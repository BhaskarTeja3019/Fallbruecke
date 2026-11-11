"""
A very small Stripe client (no extra package). TEST MODE ONLY.

Only three calls are needed: create a Checkout session, read it back, and open the customer portal.
Webhook signatures are checked with HMAC-SHA256 as Stripe documents it.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings

API = "https://api.stripe.com/v1"
TEST_PREFIXES = ("sk_test_", "rk_test_")


class StripeError(RuntimeError):
    pass


def key_status() -> tuple[bool, str]:
    key = settings.STRIPE_SECRET_KEY or ""
    if not key:
        return False, "Stripe is not set up (no STRIPE_SECRET_KEY)."
    if not key.startswith(TEST_PREFIXES):
        return False, "Only Stripe TEST keys are allowed until the legal opinion on prices is done. The key in use was refused."
    if not (settings.STRIPE_PRICE_PRO and settings.STRIPE_PRICE_KANZLEI):
        return False, "Stripe price IDs are missing (STRIPE_PRICE_PRO, STRIPE_PRICE_KANZLEI)."
    return True, "Stripe test mode is ready."


def ready() -> bool:
    return key_status()[0]


def _flatten(data: dict, prefix: str = "") -> list[tuple[str, str]]:
    out = []
    for key, value in data.items():
        name = f"{prefix}[{key}]" if prefix else key
        if isinstance(value, dict):
            out += _flatten(value, name)
        elif isinstance(value, list):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    out += _flatten(item, f"{name}[{i}]")
                else:
                    out.append((f"{name}[{i}]", str(item)))
        elif value is not None:
            out.append((name, "true" if value is True else "false" if value is False else str(value)))
    return out


def _call(method: str, path: str, data: dict | None = None) -> dict:
    ok, why = key_status()
    if not ok:
        raise StripeError(why)
    body = urllib.parse.urlencode(_flatten(data or {})).encode() if method == "POST" else None
    url = API + path + ("?" + urllib.parse.urlencode(_flatten(data or {})) if method == "GET" and data else "")
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {settings.STRIPE_SECRET_KEY}",
        "Content-Type": "application/x-www-form-urlencoded",
        "Stripe-Version": "2024-06-20",
    })
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https host
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        try:
            message = json.loads(exc.read().decode()).get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            message = ""
        raise StripeError(f"Stripe error {exc.code}: {message or exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise StripeError("Stripe could not be reached. Check the internet connection.") from exc


def create_checkout(*, price: str, lawyer_id: str, email: str, customer: str, plan: str, success_url: str, cancel_url: str) -> dict:
    data = {
        "mode": "subscription",
        "line_items": [{"price": price, "quantity": 1}],
        "success_url": success_url,
        "cancel_url": cancel_url,
        "client_reference_id": lawyer_id,
        "metadata": {"lawyer": lawyer_id, "plan": plan},
        "subscription_data": {"metadata": {"lawyer": lawyer_id, "plan": plan}},
        "billing_address_collection": "required",
        "tax_id_collection": {"enabled": True},
        "allow_promotion_codes": True,
    }
    if customer:
        data["customer"] = customer
    else:
        data["customer_email"] = email
    return _call("POST", "/checkout/sessions", data)


def get_checkout(session_id: str) -> dict:
    return _call("GET", f"/checkout/sessions/{urllib.parse.quote(session_id)}", {"expand": ["subscription"]})


def create_portal(customer: str, return_url: str) -> dict:
    return _call("POST", "/billing_portal/sessions", {"customer": customer, "return_url": return_url})


def verify_signature(payload: bytes, header: str, secret: str, tolerance: int = 300, now: int | None = None) -> bool:
    if not secret or not header:
        return False
    parts = {}
    for item in header.split(","):
        key, _, value = item.strip().partition("=")
        parts.setdefault(key, []).append(value)
    try:
        timestamp = int(parts.get("t", ["0"])[0])
    except ValueError:
        return False
    if abs((now or int(time.time())) - timestamp) > tolerance:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in parts.get("v1", []))
