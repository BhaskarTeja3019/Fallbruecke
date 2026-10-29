"""
Rule-based classification: keyword scoring against the fixed case-type list.

Always available (no AI needed) and used as the baseline that the LLM result is compared with.
"""
from __future__ import annotations

import re
from functools import lru_cache

from legal.catalog import CASE_TYPES


@lru_cache(maxsize=512)
def keyword_pattern(keyword: str) -> re.Pattern:
    """Words must start at a word boundary; short keywords (4 letters or less) must also end at one."""
    body = re.escape(keyword)
    return re.compile(rf"\b{body}\b" if len(keyword) <= 4 else rf"\b{body}", re.IGNORECASE)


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
    for ct in CASE_TYPES.values():
        score = 0.0
        evidence = []
        for kw in ct.keywords:
            pattern = keyword_pattern(kw)
            in_story = bool(pattern.search(story))
            in_doc = bool(pattern.search(documents_text))
            if in_story:
                score += 1.0
                evidence.append(_snippet(story, kw))
            if in_doc:
                score += 1.5
                evidence.append(_snippet(documents_text, kw))
        if score:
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
