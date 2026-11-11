"""Admin console: metadata, verification, review queues and the audit log. No case content."""
import os

from django import forms
from django.conf import settings
from django.contrib import messages
from django.core.management import call_command
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from audit.models import AuditEvent, record, verify_chain
from cases import services
from cases.models import Analysis, Case, DataRequest, Mandate
from core.decorators import role_required
from intelligence import llm
from lawyers.doccheck import ocr_status
from lawyers.models import LawyerProfile
from legal.catalog import AREAS, CASE_TYPES

admin_only = role_required("admin")


@admin_only
@require_GET
def overview(request):
    by_type = Case.objects.values("case_type").annotate(n=Count("id")).order_by("-n")
    by_area: dict[str, int] = {}
    for row in by_type:
        ct = CASE_TYPES.get(row["case_type"])
        name = AREAS[ct.area].name if ct else "Not classified"
        by_area[name] = by_area.get(name, 0) + row["n"]
    stats = {
        "cases": Case.objects.count(),
        "people": User.objects.filter(role="client").count(),
        "lawyers": LawyerProfile.objects.filter(verification="verified").count(),
        "pending_lawyers": LawyerProfile.objects.filter(verification="pending").count(),
        "review": Analysis.objects.filter(needs_review=True, reviewed_at__isnull=True).exclude(status="superseded").count(),
        "open_requests": DataRequest.objects.filter(status="open").count(),
        "mandates_open": Mandate.objects.filter(status__in=["requested", "accepted"]).count(),
    }
    return render(request, "console/overview.html", {
        "stats": stats, "by_area": sorted(by_area.items(), key=lambda x: -x[1]),
        "ai": {"provider": settings.AI_PROVIDER, "base_url": settings.AI_BASE_URL, "model": settings.AI_MODEL,
               "has_key": bool(settings.AI_API_KEY)},
        "chain": verify_chain(),
    })


@admin_only
@require_POST
def ai_test(request):
    result = llm.ping() if llm.llm_enabled() else {"ok": None}
    record("ai.health_checked", request.user, None, ok=result.get("ok"))
    return render(request, "console/_ai_status.html", {"result": result})


@admin_only
@require_GET
def lawyers(request):
    return render(request, "console/lawyers.html", {"profiles": LawyerProfile.objects.select_related("user", "vcheck").order_by("verification", "user__full_name")})


@admin_only
@require_POST
def verify_lawyer(request, pk):
    """Decision. "Verify" only works once both checks are recorded on the lawyer's verification page."""
    from lawyers import verification as vf

    lp = get_object_or_404(LawyerProfile, pk=pk)
    decision = request.POST.get("decision")
    try:
        vf.decide(lp, request.user, decision, request.POST.get("note", ""))
    except vf.VerificationError as exc:
        messages.error(request, str(exc))
        return redirect("console:lawyer_check", pk=lp.pk)
    messages.success(request, f"{lp.user.full_name}: {lp.get_verification_display()}.")
    return redirect("console:lawyers")


_INPUT = "w-full rounded-lg border border-input bg-card px-3 py-2"


class DirectoryForm(forms.Form):
    admitted_on = forms.DateField(label="Admission date in the directory", widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date", "class": _INPUT}))
    chamber = forms.CharField(max_length=80, label="Chamber in the directory", widget=forms.TextInput(attrs={"class": _INPUT}))
    titles = forms.MultipleChoiceField(required=False, label="Specialist titles shown in the directory",
                                    choices=[(a.code, f"Fachanwalt für {a.name_de}") for a in AREAS.values() if a.specialist_title],
                                    widget=forms.CheckboxSelectMultiple)
    no_restrictions = forms.BooleanField(required=False, label="No ban on practising, withdrawal or revocation is shown")
    note = forms.CharField(max_length=240, required=False, label="Note (what you checked)",
                        widget=forms.TextInput(attrs={"class": _INPUT,
                                                   "placeholder": "Directory entry found; name and firm address match"}))


@admin_only
def lawyer_check(request, pk):
    from lawyers import verification as vf
    from lawyers.models import Verification

    lp = get_object_or_404(LawyerProfile.objects.select_related("user"), pk=pk)
    v = vf.for_profile(lp)
    vf.purge_documents()
    action = request.POST.get("action") if request.method == "POST" else None
    new_code = None
    form = DirectoryForm(initial={"admitted_on": v.admitted_on or v.claimed_admitted_on, "chamber": v.chamber or v.claimed_chamber,
                                  "titles": v.confirmed_titles if v.directory_checked_at else lp.specialist_titles,
                                  "no_restrictions": v.no_restrictions, "note": v.directory_note})
    if action == "directory":
        form = DirectoryForm(request.POST)
        if form.is_valid():
            d = form.cleaned_data
            try:
                vf.record_directory(lp, request.user, d["admitted_on"], d["chamber"], d["titles"], d["no_restrictions"], d["note"])
                if not d["no_restrictions"]:
                    messages.error(request, "Saved. Without confirming there is no ban or revocation, the lawyer cannot be verified.")
                else:
                    messages.success(request, "Directory check saved.")
                return redirect("console:lawyer_check", pk=lp.pk)
            except vf.VerificationError as exc:
                form.add_error("admitted_on", str(exc))
    elif action == "code":
        try:
            new_code = vf.issue_code(lp, request.user, request.POST.get("channel", ""))
            v.refresh_from_db()
        except vf.VerificationError as exc:
            messages.error(request, str(exc))
    elif action == "doccheck":
        from lawyers import doccheck
        from lawyers.models import VerificationDocument

        doc_id = request.POST.get("doc", "")
        doc = get_object_or_404(VerificationDocument, pk=int(doc_id) if doc_id.isdigit() else 0, verification=v)
        doccheck.start(doc)
        record("lawyer.document_check_started", request.user, lp, kind=doc.kind)
        return redirect("console:lawyer_check", pk=lp.pk)
    elif action == "recheck":
        vf.start_recheck(lp, request.user)
        messages.info(request, "Re-check started. Check the directory again and save.")
        return redirect("console:lawyer_check", pk=lp.pk)
    elif request.method not in ("GET", "POST"):
        return HttpResponse(status=405)
    return render(request, "console/lawyer_check.html", {
        "lp": lp, "v": v, "form": form, "new_code": new_code, "channels": Verification.Channel.choices,
        "directory_url": settings.LAWYER_DIRECTORY_URL,
    })


@admin_only
@require_GET
def lawyer_document(request, pk, doc_id):
    from lawyers import verification as vf
    from lawyers.models import VerificationDocument

    doc = get_object_or_404(VerificationDocument.objects.select_related("verification__profile"), pk=doc_id, verification__profile_id=pk)
    record("lawyer.verification_document_viewed", request.user, doc.verification.profile, kind=doc.kind, sha256=doc.sha256)
    resp = HttpResponse(vf.document_bytes(doc), content_type=doc.content_type)
    resp["Content-Disposition"] = f'attachment; filename="{doc.filename}"'
    resp["Content-Security-Policy"] = "sandbox; default-src 'none'"
    resp["Cache-Control"] = "no-store"
    return resp


@admin_only
@require_GET
def ai_review(request):
    items = Analysis.objects.filter(needs_review=True).exclude(status="superseded").select_related("case").order_by("reviewed_at", "-created_at")[:50]
    rows = []
    for a in items:
        result = a.result
        # Only pseudonymised blocked sentences and metadata are shown here, never the case content.
        rows.append({"a": a, "blocked": result.get("blocked", []), "case_type": a.top_case_type})
    return render(request, "console/ai_review.html", {"rows": rows})


@admin_only
@require_POST
def mark_reviewed(request, pk):
    a = get_object_or_404(Analysis, pk=pk)
    a.reviewed_at, a.reviewed_by = timezone.now(), request.user
    a.save(update_fields=["reviewed_at", "reviewed_by"])
    record("analysis.reviewed", request.user, a, a.case)
    return redirect("console:ai_review")


@admin_only
@require_GET
def data_requests(request):
    return render(request, "console/requests.html", {"requests": DataRequest.objects.select_related("user")})


@admin_only
@require_POST
def complete_request(request, pk):
    req = get_object_or_404(DataRequest, pk=pk, status=DataRequest.Status.OPEN)
    if req.kind == DataRequest.Kind.ERASURE and req.user:
        user = req.user
        for case in list(user.cases.all()):
            services.delete_case(case, request.user)
        user.is_active = False
        user.email = f"deleted-{user.pk}@deleted.invalid"
        user.full_name = "Deleted user"
        user.set_unusable_password()
        user.save()
    req.status, req.completed_at = DataRequest.Status.DONE, timezone.now()
    req.save()
    record("data_request.completed", request.user, req, kind=req.kind)
    messages.success(request, "Request completed.")
    return redirect("console:requests")


@admin_only
@require_GET
def audit(request):
    page = Paginator(AuditEvent.objects.all(), 50).get_page(request.GET.get("page"))
    return render(request, "console/audit.html", {"page": page, "chain": verify_chain()})


@admin_only
@require_POST
def reset_demo(request):
    if not settings.DEMO_MODE:
        messages.error(request, "Demo reset is only available in demo mode.")
        return redirect("console:overview")
    call_command("seed_demo", reset=True)
    messages.success(request, "Demo data was reset. Please sign in again.")
    return redirect("accounts:sign_in")


@admin_only
@require_GET
def ai_agents(request):
    from agents.models import AgentJob

    cfg = llm.llm_config()
    allowed, why = llm.remote_allowed(cfg)
    jobs = AgentJob.objects.select_related("created_by").order_by("-created_at")[:25]
    return render(request, "console/ai.html", {
        "provider": settings.AI_PROVIDER, "cfg": cfg, "allowed": allowed, "why": why,
        "remote_hosts": settings.AI_REMOTE_HOSTS, "allow_remote": settings.AI_ALLOW_REMOTE,
        "models": llm.ollama_models() if settings.AI_PROVIDER == "llm" else {"ok": None, "models": []},
        "jobs": jobs, "per_hour": settings.AI_JOBS_PER_HOUR,
        "agents": [
            ("Document reader", "Reads letters; keeps a date or sender only if its exact words are in the letter."),
            ("Sorter", "Suggests the topic from a fixed list; rules first, model second."),
            ("Summariser", "Writes a plain-language summary from the facts, without legal labels."),
            ("Reviewer", "Removes advice, dates or amounts not in the input, links and injected instructions."),
            ("Intake interviewer", "Asks one question at a time; rules choose the question, the person confirms every answer."),
            ("Lawyer assistant", "Brief, open questions and a draft message for the lawyer; never sends anything."),
            ("Document checker", "Reads lawyer licence documents (text or OCR), compares them with the directory check and flags edits; local only."),
        ],
        "ocr": ocr_status(),
    })


@admin_only
@require_GET
def security_status(request):
    from accounts.models import User

    staff = User.objects.filter(role__in=["lawyer", "admin"], is_active=True)
    cfg = llm.llm_config()
    allowed, _ = llm.remote_allowed(cfg)
    checks = [
        ("Debug mode off", not settings.DEBUG, "DEBUG=false in .env for any shared or public use."),
        ("Demo sign-in off", not settings.DEMO_MODE, "DEMO_MODE=false before real users."),
        ("Secret keys from the environment", bool(os.environ.get("SECRET_KEY")) and bool(os.environ.get("FIELD_ENCRYPTION_KEY")),
         "On your laptop keys are generated in instance/. On a server set SECRET_KEY and FIELD_ENCRYPTION_KEY."),
        ("HTTPS and secure cookies", not settings.DEBUG and getattr(settings, "SESSION_COOKIE_SECURE", False), "Automatic when DEBUG=false behind HTTPS."),
        ("AI stays on this computer", settings.AI_PROVIDER != "llm" or cfg.is_local, "Cloud AI is allowed only for listed EU hosts with names removed."),
        ("Cloud AI guard", (not settings.AI_ALLOW_REMOTE) or bool(settings.AI_REMOTE_HOSTS), "AI_ALLOW_REMOTE is off, or limited to AI_REMOTE_HOSTS."),
        ("Two-factor for lawyers and admins", staff.filter(totp_enabled=False).count() == 0,
         f"{staff.filter(totp_enabled=True).count()} of {staff.count()} staff accounts have it on. Required when REQUIRE_2FA_ROLES is set."),
        ("Audit chain intact", verify_chain()["ok"], "Every write, view and export is chained; tampering breaks the chain."),
        ("Idle sign-out", settings.IDLE_TIMEOUT_MINUTES <= 60, f"After {settings.IDLE_TIMEOUT_MINUTES} minutes without activity."),
        ("Sign-in lockout", settings.LOGIN_MAX_ATTEMPTS <= 10, f"{settings.LOGIN_MAX_ATTEMPTS} failed attempts lock for {settings.LOGIN_LOCKOUT_MINUTES} minutes."),
        ("Payments in test mode only", not settings.STRIPE_SECRET_KEY or settings.STRIPE_SECRET_KEY.startswith(("sk_test_", "rk_test_")),
         "Stripe live keys are refused until the legal opinion on the price model is done." if settings.STRIPE_SECRET_KEY else "Stripe is not set up; plans can only be switched in demo mode."),
        ("Stripe webhook signed", not settings.STRIPE_SECRET_KEY or bool(settings.STRIPE_WEBHOOK_SECRET),
         "STRIPE_WEBHOOK_SECRET is set, so only events signed by Stripe change plans."),
        ("LinkedIn sign-in", True, "On: name and confirmed email only, no tokens stored." if settings.LINKEDIN_CLIENT_ID and settings.LINKEDIN_CLIENT_SECRET
         else "Off (optional). Set LINKEDIN_CLIENT_ID and LINKEDIN_CLIENT_SECRET to switch it on."),
    ]
    return render(request, "console/security.html", {"checks": checks, "passed": sum(1 for c in checks if c[1]), "total": len(checks), "allowed_ai": allowed})


@admin_only
@require_GET
def lawyer_import_template(request):
    from lawyers.importer import template_csv

    resp = HttpResponse(template_csv(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = 'attachment; filename="lawyers-template.csv"'
    return resp


@admin_only
def lawyer_import(request):
    from dataclasses import asdict

    from lawyers import importer
    from legal.catalog import LANGUAGES

    ctx = {"columns": importer.COLUMNS, "areas": [(c, a.name, a.specialist_title) for c, a in AREAS.items() if a.supported],
           "languages": LANGUAGES.items(), "max_rows": importer.MAX_ROWS}
    action = request.POST.get("action")
    if request.method == "POST" and action == "check":
        upload = request.FILES.get("file")
        if not upload or not upload.name.lower().endswith((".csv", ".txt")):
            messages.error(request, "Choose a .csv file.")
            return render(request, "console/lawyer_import.html", ctx)
        rows, error = importer.parse(upload.read(importer.MAX_BYTES + 1))
        if error:
            messages.error(request, error)
            return render(request, "console/lawyer_import.html", ctx)
        request.session["lawyer_import"] = [asdict(r) for r in rows if r.status == "ok"]
        record("lawyer.import_checked", request.user, None, rows=len(rows), ok=sum(r.status == "ok" for r in rows))
        ctx.update(rows=rows, ready=sum(r.status == "ok" for r in rows))
        return render(request, "console/lawyer_import.html", ctx)
    if request.method == "POST" and action == "create":
        saved = request.session.pop("lawyer_import", None)
        if not saved:
            messages.error(request, "Nothing to import. Check the file again.")
            return redirect("console:lawyer_import")
        rows = [importer.Row(**r) for r in saved]
        for r in rows:  # someone may have registered in between
            if User.objects.filter(email=r.data["email"]).exists():
                r.status = "exists"
        importer.create(rows, request.user, request)
        ctx.update(created=[r for r in rows if r.status == "created"], skipped=[r for r in rows if r.status != "created"])
        return render(request, "console/lawyer_import.html", ctx)
    if request.method not in ("GET", "POST"):
        return HttpResponse(status=405)
    return render(request, "console/lawyer_import.html", ctx)


@admin_only
@require_GET
def lawyer_doc_report(request, pk, doc_id):
    from lawyers.models import VerificationDocument

    lp = get_object_or_404(LawyerProfile, pk=pk)
    d = get_object_or_404(VerificationDocument, pk=doc_id, verification__profile=lp)
    return render(request, "console/_doc_report.html", {"lp": lp, "d": d})


# ---------- AI accuracy test set ----------

@admin_only
@require_GET
def accuracy(request):
    from agents.models import EvalRun
    from intelligence.evals.dataset import ADVICE_SENTENCES, CASES

    runs = list(EvalRun.objects.all()[:10])
    selected = runs[0] if runs else None
    if request.GET.get("run"):
        selected = get_object_or_404(EvalRun, pk=request.GET["run"])
    return render(request, "console/accuracy.html", {
        "run": selected, "runs": runs, "n_cases": len(CASES), "n_sentences": len(ADVICE_SENTENCES),
        "ai_on": llm.llm_enabled(), "model": llm.llm_config().model,
    })


@admin_only
@require_POST
def accuracy_run(request):
    from intelligence.evals import jobs

    use_ai = request.POST.get("use_ai") == "1" and llm.llm_enabled()
    jobs.start(request.user, use_ai)
    return redirect("console:accuracy")


@admin_only
@require_GET
def accuracy_status(request, pk):
    from agents.models import EvalRun

    run = get_object_or_404(EvalRun, pk=pk)
    if not run.is_active:
        resp = HttpResponse(status=204)
        from django.urls import reverse

        resp["HX-Redirect"] = f"{reverse('console:accuracy')}?run={run.pk}"
        return resp
    return render(request, "console/_accuracy_progress.html", {"run": run})
