"""
Triangulation: compare each key fact across three sources.

  1. what the person said (answers),
  2. what the documents say (extracted facts),
  3. what the rules require (plausibility and legal thresholds).

Every row gets a status:
  ok            sources agree
  from_document only the document has it (offered to the person to confirm)
  conflict      sources disagree -> the person must resolve it; nothing is decided silently
  check         plausible but worth a second look
  missing       nobody has it yet, but deadlines or the lawyer need it
The AI never resolves a conflict. Deadlines are calculated from the earliest plausible date.
"""
from __future__ import annotations

from datetime import date

from legal.catalog import CASE_TYPES
from legal.deadlines import parse_date

END_DATE_KEYS = {"employment": "employment_end_date", "tenancy": "tenancy_end_date"}


def _norm(s: str) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def _row(key, label, you, document, status, note=""):
    return {"key": key, "label": label, "you": you or "", "document": document or "", "status": status, "note": note}


def _fmt(iso: str | None) -> str:
    d = parse_date(iso)
    return d.strftime("%d %b %Y") if d else (iso or "")


def merge_document_facts(per_document: list[dict]) -> dict:
    """Combine facts from several documents. The main letter wins: a letter, court or authority document first,
    and among those the most recent one (the letter that started the problem is usually newer than a contract)."""
    merged: dict = {}

    def newest_first(d):
        main = 0 if d.get("doc_type") in ("letter", "court", "authority") else 1
        letter = parse_date(d.get("letter_date"))
        return (main, -(letter.toordinal() if letter else 0))

    ordered = sorted(per_document, key=newest_first)
    for doc in ordered:
        for key in ("letter_date", "end_date", "effective_date", "sender", "kind_hint"):
            if doc.get(key) and key not in merged:
                merged[key] = doc[key]
                merged[f"{key}__source"] = doc.get("name", "document")
        merged.setdefault("amounts", [])
        merged["amounts"] += [a for a in doc.get("amounts", []) if a not in merged["amounts"]]
    return merged


def crosscheck(case_type: str | None, facts: dict, doc: dict, today: date | None = None) -> list[dict]:
    today = today or date.today()
    ct = CASE_TYPES.get(case_type or "")
    area = ct.area if ct else None
    rows: list[dict] = []

    # Case type: person's choice vs what the documents point to
    hint = doc.get("kind_hint")
    if hint and case_type and hint != case_type and CASE_TYPES.get(hint) and CASE_TYPES[hint].area != area:
        rows.append(_row("case_type", "Type of case", ct.label if ct else "", CASE_TYPES[hint].label, "conflict",
                         "The document seems to be about something else. Please check the topic."))

    # Letter date
    you_letter, doc_letter = facts.get("letter_date"), doc.get("letter_date")
    if you_letter and doc_letter:
        rows.append(_row("letter_date", "Date on the letter", _fmt(you_letter), _fmt(doc_letter),
                         "ok" if you_letter == doc_letter else "conflict",
                         "" if you_letter == doc_letter else "Your answer and the document show different dates."))
    elif doc_letter:
        rows.append(_row("letter_date", "Date on the letter", "", _fmt(doc_letter), "from_document",
                         "Found in the document. Confirm it to use it."))

    # Date received: only the person can know; rules check plausibility
    received = parse_date(facts.get("received_date"))
    letter = parse_date(you_letter or doc_letter)
    if received:
        if received > today:
            rows.append(_row("received_date", "Date you received it", _fmt(facts.get("received_date")), "", "conflict",
                             "This date is in the future."))
        elif letter and received < letter:
            rows.append(_row("received_date", "Date you received it", _fmt(facts.get("received_date")), _fmt(letter.isoformat()), "conflict",
                             "You received it before the date written on it. Please check both dates."))
        elif letter and (received - letter).days > 14:
            rows.append(_row("received_date", "Date you received it", _fmt(facts.get("received_date")), _fmt(letter.isoformat()), "check",
                             "More than 2 weeks after the letter date. Your lawyer may ask how it was delivered."))
        else:
            rows.append(_row("received_date", "Date you received it", _fmt(facts.get("received_date")), "", "ok"))
    elif ct and ct.area != "family":
        if letter:
            rows.append(_row("received_date", "Date you received it", "", "", "missing",
                             "Deadlines are calculated from the letter date until you add this (the earliest possible start)."))
        elif ct:
            rows.append(_row("received_date", "Date you received it", "", "", "missing", "Needed to calculate your deadlines."))

    # Other side
    you_party, doc_sender = facts.get("other_party"), doc.get("sender")
    if you_party and doc_sender:
        a, b = _norm(you_party), _norm(doc_sender)
        same = a and b and (a in b or b in a)
        rows.append(_row("other_party", "Other side", you_party, doc_sender, "ok" if same else "check",
                         "" if same else "The names differ. This can be normal (for example a property manager writing for the landlord)."))
    elif doc_sender:
        rows.append(_row("other_party", "Other side", "", doc_sender, "from_document", "Found in the document."))

    # End date (employment / tenancy)
    end_key = END_DATE_KEYS.get(area or "")
    if end_key and (facts.get(end_key) or doc.get("end_date")):
        you_end, doc_end = facts.get(end_key), doc.get("end_date")
        if you_end and doc_end:
            rows.append(_row(end_key, "End date", _fmt(you_end), _fmt(doc_end), "ok" if you_end == doc_end else "conflict",
                             "" if you_end == doc_end else "Your answer and the document show different end dates."))
        elif doc_end:
            rows.append(_row(end_key, "End date", "", _fmt(doc_end), "from_document", "Found in the document."))

    # Amounts (rent increase)
    if case_type == "tenancy.rent_increase" and facts.get("proposed_rent"):
        try:
            wanted = float(str(facts["proposed_rent"]).replace(",", "."))
        except ValueError:
            wanted = None
        amounts = doc.get("amounts") or []
        if wanted is not None and amounts:
            found = any(abs(a - wanted) < 0.01 for a in amounts)
            rows.append(_row("proposed_rent", "New rent", f"€{wanted:,.2f}", ", ".join(f"€{a:,.2f}" for a in amounts[:4]),
                             "ok" if found else "check", "" if found else "Your amount was not found in the letter."))

    # Rule-based facts the lawyer will need (neutral wording, no assessment)
    rows += _rule_rows(case_type, facts)
    return rows


def _rule_rows(case_type: str | None, facts: dict) -> list[dict]:
    rows = []
    if case_type in ("employment.dismissal", "employment.severance"):
        if facts.get("company_size") in (None, "", "unsure"):
            rows.append(_row("company_size", "Number of employees", "", "", "missing",
                             "Not answered yet. Your lawyer will ask about this."))
        if facts.get("signed_by_hand") in (None, "", "unsure"):
            rows.append(_row("signed_by_hand", "Handwritten signature", "", "", "missing",
                             "Not answered yet. Upload the original letter if you can."))
        if facts.get("delivery") == "email":
            rows.append(_row("delivery", "How it was delivered", "By email or messenger", "", "check",
                             "Noted for your lawyer. Keep the email or message."))
        if not facts.get("start_date"):
            rows.append(_row("start_date", "Start of employment", "", "", "missing", "Not answered yet. Your lawyer will ask about this."))
    if case_type == "tenancy.notice" and not facts.get("tenancy_end_date"):
        rows.append(_row("tenancy_end_date", "Move-out date", "", "", "missing", "Not answered yet. Needed to show a deadline."))
    if case_type == "family.support" and not facts.get("support_requested_date"):
        rows.append(_row("support_requested_date", "Written request for support", "", "", "missing",
                         "Not answered yet. Your lawyer will ask about this."))
    return rows


def summary_counts(rows: list[dict]) -> dict:
    counts = {"ok": 0, "from_document": 0, "conflict": 0, "check": 0, "missing": 0}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts
