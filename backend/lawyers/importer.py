"""Import lawyers from a CSV file, only lawyers who agreed to be listed.

Every imported lawyer starts as "Waiting for verification" and gets a one-time link to set a password.
Nothing is overwritten: a row whose email already exists is skipped.
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import date

from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from accounts.models import User
from audit.models import record
from legal.catalog import AREAS, LANGUAGES

from .models import LawyerProfile

MAX_BYTES = 1024 * 1024
MAX_ROWS = 500

COLUMNS = [
    ("full_name", True, "Dr. Miriam Kessler"),
    ("email", True, "kessler@kanzlei-example.de"),
    ("firm_name", True, "Kanzlei Kessler"),
    ("city", False, "Berlin"),
    ("district", False, "Mitte"),
    ("bar_chamber", False, "Berlin"),
    ("areas", True, "employment|tenancy"),
    ("specialist_titles", False, "employment"),
    ("languages", True, "de|en"),
    ("years_experience", False, "12"),
    ("weekly_capacity", False, "5"),
    ("typical_response_hours", False, "24"),
    ("accepts_legal_aid", False, "yes"),
    ("offers_video", False, "yes"),
    ("bio", False, "Advises employees on dismissals and severance."),
    ("consent_date", True, "2026-11-05"),
    ("consent_source", False, "Pilot sign-up form"),
]
REQUIRED = [c for c, req, _ in COLUMNS if req]
YES, NO = {"yes", "y", "ja", "true", "1", "x"}, {"no", "n", "nein", "false", "0", ""}


def template_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([c for c, _, _ in COLUMNS])
    w.writerow([ex for _, _, ex in COLUMNS])
    return out.getvalue()


@dataclass
class Row:
    line: int
    data: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)
    status: str = "ok"  # ok | error | exists | created
    invite_url: str = ""

    @property
    def name(self):
        return self.data.get("full_name") or "(no name)"


def _list(value: str) -> list[str]:
    return [p.strip() for p in value.replace(",", "|").split("|") if p.strip()]


def _area_code(token: str) -> str | None:
    t = token.lower().strip()
    for code, a in AREAS.items():
        if t in (code, a.name.lower(), a.name.lower().removesuffix(" law"), a.name_de.lower()):
            return code
    # Short German forms such as "Mietrecht" for "Miet- und Wohnungseigentumsrecht": accept only a single match.
    stem = t.removesuffix("recht")
    if len(stem) >= 4:
        hits = [code for code, a in AREAS.items() if a.name_de.lower().startswith(stem)]
        if len(hits) == 1:
            return hits[0]
    return None


def _lang_code(token: str) -> str | None:
    t = token.lower()
    for code, name in LANGUAGES.items():
        if t in (code, name.lower()):
            return code
    return None


def _int(value, lo, hi, default, name, errors):
    if not value:
        return default
    try:
        n = int(value)
    except ValueError:
        errors.append(f"{name} must be a whole number")
        return default
    if not lo <= n <= hi:
        errors.append(f"{name} must be between {lo} and {hi}")
    return n


def _bool(value, name, errors, default=False):
    v = (value or "").strip().lower()
    if not v:
        return default
    if v in YES:
        return True
    if v in NO:
        return False
    errors.append(f"{name} must be yes or no")
    return default


def _clean(raw: dict, line: int) -> Row:
    r = Row(line=line)
    get = lambda k: (raw.get(k) or "").strip()  # noqa: E731
    e = r.errors
    for col in REQUIRED:
        if not get(col):
            e.append(f"{col} is missing")
    email = get("email").lower()
    if email:
        try:
            validate_email(email)
        except ValidationError:
            e.append("email is not valid")
    areas, titles, langs = [], [], []
    for tok in _list(get("areas")):
        code = _area_code(tok)
        (areas.append(code) if code else e.append(f"unknown area '{tok}'"))
    for tok in _list(get("specialist_titles")):
        code = _area_code(tok)
        if not code:
            e.append(f"unknown specialist title '{tok}'")
        elif not AREAS[code].specialist_title:
            e.append(f"there is no Fachanwalt title for '{tok}'")
        elif code not in areas:
            e.append(f"specialist title '{tok}' must also be in areas")
        else:
            titles.append(code)
    for tok in _list(get("languages")):
        code = _lang_code(tok)
        (langs.append(code) if code else e.append(f"unknown language '{tok}'"))
    consent = None
    if get("consent_date"):
        try:
            consent = date.fromisoformat(get("consent_date"))
            if consent > date.today():
                e.append("consent_date is in the future")
        except ValueError:
            e.append("consent_date must look like 2026-11-05")
    bio = get("bio")
    if len(bio) > 800:
        e.append("bio is longer than 800 characters")
    for col, limit in (("full_name", 120), ("firm_name", 160), ("city", 80), ("district", 80), ("bar_chamber", 80), ("consent_source", 120)):
        if len(get(col)) > limit:
            e.append(f"{col} is longer than {limit} characters")
    r.data = {
        "full_name": get("full_name"), "email": email, "firm_name": get("firm_name"),
        "city": get("city") or "Berlin", "district": get("district"), "bar_chamber": get("bar_chamber") or "Berlin",
        "areas": list(dict.fromkeys(areas)), "specialist_titles": list(dict.fromkeys(titles)), "languages": list(dict.fromkeys(langs)),
        "years_experience": _int(get("years_experience"), 0, 60, 1, "years_experience", e),
        "weekly_capacity": _int(get("weekly_capacity"), 0, 50, 5, "weekly_capacity", e),
        "typical_response_hours": _int(get("typical_response_hours"), 1, 168, 24, "typical_response_hours", e),
        "accepts_legal_aid": _bool(get("accepts_legal_aid"), "accepts_legal_aid", e),
        "offers_video": _bool(get("offers_video"), "offers_video", e, default=True),
        "bio": bio, "consent_date": consent.isoformat() if consent else "", "consent_source": get("consent_source"),
    }
    if e:
        r.status = "error"
    elif User.objects.filter(email=email).exists():
        r.status = "exists"
    return r


def parse(content: bytes) -> tuple[list[Row], str]:
    """Return the checked rows, or an error message for the whole file."""
    if len(content) > MAX_BYTES:
        return [], "The file is larger than 1 MB."
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("cp1252")  # Excel on Windows without UTF-8
        except UnicodeDecodeError:
            return [], "Could not read the file. Save it as CSV UTF-8."
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in headers]
    if missing:
        return [], "Missing columns: " + ", ".join(missing) + ". Download the template and keep its first row."
    reader.fieldnames = headers
    rows, seen = [], set()
    for i, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for k, v in raw.items() if k):
            continue
        if len(rows) >= MAX_ROWS:
            return [], f"More than {MAX_ROWS} lawyers. Split the file."
        r = _clean(raw, i)
        if r.data["email"] and r.data["email"] in seen and r.status != "error":
            r.status, r.errors = "error", ["this email appears twice in the file"]
        seen.add(r.data["email"])
        rows.append(r)
    if not rows:
        return [], "The file has no lawyers in it."
    return rows, ""


def invite_url(request, user) -> str:
    path = reverse("accounts:set_password", args=[urlsafe_base64_encode(force_bytes(user.pk)), default_token_generator.make_token(user)])
    return request.build_absolute_uri(path) if request else path


@transaction.atomic
def create(rows: list[Row], actor, request=None) -> list[Row]:
    from cases.models import Consent

    for r in rows:
        if r.status != "ok":
            continue
        d = r.data
        user = User.objects.create_user(d["email"], None, full_name=d["full_name"], role=User.Role.LAWYER)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        lp = LawyerProfile.objects.create(
            user=user, firm_name=d["firm_name"], city=d["city"], district=d["district"], bar_chamber=d["bar_chamber"],
            areas=d["areas"], specialist_titles=d["specialist_titles"], languages=d["languages"],
            years_experience=d["years_experience"], weekly_capacity=d["weekly_capacity"],
            typical_response_hours=d["typical_response_hours"], accepts_legal_aid=d["accepts_legal_aid"],
            offers_video=d["offers_video"], bio=d["bio"], verification=LawyerProfile.Verification.PENDING,
        )
        Consent.objects.create(user=user, kind=Consent.Kind.LAWYER_LISTING,
                               details={"agreed_on": d["consent_date"], "source": d["consent_source"], "imported_by": actor.email})
        record("lawyer.imported", actor, lp, agreed_on=d["consent_date"], source=d["consent_source"])
        r.status, r.invite_url = "created", invite_url(request, user)
    return rows
