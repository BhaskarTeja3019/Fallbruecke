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

    @property
    def is_verified(self):
        return self.verification == self.Verification.VERIFIED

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
