"""Team membership and invite routes."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Request

from src.config.database import get_db
from src.config.settings import get_settings
from src.middleware.org_scope import get_org_access
from src.middleware.rate_limit import limiter
from src.middleware.rbac import require_role
from src.services import audit_service as audit
from src.schemas.team import (
    AcceptInviteRequest,
    ChangeRoleRequest,
    InviteCreatedResponse,
    InviteLookupRequest,
    InviteRequest,
    MessageResponse,
)
from src.services.email_service import EmailService
from src.types.models import UserContext
from src.utils.errors import AppError
from src.utils.security import generate_token, hash_password, verify_password

router = APIRouter(prefix="/v1/orgs/{org_id}/team", tags=["team"])
email_service = EmailService()
INVITE_LIFETIME = timedelta(days=7)


def _serialize_member(row: asyncpg.Record) -> dict:
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "email": row["email"],
        "name": row["name"],
        "role": row["role"],
        "invite_accepted": row["invite_accepted"],
        "created_at": row["created_at"].isoformat(),
    }


@router.get("")
async def list_team(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("viewer")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    rows = await db.fetch(
        """
        SELECT tm.*, u.email, u.name
        FROM team_members tm
        JOIN users u ON u.id = tm.user_id
        WHERE tm.org_id = $1
        ORDER BY tm.created_at ASC
        """,
        org["id"],
    )
    return [_serialize_member(r) for r in rows]


@router.post("/invite", response_model=InviteCreatedResponse, status_code=201)
@limiter.limit("60/hour")
async def invite_member(
    request: Request,
    body: InviteRequest,
    org: dict = Depends(get_org_access),
    current_user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> InviteCreatedResponse:
    existing_member = await db.fetchval(
        """
        SELECT 1 FROM team_members tm
        JOIN users u ON u.id = tm.user_id
        WHERE tm.org_id = $1 AND u.email = $2
        """,
        org["id"],
        body.email,
    )
    if existing_member:
        raise AppError("User is already a team member", status_code=409, code="conflict")

    active_invite = await db.fetchval(
        """
        SELECT 1 FROM invites
        WHERE org_id = $1 AND email = $2 AND accepted_at IS NULL AND expires_at > NOW()
        """,
        org["id"],
        body.email,
    )
    if active_invite:
        raise AppError("An active invite already exists for this email", status_code=409)

    raw_token = generate_token(32)
    # An expired invite still holds the unique (org, email) slot, so renew it in place.
    invite = await db.fetchrow(
        """
        INSERT INTO invites (org_id, email, role, token_hash, expires_at, invited_by)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (org_id, email) WHERE accepted_at IS NULL DO UPDATE SET
          role = EXCLUDED.role, token_hash = EXCLUDED.token_hash,
          expires_at = EXCLUDED.expires_at, invited_by = EXCLUDED.invited_by, created_at = NOW()
        RETURNING id, email, role
        """,
        org["id"],
        body.email,
        body.role,
        hash_password(raw_token),
        datetime.now(tz=UTC) + INVITE_LIFETIME,
        current_user.user_id,
    )
    await audit.record(db, org["id"], "invite.sent", target=body.email, detail=body.role, user=current_user)
    return await _send_invite(db, org, invite, raw_token)


async def _send_invite(
    db: asyncpg.Connection, org: dict, invite: asyncpg.Record, raw_token: str
) -> InviteCreatedResponse:
    """Email the invite; hand the link to the admin only if that fails."""
    mail = await email_service.for_org(db, org["id"])
    sent = await asyncio.to_thread(
        mail.send_invite,
        invite["email"],
        str(org["id"]),
        org["name"],
        raw_token,
        invite["role"],
    )
    return InviteCreatedResponse(
        message="Invite sent" if sent else "Invite created. Email is unavailable, so share the link.",
        invite_id=str(invite["id"]),
        email_sent=sent,
        invite_url=None if sent else email_service.invite_link(str(org["id"]), raw_token),
    )


@router.get("/invites")
async def list_invites(
    org: dict = Depends(get_org_access),
    _: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    """Invites that nobody has accepted yet, expired ones included."""
    rows = await db.fetch(
        """
        SELECT id, email, role, created_at, expires_at, expires_at < NOW() AS expired
        FROM invites WHERE org_id = $1 AND accepted_at IS NULL ORDER BY created_at DESC
        """,
        org["id"],
    )
    return [
        {
            "id": str(r["id"]),
            "email": r["email"],
            "role": r["role"],
            "created_at": r["created_at"].isoformat(),
            "expires_at": r["expires_at"].isoformat(),
            "expired": r["expired"],
        }
        for r in rows
    ]


@router.post("/invites/{invite_id}/resend", response_model=InviteCreatedResponse)
@limiter.limit("30/hour")
async def resend_invite(
    request: Request,
    invite_id: UUID,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> InviteCreatedResponse:
    """Issue a new link; the old one stops working."""
    raw_token = generate_token(32)
    invite = await db.fetchrow(
        """
        UPDATE invites SET token_hash = $3, expires_at = $4
        WHERE id = $1 AND org_id = $2 AND accepted_at IS NULL
        RETURNING id, email, role
        """,
        invite_id,
        org["id"],
        hash_password(raw_token),
        datetime.now(tz=UTC) + INVITE_LIFETIME,
    )
    if invite is None:
        raise AppError("Invite not found", status_code=404)
    await audit.record(db, org["id"], "invite.resent", target=invite["email"], user=user)
    return await _send_invite(db, org, invite, raw_token)


@router.delete("/invites/{invite_id}", response_model=MessageResponse)
async def revoke_invite(
    invite_id: UUID,
    org: dict = Depends(get_org_access),
    user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> MessageResponse:
    email = await db.fetchval(
        "DELETE FROM invites WHERE id = $1 AND org_id = $2 AND accepted_at IS NULL RETURNING email",
        invite_id,
        org["id"],
    )
    if email is None:
        raise AppError("Invite not found", status_code=404)
    await audit.record(db, org["id"], "invite.revoked", target=email, user=user)
    return MessageResponse(message="Invite revoked")


async def _find_invite(db: asyncpg.Connection, org_id: UUID, token: str) -> asyncpg.Record:
    """Look up an open invite by its secret token."""
    invites = await db.fetch(
        """
        SELECT i.*, o.name AS org_name FROM invites i JOIN organizations o ON o.id = i.org_id
        WHERE i.org_id = $1 AND i.accepted_at IS NULL ORDER BY i.created_at DESC
        """,
        org_id,
    )
    invite = next((row for row in invites if verify_password(token, row["token_hash"])), None)
    if invite is None:
        raise AppError("Invalid invite token", status_code=400)
    if invite["expires_at"] < datetime.now(tz=UTC):
        raise AppError("Invite has expired", status_code=400)
    return invite


@router.post("/invite-details")
@limiter.limit("30/15minutes")
async def invite_details(
    request: Request,
    body: InviteLookupRequest,
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    """What the invite page shows: who is invited, where, and if they need to set a password."""
    invite = await _find_invite(db, body.org_id, body.token)
    has_account = await db.fetchval("SELECT 1 FROM users WHERE email = $1", invite["email"])
    return {
        "email": invite["email"],
        "org_name": invite["org_name"],
        "role": invite["role"],
        "has_account": has_account is not None,
    }


@router.post("/accept-invite", response_model=dict)
@limiter.limit("30/15minutes")
async def accept_invite(
    request: Request,
    body: AcceptInviteRequest,
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    invite = await _find_invite(db, body.org_id, body.token)
    async with db.transaction():
        user = await db.fetchrow("SELECT id FROM users WHERE email = $1", invite["email"])
        if not user:
            if not get_settings().password_login_enabled:
                raise AppError("Use single sign-on with this email to join", status_code=403)
            if not body.name or not body.password:
                raise AppError("Name and password required for new users", status_code=400)
            user = await db.fetchrow(
                """
                INSERT INTO users (email, name, password_hash, email_verified)
                VALUES ($1, $2, $3, TRUE)
                RETURNING id
                """,
                invite["email"],
                body.name,
                hash_password(body.password),
            )
        member = await db.fetchval(
            """
            INSERT INTO team_members (org_id, user_id, role, invite_accepted, invited_by)
            VALUES ($1, $2, $3, TRUE, $4)
            ON CONFLICT (org_id, user_id) DO NOTHING RETURNING id
            """,
            body.org_id,
            user["id"],
            invite["role"],
            invite["invited_by"],
        )
        if member is None:
            raise AppError("User is already a member", status_code=409)
        # Next sign-in opens the org they just joined, even if they already had one.
        await db.execute(
            "UPDATE users SET default_org_id = $2 WHERE id = $1", user["id"], body.org_id
        )
        await db.execute("UPDATE invites SET accepted_at = NOW() WHERE id = $1", invite["id"])
        await audit.record(
            db, body.org_id, "member.joined", user_id=user["id"], actor=invite["email"],
            target=invite["email"], detail=f"Accepted an invite as {invite['role']}",
        )
    return {"message": "Invite accepted", "user_id": str(user["id"])}


@router.put("/{member_id}/role")
async def change_role(
    member_id: UUID,
    body: ChangeRoleRequest,
    org: dict = Depends(get_org_access),
    current_user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    member = await db.fetchrow(
        "SELECT * FROM team_members WHERE id = $1 AND org_id = $2",
        member_id,
        org["id"],
    )
    if not member:
        raise AppError("Member not found", status_code=404)

    if member["role"] == "owner" and body.role != "owner":
        raise AppError("Cannot demote the organization owner", status_code=403)

    if body.role == "owner":
        if current_user.role != "owner":
            raise AppError("Only the owner can assign ownership", status_code=403)
        async with db.transaction():
            await db.execute(
                "UPDATE team_members SET role = 'admin' WHERE org_id = $1 AND role = 'owner'",
                org["id"],
            )
            await db.execute(
                "UPDATE team_members SET role = $1 WHERE id = $2",
                body.role,
                member_id,
            )
    else:
        await db.execute(
            "UPDATE team_members SET role = $1 WHERE id = $2 AND org_id = $3",
            body.role,
            member_id,
            org["id"],
        )

    row = await db.fetchrow(
        """
        SELECT tm.*, u.email, u.name FROM team_members tm
        JOIN users u ON u.id = tm.user_id
        WHERE tm.id = $1
        """,
        member_id,
    )
    await audit.record(db, org["id"], "member.role_changed", target=row["email"], detail=body.role, user=current_user)
    return _serialize_member(row)  # type: ignore[arg-type]


@router.delete("/{member_id}", response_model=MessageResponse)
async def remove_member(
    member_id: UUID,
    org: dict = Depends(get_org_access),
    current_user: UserContext = Depends(require_role("admin")),
    db: asyncpg.Connection = Depends(get_db),
) -> MessageResponse:
    member = await db.fetchrow(
        """
        SELECT tm.*, u.email FROM team_members tm JOIN users u ON u.id = tm.user_id
        WHERE tm.id = $1 AND tm.org_id = $2
        """,
        member_id,
        org["id"],
    )
    if not member:
        raise AppError("Member not found", status_code=404)
    if member["role"] == "owner":
        raise AppError("Cannot remove the organization owner", status_code=403)
    if member["user_id"] == current_user.user_id and current_user.role == "owner":
        raise AppError("Owner cannot remove themselves", status_code=403)
    await db.execute("DELETE FROM team_members WHERE id = $1", member_id)
    # Drop sessions so removed users cannot refresh into a leftover membership race.
    await db.execute(
        "UPDATE refresh_tokens SET revoked_at = NOW() WHERE user_id = $1 AND revoked_at IS NULL",
        member["user_id"],
    )
    await audit.record(db, org["id"], "member.removed", target=member["email"], user=current_user)
    return MessageResponse(message="Member removed")
