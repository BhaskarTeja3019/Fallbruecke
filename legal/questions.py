"""
Guided questions per area and case type. Fixed rules, not AI.

Each question writes one key into case.facts. `applies_to` lists case type ids (or "*" for the
whole area). Areas without a question set get the GENERIC questions only.
"""
from dataclasses import dataclass, field

YES_NO_UNSURE = [("yes", "Yes"), ("no", "No"), ("unsure", "Not sure")]


@dataclass(frozen=True)
class Question:
    key: str
    label: str
    kind: str  # date | text | longtext | choice | number
    applies_to: tuple[str, ...] = ("*",)
    choices: tuple[tuple[str, str], ...] = field(default_factory=tuple)
    help: str = ""
    sensitive: bool = False  # special category data (GDPR Art. 9) -> needs explicit consent


Q = Question

GENERIC = [
    Q("other_party", "Who is the other side? (person, company or authority)", "text"),
    Q("letter_date", "Date written on the most important letter or decision", "date",
      help="Leave empty if there is no letter."),
    Q("received_date", "When did you receive it?", "date",
      help="Deadlines usually start from the day you received it, not the date written on it."),
    Q("goal", "What would you like to achieve?", "longtext"),
]

EMPLOYMENT = [
    Q("other_party", "Employer (company name)", "text"),
    Q("job_title", "Your job title", "text"),
    Q("start_date", "When did you start working there?", "date"),
    Q("letter_date", "Date written on the letter", "date",
      ("employment.dismissal", "employment.warning", "employment.termination_agreement", "employment.fixed_term", "employment.severance")),
    Q("received_date", "When did you receive the letter?", "date",
      ("employment.dismissal", "employment.warning", "employment.termination_agreement", "employment.fixed_term", "employment.severance", "employment.discrimination"),
      help="The 3-week deadline for dismissals starts on this day."),
    Q("delivery", "How did you receive it?", "choice",
      ("employment.dismissal", "employment.warning", "employment.severance"),
      (("in_person", "Handed over in person"), ("post", "By post"), ("email", "By email or messenger"), ("other", "Other"))),
    Q("signed_by_hand", "Is the letter signed by hand?", "choice",
      ("employment.dismissal", "employment.severance"), tuple(YES_NO_UNSURE),
      help="A dismissal must be in writing with a handwritten signature (§623 BGB)."),
    Q("employment_end_date", "Last working day stated in the letter or contract", "date",
      ("employment.dismissal", "employment.termination_agreement", "employment.fixed_term", "employment.severance")),
    Q("company_size", "How many people work for the employer?", "choice",
      ("employment.dismissal", "employment.severance"),
      (("10_or_fewer", "10 or fewer"), ("over_10", "More than 10"), ("unsure", "Not sure"))),
    Q("works_council", "Is there a works council (Betriebsrat)?", "choice",
      ("employment.dismissal", "employment.works_council", "employment.severance"), tuple(YES_NO_UNSURE)),
    Q("special_protection", "Does any of this apply to you?", "choice",
      ("employment.dismissal", "employment.severance", "employment.discrimination"),
      (("none", "None of these"), ("pregnancy", "Pregnant or on parental leave"), ("disability", "Recognised severe disability"),
       ("council_member", "Works council member"), ("unsure", "Not sure")),
      sensitive=True),
    Q("reason_given", "Reason given by the employer (if any)", "longtext",
      ("employment.dismissal", "employment.warning", "employment.severance")),
    Q("agreement_signed", "Have you already signed the agreement?", "choice",
      ("employment.termination_agreement",), tuple(YES_NO_UNSURE)),
    Q("amount_owed", "What is owed and since when? (e.g. 'October salary', '40 overtime hours')", "text",
      ("employment.wages",)),
    Q("wage_due_date", "When was the payment due?", "date", ("employment.wages",)),
    Q("incident_date", "When did you learn about the discrimination?", "date", ("employment.discrimination",),
      help="Claims under the AGG must be made in writing within 2 months."),
]

TENANCY = [
    Q("other_party", "Landlord or property manager", "text"),
    Q("city", "City of the flat", "text"),
    Q("tenancy_start", "When did your tenancy start?", "date"),
    Q("current_rent", "Current monthly rent (cold, in €)", "number"),
    Q("letter_date", "Date written on the landlord's letter", "date",
      ("tenancy.notice", "tenancy.rent_increase", "tenancy.service_charges")),
    Q("received_date", "When did you receive the letter?", "date",
      ("tenancy.notice", "tenancy.rent_increase", "tenancy.service_charges"),
      help="For a rent increase, your time to answer depends on this date."),
    Q("tenancy_end_date", "Date you are asked to move out", "date", ("tenancy.notice",)),
    Q("notice_reason", "Reason given by the landlord", "choice", ("tenancy.notice",),
      (("own_use", "Own use (Eigenbedarf)"), ("arrears", "Rent arrears"), ("behaviour", "Behaviour / disturbance"),
       ("other", "Other"), ("none", "No reason given"))),
    Q("lawsuit_served_date", "Have you received an eviction lawsuit from the court? Date received", "date",
      ("tenancy.notice",), help="Leave empty if not."),
    Q("proposed_rent", "New rent asked for (cold, in €)", "number", ("tenancy.rent_increase",)),
    Q("increase_effective_date", "From when should the new rent apply?", "date", ("tenancy.rent_increase",)),
    Q("deposit_amount", "Deposit paid (in €)", "number", ("tenancy.deposit",)),
    Q("moved_out_date", "When did you move out?", "date", ("tenancy.deposit",)),
    Q("defect_description", "Describe the defect", "longtext", ("tenancy.defects",)),
    Q("defect_reported_date", "When did you report it to the landlord?", "date", ("tenancy.defects",)),
    Q("meeting_date", "Date of the owners' meeting", "date", ("tenancy.condo",),
      help="Challenging a resolution: within 1 month of the meeting (§45 WEG)."),
]

FAMILY = [
    Q("other_party", "Name of the other parent or spouse", "text"),
    Q("marriage_date", "Date of marriage (if married)", "date", ("family.divorce", "family.assets", "family.support")),
    Q("separation_date", "Date you separated", "date", ("family.divorce", "family.support", "family.assets")),
    Q("children_count", "Number of children together", "number", ("family.divorce", "family.custody", "family.support")),
    Q("children_ages", "Ages of the children", "text", ("family.custody", "family.support")),
    Q("children_live_with", "Who do the children live with?", "choice", ("family.custody", "family.support"),
      (("me", "With me"), ("other", "With the other parent"), ("shared", "Shared"), ("other_person", "Someone else"))),
    Q("support_requested_date", "Have you asked the other side in writing for support? Date", "date",
      ("family.support",), help="Support can usually only be claimed back to the date you asked for it in writing."),
    Q("divorce_final_date", "Date the divorce became final (if divorced)", "date", ("family.assets",)),
    Q("court_decision_received", "Have you received a family court decision? Date received", "date",
      ("family.custody", "family.support", "family.assets", "family.divorce"), help="Leave empty if not."),
    Q("decision_type", "What kind of court decision is it?", "choice",
      ("family.custody", "family.support", "family.assets", "family.divorce"),
      (("final", "Final decision (Beschluss)"), ("interim", "Interim order (einstweilige Anordnung)"), ("unsure", "Not sure"))),
    Q("safe_now", "Are you safe right now?", "choice", ("family.protection",),
      (("yes", "Yes"), ("no", "No"), ("unsure", "Not sure"))),
    Q("incident_date", "Date of the last incident", "date", ("family.protection",)),
]

QUESTION_SETS = {"employment": EMPLOYMENT, "tenancy": TENANCY, "family": FAMILY}


def questions_for(case_type_id: str | None) -> list[Question]:
    from .catalog import CASE_TYPES

    ct = CASE_TYPES.get(case_type_id or "")
    if not ct:
        return GENERIC
    qs = QUESTION_SETS.get(ct.area)
    if not qs:
        return GENERIC
    return [q for q in qs if "*" in q.applies_to or ct.id in q.applies_to]
