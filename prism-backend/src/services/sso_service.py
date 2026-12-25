"""Single sign-on: identity providers, token verification, and which account a person gets.

What: Google, Microsoft Entra ID and any OpenID Connect provider behind one interface.
Why server settings only: whoever configures sign-in can sign in as anyone, so an organization
owner must not be able to change it from the UI of a shared server.
How to add a provider: return an `SsoProvider` from `get_provider`; the routes in
`src/routers/sso.py` need no change.
"""

from __future__ import annotations

import base64
import hashlib
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlsplit

import asyncpg
import httpx
from jose import jwk
from jose import jwt as jose_jwt

from src.config.settings import get_settings
from src.services import audit_service as audit
from src.services.session_service import home_membership

# Tenant ID Microsoft uses for all personal accounts, whose addresses it verifies itself.
_MICROSOFT_PERSONAL_TENANT = "9188040d-6c67-4b5b-b112-36a304b66dad"
_SHARED_TENANTS = ("common", "organizations", "consumers")
_CACHE_SECONDS = 3600
_documents: dict[str, tuple[float, dict[str, Any]]] = {}


@dataclass(frozen=True)
class SsoProvider:
    key: str
    client_id: str
    client_secret: str
    redirect_uri: str
    authorize_url: str
    token_url: str
    jwks_url: str
    issuer: str = ""
    tenant: str = ""


@dataclass(frozen=True)
class Identity:
    """A person the provider vouched for."""

    subject: str
    email: str
    name: str
    email_trusted: bool
    picture: str | None = None


class SsoRefused(Exception):
    """Sign-in is not allowed. `reason` is an error code the login page explains."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# Column holding each provider's subject. Fixed names: they are placed in SQL.
_COLUMNS = {"google": "google_id", "microsoft": "microsoft_id", "oidc": "oidc_id"}


def enabled_providers() -> dict[str, bool]:
    settings = get_settings()
    return {
        "google": bool(settings.google_client_id and settings.google_client_secret),
        "microsoft": bool(settings.microsoft_client_id and settings.microsoft_client_secret),
        "oidc": bool(
            settings.oidc_issuer and settings.oidc_client_id and settings.oidc_client_secret
        ),
    }


def redirect_uri(key: str) -> str:
    """The callback address to register with the provider."""
    settings = get_settings()
    configured = {
        "google": settings.google_redirect_uri,
        "microsoft": settings.microsoft_redirect_uri,
        "oidc": settings.oidc_redirect_uri,
    }
    if configured[key]:
        return configured[key]
    # One configured address reveals the API's public host, which the others share.
    known = next((uri for uri in configured.values() if uri), "")
    parts = urlsplit(known)
    base = f"{parts.scheme}://{parts.netloc}" if known else f"http://localhost:{settings.port}"
    return f"{base}/v1/auth/{key}/callback"


async def _get_json(url: str, *, fresh: bool = False) -> dict[str, Any]:
    """Fetch a provider document (keys or discovery), cached for an hour."""
    cached = _documents.get(url)
    if cached and not fresh and time.monotonic() - cached[0] < _CACHE_SECONDS:
        return cached[1]
    async with httpx.AsyncClient(timeout=10.0) as client:
        res = await client.get(url)
        res.raise_for_status()
        document: dict[str, Any] = res.json()
    _documents[url] = (time.monotonic(), document)
    return document


async def get_provider(key: str) -> SsoProvider | None:
    """The configured provider, or None when it is not set up."""
    if not enabled_providers().get(key):
        return None
    settings = get_settings()
    if key == "google":
        return SsoProvider(
            key,
            settings.google_client_id,
            settings.google_client_secret,
            redirect_uri(key),
            "https://accounts.google.com/o/oauth2/v2/auth",
            "https://oauth2.googleapis.com/token",
            "https://www.googleapis.com/oauth2/v3/certs",
            issuer="https://accounts.google.com",
        )
    if key == "microsoft":
        tenant = settings.microsoft_tenant_id or "common"
        base = f"https://login.microsoftonline.com/{tenant}"
        return SsoProvider(
            key,
            settings.microsoft_client_id,
            settings.microsoft_client_secret,
            redirect_uri(key),
            f"{base}/oauth2/v2.0/authorize",
            f"{base}/oauth2/v2.0/token",
            f"{base}/discovery/v2.0/keys",
            tenant=tenant,
        )
    issuer = settings.oidc_issuer.strip()
    if not issuer.startswith("https://") and urlsplit(issuer).hostname != "localhost":
        raise ValueError("OIDC_ISSUER must use https://")
    found = await _get_json(f"{issuer.rstrip('/')}/.well-known/openid-configuration")
    if str(found["issuer"]).rstrip("/") != issuer.rstrip("/"):
        raise ValueError("OIDC_ISSUER does not match the provider's own issuer")
    return SsoProvider(
        key,
        settings.oidc_client_id,
        settings.oidc_client_secret,
        redirect_uri(key),
        found["authorization_endpoint"],
        found["token_endpoint"],
        found["jwks_uri"],
        issuer=found["issuer"],
    )


def authorization_url(provider: SsoProvider, state: str, nonce: str, verifier: str) -> str:
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    query = {
        "client_id": provider.client_id,
        "redirect_uri": provider.redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge.rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    if provider.key != "oidc":
        # People with a personal and a work account need to pick the right one.
        query["prompt"] = "select_account"
    return f"{provider.authorize_url}?{urlencode(query)}"


async def identify(provider: SsoProvider, code: str, verifier: str, nonce: str) -> Identity:
    """Redeem the code and return the verified person."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.post(
            provider.token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": provider.redirect_uri,
                "client_id": provider.client_id,
                "client_secret": provider.client_secret,
                "code_verifier": verifier,
            },
        )
        res.raise_for_status()
        id_token = res.json().get("id_token")
    if not id_token:
        raise ValueError("The provider returned no ID token")
    claims = await _verified_claims(provider, id_token)
    # Ties the token to this browser's sign-in, so a stolen one cannot be replayed.
    if claims.get("nonce") != nonce:
        raise ValueError("Unexpected nonce in the ID token")
    return to_identity(provider, claims)


async def _verified_claims(provider: SsoProvider, id_token: str) -> dict[str, Any]:
    """Check the signature and audience; issuer and tenant follow in `to_identity`."""
    kid = jose_jwt.get_unverified_header(id_token).get("kid")

    async def find(fresh: bool) -> dict[str, Any] | None:
        keys = (await _get_json(provider.jwks_url, fresh=fresh)).get("keys", [])
        return next((key for key in keys if key.get("kid") == kid), None)

    # Providers rotate keys, so an unknown one means the cached list may be old.
    key_data = await find(False) or await find(True)
    if key_data is None:
        raise ValueError("Unknown signing key")
    algorithms = ["RS256", "ES256"]
    algorithm = key_data.get("alg") or ("ES256" if key_data.get("kty") == "EC" else "RS256")
    if algorithm not in algorithms:
        raise ValueError(f"Unsupported signing algorithm {algorithm}")
    claims: dict[str, Any] = jose_jwt.decode(
        id_token,
        jwk.construct(key_data, algorithm=algorithm),
        algorithms=[algorithm],
        audience=provider.client_id,
        options={"verify_iss": False, "verify_at_hash": False},
    )
    return claims


def to_identity(provider: SsoProvider, claims: dict[str, Any]) -> Identity:
    """Apply each provider's rules on who issued the token and whether its email is proven."""
    email = str(claims.get("email") or "").strip().lower()
    subject = str(claims.get("sub") or "")
    if provider.key == "microsoft":
        email = email or str(claims.get("preferred_username") or "").strip().lower()
        subject = str(claims.get("oid") or subject)
        token_tenant = str(claims.get("tid", ""))
        if claims.get("iss") != f"https://login.microsoftonline.com/{token_tenant}/v2.0":
            raise ValueError("Unexpected Microsoft token issuer")
        shared = provider.tenant in _SHARED_TENANTS
        if not shared and token_tenant != provider.tenant:
            raise ValueError("Microsoft account belongs to another tenant")
        # Any Entra tenant's admin can put any address in the email claim. When the app accepts
        # every tenant, trust the address only if Microsoft vouches for it ("nOAuth" takeover).
        trusted = (
            not shared
            or token_tenant == _MICROSOFT_PERSONAL_TENANT
            or str(claims.get("xms_edov", "")).lower() in ("1", "true")
        )
    else:
        issuer = str(claims.get("iss", ""))
        if provider.key == "google" and issuer == "accounts.google.com":
            issuer = provider.issuer
        if issuer != provider.issuer:
            raise ValueError("Unexpected token issuer")
        trusted = str(claims.get("email_verified", "")).lower() == "true"
        if provider.key == "oidc":
            subject = f"{provider.issuer}|{subject}"
            if "email_verified" not in claims and get_settings().oidc_trust_email:
                trusted = True
    if not subject or "@" not in email:
        raise ValueError("The provider did not share an email address")
    picture = claims.get("picture")
    return Identity(
        subject=subject,
        email=email,
        name=str(claims.get("name") or email)[:200],
        email_trusted=trusted,
        picture=picture if isinstance(picture, str) and picture.startswith("https://") else None,
    )


async def sign_in(db: asyncpg.Connection, provider: SsoProvider, who: Identity) -> asyncpg.Record:
    """Find or create the person's account; return the membership their session opens in."""
    settings = get_settings()
    if settings.allowed_domains and who.email.rpartition("@")[2] not in settings.allowed_domains:
        raise SsoRefused("sso_domain")
    column = _COLUMNS[provider.key]
    async with db.transaction():
        user = await db.fetchrow(f"SELECT * FROM users WHERE {column} = $1", who.subject)
        if user is None:
            # First sign-in with this identity: the email decides which account it becomes.
            if not who.email_trusted:
                raise SsoRefused("oauth_email_untrusted")
            user = await db.fetchrow("SELECT * FROM users WHERE email = $1", who.email)
            if user is not None and user[column]:
                raise SsoRefused("oauth_failed")
            if user is not None:
                # Whoever signed up with this address without confirming it may not be its
                # owner. The person who just proved ownership keeps the account; the old
                # password stops working.
                await db.execute(
                    f"""
                    UPDATE users SET {column} = $2, avatar_url = COALESCE($3, avatar_url),
                        password_hash = CASE WHEN email_verified THEN password_hash END,
                        email_verified = TRUE
                    WHERE id = $1
                    """,
                    user["id"],
                    who.subject,
                    who.picture,
                )
        if user is None:
            user = await _create_user(db, column, who)
        elif who.email_trusted and who.email == user["email"]:
            await _accept_invites(db, user)
        await db.execute("UPDATE users SET last_login = NOW() WHERE id = $1", user["id"])
        membership = await home_membership(db, user["id"])
        if membership is None:
            raise SsoRefused("sso_no_access")
        await audit.record(
            db,
            membership["org_id"],
            "user.signed_in",
            user_id=user["id"],
            actor=membership["email"],
            detail=f"Single sign-on ({provider.key})",
        )
    return membership


async def _create_user(db: asyncpg.Connection, column: str, who: Identity) -> asyncpg.Record:
    """New person: invited teams first, then the company workspace, then a workspace of their own."""
    settings = get_settings()
    user = await db.fetchrow(
        f"""
        INSERT INTO users (email, name, {column}, avatar_url, email_verified)
        VALUES ($1, $2, $3, $4, TRUE) RETURNING *
        """,
        who.email,
        who.name,
        who.subject,
        who.picture,
    )
    if await _accept_invites(db, user):
        return user
    if settings.sso_auto_join_org_id:
        org_id, role = settings.sso_auto_join_org_id, settings.sso_auto_join_role
        if not await db.fetchval("SELECT 1 FROM organizations WHERE id = $1", org_id):
            raise SsoRefused("sso_no_access")
        await audit.record(
            db, org_id, "member.joined", user_id=user["id"], actor=who.email,
            target=who.email, detail=f"Joined as {role} through single sign-on",
        )
    elif settings.signup_enabled:
        role = "owner"
        org_id = await db.fetchval(
            "INSERT INTO organizations (name) VALUES ($1) RETURNING id", f"{who.name}'s workspace"
        )
        await db.execute(
            "INSERT INTO notification_settings (org_id, alert_emails) VALUES ($1, $2)",
            org_id,
            [who.email],
        )
    else:
        raise SsoRefused("sso_no_access")
    await db.execute(
        """
        INSERT INTO team_members (org_id, user_id, role, invite_accepted)
        VALUES ($1, $2, $3, TRUE)
        """,
        org_id,
        user["id"],
        role,
    )
    return user


async def _accept_invites(db: asyncpg.Connection, user: asyncpg.Record) -> bool:
    """Join every organization that invited this proven address."""
    invites = await db.fetch(
        """
        UPDATE invites SET accepted_at = NOW()
        WHERE email = $1 AND accepted_at IS NULL AND expires_at > NOW()
        RETURNING org_id, role, invited_by
        """,
        user["email"],
    )
    for invite in invites:
        await db.execute(
            """
            INSERT INTO team_members (org_id, user_id, role, invite_accepted, invited_by)
            VALUES ($1, $2, $3, TRUE, $4) ON CONFLICT (org_id, user_id) DO NOTHING
            """,
            invite["org_id"],
            user["id"],
            invite["role"],
            invite["invited_by"],
        )
        await db.execute(
            "UPDATE users SET default_org_id = $2 WHERE id = $1", user["id"], invite["org_id"]
        )
        await audit.record(
            db, invite["org_id"], "member.joined", user_id=user["id"], actor=user["email"],
            target=user["email"], detail=f"Accepted an invite as {invite['role']}",
        )
    return bool(invites)
