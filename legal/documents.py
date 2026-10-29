"""Documents a lawyer usually needs per case type (doc_type codes from Evidence.DocType)."""

REQUIRED: dict[str, list[tuple[str, str]]] = {
    "employment.dismissal": [("letter", "The dismissal letter"), ("contract", "Employment contract"), ("payslip", "Last 3 payslips")],
    "employment.severance": [("letter", "The dismissal letter or offer"), ("contract", "Employment contract"), ("payslip", "Last 3 payslips")],
    "employment.termination_agreement": [("letter", "The draft termination agreement"), ("contract", "Employment contract")],
    "employment.warning": [("letter", "The warning letter"), ("contract", "Employment contract")],
    "employment.wages": [("contract", "Employment contract"), ("payslip", "Payslips or time records")],
    "employment.reference": [("letter", "The reference you received"), ("contract", "Employment contract")],
    "employment.discrimination": [("message", "Emails, messages or notes of what happened"), ("contract", "Employment contract")],
    "employment.fixed_term": [("contract", "The fixed-term contract and any extensions")],
    "employment.works_council": [("letter", "Relevant letters or notices")],
    "tenancy.notice": [("letter", "The landlord's notice"), ("contract", "Tenancy agreement")],
    "tenancy.rent_increase": [("letter", "The rent increase letter"), ("contract", "Tenancy agreement")],
    "tenancy.rent_cap": [("contract", "Tenancy agreement")],
    "tenancy.deposit": [("contract", "Tenancy agreement"), ("payslip", "Proof of deposit payment"), ("letter", "Handover report")],
    "tenancy.defects": [("photo", "Photos of the defect"), ("message", "Your report to the landlord"), ("contract", "Tenancy agreement")],
    "tenancy.service_charges": [("letter", "The service charge statement"), ("contract", "Tenancy agreement")],
    "tenancy.condo": [("letter", "Minutes of the owners' meeting")],
    "family.divorce": [("contract", "Marriage certificate")],
    "family.custody": [("court", "Any court decisions or Jugendamt letters")],
    "family.support": [("payslip", "Income proof (yours and, if known, the other side's)"), ("letter", "Any support request or reply")],
    "family.assets": [("contract", "Marriage contract, if any"), ("payslip", "Bank or asset statements")],
    "family.protection": [("photo", "Photos or medical notes, if you have them safely"), ("message", "Threatening messages")],
}

GENERIC = [("letter", "The most important letter, notice or decision")]


def required_documents(case_type: str | None) -> list[tuple[str, str]]:
    return REQUIRED.get(case_type or "", GENERIC)
