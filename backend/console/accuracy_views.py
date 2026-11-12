"""Admin pages for the AI accuracy test set (backend/intelligence/evals/)."""
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core.decorators import role_required
from intelligence import llm

admin_only = role_required("admin")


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
        resp["HX-Redirect"] = f"{reverse('console:accuracy')}?run={run.pk}"
        return resp
    return render(request, "console/_accuracy_progress.html", {"run": run})
