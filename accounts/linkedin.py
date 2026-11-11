"""
Sign in with LinkedIn (OpenID Connect, scopes: openid profile email).

Only LinkedIn's member id, name and verified email are read. The access token is used once,
server to server, and is never stored. Nothing is posted to LinkedIn.
Set LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET to switch it on (see README).
"""
from __future__ import annotations

import json
import secrets
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.urls import reverse

AUTHORIZE = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN = "https://www.linkedin.com/oauth/v2/accessToken"
USERINFO = "https://api.linkedin.com/v2/userinfo"
SCOPES = "openid profile email"


class LinkedInError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(settings.LINKEDIN_CLIENT_ID and settings.LINKEDIN_CLIENT_SECRET)


def redirect_uri(request) -> str:
    return request.build_absolute_uri(reverse("accounts:linkedin_callback"))


def authorize_url(request, mode: str, nxt: str = "") -> str:
    state = secrets.token_urlsafe(24)
    request.session["li_state"] = state
    request.session["li_mode"] = mode  # signin | lawyer | link
    request.session["li_next"] = nxt
    query = urllib.parse.urlencode({"response_type": "code", "client_id": settings.LINKEDIN_CLIENT_ID,
                                    "redirect_uri": redirect_uri(request), "state": state, "scope": SCOPES})
    return f"{AUTHORIZE}?{query}"


def _json(req) -> dict:
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 - fixed https hosts
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise LinkedInError(f"LinkedIn answered with error {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise LinkedInError("LinkedIn could not be reached. Please try again.") from exc


def exchange(request, code: str) -> dict:
    """Code -> access token -> profile {sub, name, email, email_verified}."""
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(request),
                                   "client_id": settings.LINKEDIN_CLIENT_ID, "client_secret": settings.LINKEDIN_CLIENT_SECRET}).encode()
    token = _json(urllib.request.Request(TOKEN, data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"}))
    access = token.get("access_token")
    if not access:
        raise LinkedInError("LinkedIn did not confirm the sign-in.")
    info = _json(urllib.request.Request(USERINFO, headers={"Authorization": f"Bearer {access}"}))
    if not info.get("sub"):
        raise LinkedInError("LinkedIn did not send a member id.")
    return {
        "sub": str(info["sub"])[:64],
        "name": str(info.get("name") or " ".join(filter(None, [info.get("given_name"), info.get("family_name")])))[:120],
        "email": str(info.get("email") or "").lower()[:254],
        "email_verified": info.get("email_verified") is True,
    }
