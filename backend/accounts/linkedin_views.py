"""Views for Sign in with LinkedIn. The OpenID Connect calls are in linkedin.py."""
import time

from django.contrib import messages
from django.contrib.auth import login
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from audit.models import record
from cases.models import Consent

from .models import User


# ---------- Sign in with LinkedIn ----------

def _complete_sign_in(request, user, nxt, method):
    """Same rules as a password sign-in: the second factor still decides when it is on."""
    if user.totp_enabled:
        request.session.cycle_key()
        request.session["2fa_user"] = user.pk
        request.session["2fa_at"] = int(time.time())
        request.session["2fa_next"] = nxt or user.home_url
        return redirect("accounts:verify")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    record("auth.signed_in", user, user, method=method)
    return redirect(nxt or user.home_url)


@require_http_methods(["GET"])
def linkedin_start(request):
    from . import linkedin

    if not linkedin.enabled():
        messages.error(request, "Sign in with LinkedIn is not set up yet.")
        return redirect("accounts:sign_in")
    mode = request.GET.get("mode", "signin")
    if mode == "link" and not request.user.is_authenticated:
        mode = "signin"
    if mode not in ("signin", "lawyer", "link"):
        mode = "signin"
    nxt = request.GET.get("next", "")
    if not (nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure())):
        nxt = ""
    return redirect(linkedin.authorize_url(request, mode, nxt))


@require_http_methods(["GET"])
def linkedin_callback(request):
    import hmac

    from . import linkedin

    state, mode, nxt = request.session.pop("li_state", ""), request.session.pop("li_mode", "signin"), request.session.pop("li_next", "")
    back = "accounts:security" if mode == "link" else "accounts:sign_in"
    if request.GET.get("error"):
        messages.info(request, "LinkedIn sign-in was cancelled.")
        return redirect(back)
    if not state or not hmac.compare_digest(state, request.GET.get("state", "")) or not request.GET.get("code"):
        messages.error(request, "The LinkedIn sign-in could not be checked. Please start again.")
        return redirect(back)
    try:
        profile = linkedin.exchange(request, request.GET["code"])
    except linkedin.LinkedInError as exc:
        messages.error(request, str(exc))
        return redirect(back)

    owner = User.objects.filter(linkedin_sub=profile["sub"]).first()
    if mode == "link":
        if owner and owner.pk != request.user.pk:
            messages.error(request, "This LinkedIn account is already connected to another Fallbrücke account.")
        else:
            request.user.linkedin_sub = profile["sub"]
            request.user.save(update_fields=["linkedin_sub"])
            record("auth.linkedin_connected", request.user, request.user)
            messages.success(request, "LinkedIn is connected. You can use it to sign in.")
        return redirect("accounts:security")

    if not profile["email_verified"] or not profile["email"]:
        messages.error(request, "Your LinkedIn account has no confirmed email address. Confirm it on LinkedIn, or sign in with your password.")
        return redirect("accounts:sign_in")
    user = owner or User.objects.filter(email__iexact=profile["email"]).first()
    if user:
        if not user.is_active:
            messages.error(request, "This account is not active.")
            return redirect("accounts:sign_in")
        if not user.linkedin_sub:
            user.linkedin_sub = profile["sub"]
            user.save(update_fields=["linkedin_sub"])
            record("auth.linkedin_connected", user, user, by_verified_email=True)
        return _complete_sign_in(request, user, nxt, "linkedin")
    if mode == "lawyer":
        request.session["li_pending"] = {"sub": profile["sub"], "name": profile["name"], "email": profile["email"]}
        return redirect("accounts:linkedin_confirm")
    messages.info(request, "There is no Fallbrücke account for this LinkedIn email yet. Create an account first; lawyers can register with LinkedIn.")
    return redirect("accounts:register")


@require_http_methods(["GET", "POST"])
def linkedin_confirm(request):
    """New lawyer from LinkedIn: confirm firm details and accept the privacy notice before the account exists."""
    from .forms import LinkedInLawyerForm

    pending = request.session.get("li_pending")
    if not pending:
        return redirect("accounts:register")
    form = LinkedInLawyerForm(request.POST or None, initial={"full_name": pending["name"]})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if User.objects.filter(email__iexact=pending["email"]).exists() or User.objects.filter(linkedin_sub=pending["sub"]).exists():
            request.session.pop("li_pending", None)
            messages.error(request, "An account with this email already exists. Please sign in.")
            return redirect("accounts:sign_in")
        from lawyers.models import LawyerProfile

        with transaction.atomic():
            user = User.objects.create_user(pending["email"], None, full_name=d["full_name"].strip(), role="lawyer",
                                            preferred_language=d["preferred_language"], linkedin_sub=pending["sub"])
            Consent.objects.create(user=user, kind=Consent.Kind.PRIVACY_NOTICE, details={"text": form.fields["accept_notice"].label, "via": "linkedin"})
            LawyerProfile.objects.create(user=user, firm_name=d["firm_name"], city=d["city"], areas=d["areas"], languages=d["languages"])
            record("auth.registered", user, user, role="lawyer", method="linkedin")
        request.session.pop("li_pending", None)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.info(request, "Welcome. Next: verification. People can find you once your admission is checked.")
        return redirect("lawyers:verification")
    return render(request, "accounts/linkedin_confirm.html", {"form": form, "pending": pending})


@require_POST
def linkedin_disconnect(request):
    if not request.user.is_authenticated:
        return redirect("accounts:sign_in")
    if not request.user.has_usable_password():
        messages.error(request, "Set a password first, otherwise you could not sign in any more.")
    else:
        request.user.linkedin_sub = None
        request.user.save(update_fields=["linkedin_sub"])
        record("auth.linkedin_disconnected", request.user, request.user)
        messages.info(request, "LinkedIn is disconnected.")
    return redirect("accounts:security")
