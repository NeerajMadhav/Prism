"""Email through Microsoft Graph, with AWS SES as the fallback.

A workspace can use its own Microsoft 365 mailbox (`for_org`); otherwise the server's settings
apply. Every send returns False instead of raising, so mail trouble never breaks the caller.
"""

from __future__ import annotations

import base64
import copy
import re
from email.message import EmailMessage
from typing import Any
from urllib.parse import quote
from uuid import UUID

import boto3
import httpx

from src.config.settings import get_settings
from src.utils.encrypt import aes_decrypt
from src.utils.logger import get_logger
from src.utils.retry import explain_http_error

logger = get_logger(__name__)


def _inline_pictures(html: str) -> tuple[str, dict[str, bytes]]:
    """Move pictures out of the HTML: Gmail and Outlook only show them as inline attachments."""
    pictures: dict[str, bytes] = {}

    def attach(match: re.Match[str]) -> str:
        cid = f"picture{len(pictures) + 1}"
        pictures[cid] = base64.b64decode(match[1])
        return f'src="cid:{cid}"'

    return re.sub(r'src="data:image/png;base64,([A-Za-z0-9+/=]+)"', attach, html), pictures


class EmailService:
    """Send transactional emails through Graph when configured, else SES."""

    def __init__(self) -> None:
        settings = get_settings()
        self.from_addr = settings.aws_ses_from
        self.frontend_url = settings.frontend_url
        self._ses: Any = None
        self.last_error: str | None = None  # why the last send failed, for the test button
        self._graph = {
            "tenant": settings.ms_graph_tenant_id.strip(),
            "client_id": settings.ms_graph_client_id.strip(),
            "client_secret": settings.ms_graph_client_secret.strip(),
            "sender": settings.ms_graph_sender.strip(),
        }
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            self._ses = boto3.client(
                "ses",
                region_name=settings.aws_ses_region,
                aws_access_key_id=settings.aws_access_key_id,
                aws_secret_access_key=settings.aws_secret_access_key,
            )

    @property
    def graph_configured(self) -> bool:
        g = self._graph
        return bool(g["tenant"] and g["client_id"] and g["client_secret"] and g["sender"])

    @property
    def configured(self) -> bool:
        """Whether any mail transport exists; without one every send returns False."""
        return self.graph_configured or self._ses is not None

    async def for_org(self, db: Any, org_id: UUID) -> EmailService:
        """This service, sending from the workspace's own mailbox when it has set one up."""
        row = await db.fetchrow("SELECT * FROM org_mail_settings WHERE org_id = $1", org_id)
        if row is None:
            return self
        mail = copy.copy(self)
        mail._graph = {
            "tenant": row["tenant_id"],
            "client_id": row["client_id"],
            "client_secret": aes_decrypt(row["client_secret_enc"]),
            "sender": row["sender"],
        }
        return mail

    def _graph_token(self) -> str | None:
        if not self.graph_configured:
            return None
        url = f"https://login.microsoftonline.com/{self._graph['tenant']}/oauth2/v2.0/token"
        try:
            with httpx.Client(timeout=20.0) as client:
                res = client.post(
                    url,
                    data={
                        "client_id": self._graph["client_id"],
                        "client_secret": self._graph["client_secret"],
                        "scope": "https://graph.microsoft.com/.default",
                        "grant_type": "client_credentials",
                    },
                )
                res.raise_for_status()
                return str(res.json()["access_token"])
        except Exception as exc:
            self.last_error = explain_http_error(exc)
            logger.error("ms_graph_token_failed", error=self.last_error)
            return None

    def _send_graph(
        self,
        to: list[str],
        subject: str,
        html: str,
        text: str,
        attachments: list[dict[str, Any]] | None = None,
    ) -> bool:
        token = self._graph_token()
        if not token:
            return False
        sender = self._graph["sender"]
        html, pictures = _inline_pictures(html)
        attachments = [
            *(attachments or []),
            *(
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": f"{cid}.png",
                    "contentType": "image/png",
                    "contentBytes": base64.b64encode(picture).decode("ascii"),
                    "contentId": cid,
                    "isInline": True,
                }
                for cid, picture in pictures.items()
            ),
        ]
        message: dict[str, Any] = {
            "subject": subject,
            "body": {"contentType": "HTML", "content": html or text},
            "toRecipients": [{"emailAddress": {"address": addr}} for addr in to],
        }
        if attachments:
            message["attachments"] = attachments
        try:
            with httpx.Client(timeout=30.0) as client:
                res = client.post(
                    f"https://graph.microsoft.com/v1.0/users/{quote(sender)}/sendMail",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"message": message, "saveToSentItems": True},
                )
                res.raise_for_status()
            logger.info("email_sent", transport="ms_graph", recipients=len(to), subject=subject)
            return True
        except Exception as exc:
            self.last_error = explain_http_error(exc)
            logger.error(
                "ms_graph_send_failed", recipients=len(to), subject=subject, error=self.last_error
            )
            return False

    def _send_ses(
        self,
        to: list[str],
        subject: str,
        html: str,
        text: str,
        pdf_bytes: bytes | None = None,
        pdf_filename: str = "prism-report.pdf",
    ) -> bool:
        if not self._ses:
            return False
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self.from_addr
        message["To"] = ", ".join(to)
        message.set_content(text)
        html, pictures = _inline_pictures(html)
        message.add_alternative(html, subtype="html")
        body = message.get_body(("html",))
        for cid, picture in pictures.items():
            body.add_related(picture, "image", "png", cid=f"<{cid}>")  # type: ignore[union-attr]
        if pdf_bytes:
            message.add_attachment(
                pdf_bytes, maintype="application", subtype="pdf", filename=pdf_filename
            )
        try:
            # Raw email: SES's simple send_email call cannot carry attachments.
            self._ses.send_raw_email(
                Source=self.from_addr,
                Destinations=to,
                RawMessage={"Data": message.as_bytes()},
            )
            logger.info("email_sent", transport="ses", recipients=len(to), subject=subject)
            return True
        except Exception as exc:
            logger.error("email_failed", transport="ses", subject=subject, error=str(exc))
            return False

    def _send(
        self,
        to: list[str],
        subject: str,
        html: str,
        text: str,
        pdf_bytes: bytes | None = None,
        pdf_filename: str = "prism-report.pdf",
    ) -> bool:
        """Send via Graph when configured; otherwise SES; otherwise log skip."""
        # Org and account names reach the subject; a line break would corrupt the headers.
        subject = " ".join(subject.split())
        attachments: list[dict[str, Any]] | None = None
        if pdf_bytes:
            attachments = [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": pdf_filename,
                    "contentType": "application/pdf",
                    "contentBytes": base64.b64encode(pdf_bytes).decode("ascii"),
                }
            ]
        if self.graph_configured:
            if self._send_graph(to, subject, html, text, attachments=attachments):
                return True
            logger.warning("ms_graph_send_fallback_ses", subject=subject)
        if self._send_ses(to, subject, html, text, pdf_bytes, pdf_filename):
            return True
        logger.info("email_skipped_no_transport", recipients=len(to), subject=subject)
        return False

    def send_verification(self, email: str, user_id: str, token: str) -> bool:
        link = f"{self.frontend_url}/verify-email?userId={user_id}&token={token}"
        return self._send(
            [email],
            "Verify your PRISM account",
            f"<p>Click to verify: <a href='{link}'>{link}</a></p>",
            f"Verify your account: {link}",
        )

    def send_password_reset(self, email: str, user_id: str, token: str) -> bool:
        link = f"{self.frontend_url}/reset-password?userId={user_id}&token={token}"
        return self._send(
            [email],
            "Reset your PRISM password",
            f"<p>Reset password: <a href='{link}'>{link}</a></p>",
            f"Reset password: {link}",
        )

    def invite_link(self, org_id: str, token: str) -> str:
        return f"{self.frontend_url}/accept-invite?token={token}&org_id={org_id}"

    def send_invite(self, email: str, org_id: str, org_name: str, token: str, role: str) -> bool:
        link = self.invite_link(org_id, token)
        return self._send(
            [email],
            f"You're invited to {org_name} on PRISM",
            f"<p>Join as {role}: <a href='{link}'>{link}</a></p>",
            f"Join {org_name} as {role}: {link}",
        )

    def send_alert_email(
        self, emails: list[str], org_name: str, message: str, html: str, text: str
    ) -> bool:
        return self._send(emails, f"{message[:120]} — {org_name}", html, text)

    def send_monthly_report(
        self,
        emails: list[str],
        org_name: str,
        month_label: str,
        html: str,
        text: str,
        pdf_bytes: bytes | None = None,
    ) -> bool:
        slug = re.sub(r"[^a-z0-9]+", "-", f"{org_name} {month_label}".lower()).strip("-")
        return self._send(
            emails,
            f"{org_name}: cloud cost report for {month_label}",
            html,
            text,
            pdf_bytes=pdf_bytes,
            pdf_filename=f"cloud-cost-report-{slug}.pdf",
        )
