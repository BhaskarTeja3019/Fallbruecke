import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.functional import cached_property

from legal.catalog import AREAS, CASE_TYPES, area_of

from .crypto import CaseCipher, new_wrapped_key
from .vault import Vault

NOTICE_VERSION = "2026-10-v2"


class Case(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONFIRMED = "confirmed", "Ready for a lawyer"
        SHARED = "shared", "Waiting for the lawyer"
        ACTIVE = "active", "Lawyer working on it"
        CLOSED = "closed", "Closed"

    class Language(models.TextChoices):
        EN = "en", "English"
        DE = "de", "German"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cases")
    title = models.CharField(max_length=120)
    case_type = models.CharField(max_length=60, blank=True)
    case_type_confirmed = models.BooleanField(default=False)
    language = models.CharField(max_length=2, choices=Language.choices, default=Language.EN)
    city = models.CharField(max_length=80, default="Berlin")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    wrapped_key = models.BinaryField(editable=False)
    story_enc = models.TextField(blank=True)
    facts_enc = models.TextField(blank=True)
    sensitive_consent_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    next_deadline = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.wrapped_key:
            self.wrapped_key = new_wrapped_key()
        super().save(*args, **kwargs)
        if "cipher" in self.__dict__:  # identifiers collected before the case existed
            self.cipher.vault.flush()

    # ---- Encrypted content ----
    @cached_property
    def cipher(self) -> CaseCipher:
        if not self.wrapped_key:
            self.wrapped_key = new_wrapped_key()
        return CaseCipher(self.wrapped_key, vault=Vault(self))

    @property
    def story(self) -> str:
        return self.cipher.decrypt_text(self.story_enc)

    @story.setter
    def story(self, value: str):
        self.story_enc = self.cipher.encrypt_text(value or "")

    @property
    def facts(self) -> dict:
        return self.cipher.decrypt_json(self.facts_enc, {}) or {}

    @facts.setter
    def facts(self, value: dict):
        self.facts_enc = self.cipher.encrypt_json(value or {})

    # ---- Labels ----
    @property
    def case_type_label(self):
        ct = CASE_TYPES.get(self.case_type)
        return ct.label if ct else "Not classified yet"

    @property
    def topic(self):
        """Plain-language description shown to the person (the legal type is for the lawyer)."""
        from legal.topics import topic_for

        return topic_for(self.case_type)

    @property
    def area_topic(self):
        from legal.topics import area_topic_for

        return area_topic_for(self.case_type)

    @property
    def area(self):
        return area_of(self.case_type)

    @property
    def area_name(self):
        a = self.area
        return a.name if a else "Area not known yet"

    @property
    def is_supported_area(self):
        a = self.area
        return bool(a and a.supported)

    @property
    def is_urgent_type(self):
        ct = CASE_TYPES.get(self.case_type)
        return bool(ct and ct.urgent)

    def deadlines(self, today=None):
        from legal.deadlines import compute_deadlines

        return compute_deadlines(self.case_type, self.facts, today)

    def latest_analysis(self):
        return self.analyses.order_by("-created_at").first()

    def open_mandate(self):
        """The accepted mandate, or else the newest open request."""
        qs = self.mandates.select_related("lawyer__user")
        return qs.filter(status=Mandate.Status.ACCEPTED).first() or qs.filter(status=Mandate.Status.REQUESTED).first()

    def open_requests(self):
        return self.mandates.filter(status=Mandate.Status.REQUESTED).select_related("lawyer__user")

    def has_sensitive_facts(self) -> bool:
        from legal.questions import questions_for

        facts = self.facts
        for q in questions_for(self.case_type):
            if q.sensitive and facts.get(q.key) not in (None, "", "none", "unsure"):
                return True
        return False


class Evidence(models.Model):
    class DocType(models.TextChoices):
        LETTER = "letter", "Letter or notice"
        CONTRACT = "contract", "Contract"
        PAYSLIP = "payslip", "Payslip or payment proof"
        COURT = "court", "Court document"
        AUTHORITY = "authority", "Letter from an authority"
        MESSAGE = "message", "Email, chat or message"
        PHOTO = "photo", "Photo"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="evidence")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    doc_type = models.CharField(max_length=12, choices=DocType.choices, default=DocType.LETTER)
    original_name = models.CharField(max_length=200)
    stored_name = models.CharField(max_length=80, unique=True)
    content_type = models.CharField(max_length=60)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    client_sha256 = models.CharField(max_length=64, blank=True)
    text_enc = models.TextField(blank=True)
    extracted_enc = models.TextField(blank=True)
    extraction_note = models.CharField(max_length=200, blank=True)
    uploaded_at = models.DateTimeField(default=timezone.now)
    ledger_prev = models.CharField(max_length=64)
    ledger_hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["uploaded_at"]

    @property
    def text(self) -> str:
        return self.case.cipher.decrypt_text(self.text_enc)

    @property
    def extracted(self) -> dict:
        return self.case.cipher.decrypt_json(self.extracted_enc, {}) or {}

    @property
    def size_label(self):
        if self.size < 1024:
            return f"{self.size} B"
        if self.size < 1024 * 1024:
            return f"{self.size / 1024:.0f} KB"
        return f"{self.size / 1024 / 1024:.1f} MB"


class Analysis(models.Model):
    """One run of 'organise my case': classification, document facts, cross-check and summary."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Waiting for your check"
        CONFIRMED = "confirmed", "Confirmed by you"
        SUPERSEDED = "superseded", "Replaced by a newer version"

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="analyses")
    created_at = models.DateTimeField(default=timezone.now)
    provider = models.CharField(max_length=120)
    top_case_type = models.CharField(max_length=60, blank=True)
    confidence = models.FloatField(default=0)
    blocked_count = models.PositiveSmallIntegerField(default=0)
    conflict_count = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    needs_review = models.BooleanField(default=False)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    result_enc = models.TextField()

    class Meta:
        ordering = ["-created_at"]

    @property
    def result(self) -> dict:
        return self.case.cipher.decrypt_json(self.result_enc, {}) or {}


class Mandate(models.Model):
    """A request from a person to one lawyer, with the consent that allows sharing."""

    class Status(models.TextChoices):
        REQUESTED = "requested", "Waiting for the lawyer"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"
        CLOSED = "closed", "Closed"
        TAKEN = "taken", "Taken by another lawyer"
        EXPIRED = "expired", "No answer in time"

    SCOPES = [
        ("summary", "Case summary, answers and deadlines"),
        ("documents", "Uploaded documents"),
        ("messages", "Messages with the lawyer"),
    ]

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="mandates")
    lawyer = models.ForeignKey("lawyers.LawyerProfile", on_delete=models.CASCADE, related_name="mandates")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    scope = models.JSONField(default=list)
    consent_at = models.DateTimeField()
    match_score = models.PositiveSmallIntegerField(default=0)
    match_reasons = models.JSONField(default=list)
    lawyer_case_type = models.CharField(max_length=60, blank=True)
    conflict_checked_at = models.DateTimeField(null=True, blank=True, help_text="Lawyer confirmed no conflict of interest after the preview")
    decline_reason = models.CharField(max_length=200, blank=True)
    decline_code = models.CharField(max_length=20, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, help_text="The lawyer must answer by then")
    reminders_sent = models.PositiveSmallIntegerField(default=0)
    last_reminder_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_open(self):
        return self.status in (self.Status.REQUESTED, self.Status.ACCEPTED)

    @property
    def in_preview(self) -> bool:
        """A new request the lawyer has not yet cleared for conflicts: only a short preview is visible."""
        return self.status == self.Status.REQUESTED and self.conflict_checked_at is None

    def allows(self, scope: str) -> bool:
        return self.is_open and not self.in_preview and scope in (self.scope or [])

    @property
    def hours_left(self) -> int | None:
        if self.status != self.Status.REQUESTED or not self.expires_at:
            return None
        return max(0, int((self.expires_at - timezone.now()).total_seconds() // 3600))

    @property
    def notice(self):
        """The lawyer's 'new case request' notification for this case (in-app), with emailed_at once the email went out."""
        from notifications.models import Notification

        return (Notification.objects.filter(user_id=self.lawyer.user_id, kind="request.new", url__contains=str(self.case_id))
                .order_by("-created_at").first())


class Proposal(models.Model):
    """A lawyer who was too late (another lawyer accepted first) tells the person they are still interested."""

    mandate = models.OneToOneField(Mandate, on_delete=models.CASCADE, related_name="proposal")
    body_enc = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def body(self) -> str:
        return self.mandate.case.cipher.decrypt_text(self.body_enc)


class Message(models.Model):
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    body_enc = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at"]

    @property
    def body(self) -> str:
        return self.case.cipher.decrypt_text(self.body_enc)


class Consent(models.Model):
    class Kind(models.TextChoices):
        PRIVACY_NOTICE = "privacy_notice", "Privacy notice acknowledged"
        SPECIAL_CATEGORY = "special_category", "Sensitive details (GDPR Art. 9)"
        SHARE_WITH_LAWYER = "share_with_lawyer", "Sharing with a lawyer"
        AI_PROCESSING = "ai_processing", "AI organising my case"
        LAWYER_LISTING = "lawyer_listing", "Lawyer agreed to be listed"
        BROWSER_SPEECH = "browser_speech", "Speech recognition by my browser's provider"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="consents")
    case = models.ForeignKey(Case, null=True, blank=True, on_delete=models.CASCADE, related_name="consents")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    version = models.CharField(max_length=20, default=NOTICE_VERSION)
    details = models.JSONField(default=dict, blank=True)
    given_at = models.DateTimeField(default=timezone.now)
    withdrawn_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-given_at"]


class DataRequest(models.Model):
    class Kind(models.TextChoices):
        ACCESS = "access", "Copy of my data (Art. 15)"
        RECTIFICATION = "rectification", "Correct my data (Art. 16)"
        ERASURE = "erasure", "Delete my account (Art. 17)"
        OBJECTION = "objection", "Object to processing (Art. 21)"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        DONE = "done", "Completed"
        REJECTED = "rejected", "Rejected"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="data_requests")
    user_email = models.EmailField()
    kind = models.CharField(max_length=15, choices=Kind.choices)
    note = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def due_date(self):
        from legal.deadlines import add_months

        return add_months(self.created_at.date(), 1)


__all__ = ["Case", "Evidence", "Analysis", "Mandate", "Message", "Consent", "DataRequest", "AREAS"]


class VaultEntry(models.Model):
    """One personal identifier of a case (name, email, phone, IBAN, address), encrypted with the vault key."""

    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="vault_entries")
    token = models.CharField(max_length=40)
    kind = models.CharField(max_length=10)
    value_enc = models.BinaryField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["case", "token"], name="unique_vault_token_per_case")]
