"""
Notify a person or lawyer: always in the app, and by email unless email=False.

Emails never contain case content (story, names of the other side, documents): only what happened,
the type of case and a link. Everything else is behind sign-in. Emails are sent after the database
transaction commits, so a rolled-back action never sends mail.
"""
from __future__ import annotations

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Notification

log = logging.getLogger("aiadvocate")


def notify(user, kind: str, title: str, body: str = "", url: str = "", email: bool = True) -> Notification:
    note = Notification.objects.create(user=user, kind=kind, title=title[:160], body=body[:500], url=url[:300])
    if email and user.email and user.is_active:
        transaction.on_commit(lambda: _send(note.pk))
    return note


def _send(note_id: int) -> None:
    note = Notification.objects.select_related("user").filter(pk=note_id).first()
    if not note:
        return
    link = f"{settings.SITE_URL}{note.url}" if note.url.startswith("/") else note.url
    text = render_to_string("emails/notification.txt", {"note": note, "user": note.user, "link": link, "site": settings.SITE_URL})
    try:
        send_mail(f"Fallbrücke: {note.title}", text, settings.DEFAULT_FROM_EMAIL, [note.user.email])
    except Exception:  # noqa: BLE001 - a mail server problem must never break the action itself
        log.exception("Email for notification %s could not be sent", note_id)
        return
    Notification.objects.filter(pk=note_id).update(emailed_at=timezone.now())


def unread_count(user) -> int:
    return Notification.objects.filter(user=user, read_at__isnull=True).count()


def mark_all_read(user) -> int:
    return Notification.objects.filter(user=user, read_at__isnull=True).update(read_at=timezone.now())
