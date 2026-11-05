"""
Two-factor sign-in with an authenticator app (TOTP, RFC 6238), standard library only.

The secret is stored encrypted with the platform master key. A code can be used only once
(replay protection), and one step of clock drift either way is accepted.
"""
import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10 ** DIGITS).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((now or time.time()) // STEP)


def verify(secret: str, code: str, last_step: int = -1, now: float | None = None) -> int | None:
    """Returns the matched time step (store it to block reuse), or None."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS or not secret:
        return None
    step = current_step(now)
    for s in (step - 1, step, step + 1):
        if s > last_step and hmac.compare_digest(_code(secret, s), code):
            return s
    return None


def provisioning_uri(secret: str, account: str, issuer: str = "AI Advocate") -> str:
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={STEP}"


def qr_svg(uri: str) -> str:
    """An inline SVG QR code, or an empty string if the qrcode package is not installed."""
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return ""
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf)
    svg = buf.getvalue().decode()
    return svg[svg.find("<svg"):]


def encrypt(secret: str) -> str:
    from cases.crypto import _master

    return _master().encrypt(secret.encode()).decode()


def decrypt(token: str) -> str:
    from cases.crypto import _master

    return _master().decrypt(token.encode()).decode() if token else ""
