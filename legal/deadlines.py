"""
Deadline engine: fixed legal rules, no AI.

Periods are counted as in §§187-188 BGB / §222 ZPO:
- weeks: the deadline is the same weekday N weeks after the starting event;
- months: the same day number N months later, or the last day of that month if it does not exist (§188(3) BGB).
If a deadline for a declaration or court filing falls on a Saturday, Sunday or public holiday,
it moves to the next working day (§193 BGB, §222(2) ZPO). Holidays: Berlin.

When the date of receipt is unknown, the letter date is used instead: it is the earliest possible
start, so the shown deadline is never later than the real one.

Every result is a planning aid. The lawyer confirms each deadline.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta

from .catalog import CASE_TYPES


# ---------- Date helpers ----------

def parse_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def add_months(d: date, months: int) -> date:
    """§188(2),(3) BGB: same day number, or the last day of the month if that day does not exist."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def end_of_month(d: date) -> date:
    return date(d.year, d.month, calendar.monthrange(d.year, d.month)[1])


def easter_sunday(year: int) -> date:
    """Anonymous Gregorian algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def berlin_holidays(year: int) -> dict[date, str]:
    easter = easter_sunday(year)
    return {
        date(year, 1, 1): "New Year's Day",
        date(year, 3, 8): "International Women's Day (Berlin)",
        easter - timedelta(days=2): "Good Friday",
        easter + timedelta(days=1): "Easter Monday",
        date(year, 5, 1): "Labour Day",
        easter + timedelta(days=39): "Ascension Day",
        easter + timedelta(days=50): "Whit Monday",
        date(year, 10, 3): "German Unity Day",
        date(year, 12, 25): "Christmas Day",
        date(year, 12, 26): "Second Day of Christmas",
    }


def next_working_day(d: date) -> tuple[date, list[str]]:
    """§193 BGB: move a deadline off weekends and public holidays. Holidays are checked first."""
    reasons: list[str] = []
    current = d
    for _ in range(14):
        holiday = berlin_holidays(current.year).get(current)
        if holiday:
            reasons.append(holiday)
        elif current.weekday() == 5:
            reasons.append("Saturday")
        elif current.weekday() == 6:
            reasons.append("Sunday")
        else:
            break
        current += timedelta(days=1)
    return current, reasons


# ---------- Result ----------

@dataclass
class Deadline:
    key: str
    label: str
    date: date
    rule: str
    legal_basis: str
    kind: str = "legal"  # legal | guidance | earliest
    shifted_from: date | None = None
    shift_reasons: list[str] = field(default_factory=list)
    note: str = ""
    days_left: int = 0
    basis: str = ""  # which date the deadline starts from, in plain words


    @property
    def urgency(self) -> str:
        return urgency(self.days_left) if self.kind == "legal" else ("info" if self.days_left >= 0 else "past")

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "date": self.date.isoformat(),
            "days_left": self.days_left,
            "rule": self.rule,
            "legal_basis": self.legal_basis,
            "kind": self.kind,
            "shifted_from": self.shifted_from.isoformat() if self.shifted_from else None,
            "shift_reasons": self.shift_reasons,
            "note": self.note,
            "basis": self.basis,
        }


def urgency(days_left: int) -> str:
    if days_left < 0:
        return "overdue"
    if days_left <= 3:
        return "critical"
    if days_left <= 7:
        return "soon"
    return "ok"


def days_left_text(days_left: int) -> str:
    if days_left < 0:
        n = abs(days_left)
        return f"{n} day{'s' if n != 1 else ''} overdue"
    if days_left == 0:
        return "Due today"
    return f"{days_left} day{'s' if days_left != 1 else ''} left"


def _legal(key, label, raw: date, rule, basis, note="", shift=True) -> Deadline:
    if shift:
        moved, reasons = next_working_day(raw)
        return Deadline(key, label, moved, rule, basis, "legal", raw if reasons else None, reasons, note)
    return Deadline(key, label, raw, rule, basis, "legal", note=note)


BASIS_WORDS = {
    "received_date": "the day you received the letter",
    "letter_date": "the date written on the letter (date of receipt not given)",
    "employment_end_date": "the end date of your job",
    "incident_date": "the day you first learned about it",
    "wage_due_date": "the day the payment was due",
    "tenancy_end_date": "the move-out date in the landlord's letter",
    "lawsuit_served_date": "the day you received the court papers",
    "meeting_date": "the date of the owners' meeting",
    "moved_out_date": "the day you moved out",
    "separation_date": "the date you separated",
    "divorce_final_date": "the date the divorce became final",
    "court_decision_received": "the day you received the court decision",
}


def _basis(key: str, d: date) -> str:
    return f"Starts from {d.strftime('%d %b %Y')}, {BASIS_WORDS.get(key, key)}."


def _start(facts: dict, *keys: str) -> tuple[date | None, str]:
    """First available date among keys, with a note if we fell back to a less exact one."""
    d, note, _ = _start_with_key(facts, *keys)
    return d, note


def _start_with_key(facts: dict, *keys: str) -> tuple[date | None, str, str]:
    for i, key in enumerate(keys):
        d = parse_date(facts.get(key))
        if d:
            note = "" if i == 0 else "Date of receipt is missing, so this is calculated from the letter date (the earliest possible start)."
            return d, note, key
    return None, "", ""


def _jobseeker(start: date, end: date | None, note: str) -> Deadline:
    """§38(1) SGB III: at the latest 3 months before the job ends; if you learn later, within 3 days."""
    raw = start + timedelta(days=3)
    if end and add_months(end, -3) > raw:
        raw = add_months(end, -3)
    return Deadline("jobseeker_registration", "Register as a jobseeker (Agentur für Arbeit)", raw,
                    "At the latest 3 months before the job ends; if you learn later, within 3 days.", "§38(1) SGB III",
                    "legal", note=note)


def _appeal(facts: dict) -> list[Deadline]:
    received = parse_date(facts.get("court_decision_received"))
    if not received:
        return []
    kind = facts.get("decision_type")
    if kind == "final":
        return [_legal("family_appeal", "Appeal against the family court decision", add_months(received, 1),
                       "1 month from receiving the written decision.", "§63(1) FamFG")]
    note = "" if kind == "interim" else "Type of decision not known, so the shorter 2-week period is shown."
    return [_legal("family_appeal", "Appeal against the interim order", received + timedelta(weeks=2),
                   "2 weeks from receiving an interim order.", "§63(2) FamFG", note)]


def _end_of_year_plus(d: date, years: int) -> date:
    return date(d.year + years, 12, 31)


# Short statutory deadlines for areas that are routed but not fully supported yet.
_ROUTED_RULES = {
    "traffic.fine": ("Objection to the fine notice", 2, "weeks", "§67 OWiG"),
    "traffic.driving_ban": ("Objection to the fine notice", 2, "weeks", "§67 OWiG"),
    "criminal.penalty_order": ("Objection to the penalty order", 2, "weeks", "§410 StPO"),
    "social.unemployment": ("Objection (Widerspruch) to the decision", 1, "months", "§84 SGG"),
    "social.sanction": ("Objection (Widerspruch) to the decision", 1, "months", "§84 SGG"),
    "social.disability": ("Objection (Widerspruch) to the decision", 1, "months", "§84 SGG"),
    "social.insurer_refusal": ("Objection (Widerspruch) to the decision", 1, "months", "§84 SGG"),
    "social.care_level": ("Objection (Widerspruch) to the decision", 1, "months", "§84 SGG"),
    "administrative.authority_decision": ("Objection or lawsuit against the decision", 1, "months", "§§70, 74 VwGO"),
    "administrative.permit": ("Objection or lawsuit against the decision", 1, "months", "§§70, 74 VwGO"),
    "tax.assessment": ("Objection (Einspruch) to the tax assessment", 1, "months", "§355 AO"),
    "tax.appeal": ("Objection (Einspruch) to the tax assessment", 1, "months", "§355 AO"),
}


def compute_deadlines(case_type: str | None, facts: dict, today: date | None = None) -> list[Deadline]:
    today = today or date.today()
    facts = facts or {}
    out: list[Deadline] = []
    ct = case_type or ""

    # ---- Employment ----
    if ct in ("employment.dismissal", "employment.severance"):
        start, note = _start(facts, "received_date", "letter_date")
        if start:
            out.append(_legal("claim_filing", "File the claim at the labour court", start + timedelta(weeks=3),
                              "3 weeks from receiving the dismissal letter.", "§4 KSchG, §222 ZPO, §193 BGB", note))
            out.append(_jobseeker(start, parse_date(facts.get("employment_end_date")), note))
    elif ct == "employment.fixed_term":
        end = parse_date(facts.get("employment_end_date"))
        if end:
            out.append(_legal("claim_filing", "Challenge the fixed term at the labour court", end + timedelta(weeks=3),
                              "3 weeks after the agreed end of the contract.", "§17 TzBfG"))
        start, note = _start(facts, "received_date", "letter_date")
        if start or end:
            out.append(_jobseeker(start or today, end, note))
    elif ct == "employment.termination_agreement":
        start, note = _start(facts, "received_date", "letter_date")
        if start:
            out.append(_jobseeker(start, parse_date(facts.get("employment_end_date")), note))
    elif ct == "employment.wages":
        due = parse_date(facts.get("wage_due_date"))
        if due:
            out.append(Deadline("exclusion_period", "Possible contractual exclusion period", add_months(due, 3),
                                "Many contracts and collective agreements require claims in writing within about 3 months. Check yours.",
                                "Employment contract / collective agreement", "guidance"))
            out.append(Deadline("limitation", "Statutory limitation", _end_of_year_plus(due, 3),
                                "3 years from the end of the year the payment was due.", "§§195, 199 BGB", "guidance"))
    elif ct == "employment.discrimination":
        start, note = _start(facts, "incident_date", "received_date")
        if start:
            out.append(_legal("agg_claim", "Make your claim in writing to the employer", add_months(start, 2),
                              "2 months from learning about the discrimination.", "§15(4) AGG", note))

    # ---- Tenancy ----
    elif ct == "tenancy.rent_increase":
        start, note = _start(facts, "received_date", "letter_date")
        if start:
            out.append(_legal("consent_period", "Decide whether to agree to the rent increase", end_of_month(add_months(start, 2)),
                              "Until the end of the second calendar month after receiving the request.", "§558b(1) BGB", note))
    elif ct == "tenancy.notice":
        end = parse_date(facts.get("tenancy_end_date"))
        if end:
            out.append(_legal("hardship_objection", "Object to the notice (hardship, Widerspruch)", add_months(end, -2),
                              "At the latest 2 months before the tenancy ends.", "§574b(2) BGB",
                              "Applies to ordinary notice. If the landlord did not inform you of this right, you may still object at the first court hearing."))
        served = parse_date(facts.get("lawsuit_served_date"))
        if served:
            out.append(Deadline("court_response", "Respond to the eviction lawsuit", served + timedelta(weeks=2),
                                "Courts usually set at least 2 weeks. The exact date is in the court's letter.", "§276 ZPO", "guidance"))
            if facts.get("notice_reason") == "arrears":
                out.append(_legal("cure_period", "Period to pay all rent arrears", add_months(served, 2),
                                  "2 months from service of the eviction lawsuit (once within 2 years).", "§569(3) No. 2 BGB"))
    elif ct == "tenancy.service_charges":
        start, note = _start(facts, "received_date", "letter_date")
        if start:
            out.append(_legal("statement_objection", "Raise objections to the service charge statement", add_months(start, 12),
                              "12 months from receiving the statement.", "§556(3) BGB", note))
    elif ct == "tenancy.condo":
        meeting = parse_date(facts.get("meeting_date"))
        if meeting:
            out.append(_legal("resolution_challenge", "Challenge the resolution at court", add_months(meeting, 1),
                              "1 month from the owners' meeting; reasons within 2 months.", "§45 WEG"))
    elif ct == "tenancy.deposit":
        moved = parse_date(facts.get("moved_out_date"))
        if moved:
            out.append(Deadline("limitation", "Statutory limitation for the deposit claim", _end_of_year_plus(moved, 3),
                                "Usually 3 years from the end of the year the repayment became due.", "§§195, 199 BGB", "guidance"))

    # ---- Family ----
    elif ct.startswith("family."):
        if ct == "family.divorce":
            sep = parse_date(facts.get("separation_date"))
            if sep:
                out.append(Deadline("earliest_divorce", "Earliest date to file for divorce", add_months(sep, 12),
                                    "Normally after 1 year of separation.", "§§1565, 1566 BGB", "earliest"))
        if ct == "family.support" and not parse_date(facts.get("support_requested_date")):
            out.append(Deadline("request_support", "Ask the other side in writing for support", today,
                                "Support can usually only be claimed back to the date of a written request.", "§1613 BGB", "guidance"))
        if ct == "family.assets":
            final = parse_date(facts.get("divorce_final_date"))
            if final:
                out.append(Deadline("limitation", "Statutory limitation for the equalisation claim", _end_of_year_plus(final, 3),
                                    "3 years from the end of the year the divorce became final.", "§§195, 199 BGB", "guidance"))
        out.extend(_appeal(facts))

    # ---- Routed areas with short statutory deadlines ----
    elif ct in _ROUTED_RULES:
        label, n, unit, basis = _ROUTED_RULES[ct]
        start, note = _start(facts, "received_date", "letter_date")
        if start:
            raw = start + timedelta(weeks=n) if unit == "weeks" else add_months(start, n)
            out.append(_legal("objection", label, raw, f"{n} {unit[:-1] if n == 1 else unit} from receiving the decision.", basis,
                              (note + " " if note else "") + "Check the instructions at the end of the letter (Rechtsbehelfsbelehrung). Letters sent by post count as received on the 4th day after posting."))

    _fill_basis(out, ct, facts, today)
    for d in out:
        d.days_left = (d.date - today).days
    order = {"legal": 0, "guidance": 1, "earliest": 2}
    out.sort(key=lambda d: (order.get(d.kind, 3), d.date))
    return out


def _fill_basis(out: list[Deadline], ct: str, facts: dict, today: date) -> None:
    """Say in plain words which date each deadline starts from (shown to the person and the lawyer)."""
    start_d, _, start_key = _start_with_key(facts, "received_date", "letter_date")
    by_key = {
        "claim_filing": ("employment_end_date",) if ct == "employment.fixed_term" else ("received_date", "letter_date"),
        "jobseeker_registration": ("received_date", "letter_date"),
        "agg_claim": ("incident_date", "received_date"),
        "exclusion_period": ("wage_due_date",),
        "limitation": ("wage_due_date", "moved_out_date", "divorce_final_date"),
        "consent_period": ("received_date", "letter_date"),
        "hardship_objection": ("tenancy_end_date",),
        "court_response": ("lawsuit_served_date",),
        "cure_period": ("lawsuit_served_date",),
        "statement_objection": ("received_date", "letter_date"),
        "resolution_challenge": ("meeting_date",),
        "earliest_divorce": ("separation_date",),
        "family_appeal": ("court_decision_received",),
        "objection": ("received_date", "letter_date"),
    }
    for d in out:
        if d.key == "request_support":
            d.basis = "Shown for today: you have not said you asked in writing yet."
            continue
        keys = by_key.get(d.key)
        if not keys:
            continue
        sd, _, key = _start_with_key(facts, *keys)
        if sd:
            d.basis = _basis(key, sd)
            if key == "letter_date":
                d.note = "This is the earliest possible start. Add the date you received the letter for a more exact date."
        if d.key == "jobseeker_registration" and parse_date(facts.get("employment_end_date")) and start_d:
            d.basis += " If your job ends more than 3 months later, the date is 3 months before the end date."


def next_legal_deadline(deadlines: list[Deadline]) -> Deadline | None:
    legal = [d for d in deadlines if d.kind == "legal" and d.days_left >= 0]
    return min(legal, key=lambda d: d.date) if legal else None


def is_urgent_type(case_type: str | None) -> bool:
    ct = CASE_TYPES.get(case_type or "")
    return bool(ct and ct.urgent)
