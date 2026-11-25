"""
The fixed list of areas of law and case types.

- 24 specialist lawyer titles (Fachanwalt, §1 FAO) plus general civil/consumer law = 25 lawyer types.
- 66 case types for the areas people most often need.
- Three areas are fully supported in the prototype (guided questions + deadlines):
  employment, tenancy and family law. All others can be classified and routed to a lawyer
  with a basic intake.

The AI may only choose case types from this list. It can never invent a category.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Area:
    code: str
    name: str
    name_de: str
    specialist_title: bool  # True = a Fachanwalt title exists for this area
    phase: int  # 1-3 = consumer roadmap, 9 = mainly business clients
    supported: bool = False  # guided questions + deadline rules in this prototype


@dataclass(frozen=True)
class CaseType:
    id: str
    area: str
    label: str
    keywords: tuple[str, ...] = field(default_factory=tuple)
    urgent: bool = False  # needs a lawyer or help immediately


AREAS: dict[str, Area] = {
    a.code: a
    for a in [
        Area("employment", "Employment law", "Arbeitsrecht", True, 1, True),
        Area("tenancy", "Tenancy law", "Miet- und Wohnungseigentumsrecht", True, 2, True),
        Area("family", "Family law", "Familienrecht", True, 2, True),
        Area("social", "Social law", "Sozialrecht", True, 2),
        Area("traffic", "Traffic law", "Verkehrsrecht", True, 2),
        Area("consumer", "Consumer and contract law", "Verbraucher- und Vertragsrecht", False, 2),
        Area("migration", "Migration law", "Migrationsrecht", True, 3),
        Area("criminal", "Criminal law", "Strafrecht", True, 3),
        Area("inheritance", "Inheritance law", "Erbrecht", True, 3),
        Area("medical", "Medical law", "Medizinrecht", True, 3),
        Area("insurance", "Insurance law", "Versicherungsrecht", True, 3),
        Area("administrative", "Administrative law", "Verwaltungsrecht", True, 3),
        Area("tax", "Tax law", "Steuerrecht", True, 3),
        Area("banking", "Banking and capital markets law", "Bank- und Kapitalmarktrecht", True, 3),
        Area("it", "IT law", "Informationstechnologierecht", True, 3),
        Area("copyright", "Copyright and media law", "Urheber- und Medienrecht", True, 3),
        Area("construction", "Construction and architects' law", "Bau- und Architektenrecht", True, 3),
        Area("insolvency", "Insolvency and restructuring law", "Insolvenz- und Sanierungsrecht", True, 3),
        Area("commercial", "Commercial and company law", "Handels- und Gesellschaftsrecht", True, 9),
        Area("ip", "Industrial property protection", "Gewerblicher Rechtsschutz", True, 9),
        Area("international", "International business law", "Internationales Wirtschaftsrecht", True, 9),
        Area("procurement", "Public procurement law", "Vergaberecht", True, 9),
        Area("transport", "Transport and shipping law", "Transport- und Speditionsrecht", True, 9),
        Area("agriculture", "Agricultural law", "Agrarrecht", True, 9),
        Area("sports", "Sports law", "Sportrecht", True, 9),
    ]
}

_CT = CaseType
CASE_TYPES: dict[str, CaseType] = {
    c.id: c
    for c in [
        # ---- Employment (9) ----
        _CT("employment.dismissal", "employment", "Dismissal",
            ("kündigung", "gekündigt", "kündige", "dismiss", "fired", "termination letter", "terminated", "notice of termination", "let go",
             # everyday and spoken words
             "sacked", "laid off", "lost my job", "my job ends", "job will end", "ends my job", "ending my job", "end my employment",
             "letting me go", "my last working day", "mein letzter arbeitstag", "arbeitsverhältnis endet", "gefeuert", "entlassen", "entlassung", "rausgeschmissen", "job verloren",
             "arbeit verloren", "kovuldum", "işten çıkar", "işimi kaybettim", "zwolnion", "звільнили", "уволили", "طردوني", "فصلوني")),
        _CT("employment.termination_agreement", "employment", "Termination agreement",
            ("aufhebungsvertrag", "termination agreement", "mutual termination", "aufhebung")),
        _CT("employment.severance", "employment", "Severance",
            ("abfindung", "severance", "settlement payment")),
        _CT("employment.warning", "employment", "Formal warning",
            ("abmahnung", "formal warning", "written warning", "warning letter")),
        _CT("employment.wages", "employment", "Unpaid wages or overtime",
            ("lohn", "gehalt", "überstunden", "unpaid", "wages", "salary not paid", "overtime", "not been paid",
             "hasn't paid me", "didn't pay me", "haven't been paid", "no salary", "zahlt nicht", "kein gehalt", "kein lohn",
             "maaşımı", "maaş ödenmedi")),
        _CT("employment.reference", "employment", "Employment reference",
            ("arbeitszeugnis", "zeugnis", "reference letter", "employment reference")),
        _CT("employment.discrimination", "employment", "Discrimination at work",
            ("diskriminierung", "agg", "benachteiligung", "discriminat", "harass", "mobbing", "bullying")),
        _CT("employment.fixed_term", "employment", "Fixed-term contract ending",
            ("befristet", "befristung", "fixed-term", "fixed term", "contract not renewed", "contract ends")),
        _CT("employment.works_council", "employment", "Works council issue",
            ("betriebsrat", "works council")),
        # ---- Tenancy (7) ----
        _CT("tenancy.notice", "tenancy", "Notice to leave or eviction",
            ("kündigung der wohnung", "eigenbedarf", "räumung", "eviction", "evict", "notice to leave", "move out by", "räumungsklage", "landlord terminated",
             "kick me out of", "kicked out of my flat", "have to move out", "muss ausziehen", "soll ausziehen", "aus der wohnung raus",
             "evden çık")),
        _CT("tenancy.rent_increase", "tenancy", "Rent increase",
            ("mieterhöhung", "rent increase", "increase the rent", "higher rent", "ortsübliche vergleichsmiete",
             "more rent", "raise my rent", "raised my rent", "raise the rent", "mehr miete", "miete erhöht", "miete erhöhen",
             "kira artış", "kiramı artır")),
        _CT("tenancy.rent_cap", "tenancy", "Rent cap (Mietpreisbremse)",
            ("mietpreisbremse", "rent cap", "rent too high", "rent brake")),
        _CT("tenancy.deposit", "tenancy", "Deposit not returned",
            ("kaution", "deposit", "depozito")),
        _CT("tenancy.defects", "tenancy", "Defects and rent reduction",
            ("mangel", "mängel", "schimmel", "mietminderung", "mould", "mold", "heating broken", "defect", "rent reduction", "leak",
             "no hot water", "kein warmwasser", "heizung kaputt", "heizung geht nicht", "heater broken", "damp", "feuchtigkeit", "küf")),
        _CT("tenancy.service_charges", "tenancy", "Service charge statement",
            ("nebenkosten", "betriebskosten", "service charge", "utility bill", "nebenkostenabrechnung", "additional costs")),
        _CT("tenancy.condo", "tenancy", "Condominium owners' dispute",
            ("wohnungseigentum", "eigentümerversammlung", "condominium", "owners' meeting", "hausverwaltung beschluss")),
        # ---- Family (5) ----
        _CT("family.divorce", "family", "Divorce",
            ("scheidung", "divorce", "trennung", "separation", "separated", "boşanma", "split up")),
        _CT("family.custody", "family", "Custody and contact",
            ("sorgerecht", "umgang", "umgangsrecht", "custody", "contact with my child", "visitation")),
        _CT("family.support", "family", "Child or spousal support",
            ("unterhalt", "kindesunterhalt", "child support", "maintenance", "spousal support", "alimony",
             "doesn't pay for the kids", "won't pay for the children", "zahlt nicht für die kinder", "nafaka")),
        _CT("family.assets", "family", "Dividing assets",
            ("zugewinn", "vermögen", "dividing assets", "property division", "house after divorce")),
        _CT("family.protection", "family", "Protection order (domestic violence)",
            ("gewaltschutz", "häusliche gewalt", "domestic violence", "protection order", "threatened me", "hit me"),
            urgent=True),
        # ---- Social (5) ----
        _CT("social.unemployment", "social", "Unemployment benefit or Bürgergeld decision",
            ("arbeitslosengeld", "alg", "bürgergeld", "jobcenter", "agentur für arbeit", "unemployment benefit",
             "job centre", "job center", "arbeitsamt", "hartz", "işsizlik parası")),
        _CT("social.sanction", "social", "Jobcenter sanction",
            ("sanktion", "leistungsminderung", "sanction", "sperrzeit", "gemindert", "gekürzt", "kürzung",
             "benefits cut", "cut my benefit", "cut my bürgergeld", "reduced my benefit",
             "cut my money", "less money from the jobcenter", "weniger geld", "geld gekürzt",
             "missed an appointment", "missed one appointment", "missed the appointment", "termin verpasst", "meldeversäumnis")),
        _CT("social.disability", "social", "Disability status",
            ("schwerbehinderung", "gdb", "disability status", "versorgungsamt")),
        _CT("social.insurer_refusal", "social", "Pension or health insurer refusal",
            ("krankenkasse", "rentenversicherung", "erwerbsminderung", "health insurer refused", "pension refused")),
        _CT("social.care_level", "social", "Care level (Pflegegrad)",
            ("pflegegrad", "pflegekasse", "care level")),
        # ---- Traffic (4) ----
        _CT("traffic.accident", "traffic", "Accident claim",
            ("unfall", "verkehrsunfall", "car accident", "accident")),
        _CT("traffic.fine", "traffic", "Fine and penalty points",
            ("bußgeld", "bussgeld", "blitzer", "punkte", "speeding", "fine notice", "penalty points",
             "speed camera", "geblitzt", "speeding ticket", "parking ticket", "strafzettel")),
        _CT("traffic.driving_ban", "traffic", "Driving ban",
            ("fahrverbot", "führerschein", "driving ban", "licence suspended")),
        _CT("traffic.insurer", "traffic", "Car insurer dispute",
            ("kfz-versicherung", "car insurance", "kasko")),
        # ---- Consumer (5) ----
        _CT("consumer.online_purchase", "consumer", "Online purchase problem",
            ("online bestellt", "online order", "never arrived", "online shop", "bestellung")),
        _CT("consumer.refund", "consumer", "Refund or cancellation",
            ("widerruf", "rückerstattung", "refund", "cancellation", "flight cancelled", "flug")),
        _CT("consumer.subscription", "consumer", "Subscription or contract trap",
            ("abo", "abonnement", "subscription", "kündigung vertrag", "fitnessstudio", "gym contract",
             "can't cancel", "won't let me cancel", "gym membership")),
        _CT("consumer.debt_collection", "consumer", "Debt collection letter",
            ("inkasso", "mahnung", "debt collect", "mahnbescheid", "payment reminder",
             "collection agency", "debt collector", "zahlungserinnerung")),
        _CT("consumer.warranty", "consumer", "Faulty goods (warranty)",
            ("gewährleistung", "garantie", "defekt", "warranty", "faulty", "broken product")),
        # ---- Migration (5) ----
        _CT("migration.residence_permit", "migration", "Residence permit",
            ("aufenthaltstitel", "aufenthaltserlaubnis", "residence permit", "ausländerbehörde", "lea")),
        _CT("migration.blue_card", "migration", "EU Blue Card",
            ("blaue karte", "blue card")),
        _CT("migration.visa_refusal", "migration", "Visa refusal",
            ("visum", "visa refused", "visa rejection", "visa")),
        _CT("migration.family_reunion", "migration", "Family reunion",
            ("familiennachzug", "family reunion", "bring my wife", "bring my family")),
        _CT("migration.deportation", "migration", "Deportation",
            ("abschiebung", "ausreisepflicht", "deportation", "deport"), urgent=True),
        # ---- Criminal (3) ----
        _CT("criminal.summons", "criminal", "Police summons",
            ("vorladung", "polizei", "beschuldigter", "police summons", "summoned by police"), urgent=True),
        _CT("criminal.penalty_order", "criminal", "Penalty order (Strafbefehl)",
            ("strafbefehl", "penalty order"), urgent=True),
        _CT("criminal.defence", "criminal", "Criminal defence",
            ("anklage", "strafverfahren", "charged with", "criminal case", "arrested"), urgent=True),
        # ---- Inheritance (3) ----
        _CT("inheritance.will", "inheritance", "Will and estate",
            ("testament", "nachlass", "last will", "estate of", "erbschein")),
        _CT("inheritance.compulsory_share", "inheritance", "Compulsory share",
            ("pflichtteil", "compulsory share", "disinherited", "enterbt")),
        _CT("inheritance.heirs_dispute", "inheritance", "Dispute between heirs",
            ("erbengemeinschaft", "erbstreit", "heirs dispute", "siblings inheritance")),
        # ---- Medical (2) ----
        _CT("medical.malpractice", "medical", "Treatment error",
            ("behandlungsfehler", "arztfehler", "malpractice", "treatment error", "surgery went wrong")),
        _CT("medical.patient_rights", "medical", "Patient rights",
            ("patientenakte", "patient rights", "medical records")),
        # ---- Insurance (1) ----
        _CT("insurance.claim_refused", "insurance", "Insurance claim refused",
            ("versicherung lehnt", "hausrat", "haftpflicht", "berufsunfähigkeit", "insurance refused", "claim rejected")),
        # ---- Administrative (3) ----
        _CT("administrative.authority_decision", "administrative", "Decision by an authority",
            ("bescheid", "behörde", "authority decision", "widerspruch gegen")),
        _CT("administrative.permit", "administrative", "Permit refused",
            ("genehmigung", "baugenehmigung", "permit refused")),
        _CT("administrative.education", "administrative", "School or university matter",
            ("schule", "universität", "hochschule", "exmatrikulation", "university", "school place", "exam failed")),
        # ---- Tax (2) ----
        _CT("tax.assessment", "tax", "Tax assessment",
            ("steuerbescheid", "finanzamt", "tax assessment", "tax office")),
        _CT("tax.appeal", "tax", "Appeal against the tax office",
            ("einspruch finanzamt", "tax appeal")),
        # ---- Banking (3) ----
        _CT("banking.loan", "banking", "Loan dispute",
            ("kredit", "darlehen", "loan")),
        _CT("banking.investment", "banking", "Investment loss",
            ("geldanlage", "investment loss", "fonds", "krypto", "crypto")),
        _CT("banking.account_block", "banking", "Account blocked",
            ("konto gesperrt", "kontosperre", "account blocked", "account frozen")),
        # ---- IT (3) ----
        _CT("it.gdpr_complaint", "it", "Data protection complaint",
            ("dsgvo", "datenschutz", "gdpr", "data protection")),
        _CT("it.data_leak", "it", "Data leak",
            ("datenleck", "data leak", "data breach", "hacked")),
        _CT("it.online_contract", "it", "Online or software contract",
            ("software", "it-vertrag", "app contract", "website contract")),
        # ---- Copyright and media (2) ----
        _CT("copyright.warning_letter", "copyright", "Copyright warning letter (Abmahnung)",
            ("urheberrecht", "filesharing", "copyright", "bildrechte", "abmahnung wegen")),
        _CT("copyright.defamation", "copyright", "Defamation",
            ("verleumdung", "beleidigung", "defamation", "slander", "fake review")),
        # ---- Construction (2) ----
        _CT("construction.defects", "construction", "Building defects",
            ("baumangel", "baumängel", "building defect", "renovation defect")),
        _CT("construction.builder_dispute", "construction", "Dispute with a builder",
            ("bauunternehmer", "handwerker", "builder", "contractor", "architekt")),
        # ---- Insolvency (2) ----
        _CT("insolvency.personal", "insolvency", "Personal insolvency",
            ("privatinsolvenz", "schulden", "insolvency", "debts", "bankrupt")),
        _CT("insolvency.employer_insolvent", "insolvency", "Employer is insolvent",
            ("insolvenzgeld", "arbeitgeber insolvent", "employer insolvent", "employer bankrupt")),
    ]
}

assert len(AREAS) == 25, len(AREAS)
assert len(CASE_TYPES) == 66, len(CASE_TYPES)

SUPPORTED_AREAS = [a.code for a in AREAS.values() if a.supported]

LANGUAGES = {
    "de": "German",
    "en": "English",
    "tr": "Turkish",
    "ar": "Arabic",
    "ru": "Russian",
    "uk": "Ukrainian",
    "pl": "Polish",
    "fr": "French",
    "es": "Spanish",
    "hi": "Hindi",
    "te": "Telugu",
}


def area_of(case_type_id: str | None) -> Area | None:
    ct = CASE_TYPES.get(case_type_id or "")
    return AREAS.get(ct.area) if ct else None


def case_types_for(area_code: str) -> list[CaseType]:
    return [c for c in CASE_TYPES.values() if c.area == area_code]


def case_type_choices(only_supported: bool = False) -> list[tuple[str, list[tuple[str, str]]]]:
    """Grouped choices for <select>: [(area name, [(id, label), ...]), ...]."""
    groups = []
    for area in AREAS.values():
        if only_supported and not area.supported:
            continue
        items = [(c.id, c.label) for c in case_types_for(area.code)]
        if items:
            groups.append((area.name, items))
    return groups


def area_choices() -> list[tuple[str, str]]:
    return [(a.code, a.name) for a in AREAS.values()]
