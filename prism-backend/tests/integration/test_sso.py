"""Single sign-on end to end against a simulated OpenID Connect provider."""

from __future__ import annotations

import time
from functools import partial
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import ASGITransport, AsyncClient
from jose import jwk, jwt

from src.config.settings import get_settings
from src.services import sso_service as sso

ISSUER = "https://idp.example.com"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = _KEY.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
).decode()
_PUBLIC = _KEY.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
)
JWK = {**jwk.construct(_PUBLIC.decode(), "RS256").to_dict(), "kid": "k1"}


class FakeIdp:
    """Answers discovery, keys and token calls; `claims` is what the next ID token says."""

    def __init__(self) -> None:
        self.claims: dict[str, Any] = {
            "sub": "u1", "email": "new@acme.com", "name": "New Person", "email_verified": True,
        }
        self.nonce = ""
        self.token_form: dict[str, list[str]] = {}

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("openid-configuration"):
            return httpx.Response(200, json={
                "issuer": ISSUER,
                "authorization_endpoint": f"{ISSUER}/authorize",
                "token_endpoint": f"{ISSUER}/token",
                "jwks_uri": f"{ISSUER}/keys",
            })
        if path == "/keys":
            return httpx.Response(200, json={"keys": [JWK]})
        self.token_form = parse_qs(request.content.decode())
        now = int(time.time())
        token = jwt.encode(
            {"iss": ISSUER, "aud": "client", "iat": now, "exp": now + 60, "nonce": self.nonce,
             **self.claims},
            PEM, algorithm="RS256", headers={"kid": "k1"},
        )
        return httpx.Response(200, json={"id_token": token})


@pytest.fixture
def idp(monkeypatch: pytest.MonkeyPatch, app: Any) -> FakeIdp:
    fake = FakeIdp()
    settings = get_settings()
    monkeypatch.setattr(settings, "oidc_issuer", ISSUER)
    monkeypatch.setattr(settings, "oidc_client_id", "client")
    monkeypatch.setattr(settings, "oidc_client_secret", "secret")
    # Only the module under test talks to the fake; the test client keeps its own transport.
    http = type("Http", (), {
        "AsyncClient": partial(httpx.AsyncClient, transport=httpx.MockTransport(fake.handle))
    })
    monkeypatch.setattr(sso, "httpx", http)
    sso._documents.clear()
    return fake


@pytest.fixture
async def browser(app: Any) -> Any:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def _begin(browser: AsyncClient, idp: FakeIdp) -> str:
    res = await browser.get("/v1/auth/oidc")
    assert res.status_code == 307
    query = parse_qs(urlsplit(res.headers["location"]).query)
    assert query["code_challenge_method"] == ["S256"]
    idp.nonce = query["nonce"][0]
    return query["state"][0]


async def _sign_in(browser: AsyncClient, idp: FakeIdp) -> str:
    """Run the browser's part and return where it ends up."""
    state = await _begin(browser, idp)
    res = await browser.get("/v1/auth/oidc/callback", params={"code": "c", "state": state})
    return res.headers["location"]


async def _me(browser: AsyncClient, location: str) -> dict:
    code = parse_qs(urlsplit(location).query)["code"][0]
    tokens = (await browser.post("/v1/auth/oauth/exchange", json={"code": code})).json()
    again = await browser.post("/v1/auth/oauth/exchange", json={"code": code})
    assert again.status_code == 401, "a sign-in code must work once"
    res = await browser.get(
        "/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"}
    )
    return res.json()


async def test_new_person_gets_own_workspace(browser: AsyncClient, idp: FakeIdp) -> None:
    me = await _me(browser, await _sign_in(browser, idp))
    assert (me["email"], me["role"]) == ("new@acme.com", "owner")
    assert idp.token_form["code_verifier"], "PKCE verifier must reach the provider"


async def test_invited_person_joins_the_team_instead(
    browser: AsyncClient, idp: FakeIdp, auth_headers: dict, owner: dict
) -> None:
    await browser.post(
        f"/v1/orgs/{owner['org_id']}/team/invite",
        headers=auth_headers,
        json={"email": "new@acme.com", "role": "viewer"},
    )
    me = await _me(browser, await _sign_in(browser, idp))
    assert (me["org_name"], me["role"]) == ("Acme Corp", "viewer")


async def test_callback_needs_the_browser_that_started(
    browser: AsyncClient, idp: FakeIdp, app: Any
) -> None:
    state = await _begin(browser, idp)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as victim:
        res = await victim.get("/v1/auth/oidc/callback", params={"code": "c", "state": state})
    assert res.headers["location"].endswith("error=oauth_state")


async def test_replayed_token_is_refused(browser: AsyncClient, idp: FakeIdp) -> None:
    state = await _begin(browser, idp)
    idp.nonce = "from-another-sign-in"
    res = await browser.get("/v1/auth/oidc/callback", params={"code": "c", "state": state})
    assert res.headers["location"].endswith("error=oauth_failed")


@pytest.mark.parametrize("verified", [False, None])
async def test_unproven_email_cannot_take_an_account(
    browser: AsyncClient, idp: FakeIdp, owner: dict, verified: bool | None
) -> None:
    idp.claims = {"sub": "evil", "email": owner["email"], "email_verified": verified}
    if verified is None:
        del idp.claims["email_verified"]
    assert (await _sign_in(browser, idp)).endswith("error=oauth_email_untrusted")


async def test_unconfirmed_password_stops_working_after_sso(
    browser: AsyncClient, idp: FakeIdp, clean_db: Any
) -> None:
    """Someone who registered another person's address must not keep access to it."""
    from tests.conftest import STRONG_PASSWORD, _create_verified_user

    await _create_verified_user(clean_db, email="new@acme.com")
    async with clean_db.acquire() as conn:
        await conn.execute("UPDATE users SET email_verified = FALSE")
    me = await _me(browser, await _sign_in(browser, idp))
    assert me["email_verified"] is True
    login = await browser.post(
        "/v1/auth/login", json={"email": "new@acme.com", "password": STRONG_PASSWORD}
    )
    assert login.status_code == 401


async def test_company_rules_domain_auto_join_and_closed_signup(
    browser: AsyncClient, idp: FakeIdp, owner: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "sso_allowed_domains", "acme.com")
    monkeypatch.setattr(settings, "signup_enabled", False)
    assert (await _sign_in(browser, idp)).endswith("error=sso_no_access")

    monkeypatch.setattr(settings, "sso_auto_join_org_id", owner["org_id"])
    me = await _me(browser, await _sign_in(browser, idp))
    assert (me["org_name"], me["role"]) == ("Acme Corp", "viewer")

    idp.claims |= {"sub": "u2", "email": "x@elsewhere.com"}
    assert (await _sign_in(browser, idp)).endswith("error=sso_domain")


async def test_password_sign_in_can_be_turned_off(
    browser: AsyncClient, owner: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "password_login_enabled", False)
    res = await browser.post(
        "/v1/auth/login", json={"email": owner["email"], "password": owner["password"]}
    )
    assert res.status_code == 403
    options = (await browser.get("/v1/auth/providers")).json()
    assert options == {
        "google": False, "microsoft": False, "oidc": False, "oidc_name": "SSO",
        "password": False, "signup": False,
    }


def _microsoft(tenant: str) -> sso.SsoProvider:
    return sso.SsoProvider("microsoft", "c", "s", "r", "a", "t", "k", tenant=tenant)


@pytest.mark.parametrize(
    ("claims", "trusted"),
    [
        ({"tid": "attacker"}, False),
        ({"tid": "work", "xms_edov": True}, True),
        ({"tid": "9188040d-6c67-4b5b-b112-36a304b66dad"}, True),
    ],
)
def test_microsoft_email_trusted_only_when_verified(claims: dict, trusted: bool) -> None:
    full = {
        **claims, "email": "ceo@acme.com", "oid": "1",
        "iss": f"https://login.microsoftonline.com/{claims['tid']}/v2.0",
    }
    assert sso.to_identity(_microsoft("common"), full).email_trusted is trusted
    with pytest.raises(ValueError, match="another tenant"):
        sso.to_identity(_microsoft("our-tenant"), full)
