"""Password sign-up and sign-in, tokens, profile and organization switching.

Single sign-on is in `src/routers/sso.py`.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from src.config.database import get_db
from src.config.settings import get_settings
from src.middleware.auth import get_current_user
from src.middleware.rate_limit import SignInGuard, limit_by_ip, limiter
from src.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    SignupRequest,
    TokenResponse,
    UpdateProfileRequest,
    VerifyEmailRequest,
)
from src.services import audit_service as audit
from src.services.email_service import EmailService
from src.services.session_service import home_membership, issue_tokens
from src.types.models import UserContext
from src.utils.errors import AppError
from src.utils.logger import get_logger
from src.utils.security import (
    generate_token,
    hash_password,
    hash_token,
    verify_password,
)

router = APIRouter(prefix="/v1/auth", tags=["auth"])
logger = get_logger(__name__)
email_service = EmailService()


@router.post("/signup", response_model=dict)
@limit_by_ip("10/15minutes")
async def signup(request: Request, body: SignupRequest, db: asyncpg.Connection = Depends(get_db)) -> dict:
    _require_password_sign_in()
    if not get_settings().signup_enabled:
        raise AppError("Sign-up is closed. Ask an admin for an invite.", status_code=403)
    existing = await db.fetchval("SELECT id FROM users WHERE email = $1", body.email)
    if existing:
        raise AppError("Email already registered", status_code=409, code="conflict")

    password_hash = hash_password(body.password)
    raw_token = generate_token(32)
    token_hash = hash_password(raw_token)
    expires = datetime.now(tz=UTC) + timedelta(hours=24)

    # A development machine without mail could never deliver the link, so nobody could log in.
    skip_verification = (
        get_settings().environment == "development" and not email_service.configured
    )
    try:
        async with db.transaction():
            user = await db.fetchrow(
                """
                INSERT INTO users (
                  email, name, password_hash, email_verify_token, email_verify_expires, email_verified
                )
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING id
                """,
                body.email,
                body.name,
                password_hash,
                token_hash,
                expires,
                skip_verification,
            )
            org = await db.fetchrow(
                "INSERT INTO organizations (name) VALUES ($1) RETURNING id",
                body.org_name,
            )
            await db.execute(
                """
                INSERT INTO team_members (org_id, user_id, role, invite_accepted)
                VALUES ($1, $2, 'owner', TRUE)
                """,
                org["id"],
                user["id"],
            )
            await db.execute(
                """
                INSERT INTO notification_settings (org_id, alert_emails)
                VALUES ($1, $2)
                """,
                org["id"],
                [body.email],
            )
    except asyncpg.UniqueViolationError as exc:
        raise AppError("Email already registered", status_code=409, code="conflict") from exc

    if skip_verification:
        message = "Account created. You can sign in now."
    elif await asyncio.to_thread(
        email_service.send_verification, body.email, str(user["id"]), raw_token
    ):
        message = "Account created. Check your email to verify."
    else:
        message = (
            "Account created, but the verification email could not be sent. "
            "Ask your administrator to check the server's email settings."
        )
    logger.info("user_signup", user_id=str(user["id"]), org_id=str(org["id"]))
    return {
        "message": message,
        "email_verified": skip_verification,
        "user_id": str(user["id"]),
        "org_id": str(org["id"]),
    }


@router.post("/verify-email", response_model=MessageResponse)
@limit_by_ip("10/15minutes")
async def verify_email(
    request: Request, body: VerifyEmailRequest, db: asyncpg.Connection = Depends(get_db)
) -> MessageResponse:
    user = await db.fetchrow("SELECT * FROM users WHERE id = $1", body.user_id)
    if not user or user["email_verified"]:
        raise AppError("Invalid or expired verification token", status_code=400)
    if not user["email_verify_expires"] or user["email_verify_expires"] < datetime.now(tz=UTC):
        raise AppError("Invalid or expired verification token", status_code=400)
    if not verify_password(body.token, user["email_verify_token"]):
        raise AppError("Invalid or expired verification token", status_code=400)

    await db.execute(
        """
        UPDATE users
        SET email_verified = TRUE, email_verify_token = NULL, email_verify_expires = NULL
        WHERE id = $1
        """,
        user["id"],
    )
    return MessageResponse(message="Email verified. You can now log in.")


@router.post("/resend-verification", response_model=MessageResponse)
@limit_by_ip("10/15minutes")
async def resend_verification(
    request: Request, body: ResendVerificationRequest, db: asyncpg.Connection = Depends(get_db)
) -> MessageResponse:
    user = await db.fetchrow("SELECT * FROM users WHERE email = $1", body.email)
    if user and not user["email_verified"]:
        raw_token = generate_token(32)
        await db.execute(
            """
            UPDATE users
            SET email_verify_token = $1, email_verify_expires = $2
            WHERE id = $3
            """,
            hash_password(raw_token),
            datetime.now(tz=UTC) + timedelta(hours=24),
            user["id"],
        )
        await asyncio.to_thread(
            email_service.send_verification, body.email, str(user["id"]), raw_token
        )
    return MessageResponse(message="If that email exists and is unverified, a new link was sent.")


def _require_password_sign_in() -> None:
    if not get_settings().password_login_enabled:
        raise AppError("Use single sign-on to sign in", status_code=403, code="forbidden")


@router.post("/login")
@limit_by_ip("10/15minutes")
async def login(request: Request, body: LoginRequest, db: asyncpg.Connection = Depends(get_db)) -> dict:
    _require_password_sign_in()
    if SignInGuard.blocked(body.email):
        logger.warning("login_failed", reason="paused")
        raise AppError(
            "Too many failed attempts for this email. Wait 15 minutes or reset your password.",
            status_code=429,
            code="rate_limited",
        )
    user = await db.fetchrow("SELECT * FROM users WHERE email = $1", body.email)
    valid = verify_password(body.password, user["password_hash"] if user else None)
    if not user or not valid:
        SignInGuard.failed(body.email)
        logger.warning("login_failed", reason="invalid_credentials")
        raise AppError("Invalid email or password", status_code=401, code="unauthorized")
    if not user["email_verified"]:
        logger.warning("login_failed", reason="unverified")
        raise AppError("Check your email to verify your account.", status_code=403, code="forbidden")

    membership = await home_membership(db, user["id"])
    if not membership:
        logger.warning("login_failed", reason="no_membership")
        raise AppError("No organization membership found", status_code=403)

    tokens = await issue_tokens(
        db, user["id"], membership["org_id"], membership["role"], user["email"]
    )
    SignInGuard.succeeded(body.email)
    await db.execute("UPDATE users SET last_login = NOW() WHERE id = $1", user["id"])
    await audit.record(
        db, membership["org_id"], "user.signed_in", user_id=user["id"], actor=user["email"]
    )
    logger.info(
        "user_login",
        user_id=str(user["id"]),
        org_id=str(membership["org_id"]),
        email=user["email"],
    )
    return {
        **tokens,
        "user": {
            "id": str(user["id"]),
            "email": user["email"],
            "name": user["name"],
            "org_id": str(membership["org_id"]),
            "role": membership["role"],
        },
    }


@router.post("/refresh", response_model=TokenResponse)
# Every page load refreshes and an office shares one IP; tokens are 64 random bytes, so a
# tight limit here only logs real users out.
@limit_by_ip("300/15minutes")
async def refresh(request: Request, body: RefreshRequest, db: asyncpg.Connection = Depends(get_db)) -> TokenResponse:
    # Atomic revoke-by-hash: only one concurrent caller wins the row.
    revoked = await db.fetchrow(
        """
        UPDATE refresh_tokens
        SET revoked_at = NOW()
        WHERE token_hash = $1 AND revoked_at IS NULL AND expires_at > NOW()
        RETURNING user_id
        """,
        hash_token(body.refresh_token),
    )
    if revoked is None:
        raise AppError("Invalid or expired refresh token", status_code=401)

    membership = await home_membership(db, revoked["user_id"])
    if membership is None:
        raise AppError("No organization membership found", status_code=403)

    tokens = await issue_tokens(
        db, revoked["user_id"], membership["org_id"], membership["role"], membership["email"]
    )
    return TokenResponse(**tokens)


@router.post("/logout", response_model=MessageResponse)
@limit_by_ip("60/15minutes")
async def logout(request: Request, body: LogoutRequest, db: asyncpg.Connection = Depends(get_db)) -> MessageResponse:
    await db.execute(
        """
        UPDATE refresh_tokens
        SET revoked_at = NOW()
        WHERE token_hash = $1 AND revoked_at IS NULL AND expires_at > NOW()
        """,
        hash_token(body.refresh_token),
    )
    return MessageResponse(message="Logged out")


@router.post("/forgot-password", response_model=MessageResponse)
@limit_by_ip("10/15minutes")
async def forgot_password(
    request: Request,
    body: ForgotPasswordRequest,
    db: asyncpg.Connection = Depends(get_db),
) -> MessageResponse:
    _require_password_sign_in()
    user = await db.fetchrow("SELECT * FROM users WHERE email = $1", body.email)
    if user and user["email_verified"]:
        raw = generate_token(32)
        # Stored in Postgres so password reset works without Redis.
        await db.execute(
            """
            UPDATE users
            SET password_reset_token = $1, password_reset_expires = $2
            WHERE id = $3
            """,
            hash_password(raw),
            datetime.now(tz=UTC) + timedelta(hours=1),
            user["id"],
        )
        await asyncio.to_thread(
            email_service.send_password_reset, body.email, str(user["id"]), raw
        )
    return MessageResponse(message="If that email exists, a reset link was sent.")


@router.post("/reset-password", response_model=MessageResponse)
@limit_by_ip("10/15minutes")
async def reset_password(
    request: Request,
    body: ResetPasswordRequest,
    db: asyncpg.Connection = Depends(get_db),
) -> MessageResponse:
    user = await db.fetchrow("SELECT * FROM users WHERE id = $1", body.user_id)
    if (
        not user
        or not user["password_reset_token"]
        or not user["password_reset_expires"]
        or user["password_reset_expires"] < datetime.now(tz=UTC)
        or not verify_password(body.token, user["password_reset_token"])
    ):
        raise AppError("Invalid or expired reset token", status_code=400)

    await db.execute(
        """
        UPDATE users
        SET password_hash = $1, password_reset_token = NULL, password_reset_expires = NULL
        WHERE id = $2
        """,
        hash_password(body.new_password),
        body.user_id,
    )
    await db.execute(
        "UPDATE refresh_tokens SET revoked_at = NOW() WHERE user_id = $1 AND revoked_at IS NULL",
        body.user_id,
    )
    SignInGuard.succeeded(user["email"])
    return MessageResponse(message="Password updated. Please log in again.")


@router.get("/me")
async def me(
    current_user: UserContext = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    user = await db.fetchrow("SELECT * FROM users WHERE id = $1", current_user.user_id)
    if not user:
        raise AppError("Authentication required", status_code=401)
    org = await db.fetchrow("SELECT id, name FROM organizations WHERE id = $1", current_user.org_id)
    return {
        "id": str(user["id"]),
        "email": user["email"],
        "name": user["name"],
        "avatar_url": user["avatar_url"],
        "org_id": str(current_user.org_id),
        "org_name": org["name"] if org else None,
        "role": current_user.role,
        "email_verified": user["email_verified"],
        "last_login": user["last_login"].isoformat() if user["last_login"] else None,
    }


@router.put("/me")
async def update_me(
    body: UpdateProfileRequest,
    current_user: UserContext = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_db),
) -> dict:
    user = await db.fetchrow(
        """
        UPDATE users
        SET name = COALESCE($1, name), avatar_url = COALESCE($2, avatar_url)
        WHERE id = $3
        RETURNING id, email, name, avatar_url
        """,
        body.name,
        body.avatar_url,
        current_user.user_id,
    )
    return {
        "id": str(user["id"]),
        "email": user["email"],
        "name": user["name"],
        "avatar_url": user["avatar_url"],
    }


@router.post("/change-password", response_model=MessageResponse)
@limiter.limit("10/15minutes")
async def change_password(
    request: Request,
    body: ChangePasswordRequest,
    current_user: UserContext = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_db),
) -> MessageResponse:
    user = await db.fetchrow("SELECT password_hash FROM users WHERE id = $1", current_user.user_id)
    if not user or not verify_password(body.current_password, user["password_hash"]):
        raise AppError("Current password is incorrect", status_code=400)
    await db.execute(
        "UPDATE users SET password_hash = $1 WHERE id = $2",
        hash_password(body.new_password),
        current_user.user_id,
    )
    # Root cause: stolen refresh tokens survived password change — revoke all sessions.
    await db.execute(
        "UPDATE refresh_tokens SET revoked_at = NOW() WHERE user_id = $1 AND revoked_at IS NULL",
        current_user.user_id,
    )
    await audit.record(db, current_user.org_id, "user.password_changed", user=current_user)
    return MessageResponse(message="Password changed")


@router.get("/orgs")
async def my_orgs(
    current_user: UserContext = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_db),
) -> list[dict]:
    """Organizations the user belongs to."""
    # An API key acts for one org only; it must not reveal the owner's others.
    if current_user.is_api_key:
        raise AppError("API keys cannot list organizations", status_code=403)
    rows = await db.fetch(
        """
        SELECT o.id, o.name, tm.role FROM team_members tm
        JOIN organizations o ON o.id = tm.org_id
        WHERE tm.user_id = $1 AND tm.invite_accepted = TRUE ORDER BY o.name
        """,
        current_user.user_id,
    )
    return [{"id": str(r["id"]), "name": r["name"], "role": r["role"]} for r in rows]


class SwitchOrgRequest(BaseModel):
    org_id: UUID


@router.post("/switch-org", response_model=TokenResponse)
async def switch_org(
    body: SwitchOrgRequest,
    current_user: UserContext = Depends(get_current_user),
    db: asyncpg.Connection = Depends(get_db),
) -> TokenResponse:
    """Issue tokens for another of the user's organizations and remember the choice."""
    if current_user.is_api_key:
        raise AppError("API keys cannot switch organizations", status_code=403)
    role = await db.fetchval(
        """
        SELECT role FROM team_members
        WHERE user_id = $1 AND org_id = $2 AND invite_accepted = TRUE
        """,
        current_user.user_id,
        body.org_id,
    )
    if role is None:
        raise AppError("Organization not found", status_code=403, code="forbidden")
    await db.execute(
        "UPDATE users SET default_org_id = $2 WHERE id = $1", current_user.user_id, body.org_id
    )
    tokens = await issue_tokens(
        db, current_user.user_id, body.org_id, role, current_user.email
    )
    return TokenResponse(**tokens)
