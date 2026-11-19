"""
Guardrails around the AI (Legal Services Act / RDG boundary and GDPR data minimisation).

1. pseudonymise(): known names, emails, phone numbers, IBANs and street addresses are replaced by
   placeholders before any text leaves the platform. The mapping never leaves the platform.
2. filter_advice(): sentences that read as legal advice (outcome predictions, validity verdicts,
   entitlement statements, amounts) are removed from AI output and counted for admin review.
"""
import re

ADVICE_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\b(you|they|he|she) (will|would|should|are likely to|is likely to) (win|lose|succeed)\b",
        # "the dismissal was unlawful" is an assessment; "a lawyer can check whether the dismissal was lawful" is not
        r"(?<!whether the )(?<!whether this )(?<!if the )(?<!whether your )\b(dismissal|notice|termination|increase|decision|order|contract|clause|warning) (is|was|seems|appears to be|appears|looks) (clearly )?(invalid|valid|unlawful|lawful|void|unfair|fair|illegal|legal|ineffective|effective)\b",
        r"\b(unwirksam|wirksam|rechtswidrig|rechtmäßig|nichtig)\b",
        r"\b(you are|you're|you will be) (entitled|owed)\b",
        r"\bhaben (sie|du) (einen )?anspruch\b",
        r"\bseverance (of|amount|would be|should be|will be)\b",
        r"\b\d+(?:[.,]\d+)?\s*(?:€|eur|euro|monthly salar(?:y|ies)|monatsgehälter)\b.*\b(severance|abfindung|compensation|entschädigung)\b",
        r"\bchances? of (success|winning)\b",
        r"\b(erfolgsaussicht|gewinnchance)",
        r"\bI (recommend|advise|suggest) (you|that you)\b",
        r"\byou (should|must) (sue|sign|refuse|accept|agree|not sign|not agree|object|appeal)\b",
        r"\b(sie sollten|du solltest) (klagen|unterschreiben|zustimmen|widersprechen)\b",
    ]
]


def is_advice(sentence: str) -> bool:
    return any(p.search(sentence) for p in ADVICE_PATTERNS)


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def filter_advice(text: str) -> tuple[str, list[str]]:
    kept, blocked = [], []
    for s in _SENTENCE_SPLIT.split(text or ""):
        if not s.strip():
            continue
        (blocked if is_advice(s) else kept).append(s)
    return " ".join(kept), blocked


def filter_list(items: list[str]) -> tuple[list[str], list[str]]:
    kept = [i for i in items if not is_advice(i)]
    return kept, [i for i in items if is_advice(i)]


IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){3,7}(?:\s?[A-Z0-9]{1,3})?\b")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
PHONE = re.compile(r"(?:\+49|0049|\b0)[\d\s/-]{7,}\d\b")
STREET = re.compile(
    r"\b[A-ZÄÖÜ][\wäöüß.-]*(?:straße|strasse|str\.|weg|allee|platz|damm|ufer|gasse|ring|chaussee)\s+\d+[a-z]?\b",
    re.IGNORECASE,
)


def pseudonymise(text: str, names: list[str]) -> tuple[str, dict[str, str]]:
    mapping: dict[str, str] = {}
    out = IBAN.sub("[IBAN]", text or "")
    out = EMAIL.sub("[EMAIL]", out)
    out = PHONE.sub("[PHONE]", out)
    out = STREET.sub("[ADDRESS]", out)
    # Tokens follow the order given (the person first); replacement runs longest name first,
    # so "Lena Fischer" is replaced before a shorter name contained in it.
    unique: list[str] = []
    for n in names:
        n = (n or "").strip()
        if len(n) > 2 and n.lower() not in {u.lower() for u in unique}:
            unique.append(n)
    tokens = {name: f"[PERSON_{i + 1}]" for i, name in enumerate(unique)}
    for name in sorted(unique, key=len, reverse=True):
        token = tokens[name]
        pattern = re.compile(re.escape(name), re.IGNORECASE)
        if pattern.search(out):
            mapping[token] = name
            out = pattern.sub(token, out)
    # Then each distinctive part of a multi-word name used on its own (e.g. a surname).
    for name in unique:
        parts = [p for p in name.split() if len(p) > 3 and p[0].isupper() and not _is_company_word(p)]
        if len(parts) > 1:
            for part in parts:
                part_pattern = re.compile(rf"\b{re.escape(part)}\b")
                if part_pattern.search(out):
                    mapping.setdefault(tokens[name], name)
                    out = part_pattern.sub(tokens[name], out)
    return out, mapping


_COMPANY_WORDS = {"gmbh", "mbh", "ag", "ug", "kg", "ohg", "e.k.", "logistik", "hausverwaltung", "immobilien", "service", "services", "gruppe", "group"}


def _is_company_word(word: str) -> bool:
    return word.lower().strip(".,") in _COMPANY_WORDS


def reidentify(text: str, mapping: dict[str, str]) -> str:
    out = text or ""
    for token, value in mapping.items():
        out = out.replace(token, value)
    return out
