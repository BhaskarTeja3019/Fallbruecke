import json

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from agents import jobs
from agents.models import AgentJob
from audit.models import record
from core.decorators import role_required
from intelligence.analyse import fact_lines
from intelligence.extract import UploadRejected
from lawyers.matching import RANKING_FACTORS, match_lawyers
from lawyers.models import LawyerProfile
from legal.catalog import AREAS, CASE_TYPES
from legal.documents import required_documents
from legal.questions import questions_for
from legal.topics import topic_for

from . import followups, services
from .access import client_case
from .forms import (DataRequestForm, DeleteCaseForm, MessageForm, NewCaseForm, ShareForm, ShareManyForm, StoryForm, UploadForm,
                    answers_form, clean_answers)
from .models import Analysis, Case, Evidence, Mandate

client_only = role_required("client")


def _job_ctx(case: Case):
    """The latest case-preparation run, if it is still working or just finished, for the progress panel."""
    job = case.agent_jobs.filter(kind=AgentJob.Kind.CASE_PREP).first()
    if not job or not job.is_active:
        return None
    return {"job": job, "poll_url": reverse("agents:case_job", args=[case.pk, job.pk])}


def steps_for(case: Case) -> list[dict]:
    facts = case.facts
    mandate = case.open_mandate()
    analysis = case.latest_analysis()
    items = [
        ("Story", bool(case.story), "facts"),
        ("Questions", bool(facts), "facts"),
        ("Documents", case.evidence.exists(), "documents"),
        ("Organise", analysis is not None, "summary"),
        ("Confirm", case.confirmed_at is not None, "summary"),
        ("Choose lawyer", mandate is not None or case.status in ("active", "closed"), "lawyers"),
        ("Lawyer accepted", case.status in ("active", "closed"), "lawyers"),
    ]
    out, current_found = [], False
    for label, done, tab in items:
        current = not done and not current_found
        current_found = current_found or current
        out.append({"label": label, "done": done, "current": current, "tab": tab})
    return out


def _ctx(case: Case, tab: str, **extra) -> dict:
    deadlines = case.deadlines()
    return {
        "case": case,
        "tab": tab,
        "steps": steps_for(case),
        "deadlines": deadlines,
        "mandate": case.open_mandate(),
        "tabs": [("overview", "Overview"), ("facts", "Story & questions"), ("interview", "Chat interview"), ("documents", "Documents"),
                 ("summary", "Summary"), ("lawyers", "Lawyer"), ("messages", "Messages")],
        "job": _job_ctx(case),
        **extra,
    }


# ---------- Dashboard ----------

@client_only
@require_GET
def dashboard(request):
    cases = list(request.user.cases.all())
    rows = []
    for c in cases:
        dls = c.deadlines()
        legal = [d for d in dls if d.kind == "legal" and d.days_left >= 0]
        steps = steps_for(c)
        rows.append({"case": c, "next": min(legal, key=lambda d: d.date) if legal else None, "mandate": c.open_mandate(),
                     "done": sum(1 for s in steps if s["done"]), "total": len(steps), "step": next((s for s in steps if s["current"]), None)})
    return render(request, "cases/dashboard.html", {"rows": rows})


@client_only
@require_http_methods(["GET", "POST"])
def new_case(request):
    form = NewCaseForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        case = services.create_case(request.user, d["title"] or "My case", d["story"], d["language"], d["city"])
        if d.get("document"):
            try:
                services.upload_evidence(case, request.user, d["document"], Evidence.DocType.LETTER, d.get("client_sha256", ""))
            except (UploadRejected, ValueError) as exc:
                messages.warning(request, f"Your case was saved, but the file was not: {exc}")
        try:
            jobs.start(case, AgentJob.Kind.CASE_PREP, request.user)
            messages.success(request, "Case saved. The assistant is reading your letter and finding the topic.")
        except jobs.TooManyJobs as exc:
            messages.warning(request, f"Case saved. {exc}")
        return redirect("cases:facts", case.pk)
    return render(request, "cases/new.html", {"form": form})


# ---------- Case workspace ----------

@client_only
@require_GET
def overview(request, case_id):
    case = client_case(request.user, case_id)
    analysis = case.latest_analysis()
    next_step = next((s for s in steps_for(case) if s["current"]), None)
    return render(request, "cases/overview.html", _ctx(case, "overview", analysis=analysis, next_step=next_step,
                                                        required=required_documents(case.case_type),
                                                        uploaded_types={e.doc_type for e in case.evidence.all()}))


@client_only
@require_http_methods(["GET", "POST"])
def facts(request, case_id):
    case = client_case(request.user, case_id)
    locked = case.status in (Case.Status.SHARED, Case.Status.ACTIVE, Case.Status.CLOSED)
    questions = questions_for(case.case_type)
    story_form = StoryForm(initial={"title": case.title, "story": case.story, "case_type": case.case_type})
    qform = answers_form(questions, initial=case.facts)
    if request.method == "POST":
        if locked:
            messages.error(request, "This case is with a lawyer. Send changes to your lawyer as a message.")
            return redirect("cases:facts", case.pk)
        if request.POST.get("form") == "story":
            story_form = StoryForm(request.POST)
            if story_form.is_valid():
                d = story_form.cleaned_data
                services.update_story_and_type(case, request.user, d["story"], d["case_type"] or "", d["title"])
                messages.success(request, "Saved.")
                return redirect("cases:facts", case.pk)
        elif request.POST.get("form") == "answers":
            qform = answers_form(questions, data=request.POST)
            if qform.is_valid():
                answers = clean_answers(qform, questions)
                if any(q.sensitive and answers.get(q.key) not in (None, "", "none", "unsure") for q in questions) and not case.sensitive_consent_at:
                    if request.POST.get("sensitive_consent") != "yes":
                        messages.error(request, "Please confirm the consent for sensitive details, or choose 'None of these' / 'Not sure'.")
                        return render(request, "cases/facts.html", _ctx(case, "facts", story_form=story_form, qform=qform, questions=questions,
                                                                         locked=locked, need_sensitive=True))
                    services.give_sensitive_consent(case, request.user)
                services.save_answers(case, request.user, answers)
                messages.success(request, "Answers saved. Deadlines are updated.")
                return redirect("cases:facts", case.pk)
    analysis = case.latest_analysis()
    candidates = analysis.result.get("candidates", []) if analysis else []
    return render(request, "cases/facts.html", _ctx(case, "facts", story_form=story_form, qform=qform, questions=questions, locked=locked,
                                                     candidates=candidates, need_sensitive=False,
                                                     sensitive_keys=[q.key for q in questions if q.sensitive]))


@client_only
@require_POST
def choose_type(request, case_id):
    case = client_case(request.user, case_id)
    ct = request.POST.get("case_type", "")
    if ct not in CASE_TYPES or case.status in (Case.Status.SHARED, Case.Status.ACTIVE, Case.Status.CLOSED):
        raise Http404
    services.update_story_and_type(case, request.user, case.story, ct)
    messages.success(request, f"Topic set to: {topic_for(ct)}.")
    return redirect("cases:facts", case.pk)


@client_only
@require_http_methods(["GET", "POST"])
def documents(request, case_id):
    case = client_case(request.user, case_id)
    form = UploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST":
        if case.status == Case.Status.CLOSED:
            raise Http404
        if form.is_valid():
            try:
                ev = services.upload_evidence(case, request.user, form.cleaned_data["document"], form.cleaned_data["doc_type"],
                                              form.cleaned_data.get("client_sha256", ""))
                messages.success(request, f"'{ev.original_name}' is stored, encrypted and fingerprinted.")
                return redirect("cases:documents", case.pk)
            except (UploadRejected, ValueError) as exc:
                form.add_error("document", str(exc))
    ledger = services.verify_ledger(case)
    return render(request, "cases/documents.html", _ctx(case, "documents", form=form, evidence=list(case.evidence.all()), ledger=ledger,
                                                         required=required_documents(case.case_type),
                                                         uploaded_types={e.doc_type for e in case.evidence.all()}))


@client_only
@require_GET
def download(request, case_id, evidence_id):
    case = client_case(request.user, case_id)
    ev = get_object_or_404(Evidence, pk=evidence_id, case=case)
    return _file_response(ev, request.user)


def _file_response(ev: Evidence, actor) -> HttpResponse:
    try:
        data = services.read_evidence_file(ev)
    except (ValueError, FileNotFoundError) as exc:
        raise Http404(str(exc)) from exc
    record("evidence.downloaded", actor, ev, ev.case)
    resp = HttpResponse(data, content_type=ev.content_type)
    resp["Content-Disposition"] = f'attachment; filename="{ev.original_name}"'
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return resp


@client_only
@require_GET
def summary(request, case_id):
    case = client_case(request.user, case_id)
    analysis = case.latest_analysis()
    result = analysis.result if analysis else {}
    return render(request, "cases/summary.html", _ctx(case, "summary", analysis=analysis, result=result,
                                                       answers=fact_lines(case.case_type, case.facts),
                                                       type_choices=_type_choices(result, case)))


def _type_choices(result: dict, case: Case):
    ids = [c["case_type"] for c in result.get("candidates", [])]
    if case.case_type and case.case_type not in ids:
        ids.insert(0, case.case_type)
    return [(i, topic_for(i), AREAS[CASE_TYPES[i].area].name) for i in ids if i in CASE_TYPES]


@client_only
@require_POST
def analyse(request, case_id):
    case = client_case(request.user, case_id)
    if case.status in (Case.Status.SHARED, Case.Status.ACTIVE, Case.Status.CLOSED):
        messages.error(request, "This case is already with a lawyer.")
        return redirect("cases:summary", case.pk)
    try:
        jobs.start(case, AgentJob.Kind.CASE_PREP, request.user)
    except jobs.TooManyJobs as exc:
        messages.error(request, str(exc))
    return redirect("cases:summary", case.pk)


@client_only
@require_POST
def confirm(request, case_id):
    case = client_case(request.user, case_id)
    analysis = get_object_or_404(Analysis, pk=request.POST.get("analysis"), case=case, status=Analysis.Status.DRAFT)
    ct = request.POST.get("case_type", "")
    if ct not in CASE_TYPES:
        messages.error(request, "Please choose what this is about.")
        return redirect("cases:summary", case.pk)
    conflicts = [r for r in analysis.result.get("crosscheck", []) if r["status"] == "conflict"]
    if conflicts and request.POST.get("ack_conflicts") != "yes":
        messages.error(request, "There are conflicts between your answers and the documents. Correct them, or tick the box to confirm you checked them.")
        return redirect("cases:summary", case.pk)
    services.confirm_analysis(case, request.user, analysis, ct)
    messages.success(request, "Confirmed. You can now choose a lawyer.")
    return redirect("cases:lawyers", case.pk)


ALLOWED_DOC_FACTS = {"letter_date", "other_party", "employment_end_date", "tenancy_end_date"}


@client_only
@require_POST
def apply_fact(request, case_id):
    """Take a value found in a document into the answers (the person confirms it with this click)."""
    case = client_case(request.user, case_id)
    analysis = case.latest_analysis()
    key = request.POST.get("key", "")
    if not analysis or key not in ALLOWED_DOC_FACTS or case.status in (Case.Status.SHARED, Case.Status.ACTIVE, Case.Status.CLOSED):
        raise Http404
    doc = analysis.result.get("document_facts", {})
    value = {"letter_date": doc.get("letter_date"), "other_party": doc.get("sender"),
             "employment_end_date": doc.get("end_date"), "tenancy_end_date": doc.get("end_date")}.get(key)
    if not value:
        raise Http404
    services.apply_document_fact(case, request.user, key, value)
    try:
        jobs.start(case, AgentJob.Kind.CASE_PREP, request.user)
        messages.success(request, "Taken from the document. The summary is being updated.")
    except jobs.TooManyJobs:
        messages.success(request, "Taken from the document. Click \"Organise again\" later to update the summary.")
    return redirect("cases:summary", case.pk)


@client_only
@require_GET
def lawyers(request, case_id):
    from django.conf import settings

    from .models import Proposal

    case = client_case(request.user, case_id)
    accepted = case.mandates.filter(status=Mandate.Status.ACCEPTED).select_related("lawyer__user").first()
    waiting = list(case.open_requests())
    past = case.mandates.exclude(status__in=[Mandate.Status.REQUESTED, Mandate.Status.ACCEPTED]).select_related("lawyer__user")
    proposals = list(Proposal.objects.filter(mandate__case=case).select_related("mandate__lawyer__user"))
    Proposal.objects.filter(mandate__case=case, seen_at__isnull=True).update(seen_at=timezone.now())
    ctx = _ctx(case, "lawyers", mandate=accepted, waiting=waiting, past=past, factors=RANKING_FACTORS, proposals=proposals,
               max_parallel=settings.MAX_PARALLEL_REQUESTS, slots_left=max(0, settings.MAX_PARALLEL_REQUESTS - len(waiting)),
               urgent=followups.is_urgent(case))
    if not accepted and case.status in (Case.Status.CONFIRMED, Case.Status.SHARED) and len(waiting) < settings.MAX_PARALLEL_REQUESTS:
        matches, excluded, info = match_lawyers(case, limit=PICK_LIST)
        skip = set(case.mandates.filter(status__in=[Mandate.Status.REQUESTED, Mandate.Status.DECLINED, Mandate.Status.EXPIRED])
                   .values_list("lawyer_id", flat=True))
        ctx.update(can_request=True, matches=[m for m in matches if m.lawyer.pk not in skip], excluded_count=len(excluded), info=info,
                   share_form=ShareForm(), needs_sensitive=case.has_sensitive_facts())
    return render(request, "cases/lawyers.html", ctx)


PICK_LIST = 12  # lawyers shown to choose from; the person may send the case to up to MAX_PARALLEL_REQUESTS (6) of them


@client_only
@require_POST
def request_lawyers(request, case_id):
    """Send the case to several lawyers in one go (up to MAX_PARALLEL_REQUESTS open at once). The first to accept gets it."""
    from django.conf import settings

    case = client_case(request.user, case_id)
    if case.status not in (Case.Status.CONFIRMED, Case.Status.SHARED):
        messages.error(request, "Please confirm your case summary first.")
        return redirect("cases:summary", case.pk)
    form = ShareManyForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect("cases:lawyers", case.pk)
    ids = list(dict.fromkeys(int(x) for x in request.POST.getlist("lawyer") if x.isdigit()))
    slots = max(0, settings.MAX_PARALLEL_REQUESTS - case.open_requests().count())
    if not ids:
        messages.error(request, "Tick at least one lawyer.")
        return redirect("cases:lawyers", case.pk)
    if len(ids) > slots:
        messages.error(request, f"You can ask up to {settings.MAX_PARALLEL_REQUESTS} lawyers at the same time. You can add {slots} more now.")
        return redirect("cases:lawyers", case.pk)
    by_id = {m.lawyer.pk: m for m in match_lawyers(case, limit=50)[0]}  # only lawyers that pass the filters can be chosen
    sent, failed = [], 0
    for pk in ids:
        match = by_id.get(pk)
        if not match:
            failed += 1
            continue
        try:
            services.request_lawyer(case, request.user, match.lawyer, form.cleaned_data["scope"], match.score, match.reasons)
            sent.append(match.lawyer.user.full_name)
        except ValueError as exc:
            messages.error(request, str(exc))
            failed += 1
    if sent:
        messages.success(request, f"Sent to {len(sent)} lawyer{'s' if len(sent) != 1 else ''}: {', '.join(sent)}. We remind them by email. The first lawyer to accept gets your case.")
    if failed and not sent:
        messages.error(request, "These lawyers are not available for your case any more. Please choose others.")
    return redirect("cases:lawyers", case.pk)


@client_only
@require_POST
def request_lawyer(request, case_id):
    case = client_case(request.user, case_id)
    if case.status not in (Case.Status.CONFIRMED, Case.Status.SHARED):
        messages.error(request, "Please confirm your case summary first.")
        return redirect("cases:summary", case.pk)
    form = ShareForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(e for errs in form.errors.values() for e in errs))
        return redirect("cases:lawyers", case.pk)
    matches, _, _ = match_lawyers(case, limit=10)
    match = next((m for m in matches if m.lawyer.pk == form.cleaned_data["lawyer"]), None)
    if not match:  # only lawyers that pass the filters can be chosen
        messages.error(request, "This lawyer is not available for your case any more. Please choose another.")
        return redirect("cases:lawyers", case.pk)
    try:
        m = services.request_lawyer(case, request.user, match.lawyer, form.cleaned_data["scope"], match.score, match.reasons)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("cases:lawyers", case.pk)
    messages.success(request, f"Sent to {match.lawyer.user.full_name}. They have until {timezone.localtime(m.expires_at):%d %b, %H:%M} to answer; "
                              "we remind them by email. The first lawyer to accept gets your case.")
    return redirect("cases:lawyers", case.pk)


@client_only
@require_POST
def withdraw(request, case_id):
    case = client_case(request.user, case_id)
    qs = Mandate.objects.filter(case=case, status=Mandate.Status.REQUESTED)
    mandate = get_object_or_404(qs, pk=request.POST["mandate"]) if request.POST.get("mandate") else qs.first()
    if not mandate:
        raise Http404
    services.withdraw_mandate(mandate, request.user)
    messages.info(request, f"Request to {mandate.lawyer.user.full_name} withdrawn. They can no longer see your case.")
    return redirect("cases:lawyers", case.pk)


@client_only
@require_POST
def choose_proposal(request, case_id, proposal_id):
    """Ask a lawyer who sent a proposal, once there is no accepted lawyer (for example after the first one closed)."""
    from .models import Proposal

    case = client_case(request.user, case_id)
    proposal = get_object_or_404(Proposal.objects.select_related("mandate__lawyer__user"), pk=proposal_id, mandate__case=case)
    old = proposal.mandate
    lawyer = old.lawyer
    if not (lawyer.is_verified and lawyer.user.is_active):
        messages.error(request, "This lawyer is not available at the moment.")
        return redirect("cases:lawyers", case.pk)
    try:
        services.request_lawyer(case, request.user, lawyer, old.scope or ["summary"], old.match_score, old.match_reasons)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("cases:lawyers", case.pk)
    messages.success(request, f"Sent to {lawyer.user.full_name}.")
    return redirect("cases:lawyers", case.pk)


@client_only
@require_http_methods(["GET", "POST"])
def case_messages(request, case_id):
    case = client_case(request.user, case_id)
    mandate = case.open_mandate()
    can_write = bool(mandate and mandate.status == Mandate.Status.ACCEPTED and "messages" in mandate.scope)
    form = MessageForm(request.POST or None)
    if request.method == "POST":
        if not can_write:
            raise Http404
        if form.is_valid():
            services.send_message(case, request.user, form.cleaned_data["body"])
            form = MessageForm()
        if request.headers.get("HX-Request"):
            return render(request, "partials/messages.html", {"case": case, "thread": case.messages.select_related("sender"), "me": request.user})
        return redirect("cases:messages", case.pk)
    return render(request, "cases/messages.html", _ctx(case, "messages", form=form, can_write=can_write,
                                                        thread=case.messages.select_related("sender"),
                                                        poll_url=reverse("cases:messages_partial", args=[case.pk])))


@client_only
@require_GET
def messages_partial(request, case_id):
    case = client_case(request.user, case_id)
    return render(request, "partials/messages.html", {"case": case, "thread": case.messages.select_related("sender"), "me": request.user})


@client_only
@require_http_methods(["GET", "POST"])
def delete(request, case_id):
    case = client_case(request.user, case_id)
    if case.status in (Case.Status.ACTIVE,):
        messages.error(request, "Your lawyer is working on this case. Ask your lawyer to close it first, or request deletion from the privacy page.")
        return redirect("cases:overview", case.pk)
    form = DeleteCaseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.delete_case(case, request.user)
        messages.success(request, "The case and its documents were deleted. Its encryption key was destroyed.")
        return redirect("cases:dashboard")
    return render(request, "cases/delete.html", _ctx(case, "overview", form=form))


# ---------- Privacy ----------

@client_only
@require_http_methods(["GET", "POST"])
def privacy(request):
    form = DataRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        services.create_data_request(request.user, form.cleaned_data["kind"], form.cleaned_data["note"])
        messages.success(request, "Request received. We reply within one month (GDPR Art. 12).")
        return redirect("cases:privacy")
    return render(request, "cases/privacy.html", {"form": form, "consents": request.user.consents.select_related("case"),
                                                  "requests": request.user.data_requests.all()})


@client_only
@require_GET
def export_data(request):
    data = services.export_user_data(request.user)
    resp = HttpResponse(json.dumps(data, indent=2, ensure_ascii=False), content_type="application/json; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="ai-advocate-my-data-{timezone.now():%Y%m%d}.json"'
    return resp
