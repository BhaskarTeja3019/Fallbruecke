from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from cases.access import client_case, lawyer_case
from cases.models import Case, Mandate
from core.decorators import role_required

from . import interviewer, jobs
from .models import AgentJob

client_only = role_required("client")
lawyer_only = role_required("lawyer")

LOCKED = (Case.Status.SHARED, Case.Status.ACTIVE, Case.Status.CLOSED)


def _progress(request, job, done_url):
    if job.status == AgentJob.Status.DONE and request.headers.get("HX-Request"):
        resp = HttpResponse("")
        # A redirect to the same page plus only a #hash would not reload it, so add a query marker.
        path, _, frag = done_url.partition("#")
        path += ("&" if "?" in path else "?") + "done=" + str(job.pk)[:8]
        resp["HX-Redirect"] = path + ("#" + frag if frag else "")
        return resp
    poll_url = request.get_full_path()
    return render(request, "agents/_progress.html", {"job": job, "poll_url": poll_url, "done_url": done_url})


# ---------- Person: case preparation ----------

@client_only
@require_POST
def prepare(request, case_id):
    case = client_case(request.user, case_id)
    if case.status in LOCKED:
        messages.error(request, "This case is already with a lawyer.")
        return redirect("cases:summary", case.pk)
    try:
        job = jobs.start(case, AgentJob.Kind.CASE_PREP, request.user)
    except jobs.TooManyJobs as exc:
        messages.error(request, str(exc))
        return redirect("cases:summary", case.pk)
    url = reverse("agents:case_job", args=[case.pk, job.pk])
    if request.headers.get("HX-Request"):
        return render(request, "agents/_progress.html", {"job": job, "poll_url": url, "done_url": reverse("cases:summary", args=[case.pk])})
    return redirect("cases:summary", case.pk)


@client_only
@require_GET
def case_job(request, case_id, job_id):
    case = client_case(request.user, case_id)
    job = get_object_or_404(AgentJob, pk=job_id, case=case, kind=AgentJob.Kind.CASE_PREP)
    nxt = request.GET.get("next", "")
    done_url = nxt if nxt.startswith(f"/app/cases/{case.pk}/") else reverse("cases:summary", args=[case.pk])
    return _progress(request, job, done_url)


# ---------- Person: intake interview ----------

def _chat_ctx(case):
    return {"case": case, "turns": interviewer.transcript(case), "proposed": interviewer.proposed_turn(case),
            "finished": interviewer.next_question(case) is None, "locked": case.status in LOCKED}


@client_only
@require_GET
def interview(request, case_id):
    case = client_case(request.user, case_id)
    if case.status not in LOCKED:
        interviewer.start(case)  # with no topic yet, the assistant suggests one from the story
    if not case.case_type and not case.interview.filter(question_key=interviewer.TOPIC_KEY).exists():
        messages.info(request, "Please tell your story or choose what this is about first; then the interview can ask the right questions.")
        return redirect("cases:facts", case.pk)
    from cases.views import _ctx

    chat = _chat_ctx(case)
    chat.pop("case")
    return render(request, "agents/interview.html", _ctx(case, "interview", **chat))


@client_only
@require_POST
def interview_answer(request, case_id):
    case = client_case(request.user, case_id)
    if case.status in LOCKED:
        raise Http404
    action = request.POST.get("action", "answer")
    error = None
    if action == "answer":
        interviewer.answer(case, request.POST.get("text", ""))
    elif action in ("yes", "no"):
        error = interviewer.confirm(case, action == "yes", request.POST.get("sensitive_consent") == "yes")
    case.refresh_from_db()
    ctx = _chat_ctx(case)
    ctx["error"] = error
    if request.headers.get("HX-Request"):
        return render(request, "agents/_chat.html", ctx)
    if error:
        messages.error(request, error)
    return redirect("agents:interview", case.pk)


# ---------- Lawyer: brief ----------

def _lawyer_mandate(user, case_id):
    case, mandate = lawyer_case(user, case_id, log_view=False)
    if mandate.in_preview or mandate.status not in (Mandate.Status.REQUESTED, Mandate.Status.ACCEPTED, Mandate.Status.CLOSED):
        raise Http404
    return case, mandate


@lawyer_only
@require_POST
def brief(request, case_id):
    case, _ = _lawyer_mandate(request.user, case_id)
    from billing.services import has_feature

    if not has_feature(request.user, "ai_brief"):
        messages.info(request, "The AI case brief is part of Lawyer Pro. Your plan never changes your ranking.")
        if request.headers.get("HX-Request"):
            resp = HttpResponse(status=204)
            resp["HX-Redirect"] = reverse("billing:plan")
            return resp
        return redirect("billing:plan")
    try:
        job = jobs.start(case, AgentJob.Kind.LAWYER_BRIEF, request.user)
    except jobs.TooManyJobs as exc:
        messages.error(request, str(exc))
        return redirect("lawyers:case", case.pk)
    url = reverse("agents:brief_job", args=[case.pk, job.pk])
    if request.headers.get("HX-Request"):
        return render(request, "agents/_progress.html", {"job": job, "poll_url": url, "done_url": reverse("lawyers:case", args=[case.pk]) + "#brief"})
    return redirect("lawyers:case", case.pk)


@lawyer_only
@require_GET
def brief_job(request, case_id, job_id):
    case, _ = _lawyer_mandate(request.user, case_id)
    job = get_object_or_404(AgentJob, pk=job_id, case=case, kind=AgentJob.Kind.LAWYER_BRIEF, created_by=request.user)
    return _progress(request, job, reverse("lawyers:case", args=[case.pk]) + "#brief")
