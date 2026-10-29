"""
Append-only, hash-chained audit log.

Every write, every case view and every export creates one event. Each event stores the hash of
the previous one, so changing or deleting any past event breaks the chain, which the admin
console verifies. Events never contain case content, only what happened, to what, and by whom.
"""
import hashlib
import json

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone


class AuditEvent(models.Model):
    at = models.DateTimeField(default=timezone.now, db_index=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    actor_label = models.CharField(max_length=160)
    action = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    case_ref = models.CharField(max_length=64, blank=True, db_index=True)
    details = models.JSONField(default=dict, blank=True)
    prev_hash = models.CharField(max_length=64)
    hash = models.CharField(max_length=64, unique=True)

    class Meta:
        ordering = ["-id"]

    def payload(self) -> str:
        return json.dumps(
            {
                "at": self.at.isoformat(),
                "actor": self.actor_label,
                "action": self.action,
                "target": f"{self.target_type}:{self.target_id}",
                "case": self.case_ref,
                "details": self.details,
                "prev": self.prev_hash,
            },
            sort_keys=True,
            ensure_ascii=False,
        )

    def compute_hash(self) -> str:
        return hashlib.sha256(self.payload().encode()).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk:
            raise PermissionError("Audit events cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Audit events cannot be deleted.")


GENESIS = "0" * 64


def record(action: str, actor=None, target=None, case=None, **details) -> AuditEvent:
    with transaction.atomic():
        last = AuditEvent.objects.select_for_update().order_by("-id").first() if _supports_lock() else AuditEvent.objects.order_by("-id").first()
        event = AuditEvent(
            actor=actor if getattr(actor, "pk", None) else None,
            actor_label=_label(actor),
            action=action,
            target_type=target.__class__.__name__.lower() if target is not None else "",
            target_id=str(getattr(target, "pk", "") or ""),
            case_ref=str(getattr(case, "pk", "") or ""),
            details=details,
            prev_hash=last.hash if last else GENESIS,
        )
        event.at = timezone.now()
        event.hash = event.compute_hash()
        models.Model.save(event)  # first and only insert; the override blocks later changes
    return event


def _supports_lock() -> bool:
    from django.db import connection

    return connection.features.has_select_for_update


def _label(actor) -> str:
    if actor is None:
        return "system"
    if isinstance(actor, str):
        return actor
    return f"{getattr(actor, 'role', 'user')}:{getattr(actor, 'email', actor)}"


def verify_chain() -> dict:
    prev = GENESIS
    count = 0
    for event in AuditEvent.objects.order_by("id").iterator():
        count += 1
        if event.prev_hash != prev or event.compute_hash() != event.hash:
            return {"ok": False, "count": count, "broken_at": event.pk}
        prev = event.hash
    return {"ok": True, "count": count, "broken_at": None}
