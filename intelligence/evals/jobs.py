"""Starts an accuracy run in the background (or inline in tests and the management command)."""
from __future__ import annotations

import logging
import threading

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from audit.models import record

log = logging.getLogger("aiadvocate")


def start(actor, use_ai: bool, sync: bool | None = None):
    from agents.models import EvalRun

    running = EvalRun.objects.filter(status=EvalRun.Status.RUNNING).first()
    if running:
        return running
    run = EvalRun.objects.create(use_ai=use_ai, created_by=actor if getattr(actor, "pk", None) else None, progress="Starting")
    record("ai.accuracy_run_started", actor, run, use_ai=use_ai)
    if settings.AGENT_JOBS_SYNC if sync is None else sync:
        execute(run.pk)
    else:
        threading.Thread(target=execute, args=(run.pk,), daemon=True, name=f"eval-{run.pk}").start()
    return EvalRun.objects.get(pk=run.pk)


def execute(run_id):
    from agents.models import EvalRun

    from .runner import run as run_eval

    close_old_connections()
    run = EvalRun.objects.get(pk=run_id)

    def progress(text):
        EvalRun.objects.filter(pk=run.pk).update(progress=text[:160])

    try:
        result = run_eval(use_ai=run.use_ai, progress=progress)
        run.summary, run.items, run.status, run.progress = result["summary"], result["items"], EvalRun.Status.DONE, "Done"
    except Exception as exc:  # noqa: BLE001 - a failed run must never crash the app
        log.exception("Accuracy run %s failed", run_id)
        run.status, run.error = EvalRun.Status.FAILED, f"{type(exc).__name__}: {exc}"[:300]
    run.finished_at = timezone.now()
    run.save()
    return run
