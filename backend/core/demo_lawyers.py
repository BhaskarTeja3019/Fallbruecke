"""
About 200 INVENTED lawyers for the demo, spread over 18 areas of law and 12 cities.

Everything here is made up: names are random combinations of common German first and last names,
firms are generic, bios are template sentences, and the "directory checks" are demo entries.
Any match with a real person is by chance. The same call always creates the same lawyers.

Used by `seed_demo` (default 200) and by `python manage.py seed_lawyers`.
Plans (Free / Pro / Kanzlei) are flat monthly fees and never change a lawyer's place in the matching.
"""
from __future__ import annotations

import random
import re
import unicodedata
from datetime import timedelta

from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from legal.catalog import AREAS, CASE_TYPES
from lawyers.models import LawyerProfile, Verification

PASSWORD = "advocate-demo-2026"

# How many of the 200 work mainly in each area (sums to 200).
AREA_WEIGHTS = {
    "employment": 26, "tenancy": 24, "family": 20, "social": 14, "traffic": 12, "consumer": 14, "migration": 16,
    "criminal": 10, "inheritance": 10, "medical": 6, "insurance": 6, "administrative": 8, "tax": 6, "banking": 6,
    "it": 6, "copyright": 5, "construction": 6, "insolvency": 5,
}

# Areas that often go together (a second area for about a quarter of the lawyers).
RELATED = {
    "employment": ["social", "insolvency"], "tenancy": ["construction", "consumer"], "family": ["inheritance", "migration"],
    "social": ["employment", "medical"], "traffic": ["insurance", "criminal"], "consumer": ["banking", "it"],
    "migration": ["administrative", "family"], "criminal": ["traffic"], "inheritance": ["family", "tax"],
    "medical": ["insurance", "social"], "insurance": ["traffic", "medical"], "administrative": ["construction", "migration"],
    "tax": ["inheritance", "banking"], "banking": ["consumer", "insolvency"],
    "it": ["copyright", "consumer"], "copyright": ["it"], "construction": ["tenancy", "administrative"],
    "insolvency": ["banking", "employment"],
}

# city, bar chamber, weight, districts
CITIES = [
    ("Berlin", "Berlin", 38, ["Mitte", "Neukölln", "Kreuzberg", "Charlottenburg", "Pankow", "Friedrichshain", "Schöneberg", "Steglitz",
                              "Wedding", "Moabit", "Lichtenberg", "Spandau", "Prenzlauer Berg", "Tempelhof"]),
    ("Hamburg", "Hamburg", 12, ["Altona", "Eimsbüttel", "Winterhude"]),
    ("München", "München", 12, ["Schwabing", "Maxvorstadt", "Sendling"]),
    ("Köln", "Köln", 9, ["Ehrenfeld", "Innenstadt", "Lindenthal"]),
    ("Frankfurt am Main", "Frankfurt", 8, ["Westend", "Bockenheim", "Sachsenhausen"]),
    ("Stuttgart", "Stuttgart", 5, ["Mitte", "West"]),
    ("Düsseldorf", "Düsseldorf", 5, ["Pempelfort", "Bilk"]),
    ("Leipzig", "Sachsen", 4, ["Südvorstadt", "Plagwitz"]),
    ("Dresden", "Sachsen", 3, ["Neustadt"]),
    ("Hannover", "Celle", 3, ["List", "Linden"]),
    ("Potsdam", "Brandenburg", 3, [""]),
    ("Nürnberg", "Nürnberg", 3, ["Altstadt"]),
]

FIRST = ["Anna", "Lena", "Sophie", "Julia", "Laura", "Katharina", "Marie", "Johanna", "Clara", "Hannah", "Nina", "Sarah", "Eva", "Miriam",
         "Leonie", "Paula", "Franziska", "Carolin", "Melanie", "Sabine", "Birgit", "Petra", "Ines", "Tanja", "Aylin", "Elif", "Selin",
         "Zeynep", "Leyla", "Yasmin", "Amira", "Nadia", "Olga", "Irina", "Oksana", "Agnieszka", "Magdalena", "Priya", "Ananya", "Meera",
         "Lucía", "Camille", "Isabelle", "Maria", "Elena", "Tobias", "Jan", "Lukas", "Felix", "Paul", "Max", "Jonas", "Leon", "Finn",
         "Niklas", "Moritz", "Stefan", "Michael", "Thomas", "Andreas", "Markus", "Christian", "Daniel", "Sebastian", "Florian", "Matthias",
         "Jürgen", "Klaus", "Ralf", "Deniz", "Emre", "Murat", "Can", "Burak", "Kemal", "Omar", "Karim", "Samir", "Tarek", "Dmitri",
         "Andrei", "Pavel", "Tomasz", "Piotr", "Marek", "Arjun", "Rahul", "Vikram", "Karan", "Pablo", "Luca", "Julien", "Antoine"]
LAST = ["Müller", "Schneider", "Fischer", "Weber", "Meyer", "Wagner", "Becker", "Schulz", "Hoffmann", "Koch", "Richter", "Klein", "Wolf",
        "Schröder", "Neumann", "Schwarz", "Zimmermann", "Braun", "Krüger", "Hofmann", "Hartmann", "Lange", "Schmitt", "Werner", "Krause",
        "Meier", "Lehmann", "Schmid", "Schulze", "Maier", "Köhler", "Herrmann", "König", "Walter", "Mayer", "Huber", "Kaiser", "Fuchs",
        "Peters", "Lang", "Scholz", "Möller", "Weiß", "Jung", "Hahn", "Vogel", "Friedrich", "Keller", "Günther", "Frank", "Berger",
        "Winkler", "Roth", "Beck", "Lorenz", "Baumann", "Franke", "Albrecht", "Schuster", "Simon", "Ludwig", "Böhm", "Winter", "Kraus",
        "Martin", "Schumacher", "Krämer", "Vogt", "Stein", "Jäger", "Otto", "Sommer", "Groß", "Seidel", "Heinrich", "Brandt", "Haas",
        "Schreiber", "Graf", "Dietrich", "Ziegler", "Kuhn", "Kühn", "Pohl", "Engel", "Horn", "Busch", "Bergmann", "Thomas", "Voigt",
        "Sauer", "Arnold", "Wolff", "Pfeiffer", "Yilmaz", "Kaya", "Demir", "Çelik", "Şahin", "Arslan", "Aydın", "Öztürk", "Doğan",
        "Kılıç", "Haddad", "Rahimi", "Hosseini", "Nasser", "Khalil", "Petrov", "Ivanova", "Kowalski", "Nowak", "Wiśniewski", "Kowalczyk",
        "Sharma", "Reddy", "Nair", "Iyer", "Rossi", "Moreau", "García", "Costa"]
LAST_PAIR = ["Partner", "& Partner", "& Kollegen", "Rechtsanwälte", "Kanzlei", "Recht", "Legal", "& Söhne"]

LANG_POOL = {"tr": 9, "ar": 7, "ru": 7, "uk": 5, "pl": 6, "fr": 6, "es": 5, "hi": 4, "te": 2}

TITLE_NAME = {code: a.name_de for code, a in AREAS.items()}


def _ascii(text: str) -> str:
    text = text.replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _pick_weighted(rng: random.Random, items, weights):
    return rng.choices(items, weights=weights, k=1)[0]


def build_demo_lawyers(count: int = 200, admin: User | None = None, start: int = 0) -> list[LawyerProfile]:
    """Create `count` invented, verified lawyers (a few not accepting or still pending, so the filters show something)."""
    from billing.models import Subscription

    rng = random.Random(2026)
    today = timezone.localdate()
    pw_hash = make_password(PASSWORD)  # hash once; hashing 200 times would take about a minute

    areas: list[str] = []
    for code, n in AREA_WEIGHTS.items():
        areas += [code] * n
    # Scale to `count` (200 gives exactly the weights above).
    rng.shuffle(areas)
    areas = (areas * (count // len(areas) + 1))[:count]

    existing = set(User.objects.values_list("email", flat=True))
    used_names: set[str] = set()
    created: list[LawyerProfile] = []

    with transaction.atomic():
        for i in range(start, start + count):
            main = areas[i - start]
            for _ in range(50):
                first, last = rng.choice(FIRST), rng.choice(LAST)
                if f"{first} {last}" not in used_names:
                    break
            used_names.add(f"{first} {last}")
            full_name = ("Dr. " if rng.random() < 0.18 else "") + f"{first} {last}"
            email = f"{_ascii(first)}.{_ascii(last)}.{i + 1:03d}.demo@example.com"
            if email in existing:
                continue
            existing.add(email)

            city, chamber, _, districts = rng.choices(CITIES, weights=[c[2] for c in CITIES], k=1)[0]
            district = rng.choice(districts)
            area_list = [main]
            if rng.random() < 0.27:
                second = rng.choice([a for a in RELATED.get(main, []) if a in AREAS and a != main] or [main])
                if second != main:
                    area_list.append(second)
            years = rng.choice([2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 16, 18, 21, 25, 30])
            titles = [main] if years >= 5 and rng.random() < 0.62 else []
            case_types: list[str] = []
            for a in area_list:
                pool = [ct.id for ct in CASE_TYPES.values() if ct.area == a]
                case_types += rng.sample(pool, min(len(pool), rng.randint(1, 4) if a == main else 1))
            langs = ["de"] + (["en"] if rng.random() < 0.72 else [])
            for code in rng.sample(list(LANG_POOL), k=rng.choice([0, 0, 1, 1, 2])):
                if rng.random() < LANG_POOL[code] / 9 + 0.15:
                    langs.append(code)
            langs = list(dict.fromkeys(langs))
            hours = rng.choice([6, 12, 12, 24, 24, 24, 48, 48, 72])
            surname_firm = rng.random()
            firm = f"{last} {rng.choice(LAST_PAIR)}" if surname_firm < 0.55 else \
                f"Kanzlei {last}" if surname_firm < 0.8 else f"{last} & {rng.choice(LAST)}"
            status_roll = rng.random()
            pending = status_roll < 0.02
            accepting = not (0.02 <= status_roll < 0.05)
            area_label = ", ".join(TITLE_NAME[a] for a in area_list)
            bio = (f"Specialist lawyer (Fachanwalt) for {TITLE_NAME[main]} in {city}." if titles else f"Lawyer for {area_label} in {city}.")
            bio += f" About {years} years of experience. Invented demo profile."

            u = User.objects.create_user(email, None, full_name=full_name, role="lawyer", is_demo=True, preferred_language="de")
            User.objects.filter(pk=u.pk).update(password=pw_hash)
            lp = LawyerProfile.objects.create(
                user=u, firm_name=firm, city=city, district=district, bar_chamber=chamber, areas=area_list, specialist_titles=titles,
                case_types=case_types, languages=langs, years_experience=years, weekly_capacity=rng.randint(3, 8), typical_response_hours=hours,
                offers_video=rng.random() < 0.78, accepts_legal_aid=rng.random() < 0.4, accepting_cases=accepting, bio=bio[:790],
                verification="pending" if pending else "verified", verified_at=None if pending else timezone.now(),
                cases_per_year=rng.choice([15, 25, 30, 40, 55, 70, 90]),
            )
            admitted = today.replace(year=today.year - years, month=rng.randint(1, 12), day=1)
            if not pending:
                Verification.objects.create(
                    profile=lp, claimed_name=full_name, claimed_chamber=chamber, claimed_admitted_on=admitted,
                    claimed_address=f"{firm}, {city}", claimed_at=timezone.now(), admitted_on=admitted, chamber=chamber,
                    confirmed_titles=titles, no_restrictions=True, directory_checked_at=timezone.now(), directory_checked_by=admin,
                    directory_note="Demo: invented directory entry", contact_channel="bea", contact_confirmed_at=timezone.now(),
                    valid_until=today + timedelta(days=365),
                )
            plan = _pick_weighted(rng, [None, "pro", "kanzlei"], [80, 15, 5])
            if plan:
                Subscription.objects.create(lawyer=lp, plan=plan, source=Subscription.Source.DEMO,
                                            current_period_end=timezone.now() + timedelta(days=30))
            created.append(lp)
    return created
