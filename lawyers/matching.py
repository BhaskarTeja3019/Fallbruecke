"""
Lawyer matching: fixed filters + a transparent score. No AI picks lawyers.

Hard filters (all must pass):
  verified · accepting cases · handles this area · speaks the case language or the person's language
  · has free capacity this week · for very urgent cases (deadline in 3 days or less): replies within 24 h

Score (0-100), the same for every lawyer, published on the page (EU P2B Regulation Art. 5):
  30  specialist title (Fachanwalt) in this area, confirmed in the federal lawyer directory
  25  regular experience with this exact case type (10 if only the area)
  20  free capacity this week
  15  location: same city (8 if video consultation is offered instead)
  10  typical response time
No paid ranking and no fee per referral (§49b(3) BRAO). Ties go to the lawyer with fewer open
requests this week, so new requests are spread fairly.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from legal.catalog import AREAS, CASE_TYPES, LANGUAGES
from legal.deadlines import next_legal_deadline

from .models import LawyerProfile

RANKING_FACTORS = [
    ("Specialist title (Fachanwalt) in this area, confirmed in the federal lawyer directory", 30),
    ("Experience with this type of case", 25),
    ("Free capacity this week", 20),
    ("Same city, or video consultation", 15),
    ("Typical response time", 10),
]


@dataclass
class Match:
    lawyer: LawyerProfile
    score: int
    reasons: list[str] = field(default_factory=list)
    open_requests: int = 0


@dataclass
class Excluded:
    lawyer: LawyerProfile
    reason: str


def match_lawyers(case, limit: int = 5) -> tuple[list[Match], list[Excluded], dict]:
    ct = CASE_TYPES.get(case.case_type)
    if not ct:
        return [], [], {"error": "The case type is not known yet."}
    area = AREAS[ct.area]
    # Only deadlines a lawyer acts on count for urgency (not the jobseeker registration, which the person does).
    deadline = next_legal_deadline([d for d in case.deadlines() if d.key != "jobseeker_registration"])
    very_urgent = bool(deadline and deadline.days_left <= 3) or ct.urgent
    wanted_languages = {case.language, case.owner.preferred_language} - {""}

    matches, excluded = [], []
    for lp in LawyerProfile.objects.select_related("user", "vcheck").all():
        reason = _exclusion(lp, area.code, wanted_languages, very_urgent)
        if reason:
            excluded.append(Excluded(lp, reason))
            continue
        open_requests = lp.open_requests_this_week()
        score, reasons = 0, []
        if area.code in lp.confirmed_title_codes:  # only titles found in the federal lawyer directory count
            score += 30
            reasons.append(f"Fachanwalt für {area.name_de} (confirmed)")
        if ct.id in lp.case_types:
            score += 25
            reasons.append(f"Regularly handles {ct.label.lower()} cases")
        else:
            score += 10
            reasons.append(f"Handles {area.name.lower()}")
        free = max(0, lp.weekly_capacity - open_requests)
        score += round(20 * min(1.0, free / max(1, lp.weekly_capacity)))
        if lp.city.strip().lower() == (case.city or "").strip().lower():
            score += 15
            reasons.append(f"Based in {lp.city}" + (f" ({lp.district})" if lp.district else ""))
        elif lp.offers_video:
            score += 8
            reasons.append(f"Video consultation (based in {lp.city})")
        if lp.typical_response_hours <= 24:
            score += 10
            reasons.append("Usually replies within 24 hours")
        elif lp.typical_response_hours <= 48:
            score += 6
            reasons.append("Usually replies within 2 days")
        else:
            score += 2
        spoken = [LANGUAGES.get(code, code) for code in lp.languages if code in wanted_languages]
        if spoken:
            reasons.append("Speaks " + " and ".join(spoken))
        if lp.accepts_legal_aid:
            reasons.append("Works with state legal aid")
        matches.append(Match(lp, score, reasons, open_requests))

    matches.sort(key=lambda m: (-m.score, m.open_requests, m.lawyer.user.full_name))
    info = {
        "area": area.name,
        "case_type": ct.label,
        "very_urgent": very_urgent,
        "deadline": deadline,
        "languages": [LANGUAGES.get(c, c) for c in wanted_languages],
        "total_considered": len(matches) + len(excluded),
    }
    return matches[:limit], excluded, info


def _exclusion(lp: LawyerProfile, area: str, languages: set[str], very_urgent: bool) -> str | None:
    if not lp.is_verified:
        return "Not verified yet"
    if not lp.accepting_cases:
        return "Not accepting new cases"
    if area not in lp.areas:
        return "Does not handle this area"
    if languages and not languages.intersection(lp.languages):
        return "Does not speak the case language"
    if lp.free_capacity() <= 0:
        return "No free capacity this week"
    if very_urgent and lp.typical_response_hours > 24:
        return "Cannot reply within 24 hours for an urgent case"
    return None
