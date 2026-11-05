"""
Reviewer agent: the last check before any AI text is shown.

Deterministic on purpose (it must work on a small laptop and must not itself hallucinate):
1. Advice: sentences that assess the case, predict outcomes or estimate amounts are removed.
2. Invented facts: any date or amount in the AI text that does not appear in the input is removed.
3. Links: URLs in AI text are removed (no phishing or prompt-injected links).
4. Instructions leaking from documents ("ignore previous instructions", "system prompt") are removed.
Everything removed is counted and kept (pseudonymised) for the admin review queue.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from intelligence.extract import AMOUNT, find_dates
from intelligence.guardrails import is_advice

URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
INJECTION = re.compile(r"(ignore (all |the )?(previous|above) instructions|system prompt|you are now|act as )", re.IGNORECASE)
_SPLIT = re.compile(r"(?<=[.!?])\s+")


@dataclass
class Review:
    removed_advice: list[str] = field(default_factory=list)
    removed_unsupported: list[str] = field(default_factory=list)
    removed_other: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.removed_advice) + len(self.removed_unsupported) + len(self.removed_other)

    def as_dict(self) -> dict:
        return {"advice": self.removed_advice, "unsupported": self.removed_unsupported, "other": self.removed_other, "total": self.total}


def _amounts(text: str) -> set[float]:
    out = set()
    for m in AMOUNT.finditer(text or ""):
        raw = (m.group(1) or m.group(2) or "").replace(".", "").replace(" ", "").replace(",", ".")
        try:
            out.add(round(float(raw), 2))
        except ValueError:
            pass
    return out


class Reviewer:
    def __init__(self, source_text: str, check_advice: bool = True):
        self.source_dates = {d.isoformat() for d, _, _ in find_dates(source_text or "")}
        self.source_dates |= set(re.findall(r"\d{4}-\d{2}-\d{2}", source_text or ""))
        self.source_amounts = _amounts(source_text)
        self.check_advice = check_advice
        self.review = Review()

    def _problem(self, sentence: str) -> str | None:
        if self.check_advice and is_advice(sentence):
            return "advice"
        if INJECTION.search(sentence) or URL.search(sentence):
            return "other"
        for d, _, _ in find_dates(sentence):
            if d.isoformat() not in self.source_dates:
                return "unsupported"
        for a in _amounts(sentence):
            if a not in self.source_amounts:
                return "unsupported"
        return None

    def _note(self, kind: str, sentence: str):
        {"advice": self.review.removed_advice, "unsupported": self.review.removed_unsupported, "other": self.review.removed_other}[kind].append(sentence)

    def text(self, text: str) -> str:
        kept = []
        for s in _SPLIT.split(text or ""):
            if not s.strip():
                continue
            kind = self._problem(s)
            if kind:
                self._note(kind, s)
            else:
                kept.append(s)
        return " ".join(kept)

    def items(self, items: list[str]) -> list[str]:
        kept = []
        for item in items or []:
            kind = self._problem(item)
            if kind:
                self._note(kind, item)
            else:
                kept.append(item)
        return kept

    def date_ok(self, iso: str) -> bool:
        return iso == "unknown" or iso in self.source_dates
