"""Email-code sign-in through Supabase Auth.

1. send_code(): Supabase emails the parent a one-time code (and creates the account the first time).
2. verify_code(): the parent types the code; Supabase checks it and returns the user.

The server makes both calls, so the browser never talks to Supabase. Only the project URL and the
publishable key are used; the secret key is not needed and should not be given to this app.
For Supabase to email a code rather than a link, the "Magic link or OTP" and "Confirm sign up"
email templates must contain {{ .Token }}.
"""
import logging
import re

import httpx

from .config import Settings

log = logging.getLogger("hope_in_steps")


def configured(s: Settings) -> bool:
    return bool(s.supabase_url and s.supabase_publishable_key)


class AuthError(Exception):
    """A Supabase Auth call failed. `message` is safe to show to the parent."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.message = message
        self.status = status


def _post(s: Settings, path: str, body: dict) -> dict:
    try:
        r = httpx.post(
            f"{s.supabase_url.rstrip('/')}/auth/v1/{path}",
            headers={"apikey": s.supabase_publishable_key},
            json=body,
            timeout=10,
        )
    except httpx.HTTPError as e:
        raise AuthError("We couldn't reach the sign-in service. Please try again.") from e
    if r.is_success:
        return r.json() if r.content else {}
    try:
        err = r.json()
    except ValueError:
        err = {}
    code = str(err.get("error_code") or err.get("code") or "")
    msg = str(err.get("msg") or err.get("message") or err.get("error_description") or "")
    # Supabase's code and message describe the limit or problem; neither contains the email address.
    log.warning("Supabase %s returned %s: %s %s", path, r.status_code, code, msg[:200])
    if r.status_code == 429:
        wait = re.search(r"after (\d+) seconds?", msg)
        if wait:
            raise AuthError(f"Please wait {wait.group(1)} seconds before asking for another code.", 429)
        if code == "over_email_send_rate_limit" or "email rate limit" in msg.lower():
            raise AuthError("We've sent the most sign-in emails allowed for now. Please try again in an hour, "
                            "or use the code from the email you already got.", 429)
        raise AuthError("Too many requests. Please wait a minute and try again.", 429)
    raise AuthError("", r.status_code)


def send_code(s: Settings, email: str) -> None:
    """Email a one-time sign-in code. Creates the account the first time an email is used."""
    try:
        _post(s, "otp", {"email": email, "create_user": True})
    except AuthError as e:
        if not e.message:
            e.message = "We couldn't send a code to that email. Check it and try again."
        raise


def verify_code(s: Settings, email: str, code: str) -> dict:
    """Check the code the parent typed. Returns the Supabase user (id, email, ...)."""
    try:
        data = _post(s, "verify", {"type": "email", "email": email, "token": code})
    except AuthError as e:
        if not e.message:
            e.message = "That code is wrong or has expired. Check it, or send a new code."
        raise
    user = data.get("user") or {}
    if not user.get("id"):
        raise AuthError("Sign-in failed. Please send a new code.")
    return user
