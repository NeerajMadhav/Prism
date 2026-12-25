"""Single sign-on routes: start, callback, and the one-time code exchange.

The browser goes /v1/auth/{provider} -> provider -> /v1/auth/{provider}/callback -> frontend
/oauth-callback, which posts a one-time code to /v1/auth/oauth/exchange for the session tokens.
Provider rules live in `src/services/sso_service.py`.
"""

import json
from typing import Literal

import asyncpg
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from src.config.database import get_db
from src.config.settings import get_settings
from src.middleware.rate_limit import limit_by_ip
from src.middleware.rbac import require_role
from src.schemas.auth import TokenResponse
from src.services import sso_service as sso
from src.services.session_service import issue_tokens
from src.types.models import UserContext
from src.utils.encrypt import aes_decrypt, aes_encrypt
from src.utils.errors import AppError
from src.utils.kv_store import kv_pop, kv_set
from src.utils.logger import get_logger
from src.utils.security import generate_token, hash_token

router = APIRouter(prefix="/v1/auth", tags=["sso"])
logger = get_logger(__name__)

_COOKIE = "prism_sso"
_FLOW_SECONDS = 600
ProviderKey = Literal["google", "microsoft", "oidc"]


def _back_to_login(reason: str) -> RedirectResponse:
    response = RedirectResponse(f"{get_settings().frontend_url}/login?error={reason}")
    response.delete_cookie(_COOKIE, path="/v1/auth")
    return response


@router.get("/providers")
async def sign_in_options() -> dict:
    """What the login page should offer."""
    settings = get_settings()
    return {
        **sso.enabled_providers(),
        "oidc_name": settings.oidc_name,
        "password": settings.password_login_enabled,
        "signup": settings.signup_enabled and settings.password_login_enabled,
    }


@router.get("/sso-setup")
async def sso_setup(_: UserContext = Depends(require_role("admin"))) -> dict:
    """Read-only view of the server's sign-in setup, for whoever configures it."""
    settings = get_settings()
    return {
        "providers": [
            {"key": key, "enabled": enabled, "redirect_uri": sso.redirect_uri(key)}
            for key, enabled in sso.enabled_providers().items()
        ],
        "oidc_name": settings.oidc_name,
        "password_login": settings.password_login_enabled,
        "signup": settings.signup_enabled,
        "allowed_domains": sorted(settings.allowed_domains),
        "auto_join": settings.sso_auto_join_org_id is not None,
        "auto_join_role": settings.sso_auto_join_role,
    }


@router.get("/{provider_key}/callback")
@limit_by_ip("60/15minutes")
async def callback(
    request: Request,
    provider_key: ProviderKey,
    code: str = Query(default="", max_length=8192),
    state: str = Query(default="", max_length=128),
    db: asyncpg.Connection = Depends(get_db),
) -> RedirectResponse:
    if not state:
        return _back_to_login("oauth_state")
    raw = await kv_pop(f"oauth:state:{state}", db=db)
    flow = json.loads(raw) if raw else None
    browser = request.cookies.get(_COOKIE, "")
    # The cookie proves this browser started the sign-in; without it someone could be signed in
    # to an attacker's account by following a prepared link.
    if not flow or flow["provider"] != provider_key or flow["browser"] != hash_token(browser):
        return _back_to_login("oauth_state")
    if not code:
        return _back_to_login("oauth_cancelled")
    try:
        provider = await sso.get_provider(provider_key)
        if provider is None:
            return _back_to_login("oauth_failed")
        who = await sso.identify(provider, code, flow["verifier"], flow["nonce"])
        member = await sso.sign_in(db, provider, who)
    except sso.SsoRefused as exc:
        logger.warning("sso_refused", provider=provider_key, reason=exc.reason)
        return _back_to_login(exc.reason)
    except Exception as exc:
        logger.warning("sso_failed", provider=provider_key, error=str(exc))
        return _back_to_login("oauth_failed")
    user_id = await db.fetchval("SELECT id FROM users WHERE email = $1", member["email"])
    tokens = await issue_tokens(db, user_id, member["org_id"], member["role"], member["email"])
    exchange_code = generate_token(24)
    await kv_set(
        f"oauth:code:{hash_token(exchange_code)}", aes_encrypt(json.dumps(tokens)), 60, db=db
    )
    response = RedirectResponse(f"{get_settings().frontend_url}/oauth-callback?code={exchange_code}")
    response.delete_cookie(_COOKIE, path="/v1/auth")
    return response


@router.get("/{provider_key}")
@limit_by_ip("60/15minutes")
async def start(
    request: Request, provider_key: ProviderKey, db: asyncpg.Connection = Depends(get_db)
) -> RedirectResponse:
    try:
        provider = await sso.get_provider(provider_key)
    except Exception as exc:
        logger.warning("sso_discovery_failed", provider=provider_key, error=str(exc))
        return _back_to_login("oauth_failed")
    if provider is None:
        return _back_to_login("oauth_not_configured")
    state, nonce, verifier, browser = (generate_token(32) for _ in range(4))
    flow = {
        "provider": provider_key,
        "nonce": nonce,
        "verifier": verifier,
        "browser": hash_token(browser),
    }
    await kv_set(f"oauth:state:{state}", json.dumps(flow), _FLOW_SECONDS, db=db)
    response = RedirectResponse(sso.authorization_url(provider, state, nonce, verifier))
    response.set_cookie(
        _COOKIE,
        browser,
        max_age=_FLOW_SECONDS,
        path="/v1/auth",
        httponly=True,
        samesite="lax",
        secure=provider.redirect_uri.startswith("https://"),
    )
    return response


class OAuthExchangeRequest(BaseModel):
    code: str = Field(min_length=16, max_length=128)


@router.post("/oauth/exchange", response_model=TokenResponse)
@limit_by_ip("60/15minutes")
async def exchange(
    request: Request, body: OAuthExchangeRequest, db: asyncpg.Connection = Depends(get_db)
) -> TokenResponse:
    """Trade the one-time code for tokens, so tokens never appear in a browser address."""
    raw = await kv_pop(f"oauth:code:{hash_token(body.code)}", db=db)
    if not raw:
        raise AppError("Invalid or expired sign-in code", status_code=401, code="unauthorized")
    return TokenResponse(**json.loads(aes_decrypt(raw)))
