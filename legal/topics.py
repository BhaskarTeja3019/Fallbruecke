"""
Plain-language topics shown to the person.

The legal case type (e.g. "employment.dismissal") is a legal classification. To keep the person's
side of the platform on the information side of the RDG, the person sees a plain description of
the situation instead ("A letter from your employer ending your job"). Only the lawyer sees the
legal case type, and the lawyer confirms or corrects it.
"""
from .catalog import AREAS, CASE_TYPES

AREA_TOPICS = {
    "employment": "Work and your employer",
    "tenancy": "Your rented home",
    "family": "Family, separation and children",
    "social": "Benefits and social authorities",
    "traffic": "Driving and road traffic",
    "consumer": "Something you bought or signed up for",
    "migration": "Residence and visas",
    "criminal": "Contact with the police or a criminal court",
    "inheritance": "An inheritance",
    "medical": "Medical treatment",
    "insurance": "An insurance claim",
    "administrative": "A decision by an authority",
    "tax": "Tax and the tax office",
    "banking": "Banks, loans and investments",
    "it": "Your data and online services",
    "copyright": "Copyright, photos and what is said about you",
    "construction": "Building work",
    "insolvency": "Debts and insolvency",
}

TOPICS = {
    "employment.dismissal": "A letter from your employer ending your job",
    "employment.termination_agreement": "Your employer wants you to sign an agreement to end your job",
    "employment.severance": "Your job is ending and money for leaving was mentioned",
    "employment.warning": "A written warning from your employer",
    "employment.wages": "Pay or overtime you have not received",
    "employment.reference": "Your job reference",
    "employment.discrimination": "Unfair treatment at work",
    "employment.fixed_term": "Your fixed-term contract is ending",
    "employment.works_council": "A question about the works council",
    "tenancy.notice": "Your landlord wants you to move out",
    "tenancy.rent_increase": "Your landlord wants higher rent",
    "tenancy.rent_cap": "You think your rent may be too high",
    "tenancy.deposit": "Your deposit was not paid back",
    "tenancy.defects": "Something in your flat is broken or unhealthy",
    "tenancy.service_charges": "A service charge (Nebenkosten) bill",
    "tenancy.condo": "A decision of the owners' meeting",
    "family.divorce": "Separating or divorcing",
    "family.custody": "Arrangements for your children",
    "family.support": "Money for children or a partner",
    "family.assets": "Sharing money and property after separation",
    "family.protection": "Someone at home is threatening or hurting you",
}


def topic_for(case_type_id: str | None) -> str:
    if not case_type_id:
        return "Topic not chosen yet"
    if case_type_id in TOPICS:
        return TOPICS[case_type_id]
    ct = CASE_TYPES.get(case_type_id)
    if not ct:
        return "Topic not chosen yet"
    return f"{AREA_TOPICS.get(ct.area, AREAS[ct.area].name)}: {ct.label}"


def area_topic_for(case_type_id: str | None) -> str:
    ct = CASE_TYPES.get(case_type_id or "")
    return AREA_TOPICS.get(ct.area, AREAS[ct.area].name) if ct else "Not chosen yet"


def topic_choices() -> list[tuple[str, list[tuple[str, str]]]]:
    """Grouped choices for the person's <select>, in plain language."""
    groups = []
    for area in AREAS.values():
        items = [(c.id, topic_for(c.id)) for c in CASE_TYPES.values() if c.area == area.code]
        if items:
            groups.append((AREA_TOPICS.get(area.code, area.name), items))
    return groups
