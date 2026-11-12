"""
Per-case envelope encryption.

Each case gets its own random data key. The data key is stored only in wrapped (encrypted) form,
wrapped by the platform master key (FIELD_ENCRYPTION_KEY, rotatable). The story, answers,
document text, uploaded files and messages are encrypted with the case's data key.

Deleting a case destroys its wrapped key, so any leftover copy (for example in a backup)
can no longer be decrypted ("crypto-shredding").
"""
import json
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings


@lru_cache(maxsize=1)
def _master() -> MultiFernet:
    return MultiFernet([Fernet(k.encode()) for k in settings.FIELD_ENCRYPTION_KEYS])


def new_wrapped_key() -> bytes:
    return _master().encrypt(Fernet.generate_key())


def rewrap(wrapped: bytes) -> bytes:
    """Re-encrypt a case key with the newest master key (key rotation)."""
    return _master().rotate(bytes(wrapped))


class CaseCipher:
    """Encrypts a case's content. With a vault, personal identifiers are tokenised first (see vault.py)."""

    def __init__(self, wrapped_key: bytes, vault=None):
        self.vault = vault
        if not wrapped_key:
            raise ValueError("This case has no encryption key (it may have been deleted).")
        try:
            self._f = Fernet(_master().decrypt(bytes(wrapped_key)))
        except InvalidToken as exc:  # wrong master key or tampered value
            raise ValueError("Cannot unlock this case's key.") from exc

    def encrypt_bytes(self, data: bytes) -> bytes:
        return self._f.encrypt(data)

    def decrypt_bytes(self, token: bytes) -> bytes:
        return self._f.decrypt(bytes(token))

    def encrypt_text(self, text: str) -> str:
        if self.vault is not None:
            text = self.vault.tokenize(text or "")
        return self._f.encrypt((text or "").encode()).decode()

    def decrypt_text(self, token: str) -> str:
        if not token:
            return ""
        text = self._f.decrypt(token.encode()).decode()
        return self.vault.detokenize(text) if self.vault is not None else text

    def decrypt_raw(self, token: str) -> str:
        """The stored text with tokens left in place (what the database really holds)."""
        return self._f.decrypt(token.encode()).decode() if token else ""

    def encrypt_json(self, value) -> str:
        return self.encrypt_text(json.dumps(value, ensure_ascii=False))

    def decrypt_json(self, token: str, default=None):
        if not token:
            return default
        return json.loads(self.decrypt_text(token))
