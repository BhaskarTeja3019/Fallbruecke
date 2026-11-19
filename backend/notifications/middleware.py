"""
Runs the follow-up sweep (reminders, expiry) by itself, at most every FOLLOWUP_TICK_SECONDS, in a background
thread, so it works on a laptop without a scheduler. On a server you can switch it off (FOLLOWUPS_AUTORUN=false)
and run `python manage.py send_followups` every 15 minutes instead.
"""
import logging
import threading
import time

from django.conf import settings
from django.db import close_old_connections

log = logging.getLogger("aiadvocate")
_lock = threading.Lock()
_last = 0.0


def _run():
    close_old_connections()
    try:
        from cases.followups import sweep

        sweep()
    except Exception:  # noqa: BLE001 - never break a page because of a reminder
        log.exception("Follow-up sweep failed")
    finally:
        close_old_connections()


class FollowupTickMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        global _last
        if settings.FOLLOWUPS_AUTORUN and time.monotonic() - _last > settings.FOLLOWUP_TICK_SECONDS and _lock.acquire(blocking=False):
            try:
                _last = time.monotonic()
                threading.Thread(target=_run, daemon=True, name="followups").start()
            finally:
                _lock.release()
        return self.get_response(request)
