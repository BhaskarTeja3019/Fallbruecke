"""
Follow-ups for case requests to lawyers.

  * A person can ask up to MAX_PARALLEL_REQUESTS lawyers at the same time.
  * Each lawyer must answer within REQUEST_RESPONSE_HOURS. Reminders go out after REMINDER_AFTER_HOURS
    (by email and in the app). Without an answer the request expires and the person is told.
  * A decline needs a reason the person can see.
  * The first lawyer to accept gets the case. The other requests become "taken": those lawyers are told
    (email + app) and lose access, but may send the person a short proposal saying they are still interested.

`sweep()` sends due reminders and expires old requests. It runs by itself every few minutes while the app
is in use (notifications.middleware) and can also be run with `python manage.py send_followups`.
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from audit.models import record
from notifications.services import notify

from .models import Case, Mandate, Proposal

DECLINE_REASONS = [
    ("capacity", "No capacity at the moment"),
    ("specialisation", "Outside my specialisation"),
    ("conflict", "Conflict of interest"),
    ("deadline", "I cannot meet the deadline in time"),
    ("other", "Other reason (please explain)"),
]
DECLINE_LABELS = dict(DECLINE_REASONS)
MIN_OTHER_REASON = 15
PROPOSAL_MIN, PROPOSAL_MAX = 30, 1500


def _case_label(case: Case) -> str:
    return f"{case.case_type_label} ({case.area_name})" if case.case_type else "a new case"


def _lawyer_url(case: Case) -> str:
    return reverse("lawyers:case", args=[case.pk])


def _person_url(case: Case) -> str:
    return reverse("cases:lawyers", args=[case.pk])


def legal_deadline(case: Case):
    """The nearest legal deadline the lawyer acts on (from rules, never AI), or None."""
    from legal.deadlines import next_legal_deadline

    try:
        return next_legal_deadline([d for d in case.deadlines() if d.key != "jobseeker_registration"])
    except Exception:  # noqa: BLE001 - a case without enough facts has no deadline yet
        return None


def is_urgent(case: Case) -> bool:
    d = legal_deadline(case)
    return bool(d and d.days_left <= settings.URGENT_DEADLINE_DAYS)


def answer_by(created_at=None, case: Case | None = None):
    hours = settings.URGENT_RESPONSE_HOURS if case is not None and is_urgent(case) else settings.REQUEST_RESPONSE_HOURS
    return (created_at or timezone.now()) + timedelta(hours=hours)


def _is_urgent_request(mandate: Mandate) -> bool:
    expires = mandate.expires_at or answer_by(mandate.created_at)
    return expires - mandate.created_at <= timedelta(hours=settings.URGENT_RESPONSE_HOURS)


def _deadline_line(case: Case) -> str:
    d = legal_deadline(case)
    if not d:
        return ""
    return f"Legal deadline in {d.days_left} day(s), calculated from legal rules. "


# ---------- events ----------

def on_requested(mandate: Mandate) -> None:
    case = mandate.case
    urgent = _is_urgent_request(mandate)
    notify(mandate.lawyer.user, "request.new", f"{'URGENT: ' if urgent else ''}New case request: {_case_label(case)}",
           f"{_deadline_line(case)}Please accept or decline by {timezone.localtime(mandate.expires_at):%d %b %Y, %H:%M}. "
           f"The person may ask up to {settings.MAX_PARALLEL_REQUESTS} lawyers; the first to accept gets the case. "
           "The case file is already prepared: facts, documents, deadlines and open questions.",
           _lawyer_url(case))


def on_accepted(mandate: Mandate, others: list[Mandate]) -> None:
    case = mandate.case
    notify(case.owner, "request.accepted", f"{mandate.lawyer.user.full_name} accepted your case",
           "You can now write to your lawyer in Fallbrücke. Your other requests were closed.", reverse("cases:messages", args=[case.pk]))
    for other in others:
        notify(other.lawyer.user, "request.taken", f"Case no longer available: {_case_label(case)}",
               "Another lawyer accepted this case first, so you no longer have access. "
               "If you are still interested, you can send the person a short proposal from your inbox.",
               reverse("lawyers:interest", args=[other.pk]))


def on_declined(mandate: Mandate) -> None:
    case = mandate.case
    left = case.open_requests().count()
    notify(case.owner, "request.declined", f"{mandate.lawyer.user.full_name} cannot take your case",
           f"Reason: {mandate.decline_reason}. " + (f"{left} other request(s) are still open." if left else "You can choose another lawyer now."),
           _person_url(case))


def on_withdrawn(mandate: Mandate) -> None:
    notify(mandate.lawyer.user, "request.withdrawn", f"Request withdrawn: {_case_label(mandate.case)}",
           "The person withdrew this request. You no longer have access to the case.", reverse("lawyers:inbox"))


# ---------- proposals from lawyers who were too late ----------

def submit_proposal(mandate: Mandate, actor, text: str) -> Proposal:
    text = " ".join((text or "").split())
    if mandate.status != Mandate.Status.TAKEN or mandate.lawyer.user_id != actor.pk:
        raise ValueError("You can only send a proposal for a case another lawyer accepted.")
    if hasattr(mandate, "proposal"):
        raise ValueError("You already sent a proposal for this case.")
    if not PROPOSAL_MIN <= len(text) <= PROPOSAL_MAX:
        raise ValueError(f"Please write between {PROPOSAL_MIN} and {PROPOSAL_MAX} characters.")
    case = mandate.case
    proposal = Proposal.objects.create(mandate=mandate, body_enc=case.cipher.encrypt_text(text))
    record("mandate.proposal_sent", actor, mandate, case)
    notify(case.owner, "proposal.new", f"{mandate.lawyer.user.full_name} is also interested in your case",
           "They were too late to accept, but sent you a proposal. You can read it and keep it for later.", _person_url(case))
    return proposal


# ---------- reminders and expiry ----------

def sweep(now=None) -> dict:
    """Send due reminders and expire unanswered requests. Safe to run as often as you like."""
    now = now or timezone.now()
    stats = {"reminded": 0, "expired": 0}
    for mandate in Mandate.objects.filter(status=Mandate.Status.REQUESTED).select_related("case__owner", "lawyer__user"):
        expires = mandate.expires_at or answer_by(mandate.created_at)
        if now >= expires:
            _expire(mandate, now)
            stats["expired"] += 1
            continue
        urgent = _is_urgent_request(mandate)
        hours = sorted(settings.URGENT_REMINDER_AFTER_HOURS if urgent else settings.REMINDER_AFTER_HOURS)
        due = sum(1 for h in hours if now >= mandate.created_at + timedelta(hours=h))
        if due > mandate.reminders_sent:
            left = max(1, int((expires - now).total_seconds() // 3600))
            notify(mandate.lawyer.user, "request.reminder",
                   f"{'URGENT ' if urgent else ''}Reminder: please answer a case request ({_case_label(mandate.case)})",
                   f"{_deadline_line(mandate.case)}The person is waiting for your answer. About {left} hour(s) left before the request expires.",
                   _lawyer_url(mandate.case))
            Mandate.objects.filter(pk=mandate.pk).update(reminders_sent=due, last_reminder_at=now)
            record("mandate.reminder_sent", None, mandate, mandate.case, number=due)
            stats["reminded"] += 1
    return stats


def _expire(mandate: Mandate, now) -> None:
    with transaction.atomic():
        updated = Mandate.objects.filter(pk=mandate.pk, status=Mandate.Status.REQUESTED).update(status=Mandate.Status.EXPIRED, decided_at=now)
        if not updated:
            return
        case = Case.objects.select_for_update().get(pk=mandate.case_id)
        if case.status == Case.Status.SHARED and not case.mandates.filter(status__in=[Mandate.Status.REQUESTED, Mandate.Status.ACCEPTED]).exists():
            case.status = Case.Status.CONFIRMED
            case.save(update_fields=["status"])
        record("mandate.expired", None, mandate, case)
        notify(mandate.lawyer.user, "request.expired", f"Request expired: {_case_label(case)}",
               "You did not answer in time, so you no longer have access to this case.", reverse("lawyers:inbox"))
        notify(case.owner, "request.expired_person", f"{mandate.lawyer.user.full_name} did not answer in time",
               "The request has expired. You can choose another lawyer now.", _person_url(case))
