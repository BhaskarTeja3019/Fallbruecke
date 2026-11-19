import json
from datetime import date, timedelta

from django import forms
from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.forms import CHECK, INPUT
from cases import services
from cases.access import lawyer_case, lawyer_scope
from cases.followups import DECLINE_REASONS
from cases.forms import MessageForm
from cases.models import Analysis, Evidence, Mandate
from cases.views import _file_response
from core.decorators import role_required
from intelligence.analyse import fact_lines
from legal.catalog import AREAS, CASE_TYPES, LANGUAGES, case_type_choices
from legal.deadlines import next_legal_deadline

lawyer_only = role_required("lawyer")


class ProfileForm(forms.Form):
    firm_name = forms.CharField(max_length=160, widget=forms.TextInput(attrs={"class": INPUT}))
    city = forms.CharField(max_length=80, widget=forms.TextInput(attrs={"class": INPUT}))
    district = forms.CharField(max_length=80, required=False, widget=forms.TextInput(attrs={"class": INPUT}))
    areas = forms.MultipleChoiceField(choices=[(a.code, a.name) for a in AREAS.values()], widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    specialist_titles = forms.MultipleChoiceField(required=False, label="Specialist titles (Fachanwalt)",
                                                  choices=[(a.code, f"Fachanwalt für {a.name_de}") for a in AREAS.values() if a.specialist_title],
                                                  widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    case_types = forms.MultipleChoiceField(required=False, label="Case types you handle regularly",
                                           choices=case_type_choices(), widget=forms.SelectMultiple(attrs={"class": INPUT + " h-56"}))
    languages = forms.MultipleChoiceField(choices=list(LANGUAGES.items()), widget=forms.CheckboxSelectMultiple(attrs={"class": CHECK}))
    years_experience = forms.IntegerField(min_value=0, max_value=60, label="Years as a lawyer", help_text="Replaced by your admission date once it is checked.",
                                          widget=forms.NumberInput(attrs={"class": INPUT}))
    cases_per_year = forms.IntegerField(min_value=0, max_value=2000, required=False, label="Cases a year in these areas (about)",
                                        help_text="Self-declared. Shown to people as your own estimate.", widget=forms.NumberInput(attrs={"class": INPUT}))
    weekly_capacity = forms.IntegerField(min_value=0, max_value=50, label="New cases per week", widget=forms.NumberInput(attrs={"class": INPUT}))
    typical_response_hours = forms.IntegerField(min_value=1, max_value=240, label="Typical response time (hours)", widget=forms.NumberInput(attrs={"class": INPUT}))
    accepting_cases = forms.BooleanField(required=False, widget=forms.CheckboxInput(attrs={"class": CHECK}))
    offers_video = forms.BooleanField(required=False, label="Offers video consultations", widget=forms.CheckboxInput(attrs={"class": CHECK}))
    accepts_legal_aid = forms.BooleanField(required=False, label="Works with state legal aid", widget=forms.CheckboxInput(attrs={"class": CHECK}))
    bio = forms.CharField(required=False, max_length=800, label="Factual profile text", help_text="Facts only, no advertising claims (§43b BRAO).",
                          widget=forms.Textarea(attrs={"class": INPUT, "rows": 3}))

    def clean(self):
        data = super().clean()
        titles = set(data.get("specialist_titles") or [])
        if titles - set(data.get("areas") or []):
            self.add_error("specialist_titles", "A specialist title must be in one of your areas.")
        areas = set(data.get("areas") or [])
        wrong = [c for c in data.get("case_types") or [] if CASE_TYPES[c].area not in areas]
        if wrong:
            self.add_error("case_types", "Case types must belong to your areas.")
        return data


def _sort_key(row):
    return row["deadline"].date if row["deadline"] else date.max


def _row(m: Mandate) -> dict:
    deadline = next_legal_deadline(m.case.deadlines())
    return {"mandate": m, "case": m.case, "deadline": deadline}


@lawyer_only
@require_GET
def inbox(request):
    lp = request.user.lawyer
    ms = Mandate.objects.filter(lawyer=lp).select_related("case__owner").order_by("-created_at")
    requested = sorted([_row(m) for m in ms if m.status == Mandate.Status.REQUESTED], key=_sort_key)
    active = sorted([_row(m) for m in ms if m.status == Mandate.Status.ACCEPTED], key=_sort_key)
    closed = [_row(m) for m in ms if m.status == Mandate.Status.CLOSED][:10]
    since = timezone.now() - timedelta(days=30)
    taken = list(ms.filter(status=Mandate.Status.TAKEN, decided_at__gte=since))[:10]
    return render(request, "lawyers/inbox.html", {"lp": lp, "requested": requested, "active": active, "closed": closed, "taken": taken})


@lawyer_only
@require_GET
def case_file(request, case_id):
    case, mandate = lawyer_case(request.user, case_id)
    if mandate.in_preview:
        return _preview(request, case, mandate)
    analysis = case.analyses.filter(status=Analysis.Status.CONFIRMED).first() or case.latest_analysis()
    result = analysis.result if analysis else {}
    result.pop("blocked", None)
    show_docs = lawyer_scope(mandate, "documents")
    show_messages = lawyer_scope(mandate, "messages") and mandate.status in (Mandate.Status.ACCEPTED, Mandate.Status.CLOSED)
    return render(request, "lawyers/case_file.html", {
        "case": case, "mandate": mandate, "analysis": analysis, "result": result,
        "answers": fact_lines(case.case_type, case.facts), "deadlines": case.deadlines(),
        "evidence": list(case.evidence.all()) if show_docs else None,
        "ledger": services.verify_ledger(case) if show_docs else None,
        "show_messages": show_messages,
        "thread": case.messages.select_related("sender") if show_messages else [],
        "form": MessageForm(),
        "type_choices": case_type_choices(),
        "poll_url": reverse("lawyers:messages_partial", args=[case.pk]),
        **_brief_ctx(case, request.user),
        "decline_reasons": DECLINE_REASONS,
    })


def _brief_ctx(case, user) -> dict:
    from agents.models import AgentJob
    from billing.services import has_feature

    allowed = has_feature(user, "ai_brief")
    job = case.agent_jobs.filter(kind=AgentJob.Kind.LAWYER_BRIEF, created_by=user).first()
    if not job or not allowed:
        return {"brief_job": None, "brief_locked": not allowed}
    return {"brief_job": job, "brief_locked": False, "brief": job.result if job.status == AgentJob.Status.DONE else None,
            "brief_poll": reverse("agents:brief_job", args=[case.pk, job.pk])}


def _preview(request, case, mandate):
    """Conflict check first (§43a(4) BRAO): only who and what, before any case content."""
    from legal.deadlines import next_legal_deadline

    facts = case.facts
    return render(request, "lawyers/preview.html", {
        "case": case, "mandate": mandate,
        "other_party": facts.get("other_party") or "Not given",
        "deadline": next_legal_deadline(case.deadlines()),
    })


@lawyer_only
@require_POST
def clear_conflict(request, case_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if not mandate.in_preview:
        raise Http404
    if request.POST.get("no_conflict") != "yes":
        messages.error(request, "Please confirm that you checked for conflicts of interest.")
        return redirect("lawyers:case", case.pk)
    services.clear_conflict(mandate, request.user)
    messages.success(request, "No conflict confirmed. The full case file is now open.")
    return redirect("lawyers:case", case.pk)


@lawyer_only
@require_POST
def decide(request, case_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if mandate.status != Mandate.Status.REQUESTED:
        raise Http404
    if request.POST.get("decision") == "accept":
        ct = request.POST.get("case_type") or case.case_type
        if ct not in CASE_TYPES:
            messages.error(request, "Choose a valid case type.")
            return redirect("lawyers:case", case.pk)
        if mandate.in_preview:
            messages.error(request, "Please complete the conflict check first.")
            return redirect("lawyers:case", case.pk)
        try:
            services.decide_mandate(mandate, request.user, True, ct)
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("lawyers:inbox")
        messages.success(request, "Mandate accepted. The client and the other lawyers asked have been informed.")
    elif request.POST.get("decision") == "decline":
        try:
            services.decide_mandate(mandate, request.user, False, reason=request.POST.get("reason_note", ""),
                                    reason_code=request.POST.get("reason", ""))
        except ValueError as exc:
            messages.error(request, str(exc))
            return redirect("lawyers:case", case.pk)
        messages.info(request, "Declined. The client sees your reason and can choose another lawyer. You can no longer see this case.")
        return redirect("lawyers:inbox")
    return redirect("lawyers:case", case.pk)


@lawyer_only
@require_http_methods(["GET", "POST"])
def interest(request, mandate_id):
    """A case another lawyer accepted first: send the person a short proposal (no access to the file)."""
    from cases import followups

    mandate = get_object_or_404(Mandate.objects.select_related("case"), pk=mandate_id, lawyer=request.user.lawyer)
    if mandate.status != Mandate.Status.TAKEN:
        raise Http404
    sent = getattr(mandate, "proposal", None)
    if request.method == "POST" and not sent:
        try:
            followups.submit_proposal(mandate, request.user, request.POST.get("proposal", ""))
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, "Proposal sent. The person can read it on their case page.")
            return redirect("lawyers:inbox")
    return render(request, "lawyers/interest.html", {"mandate": mandate, "case": mandate.case, "sent": sent,
                                                     "min": followups.PROPOSAL_MIN, "max": followups.PROPOSAL_MAX})


@lawyer_only
@require_POST
def close(request, case_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if mandate.status != Mandate.Status.ACCEPTED:
        raise Http404
    services.close_mandate(mandate, request.user)
    messages.success(request, "Case closed.")
    return redirect("lawyers:inbox")


@lawyer_only
@require_GET
def export(request, case_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if mandate.status not in (Mandate.Status.ACCEPTED, Mandate.Status.CLOSED):
        raise Http404
    bundle = services.case_bundle(case, request.user)
    resp = HttpResponse(json.dumps(bundle, indent=2, ensure_ascii=False), content_type="application/json; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="case-{str(case.pk)[:8]}.json"'
    return resp


@lawyer_only
@require_GET
def download(request, case_id, evidence_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if not lawyer_scope(mandate, "documents"):
        raise Http404
    ev = get_object_or_404(Evidence, pk=evidence_id, case=case)
    return _file_response(ev, request.user)


@lawyer_only
@require_POST
def send(request, case_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if mandate.status != Mandate.Status.ACCEPTED or not lawyer_scope(mandate, "messages"):
        raise Http404
    form = MessageForm(request.POST)
    if form.is_valid():
        services.send_message(case, request.user, form.cleaned_data["body"])
    if request.headers.get("HX-Request"):
        return render(request, "partials/messages.html", {"case": case, "thread": case.messages.select_related("sender"), "me": request.user})
    return redirect("lawyers:case", case.pk)


@lawyer_only
@require_GET
def messages_partial(request, case_id):
    case, mandate = lawyer_case(request.user, case_id, log_view=False)
    if not lawyer_scope(mandate, "messages"):
        raise Http404
    return render(request, "partials/messages.html", {"case": case, "thread": case.messages.select_related("sender"), "me": request.user})


FIELDS = ["firm_name", "city", "district", "areas", "specialist_titles", "case_types", "languages", "years_experience", "cases_per_year",
          "weekly_capacity", "typical_response_hours", "accepting_cases", "offers_video", "accepts_legal_aid", "bio"]


@lawyer_only
@require_http_methods(["GET", "POST"])
def profile(request):
    lp = request.user.lawyer
    form = ProfileForm(request.POST or None, initial={f: getattr(lp, f) for f in FIELDS})
    fields = list(FIELDS)
    if lp.years_admitted is not None:  # experience comes from the checked admission date, not from the form
        form.fields.pop("years_experience")
        fields.remove("years_experience")
    if request.method == "POST" and form.is_valid():
        for f in fields:
            setattr(lp, f, form.cleaned_data[f])
        if lp.years_admitted is not None:
            lp.years_experience = lp.years_admitted
        lp.save()
        from audit.models import record

        record("lawyer.profile_updated", request.user, lp)
        messages.success(request, "Profile saved.")
        return redirect("lawyers:profile")
    return render(request, "lawyers/profile.html", {"form": form, "lp": lp})


# ---------- Verification: proving you are a real, admitted lawyer ----------

class ClaimForm(forms.Form):
    claimed_name = forms.CharField(max_length=160, label="Your name exactly as in the federal lawyer directory", widget=forms.TextInput(attrs={"class": INPUT}))
    claimed_chamber = forms.CharField(max_length=80, label="Bar association (Rechtsanwaltskammer)", widget=forms.TextInput(attrs={"class": INPUT, "placeholder": "Berlin"}))
    claimed_admitted_on = forms.DateField(label="Date of admission (Zulassung)", widget=forms.DateInput(format="%Y-%m-%d", attrs={"class": INPUT, "type": "date"}))
    claimed_address = forms.CharField(max_length=240, label="Firm address as listed in the directory", widget=forms.TextInput(attrs={"class": INPUT}))

    def clean_claimed_admitted_on(self):
        d = self.cleaned_data["claimed_admitted_on"]
        if d > date.today() or d.year < 1950:
            raise forms.ValidationError("Enter the real date of your admission.")
        return d


def _verification_ctx(lp, claim_form=None):
    from .models import VerificationDocument

    v = lp.verification_check
    titles_waiting = [AREAS[c] for c in lp.specialist_titles if c not in lp.confirmed_title_codes] if lp.specialist_titles else []
    initial = {"claimed_name": lp.user.full_name, "claimed_chamber": lp.bar_chamber}
    if v and v.claimed_at:
        initial = {"claimed_name": v.claimed_name, "claimed_chamber": v.claimed_chamber, "claimed_admitted_on": v.claimed_admitted_on,
                   "claimed_address": v.claimed_address}
    return {"lp": lp, "v": v, "claim_form": claim_form or ClaimForm(initial=initial), "doc_kinds": VerificationDocument.Kind.choices,
            "titles_waiting": titles_waiting}


@lawyer_only
@require_http_methods(["GET", "POST"])
def verification(request):
    from . import verification as vf

    lp = request.user.lawyer
    action = request.POST.get("action")
    if request.method == "POST":
        if action == "details":
            form = ClaimForm(request.POST)
            if not form.is_valid():
                return render(request, "lawyers/verification.html", _verification_ctx(lp, form))
            d = form.cleaned_data
            vf.save_claim(lp, request.user, d["claimed_chamber"], d["claimed_admitted_on"], d["claimed_name"], d["claimed_address"])
            messages.success(request, "Thank you. We will look you up in the federal lawyer directory.")
        elif action == "upload":
            upload = request.FILES.get("file")
            if not upload:
                messages.error(request, "Choose a file first.")
            else:
                try:
                    vf.add_document(lp, request.user, request.POST.get("kind", ""), upload)
                    messages.success(request, "Document uploaded. It is encrypted and deleted after the decision.")
                except vf.VerificationError as exc:
                    messages.error(request, str(exc))
        elif action == "remove":
            from .models import VerificationDocument

            doc_id = request.POST.get("doc", "")
            doc = get_object_or_404(VerificationDocument, pk=int(doc_id) if doc_id.isdigit() else 0, verification__profile=lp)
            vf.remove_document(doc, request.user)
            messages.info(request, "Document removed.")
        elif action == "code":
            error = vf.confirm_code(lp, request.user, request.POST.get("code", ""))
            if error:
                messages.error(request, error)
            else:
                messages.success(request, "Contact confirmed. Thank you.")
        return redirect("lawyers:verification")
    return render(request, "lawyers/verification.html", _verification_ctx(lp))
