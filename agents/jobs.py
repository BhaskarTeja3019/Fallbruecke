"""
Running agents in the background, so the page stays responsive while a small local model works.

A job runs in a thread (enough for one laptop; a production setup would use a task queue).
Each step is saved as it starts and ends, and the page polls the job to show progress.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from audit.models import record

from .models import AgentJob

log = logging.getLogger("aiadvocate")

PLANS = {
    AgentJob.Kind.CASE_PREP: [
        ("read", "Document reader: reading your letters"),
        ("sort", "Finding the topic"),
        ("write", "Writing the summary"),
        ("check", "Checking facts against documents"),
        ("review", "Safety review: advice, invented facts, links"),
    ],
    AgentJob.Kind.LAWYER_BRIEF: [
        ("collect", "Collecting the confirmed file"),
        ("write", "Writing the brief and open questions"),
        ("draft", "Drafting a first message to the client"),
        ("review", "Checking dates, amounts and citations"),
    ],
}


class TooManyJobs(Exception):
    pass


def active_job(case, kind):
    return case.agent_jobs.filter(kind=kind, status__in=[AgentJob.Status.QUEUED, AgentJob.Status.RUNNING]).first()


def start(case, kind: str, actor) -> AgentJob:
    running = active_job(case, kind)
    if running:
        return running
    hour_ago = timezone.now() - timedelta(hours=1)
    if AgentJob.objects.filter(created_by=actor, created_at__gte=hour_ago).count() >= settings.AI_JOBS_PER_HOUR:
        raise TooManyJobs(f"You can start up to {settings.AI_JOBS_PER_HOUR} AI runs per hour. Please try again later.")
    job = AgentJob.objects.create(
        case=case, kind=kind, created_by=actor,
        steps=[{"key": k, "label": label, "status": "waiting", "ms": None, "note": ""} for k, label in PLANS[kind]],
    )
    record("agent.started", actor, job, case, kind=kind)
    if settings.AGENT_JOBS_SYNC:
        _run(job.pk)
    else:
        threading.Thread(target=_run, args=(job.pk,), daemon=True, name=f"agent-{job.pk}").start()
    return AgentJob.objects.get(pk=job.pk)


def _run(job_id):
    close_old_connections()
    job = AgentJob.objects.select_related("case__owner", "created_by").get(pk=job_id)
    job.status = AgentJob.Status.RUNNING
    job.save(update_fields=["status"])
    started = {}

    def step(key, status, note=""):
        now = time.monotonic()
        for s in job.steps:
            if s["key"] == key:
                s["status"] = status
                if status == "running":
                    started[key] = now
                elif key in started:
                    s["ms"] = int((now - started[key]) * 1000)
                if note:
                    s["note"] = str(note)[:160]
        job.save(update_fields=["steps"])

    try:
        if job.kind == AgentJob.Kind.CASE_PREP:
            from intelligence.analyse import run_analysis

            analysis = run_analysis(job.case, job.created_by, step=step)
            job.analysis = analysis
            job.provider = analysis.provider[:120]
        else:
            from .lawyer_assistant import prepare_brief

            result, provider = prepare_brief(job.case, job.created_by, step=step)
            job.result_enc = job.case.cipher.encrypt_json(result)
            job.provider = provider[:120]
        job.status = AgentJob.Status.DONE
    except Exception as exc:  # noqa: BLE001 - a failed agent must never crash the app
        log.exception("Agent job %s failed", job_id)
        job.status = AgentJob.Status.FAILED
        job.error = f"{type(exc).__name__}: {exc}"[:300]
        for s in job.steps:
            if s["status"] == "running":
                s["status"] = "failed"
    job.finished_at = timezone.now()
    job.save()
    record("agent.finished", job.created_by, job, job.case, kind=job.kind, status=job.status, seconds=job.seconds)
    close_old_connections()
