"""
Reading uploaded documents.

1. validate_upload(): checks the real file type from its first bytes (not the file name), size and
   extension. Only PDF, PNG, JPEG and plain text are accepted.
2. extract_text(): PDF text layer via pypdf; plain text as is; images via OCR only if Tesseract
   is installed (optional), otherwise the person can type the key facts.
3. extract_facts(): rule-based reading of dates, sender, amounts and document kind.
   The LLM can add to this, but these rules always run and are what the cross-check trusts first.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date

from legal.catalog import CASE_TYPES

ALLOWED = {
    "application/pdf": (b"%PDF-", (".pdf",)),
    "image/png": (b"\x89PNG\r\n\x1a\n", (".png",)),
    "image/jpeg": (b"\xff\xd8\xff", (".jpg", ".jpeg")),
    "text/plain": (None, (".txt",)),
}


class UploadRejected(ValueError):
    pass


@dataclass
class CheckedFile:
    content_type: str
    data: bytes
    safe_name: str


def safe_filename(name: str) -> str:
    name = (name or "document").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^\w.\- äöüÄÖÜß()]", "_", name).strip(" .")
    return (name or "document")[:150]


def validate_upload(name: str, data: bytes, max_mb: int) -> CheckedFile:
    if not data:
        raise UploadRejected("The file is empty.")
    if len(data) > max_mb * 1024 * 1024:
        raise UploadRejected(f"The file is larger than {max_mb} MB.")
    safe = safe_filename(name)
    ext = ("." + safe.rsplit(".", 1)[-1].lower()) if "." in safe else ""
    for content_type, (magic, exts) in ALLOWED.items():
        if ext not in exts:
            continue
        if magic is not None and not data.startswith(magic):
            raise UploadRejected("The file content does not match its type. Please upload the original file.")
        if magic is None:
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise UploadRejected("Text files must be UTF-8 text.") from exc
            if b"\x00" in data:
                raise UploadRejected("This does not look like a text file.")
        if content_type == "application/pdf" and re.search(rb"/(JavaScript|JS|Launch|EmbeddedFile)\b", data):
            raise UploadRejected("PDFs with scripts or embedded files are not accepted. Please print it to a plain PDF first.")
        return CheckedFile(content_type, data, safe)
    raise UploadRejected("Only PDF, PNG, JPG and TXT files can be uploaded.")


def extract_text(checked: CheckedFile) -> tuple[str, str]:
    """Returns (text, note)."""
    if checked.content_type == "text/plain":
        return checked.data.decode("utf-8")[:50_000], "Text read from the file."
    if checked.content_type == "application/pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(checked.data))
            if reader.is_encrypted:
                return "", "The PDF is password-protected, so its text could not be read."
            pages = [p.extract_text() or "" for p in reader.pages[:20]]
            text = "\n".join(pages).strip()
            if text:
                return text[:50_000], f"Text read from {len(pages)} page(s)."
            return "", "This PDF is a scan without text. Please type the key dates in the questions."
        except Exception:  # noqa: BLE001 - any parser error means we just can't read it
            return "", "The PDF could not be read."
    # Images: optional OCR
    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore

        text = pytesseract.image_to_string(Image.open(io.BytesIO(checked.data)), lang="deu+eng")
        return text[:50_000], "Text recognised from the image (OCR)."
    except Exception:  # noqa: BLE001
        return "", "Images are stored safely. Text recognition (OCR) is not installed, so please type the key dates in the questions."


# ---------- Rule-based facts ----------

MONTHS = {
    "januar": 1, "january": 1, "jan": 1, "februar": 2, "february": 2, "feb": 2, "märz": 3, "maerz": 3, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "mai": 5, "may": 5, "juni": 6, "june": 6, "jun": 6, "juli": 7, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9, "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11, "dezember": 12, "december": 12, "dez": 12, "dec": 12,
}
_MONTH_NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_PATTERNS = [
    (re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\b"), "dmy"),
    (re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"),
    # "18. November 2026", "18 Nov 2026", and the spoken forms "18th of November 2026", "November 18th, 2026"
    (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?({_MONTH_NAMES})\.?,?\s+(\d{{4}})\b", re.IGNORECASE), "d_month_y"),
    (re.compile(rf"\b({_MONTH_NAMES})\.?\s+(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.IGNORECASE), "month_d_y"),
]
END_HINTS = re.compile(
    r"(zum|mit wirkung zum|beendet.{0,20}zum|endet am|bis zum|räumen bis|herausgabe.{0,20}zum|to|until|ending on|ends on|effective|by)\s*$",
    re.IGNORECASE,
)
EFFECTIVE_HINTS = re.compile(r"(ab dem|ab|mit wirkung ab|from|as of|starting)\s*$", re.IGNORECASE)
AMOUNT = re.compile(r"(?:€\s?(\d{1,3}(?:[.\s]\d{3})*(?:,\d{2})?|\d+(?:,\d{2})?))|(?:(\d{1,3}(?:[.\s]\d{3})*(?:,\d{2})?|\d+(?:,\d{2})?)\s?(?:€|EUR|Euro))")
LEGAL_FORM = re.compile(
    r"\b(GmbH|AG|UG|KG|OHG|e\.K\.|e\.V\.|GbR|SE|Hausverwaltung|Amtsgericht|Arbeitsgericht|Landgericht|Sozialgericht|Verwaltungsgericht|"
    r"Jobcenter|Agentur für Arbeit|Familiengericht|Finanzamt|Bezirksamt|Polizei|Bußgeldstelle|Bussgeldstelle|Landesamt|Versorgungsamt|"
    r"Ausländerbehörde|Krankenkasse|Rentenversicherung|Familienkasse|Senatsverwaltung)\b")


def _to_date(groups, style) -> date | None:
    try:
        if style == "dmy":
            d, m, y = map(int, groups)
        elif style == "ymd":
            y, m, d = map(int, groups)
        elif style == "d_month_y":
            d, m, y = int(groups[0]), MONTHS[groups[1].lower().rstrip(".")], int(groups[2])
        else:
            m, d, y = MONTHS[groups[0].lower().rstrip(".")], int(groups[1]), int(groups[2])
        if 1990 <= y <= 2100:
            return date(y, m, d)
    except (ValueError, KeyError):
        return None
    return None


def find_dates(text: str) -> list[tuple[date, int, str]]:
    """(date, position, 30 chars before) for every date in the text, in reading order."""
    found = []
    for pattern, style in DATE_PATTERNS:
        for m in pattern.finditer(text):
            d = _to_date(m.groups(), style)
            if d:
                found.append((d, m.start(), text[max(0, m.start() - 30): m.start()]))
    found.sort(key=lambda x: x[1])
    return found


def _amount_value(raw: str) -> float | None:
    try:
        return float(raw.replace(".", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return None


def guess_case_type(text: str) -> tuple[str | None, int]:
    from .classify import count_hits

    best, best_hits = None, 0
    for ct in CASE_TYPES.values():
        hits, _ = count_hits(ct.keywords, text or "")
        if hits > best_hits:
            best, best_hits = ct.id, hits
    return best, best_hits


def extract_facts(text: str) -> dict:
    if not text.strip():
        return {}
    facts: dict = {}
    dates = find_dates(text)
    head = text[:400]

    # Letter date: a date in the letter head, ideally after "Berlin, den" / "Datum" / a city and comma.
    for d, pos, before in dates:
        if pos < len(head) or re.search(r"(,\s*den|datum[:\s]|date[:\s]|,)\s*$", before, re.IGNORECASE):
            facts["letter_date"] = d.isoformat()
            break

    for d, pos, before in dates:
        iso = d.isoformat()
        if iso == facts.get("letter_date"):
            continue
        if "end_date" not in facts and END_HINTS.search(before.strip() + " "):
            facts["end_date"] = iso
        elif "effective_date" not in facts and EFFECTIVE_HINTS.search(before.strip() + " "):
            facts["effective_date"] = iso
    facts["all_dates"] = sorted({d.isoformat() for d, _, _ in dates})[:12]

    # Sender: first line that carries a legal form or authority name, else the first non-empty line.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    sender = next((line for line in lines[:12] if LEGAL_FORM.search(line)), None)
    if sender:
        facts["sender"] = sender[:120]

    amounts = []
    for m in AMOUNT.finditer(text):
        value = _amount_value(m.group(1) or m.group(2))
        if value is not None and value not in amounts:
            amounts.append(value)
    if amounts:
        facts["amounts"] = amounts[:10]

    kind, hits = guess_case_type(text)
    if kind:
        facts["kind_hint"] = kind
        facts["kind_hits"] = hits
    return facts
