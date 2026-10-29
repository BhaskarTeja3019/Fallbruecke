"""
Small curated list of provisions per area. It is the citation whitelist: the AI may only cite
provisions from here. In production this becomes the versioned statute index (pgvector + full-text
search over gesetze-im-internet.de).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Provision:
    ref: str
    title: str
    case_types: tuple[str, ...]  # case type ids, or area codes, or "*" for the whole catalogue


PROVISIONS: list[Provision] = [
    # Employment
    Provision("§ 4 KSchG", "Claim within three weeks after a dismissal", ("employment.dismissal", "employment.severance")),
    Provision("§ 1 KSchG", "Socially unjustified dismissals", ("employment.dismissal", "employment.severance")),
    Provision("§ 1a KSchG", "Severance offer in the dismissal letter", ("employment.dismissal", "employment.severance")),
    Provision("§ 23 KSchG", "Scope: businesses with more than 10 employees", ("employment.dismissal", "employment.severance")),
    Provision("§ 623 BGB", "Written form for termination", ("employment.dismissal", "employment.termination_agreement")),
    Provision("§ 622 BGB", "Notice periods", ("employment.dismissal",)),
    Provision("§ 102 BetrVG", "Hearing the works council before a dismissal", ("employment.dismissal", "employment.works_council")),
    Provision("§ 17 MuSchG", "Protection during pregnancy", ("employment.dismissal",)),
    Provision("§ 168 SGB IX", "Integration office consent for severely disabled employees", ("employment.dismissal",)),
    Provision("§ 15 KSchG", "Protection of works council members", ("employment.dismissal", "employment.works_council")),
    Provision("§ 38 SGB III", "Duty to register as a jobseeker", ("employment.dismissal", "employment.termination_agreement", "employment.fixed_term", "employment.severance")),
    Provision("§ 159 SGB III", "Blocking period for unemployment benefit", ("employment.termination_agreement",)),
    Provision("§ 14 TzBfG", "Permissibility of fixed-term contracts", ("employment.fixed_term",)),
    Provision("§ 17 TzBfG", "Claim within three weeks after a fixed term ends", ("employment.fixed_term",)),
    Provision("§ 109 GewO", "Right to an employment reference", ("employment.reference",)),
    Provision("§ 611a BGB", "Employment contract and pay", ("employment.wages",)),
    Provision("§ 195 BGB", "Regular limitation period", ("employment.wages", "tenancy.deposit", "family.assets")),
    Provision("§ 15 AGG", "Compensation and damages for discrimination", ("employment.discrimination",)),
    Provision("§ 314 BGB", "Warnings before termination for cause", ("employment.warning",)),
    # Tenancy
    Provision("§ 573 BGB", "Landlord's ordinary notice", ("tenancy.notice",)),
    Provision("§ 573c BGB", "Notice periods for tenancies", ("tenancy.notice",)),
    Provision("§ 574 BGB", "Tenant's objection for hardship", ("tenancy.notice",)),
    Provision("§ 574b BGB", "Form and time of the hardship objection", ("tenancy.notice",)),
    Provision("§ 543 BGB", "Termination without notice for cause", ("tenancy.notice",)),
    Provision("§ 569 BGB", "Cure period for rent arrears", ("tenancy.notice",)),
    Provision("§ 558 BGB", "Rent increase to the local comparative rent", ("tenancy.rent_increase",)),
    Provision("§ 558a BGB", "Form and reasons for a rent increase", ("tenancy.rent_increase",)),
    Provision("§ 558b BGB", "Tenant's consent to a rent increase", ("tenancy.rent_increase",)),
    Provision("§ 556d BGB", "Rent cap on new tenancies", ("tenancy.rent_cap",)),
    Provision("§ 556g BGB", "Repayment of rent above the cap", ("tenancy.rent_cap",)),
    Provision("§ 551 BGB", "Rent deposit", ("tenancy.deposit",)),
    Provision("§ 536 BGB", "Rent reduction for defects", ("tenancy.defects",)),
    Provision("§ 536c BGB", "Duty to report defects", ("tenancy.defects",)),
    Provision("§ 556 BGB", "Service charges and annual statement", ("tenancy.service_charges",)),
    Provision("§ 45 WEG", "Time limit to challenge owners' resolutions", ("tenancy.condo",)),
    # Family
    Provision("§ 1565 BGB", "Breakdown of the marriage", ("family.divorce",)),
    Provision("§ 1566 BGB", "Presumption of breakdown after separation", ("family.divorce",)),
    Provision("§ 1671 BGB", "Sole custody after separation", ("family.custody",)),
    Provision("§ 1684 BGB", "Contact between child and parents", ("family.custody",)),
    Provision("§ 1601 BGB", "Duty to pay support between relatives", ("family.support",)),
    Provision("§ 1612a BGB", "Minimum support for minor children", ("family.support",)),
    Provision("§ 1613 BGB", "Support for the past", ("family.support",)),
    Provision("§ 1361 BGB", "Support during separation", ("family.support",)),
    Provision("§ 1378 BGB", "Equalisation of accrued gains", ("family.assets",)),
    Provision("§ 1 GewSchG", "Court protection orders", ("family.protection",)),
    Provision("§ 2 GewSchG", "Allocation of the shared home", ("family.protection",)),
    Provision("§ 63 FamFG", "Time limit for appeals in family matters", ("family.custody", "family.support", "family.assets", "family.divorce")),
]


def provisions_for(case_type_ids: list[str]) -> list[Provision]:
    from .catalog import CASE_TYPES

    areas = {CASE_TYPES[c].area for c in case_type_ids if c in CASE_TYPES}
    wanted = set(case_type_ids)
    return [p for p in PROVISIONS if wanted.intersection(p.case_types) or areas.intersection(p.case_types) or "*" in p.case_types]


def normalise_ref(ref: str) -> str:
    return "".join(ref.split()).lower()
