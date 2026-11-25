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


# Plain-language explanations for the intake assistant: why a question matters and where to find the answer.
# Fixed text, no AI. Used when the person asks "which date?", "what do you mean?", "wo finde ich das?".
EXPLAIN: dict[str, tuple[str, str]] = {
    # key: (why we ask, where to find it / an example)
    "other_party": ("Your lawyer needs to know who the dispute is with, to check for conflicts and to write to them.",
                    "It is usually the sender at the top of the letter, e.g. \"Havelpark Spedition GmbH\" or \"Jobcenter Berlin Mitte\"."),
    "job_title": ("Your role helps your lawyer understand your situation at work.", "Your job title from the contract or payslip, e.g. \"Dispatcher\" or \"Sales assistant\"."),
    "start_date": ("How long you have worked there decides which protections and notice periods apply.",
                   "Look in your employment contract (\"Beginn\" or \"start\") or on a payslip (\"Eintritt\"). The month and year are enough, e.g. \"March 2019\"."),
    "letter_date": ("The date on the letter shows when it was written. Your lawyer compares it with the day you received it.",
                    "It is printed on the letter itself, usually at the top right next to the city, e.g. \"Berlin, 16.11.2026\"."),
    "received_date": ("Deadlines usually start on the day the letter reached you, not the date printed on it. This is the most important date.",
                      "The day it was in your letterbox or handed to you, e.g. \"18 November\" or \"yesterday\"."),
    "delivery": ("How the letter reached you can matter for whether it is valid and when deadlines start.",
                 "Was it handed to you, posted, or sent by email or messenger?"),
    "signed_by_hand": ("A dismissal in Germany must be signed by hand on paper. Your lawyer will check this.",
                       "Look at the bottom of the original letter: a pen signature, not a printed or scanned name."),
    "employment_end_date": ("This is the day the job would end. Your lawyer checks whether the notice period was kept.",
                            "Look for \"zum\", \"endet am\" or \"to end on\" in the letter, e.g. \"zum 31.01.2027\"."),
    "company_size": ("In Germany, dismissal protection (KSchG) depends on whether more than 10 people work there.",
                     "Count everyone who works for the employer, including part-time staff. A rough idea is fine."),
    "works_council": ("If there is a works council (Betriebsrat), it must be heard before a dismissal.",
                      "A group of elected colleagues who represent the staff. Often mentioned in the letter (\"Der Betriebsrat wurde angehört\")."),
    "special_protection": ("Some people have extra protection against dismissal. This is sensitive, so it is only saved with your consent.",
                           "Choose \"None of these\" if nothing applies."),
    "reason_given": ("The reason the employer gives helps your lawyer understand the case.",
                     "Copy it from the letter, or write what you were told, e.g. \"job moved to Hamburg\"."),
    "amount_owed": ("Your lawyer needs to know what exactly is missing.", "For example \"October salary, 2,300 euros\" or \"40 overtime hours\"."),
    "wage_due_date": ("Some claims run out if not raised in time, so the due date matters.", "Usually the end of the month, or as written in your contract."),
    "city": ("Rent rules depend on the city.", "The city where the flat is, e.g. \"Berlin\"."),
    "tenancy_start": ("How long you have rented changes notice periods and rent rules.", "The start date in your rental contract (Mietvertrag)."),
    "current_rent": ("Your lawyer compares it with the new rent and local rent levels.", "The rent without heating and service charges (\"Kaltmiete\"), from your contract or bank transfer."),
    "proposed_rent": ("The size of the increase decides whether it can be challenged.", "The new cold rent in the landlord's letter."),
    "increase_effective_date": ("You may have time to agree or object before this date.", "Look for \"ab dem\" or \"from\" in the landlord's letter."),
    "tenancy_end_date": ("This is when the landlord wants you to leave.", "Look for \"zum\" or \"räumen bis\" in the letter."),
    "goal": ("Knowing what you want helps your lawyer choose the right way forward.", "For example \"keep my job\", \"get a fair payment\" or \"stay in my flat\"."),
}

KIND_EXAMPLE = {
    "date": "a date, for example 18.11.2026, \"18 November\" or \"yesterday\"",
    "number": "a number, for example 850",
    "text": "a short answer in your own words",
    "longtext": "a few sentences in your own words",
}


def explain(q: "Question") -> str:
    why, where = EXPLAIN.get(q.key, ("", ""))
    parts = [p for p in (why, where or q.help) if p]
    if q.kind == "choice":
        parts.append("You can answer: " + ", ".join(label for _, label in q.choices) + ".")
    elif q.kind in KIND_EXAMPLE:
        parts.append(f"Please give {KIND_EXAMPLE[q.kind]}.")
    return " ".join(parts) or "Please answer in your own words, or type \"skip\"."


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
      help="The day the letter reached you, not the date written on it."),
    Q("delivery", "How did you receive it?", "choice",
      ("employment.dismissal", "employment.warning", "employment.severance"),
      (("in_person", "Handed over in person"), ("post", "By post"), ("email", "By email or messenger"), ("other", "Other"))),
    Q("signed_by_hand", "Is the letter signed by hand?", "choice",
      ("employment.dismissal", "employment.severance"), tuple(YES_NO_UNSURE)),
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
    Q("incident_date", "When did you first learn about what happened?", "date", ("employment.discrimination",)),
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
      help="The day the letter reached you, not the date written on it."),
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
    Q("meeting_date", "Date of the owners' meeting", "date", ("tenancy.condo",)),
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
      ("family.support",), help="Leave empty if you have not asked in writing yet."),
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
