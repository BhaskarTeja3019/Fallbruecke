from django.conf import settings
from django.db import models

from legal.catalog import AREAS, CASE_TYPES, LANGUAGES


class LawyerProfile(models.Model):
    class Verification(models.TextChoices):
        PENDING = "pending", "Waiting for verification"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Rejected"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lawyer")
    firm_name = models.CharField(max_length=160)
    city = models.CharField(max_length=80, default="Berlin")
    district = models.CharField(max_length=80, blank=True)
    bar_chamber = models.CharField("Bar association (Rechtsanwaltskammer)", max_length=80, default="Berlin")
    areas = models.JSONField(default=list, help_text="Area codes the lawyer handles")
    specialist_titles = models.JSONField(default=list, help_text="Area codes with a Fachanwalt title")
    case_types = models.JSONField(default=list, help_text="Case type ids with regular experience")
    languages = models.JSONField(default=list)
    years_experience = models.PositiveSmallIntegerField(default=1)
    accepting_cases = models.BooleanField(default=True)
    weekly_capacity = models.PositiveSmallIntegerField(default=5, help_text="New cases per week")
    typical_response_hours = models.PositiveSmallIntegerField(default=24)
    offers_video = models.BooleanField(default=True)
    accepts_legal_aid = models.BooleanField(default=False, help_text="Works with Beratungshilfe / Prozesskostenhilfe")
    bio = models.TextField(blank=True, max_length=800)
    verification = models.CharField(max_length=10, choices=Verification.choices, default=Verification.PENDING)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["user__full_name"]

    def __str__(self):
        return f"{self.user.full_name} ({self.firm_name})"

    cases_per_year = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Self-declared, about how many cases a year in these areas")

    @property
    def plan(self):
        from billing.services import effective

        return effective(self)

    @property
    def plan_label(self):
        return self.plan.label

    @property
    def verification_check(self):
        try:
            return self.vcheck
        except LawyerProfile.vcheck.RelatedObjectDoesNotExist:  # not started yet
            return None

    @property
    def is_verified(self):
        """Verified, and the yearly re-check is not overdue."""
        if self.verification != self.Verification.VERIFIED:
            return False
        v = self.verification_check
        if v and v.valid_until:
            from django.utils import timezone

            return v.valid_until >= timezone.localdate()
        return True

    @property
    def recheck_due(self):
        from datetime import timedelta

        from django.utils import timezone

        v = self.verification_check
        return bool(self.verification == self.Verification.VERIFIED and v and v.valid_until
                    and v.valid_until <= timezone.localdate() + timedelta(days=30))

    @property
    def confirmed_title_codes(self):
        """Specialist titles that were found in the directory. Only these count in matching."""
        v = self.verification_check
        if not (self.is_verified and v):
            return []
        return [c for c in self.specialist_titles if c in (v.confirmed_titles or [])]

    @property
    def admitted_since(self):
        v = self.verification_check
        return v.admitted_on if v and v.directory_ok else None

    @property
    def cases_accepted_here(self) -> int:
        return self.mandates.filter(status__in=["accepted", "closed"]).count()

    @property
    def years_admitted(self):
        from django.utils import timezone

        d = self.admitted_since
        if not d:
            return None
        today = timezone.localdate()
        return today.year - d.year - ((today.month, today.day) < (d.month, d.day))

    @property
    def area_names(self):
        return [AREAS[a].name for a in self.areas if a in AREAS]

    @property
    def specialist_title_names(self):
        return [f"Fachanwalt für {AREAS[a].name_de}" if AREAS[a].specialist_title else AREAS[a].name for a in self.specialist_titles if a in AREAS]

    @property
    def language_names(self):
        return [LANGUAGES.get(code, code) for code in self.languages]

    @property
    def case_type_labels(self):
        return [CASE_TYPES[c].label for c in self.case_types if c in CASE_TYPES]

    def open_requests_this_week(self) -> int:
        from datetime import timedelta

        from django.utils import timezone

        week_ago = timezone.now() - timedelta(days=7)
        return self.mandates.filter(created_at__gte=week_ago).exclude(status="withdrawn").count()

    def free_capacity(self) -> int:
        return max(0, self.weekly_capacity - self.open_requests_this_week())


class Verification(models.Model):
    """How a lawyer was checked. Two checks are required before "Verified":

    1. Directory check: the admin finds the lawyer in the federal lawyer directory (BRAK) and records
       admission date, chamber, specialist titles and that no ban or revocation is shown.
    2. Contact check: a one-time code is sent to a contact taken FROM THE DIRECTORY (beA mailbox, firm email,
       firm phone or firm address), and the lawyer types it in here. This proves the person who signed up
       really is that lawyer, not someone using a real lawyer's name.
    Documents (lawyer ID card, Fachanwalt certificate) are optional extra evidence and are deleted after the decision.
    Verification lasts 12 months; then the directory is checked again.
    """

    class Channel(models.TextChoices):
        BEA = "bea", "beA mailbox listed in the directory"
        EMAIL = "email", "Firm email listed in the directory"
        PHONE = "phone", "Firm phone listed in the directory"
        POST = "post", "Letter to the firm address in the directory"

    profile = models.OneToOneField(LawyerProfile, on_delete=models.CASCADE, related_name="vcheck")
    # What the lawyer says (to help the admin find the entry)
    claimed_chamber = models.CharField("Bar association (Rechtsanwaltskammer)", max_length=80, blank=True)
    claimed_admitted_on = models.DateField("Date of admission", null=True, blank=True)
    claimed_name = models.CharField("Name exactly as in the directory", max_length=160, blank=True)
    claimed_address = models.CharField("Firm address as in the directory", max_length=240, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    # Directory check, by an admin
    directory_checked_at = models.DateTimeField(null=True, blank=True)
    directory_checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    admitted_on = models.DateField(null=True, blank=True)
    chamber = models.CharField(max_length=80, blank=True)
    confirmed_titles = models.JSONField(default=list, blank=True)
    no_restrictions = models.BooleanField(default=False)
    directory_note = models.CharField(max_length=240, blank=True)
    # Contact check
    contact_channel = models.CharField(max_length=10, choices=Channel.choices, blank=True)
    code_hash = models.CharField(max_length=64, blank=True)
    code_sent_at = models.DateTimeField(null=True, blank=True)
    code_attempts = models.PositiveSmallIntegerField(default=0)
    contact_confirmed_at = models.DateTimeField(null=True, blank=True)
    # Decision
    valid_until = models.DateField(null=True, blank=True)
    decision_note = models.CharField(max_length=240, blank=True)

    @property
    def directory_ok(self):
        return bool(self.directory_checked_at and self.admitted_on and self.no_restrictions)

    @property
    def contact_ok(self):
        return bool(self.contact_confirmed_at)

    @property
    def ready(self):
        return self.directory_ok and self.contact_ok

    @property
    def confirmed_title_names(self):
        return [f"Fachanwalt für {AREAS[c].name_de}" for c in self.confirmed_titles if c in AREAS]

    @property
    def code_pending(self):
        return bool(self.code_hash and not self.contact_confirmed_at)


class VerificationDocument(models.Model):
    class Kind(models.TextChoices):
        ID_CARD = "id_card", "Lawyer ID card (Anwaltsausweis)"
        ADMISSION = "admission", "Admission certificate (Zulassungsurkunde)"
        SPECIALIST = "specialist", "Fachanwalt certificate"
        OTHER = "other", "Other proof"

    verification = models.ForeignKey(Verification, on_delete=models.CASCADE, related_name="documents")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    filename = models.CharField(max_length=160)
    content_type = models.CharField(max_length=40)
    data_enc = models.BinaryField()
    sha256 = models.CharField(max_length=64)
    size = models.PositiveIntegerField()
    uploaded_at = models.DateTimeField(auto_now_add=True)
    delete_after = models.DateField(null=True, blank=True)
    check_status = models.CharField(max_length=10, blank=True)  # queued | running | done | failed
    report_enc = models.TextField(blank=True)

    class Meta:
        ordering = ["uploaded_at"]

    @property
    def report(self) -> dict:
        if not self.report_enc:
            return {}
        import json

        from .verification import _fernet

        return json.loads(_fernet().decrypt(self.report_enc.encode()))

    @property
    def checking(self):
        return self.check_status in ("queued", "running")
