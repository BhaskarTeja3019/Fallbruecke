"""Admin console: metadata, verification, review queues and the audit log. No case content."""
from django.conf import settings
from django.contrib import messages
from django.core.management import call_command
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from accounts.models import User
from audit.models import AuditEvent, record, verify_chain
from cases import services
from cases.models import Analysis, Case, DataRequest, Mandate
from core.decorators import role_required
from intelligence import llm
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
    return render(request, "console/lawyers.html", {"profiles": LawyerProfile.objects.select_related("user").order_by("verification", "user__full_name")})


@admin_only
@require_POST
def verify_lawyer(request, pk):
    lp = get_object_or_404(LawyerProfile, pk=pk)
    decision = request.POST.get("decision")
    if decision == "verify":
        lp.verification, lp.verified_at = LawyerProfile.Verification.VERIFIED, timezone.now()
    elif decision == "reject":
        lp.verification, lp.verified_at = LawyerProfile.Verification.REJECTED, None
    else:
        return redirect("console:lawyers")
    lp.save()
    record(f"lawyer.{decision}", request.user, lp, note="Checked against the federal lawyer directory (BRAK)")
    messages.success(request, f"{lp.user.full_name}: {lp.get_verification_display()}.")
    return redirect("console:lawyers")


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
