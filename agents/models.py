"""
Records of agent work.

AgentJob: one run of an agent pipeline (case preparation, lawyer brief). Its steps are shown live
in the interface. Metadata only in plain columns; any content result is encrypted with the case key.

InterviewTurn: one message in the intake interview. Text is encrypted with the case key.
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AgentJob(models.Model):
    class Kind(models.TextChoices):
        CASE_PREP = "case_prep", "Organise the case"
        LAWYER_BRIEF = "lawyer_brief", "Lawyer brief"

    class Status(models.TextChoices):
        QUEUED = "queued", "Waiting"
        RUNNING = "running", "Working"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="agent_jobs")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    steps = models.JSONField(default=list)  # [{key, label, status, ms, note}]
    provider = models.CharField(max_length=120, blank=True)
    error = models.CharField(max_length=300, blank=True)
    result_enc = models.TextField(blank=True)
    analysis = models.ForeignKey("cases.Analysis", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_active(self):
        return self.status in (self.Status.QUEUED, self.Status.RUNNING)

    @property
    def result(self) -> dict:
        return self.case.cipher.decrypt_json(self.result_enc, {}) or {}

    @property
    def seconds(self):
        end = self.finished_at or timezone.now()
        return int((end - self.created_at).total_seconds())


class InterviewTurn(models.Model):
    class Role(models.TextChoices):
        ASSISTANT = "assistant", "Assistant"
        PERSON = "person", "Person"

    class State(models.TextChoices):
        ASKED = "asked", "Asked"
        PROPOSED = "proposed", "Waiting for confirmation"
        SAVED = "saved", "Saved"
        SKIPPED = "skipped", "Skipped"
        INFO = "info", "Information"

    case = models.ForeignKey("cases.Case", on_delete=models.CASCADE, related_name="interview")
    role = models.CharField(max_length=10, choices=Role.choices)
    question_key = models.CharField(max_length=60, blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.INFO)
    text_enc = models.TextField()
    value_enc = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "id"]

    @property
    def text(self) -> str:
        return self.case.cipher.decrypt_text(self.text_enc)

    @property
    def value(self):
        return self.case.cipher.decrypt_json(self.value_enc, None) if self.value_enc else None


class EvalRun(models.Model):
    """One run of the AI accuracy test set (invented data only, so nothing here is encrypted)."""

    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        DONE = "done", "Done"
        FAILED = "failed", "Failed"

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    use_ai = models.BooleanField(default=False)
    progress = models.CharField(max_length=160, blank=True)
    summary = models.JSONField(default=dict)
    items = models.JSONField(default=list)
    error = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_active(self):
        return self.status == self.Status.RUNNING
