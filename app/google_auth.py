"""Sign in with Google (OpenID Connect, authorization code flow with PKCE).

1. start(): send the browser to Google with a random state, nonce and PKCE challenge.
2. finish(): Google redirects back to /auth/callback/google?code=...&state=... . The server swaps
   the code (plus the PKCE verifier and the client secret) for an ID token at Google's token
   endpoint, then checks the token's issuer, audience, expiry and nonce.

The ID token comes straight from Google's token endpoint over TLS, so per OpenID Connect
(section 3.1.3.7) its signature doesn't need a separate check.
"""
import base64
import hashlib
import json
import secrets
import time
from urllib.parse import urlencode

import httpx

from .config import Settings

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
CALLBACK_PATH = "/auth/callback/google"


class GoogleAuthError(Exception):
    pass


def configured(s: Settings) -> bool:
    return bool(s.google_client_id and s.google_client_secret)


def redirect_uri(s: Settings) -> str:
    return f"{s.base_url.rstrip('/')}{CALLBACK_PATH}"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def start(s: Settings) -> tuple[str, dict]:
    """Return (Google sign-in URL, values to keep in the session until the callback)."""
    flow = {
        "state": secrets.token_urlsafe(32),
        "nonce": secrets.token_urlsafe(32),
        "verifier": secrets.token_urlsafe(64),
    }
    query = urlencode({
        "client_id": s.google_client_id,
        "redirect_uri": redirect_uri(s),
        "response_type": "code",
        "scope": "openid email profile",
        "state": flow["state"],
        "nonce": flow["nonce"],
        "code_challenge": _b64url(hashlib.sha256(flow["verifier"].encode()).digest()),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    return f"{AUTHORIZE_URL}?{query}", flow


def finish(s: Settings, flow: dict, query: dict) -> dict:
    """Check the callback and return the user's claims (sub, email, name, ...)."""
    if query.get("error"):
        raise GoogleAuthError(f"Google returned {query['error']}")
    if not secrets.compare_digest(query.get("state", ""), flow.get("state", "")):
        raise GoogleAuthError("state mismatch")
    code = query.get("code")
    if not code:
        raise GoogleAuthError("no code")
    try:
        r = httpx.post(TOKEN_URL, data={
            "code": code,
            "client_id": s.google_client_id,
            "client_secret": s.google_client_secret,
            "redirect_uri": redirect_uri(s),
            "grant_type": "authorization_code",
            "code_verifier": flow["verifier"],
        }, timeout=10)
    except httpx.HTTPError as e:
        raise GoogleAuthError("couldn't reach Google") from e
    if not r.is_success:
        raise GoogleAuthError(f"token endpoint returned {r.status_code}")
    id_token = r.json().get("id_token", "")
    try:
        payload = id_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError) as e:
        raise GoogleAuthError("bad ID token") from e
    if claims.get("iss") not in ISSUERS:
        raise GoogleAuthError("wrong issuer")
    if claims.get("aud") != s.google_client_id:
        raise GoogleAuthError("wrong audience")
    if int(claims.get("exp", 0)) < time.time():
        raise GoogleAuthError("token expired")
    if not secrets.compare_digest(str(claims.get("nonce", "")), flow["nonce"]):
        raise GoogleAuthError("nonce mismatch")
    if not claims.get("sub"):
        raise GoogleAuthError("no user id")
    return claims
