"""
Tokenisation of personal data inside case content ("token vault").

Before the story, answers, document text, messages and AI results are encrypted with the case key,
personal identifiers are swapped for tokens such as ⟦EMAIL:kdpafmhcbnjo⟧:

    names of the person · email addresses · phone numbers · IBANs · street addresses

The real values are stored once per case in VaultEntry rows, encrypted with a SEPARATE vault key
(VAULT_KEY), never with the case key. So:

  * the case key alone does not reveal who the person is (split knowledge);
  * the same value always gets the same token within a case, so facts still line up;
  * deleting the vault entries of a case erases the identifiers but keeps the anonymous case;
  * reading is transparent: decrypting a field puts the real values back for people allowed to see it.

Uploaded files themselves are encrypted but cannot be tokenised (they are binary).
"""
from __future__ import annotations

import hashlib
import hmac
import re
from functools import lru_cache

from cryptography.fernet import Fernet, MultiFernet
from django.conf import settings

from intelligence.guardrails import EMAIL, IBAN, PHONE, STREET

TOKEN = re.compile(r"⟦([A-Z]+):([a-p]{12})⟧")
_HEX_TO_LETTERS = str.maketrans("0123456789abcdef", "abcdefghijklmnop")  # no digits: tokens never look like phone numbers
PATTERNS = (("IBAN", IBAN), ("EMAIL", EMAIL), ("PHONE", PHONE), ("ADDRESS", STREET))


@lru_cache(maxsize=1)
def _fernet() -> MultiFernet:
    return MultiFernet([Fernet(k.encode()) for k in settings.VAULT_KEYS])


@lru_cache(maxsize=1)
def _hmac_key() -> bytes:
    return hashlib.sha256(b"fallbruecke-vault-token|" + settings.VAULT_KEYS[0].encode()).digest()


def make_token(case_id, kind: str, value: str) -> str:
    digest = hmac.new(_hmac_key(), f"{case_id}|{kind}|{value}".encode(), hashlib.sha256).hexdigest()[:12]
    return f"⟦{kind}:{digest.translate(_HEX_TO_LETTERS)}⟧"


class Vault:
    """One per Case object. Collects new entries until the case exists in the database."""

    def __init__(self, case):
        self.case = case
        self._known: dict[str, str] = {}  # token -> value
        self._pending: dict[str, tuple[str, str]] = {}  # token -> (kind, value)
        self._loaded = False

    # ---- names to look for ----
    def _names(self) -> list[str]:
        owner = getattr(self.case, "owner", None) if self.case.owner_id else None
        full = (getattr(owner, "full_name", "") or "").strip()
        if not full:
            return []
        parts = [p for p in re.split(r"\s+", full) if len(p) >= 3 and not p.endswith(".")]
        return sorted({full, *parts}, key=len, reverse=True)

    # ---- write side ----
    def tokenize(self, text: str) -> str:
        if not text:
            return text or ""
        protected = TOKEN.split(text)  # never re-tokenise an existing token
        if len(protected) > 1:
            out = []
            for i in range(0, len(protected), 3):
                out.append(self._tokenize_plain(protected[i]))
                if i + 2 < len(protected):
                    out.append(f"⟦{protected[i + 1]}:{protected[i + 2]}⟧")
            return "".join(out)
        return self._tokenize_plain(text)

    def _tokenize_plain(self, text: str) -> str:
        for kind, pattern in PATTERNS:
            text = pattern.sub(lambda m, k=kind: self._swap(k, m.group(0)), text)
        for name in self._names():
            text = re.sub(rf"(?<![\w⟦]){re.escape(name)}(?!\w)", lambda m: self._swap("NAME", m.group(0)), text)
        return text

    def _swap(self, kind: str, value: str) -> str:
        token = make_token(self.case.pk, kind, value)
        if token not in self._known:
            self._known[token] = value
            self._pending[token] = (kind, value)
            if not self.case._state.adding:
                self.flush()
        return token

    def flush(self):
        if not self._pending or self.case._state.adding:
            return
        from .models import VaultEntry

        pending, self._pending = self._pending, {}
        existing = set(VaultEntry.objects.filter(case_id=self.case.pk, token__in=list(pending)).values_list("token", flat=True))
        VaultEntry.objects.bulk_create(
            [VaultEntry(case_id=self.case.pk, token=t, kind=k, value_enc=_fernet().encrypt(v.encode()))
             for t, (k, v) in pending.items() if t not in existing],
            ignore_conflicts=True,
        )

    # ---- read side ----
    def _load(self):
        from .models import VaultEntry

        if self.case._state.adding:
            return
        for token, enc in VaultEntry.objects.filter(case_id=self.case.pk).values_list("token", "value_enc"):
            if token not in self._known:
                self._known[token] = _fernet().decrypt(bytes(enc)).decode()
        self._loaded = True

    def detokenize(self, text: str) -> str:
        if not text or "⟦" not in text:
            return text or ""
        if not self._loaded or any(m.group(0) not in self._known for m in TOKEN.finditer(text)):
            self._load()
        # A token whose entry was erased stays visible as a token: the identifier is gone.
        return TOKEN.sub(lambda m: self._known.get(m.group(0), m.group(0)), text)

    def forget(self) -> int:
        """Erase every identifier of this case. The case stays, anonymised."""
        from .models import VaultEntry

        self._known.clear()
        self._pending.clear()
        return VaultEntry.objects.filter(case_id=self.case.pk).delete()[0]
