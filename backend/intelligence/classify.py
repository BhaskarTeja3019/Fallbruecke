"""
Rule-based classification: keyword scoring against the fixed case-type list.

Always available (no AI needed) and used as the baseline that the LLM result is compared with.
"""
from __future__ import annotations

import re
from functools import lru_cache

from legal.catalog import CASE_TYPES


# Words that name the institution or benefit, not what happened. They count half, so the event
# ("Leistungsminderung") decides the type and not the setting ("Jobcenter", "Bürgergeld").
TOPIC_WORDS = {"jobcenter", "bürgergeld", "agentur für arbeit"}

# Words that show which area of life a text is about. Types of that area that already have their
# own keyword evidence get up to +2; types of an area with no sign at all in the text count less.
AREA_CONTEXT = {
    "tenancy": ("mietverhältnis", "mietvertrag", "vermieter", "mieter", "wohnung", "landlord", "tenant", "flat", "apartment", "miete"),
    "employment": ("arbeitsverhältnis", "arbeitgeber", "arbeitnehmer", "arbeitsvertrag", "employer", "my job", "my boss", "colleague"),
    "family": ("ehemann", "ehefrau", "scheidung", "ex-husband", "ex-wife", "unterhalt", "jugendamt", "child", "daughter"),
    "social": ("jobcenter", "bürgergeld", "agentur für arbeit", "bescheid", "sozialamt", "benefit"),
}
MAX_CONTEXT_BONUS = 2.0


@lru_cache(maxsize=512)
def keyword_pattern(keyword: str) -> re.Pattern:
    """Short keywords (4 letters or less) must stand alone. Longer ones may also end a German compound:
    "kaution" finds "Mietkaution", "kündigung" finds "Mietkündigung"."""
    body = re.escape(keyword)
    if len(keyword) <= 4:
        return re.compile(rf"\b{body}\b", re.IGNORECASE)
    if len(keyword) >= 6 and " " not in keyword:
        return re.compile(rf"\w*{body}", re.IGNORECASE)
    return re.compile(rf"\b{body}", re.IGNORECASE)


def _hit_spans(keywords, text: str) -> list[tuple[str, int, int]]:
    """Each keyword's first match, dropping matches that overlap an earlier, longer one of the same type
    ("nebenkosten" inside "Nebenkostenabrechnung" counts once, not twice)."""
    found = []
    for kw in sorted(keywords, key=len, reverse=True):
        m = keyword_pattern(kw).search(text)
        if m and not any(m.start() < e and s < m.end() for _, s, e in found):
            found.append((kw, m.start(), m.end()))
    return found


def _context(text: str) -> dict[str, float]:
    out = {}
    for area, words in AREA_CONTEXT.items():
        hits = sum(1 for w in words if re.search(rf"\b{re.escape(w)}", text, re.IGNORECASE))
        if hits:
            out[area] = min(MAX_CONTEXT_BONUS, 0.5 * hits)
    return out


def count_hits(keywords, text: str) -> tuple[int, str | None]:
    hits, first = 0, None
    for kw in keywords:
        if keyword_pattern(kw).search(text):
            hits += 1
            first = first or kw
    return hits, first


def rule_candidates(story: str, documents_text: str = "", limit: int = 2) -> list[dict]:
    story = story or ""
    documents_text = documents_text or ""
    scores = []
    context = _context(f"{story}\n{documents_text}")
    for ct in CASE_TYPES.values():
        score = 0.0
        evidence = []
        for text, weight in ((story, 1.0), (documents_text, 1.5)):
            for kw, _, _ in _hit_spans(ct.keywords, text):
                score += weight * (0.5 if kw in TOPIC_WORDS else 1.0)
                evidence.append(_snippet(text, kw))
        if score:
            if ct.area in context:
                score += context[ct.area]
            elif context and ct.area in AREA_CONTEXT:
                # The text is clearly about another area of life and shows nothing of this one:
                # "Kündigung" in a letter about a flat should not win as a job dismissal.
                score *= 0.6
            scores.append((score, ct.id, [e for e in evidence if e][:2]))
    scores.sort(key=lambda s: -s[0])
    out = []
    best = scores[0][0] if scores else 0
    for i, (score, ct_id, evidence) in enumerate(scores[:limit]):
        runner_up = scores[i + 1][0] if i + 1 < len(scores) else 0
        # More keyword evidence and a clear lead over the next type -> more confidence. Never above 0.95.
        margin = (score - runner_up) / score if score else 0
        confidence = 0.25 + 0.5 * min(1.0, score / 4) + 0.2 * margin
        if score < best:
            confidence = min(confidence, 0.25 + 0.5 * min(1.0, score / 4))
        out.append({"case_type": ct_id, "confidence": round(min(0.95, confidence), 2), "evidence": evidence, "source": "rules"})
    return out


def _snippet(text: str, keyword: str, width: int = 70) -> str:
    m = keyword_pattern(keyword).search(text)
    if not m:
        return ""
    i = m.start()
    start = max(0, i - width // 2)
    end = min(len(text), i + len(keyword) + width // 2)
    piece = " ".join(text[start:end].split())
    return ("…" if start else "") + piece + ("…" if end < len(text) else "")
