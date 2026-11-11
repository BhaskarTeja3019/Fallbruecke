import hashlib
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.core.cache import cache
from django.db import transaction
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST

from audit.models import record
from cases.models import Consent

from .forms import RegisterForm, SignInForm
from .models import User


def _client_ip(request) -> str:
    # Only REMOTE_ADDR: X-Forwarded-For can be forged unless a trusted proxy sets it.
    return request.META.get("REMOTE_ADDR", "unknown")


def _keys(request, email: str):
    ip = _client_ip(request)
    email_hash = hashlib.sha256(email.lower().encode()).hexdigest()[:16]
    return f"login:ip:{ip}", f"login:acct:{email_hash}", email_hash


def _locked(request, email: str) -> bool:
    ip_key, acct_key, _ = _keys(request, email)
    limit = settings.LOGIN_MAX_ATTEMPTS
    return cache.get(acct_key, 0) >= limit or cache.get(ip_key, 0) >= limit * 4


def _fail(request, email: str):
    ip_key, acct_key, email_hash = _keys(request, email)
    ttl = settings.LOGIN_LOCKOUT_MINUTES * 60
    for key in (ip_key, acct_key):
        cache.set(key, cache.get(key, 0) + 1, ttl)
    record("auth.sign_in_failed", None, None, None, account=email_hash)


def _safe_next(request, user):
    nxt = request.POST.get("next") or request.GET.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return user.home_url


DEMO_ACCOUNTS = [
    ("lena.demo@example.com", "Lena Fischer", "Dismissal letter (employment)"),
    ("jonas.demo@example.com", "Jonas Weber", "Rent increase (tenancy)"),
    ("aylin.demo@example.com", "Aylin Kaya", "Child support (family)"),
    ("kessler.demo@example.com", "Dr. Miriam Kessler", "Employment lawyer"),
    ("berger.demo@example.com", "Tobias Berger", "Tenancy lawyer"),
    ("yilmaz.demo@example.com", "Selin Yilmaz", "Family lawyer"),
    ("admin.demo@example.com", "Platform admin", "Admin console"),
]


@require_http_methods(["GET", "POST"])
def sign_in(request):
    if request.user.is_authenticated:
        return redirect(request.user.home_url)
    form = SignInForm(request.POST or None)
    if request.method == "POST":
        if settings.DEMO_MODE and request.POST.get("demo"):
            user = User.objects.filter(email=request.POST["demo"], is_demo=True, is_active=True).first()
            if user:
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                record("auth.signed_in", user, user, demo=True)
                return redirect(user.home_url)
            messages.error(request, "Demo account not found. Run: python manage.py seed_demo")
        elif form.is_valid():
            email = form.cleaned_data["email"].lower()
            if _locked(request, email):
                messages.error(request, f"Too many attempts. Please wait {settings.LOGIN_LOCKOUT_MINUTES} minutes and try again.")
            else:
                user = authenticate(request, username=email, password=form.cleaned_data["password"])
                if user is None:
                    _fail(request, email)
                    messages.error(request, "Email or password is not correct.")
                else:
                    ip_key, acct_key, _ = _keys(request, email)
                    cache.delete(acct_key)
                    if user.totp_enabled:
                        # Password was right; the second factor decides. Nothing is signed in yet.
                        request.session.cycle_key()
                        request.session["2fa_user"] = user.pk
                        request.session["2fa_at"] = int(time.time())
                        request.session["2fa_next"] = _safe_next(request, user)
                        return redirect("accounts:verify")
                    login(request, user)
                    record("auth.signed_in", user, user)
                    return redirect(_safe_next(request, user))
    role = request.GET.get("as", "public")
    return render(request, "accounts/sign_in.html", {"form": form, "demo_accounts": DEMO_ACCOUNTS if settings.DEMO_MODE else [], "role_hint": role,
                                                     "next": request.GET.get("next", "")})


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect(request.user.home_url)
    role = "lawyer" if request.GET.get("as") == "lawyer" or request.POST.get("role") == "lawyer" else "client"
    form = RegisterForm(request.POST or None, role=role)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            user = User.objects.create_user(d["email"], d["password"], full_name=d["full_name"].strip(), role=role,
                                            preferred_language=d["preferred_language"])
            Consent.objects.create(user=user, kind=Consent.Kind.PRIVACY_NOTICE, details={"text": form.fields["accept_notice"].label})
            if role == "lawyer":
                from lawyers.models import LawyerProfile

                LawyerProfile.objects.create(user=user, firm_name=d["firm_name"], city=d["city"], areas=d["areas"], languages=d["languages"])
            record("auth.registered", user, user, role=role)
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        if role == "lawyer":
            messages.info(request, "Your profile is waiting for verification. People can find you once an admin has checked your registration.")
        return redirect(user.home_url)
    return render(request, "accounts/register.html", {"form": form, "role": role})


@require_POST
def sign_out(request):
    if request.user.is_authenticated:
        record("auth.signed_out", request.user, request.user)
    logout(request)
    return redirect("core:home")


# ---------- Two-factor sign-in ----------

@require_http_methods(["GET", "POST"])
def verify(request):
    from . import totp

    user_id, started = request.session.get("2fa_user"), request.session.get("2fa_at", 0)
    if not user_id or time.time() - started > 300:
        request.session.pop("2fa_user", None)
        messages.info(request, "Please sign in again.")
        return redirect("accounts:sign_in")
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if not user:
        return redirect("accounts:sign_in")
    if request.method == "POST":
        if _locked(request, user.email):
            messages.error(request, f"Too many attempts. Please wait {settings.LOGIN_LOCKOUT_MINUTES} minutes and try again.")
        else:
            step = totp.verify(totp.decrypt(user.totp_secret_enc), request.POST.get("code", ""), user.totp_last_step)
            if step is None:
                _fail(request, user.email)
                messages.error(request, "That code is not correct or was already used. Use the current code from your app.")
            else:
                user.totp_last_step = step
                user.save(update_fields=["totp_last_step"])
                nxt = request.session.pop("2fa_next", user.home_url)
                request.session.pop("2fa_user", None)
                login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                record("auth.signed_in", user, user, second_factor=True)
                return redirect(nxt)
    return render(request, "accounts/verify.html", {})


@require_http_methods(["GET", "POST"])
def security(request):
    from . import totp

    if not request.user.is_authenticated:
        return redirect("accounts:sign_in")
    user = request.user
    action = request.POST.get("action")
    if request.method == "POST" and action == "start" and not user.totp_enabled:
        request.session["totp_pending"] = totp.encrypt(totp.new_secret())
        return redirect("accounts:security")
    if request.method == "POST" and action == "confirm" and not user.totp_enabled:
        pending = totp.decrypt(request.session.get("totp_pending", ""))
        step = totp.verify(pending, request.POST.get("code", ""))
        if step is None:
            messages.error(request, "That code did not match. Check the time on your phone and try the current code.")
        else:
            user.totp_secret_enc, user.totp_enabled, user.totp_last_step = totp.encrypt(pending), True, step
            user.save(update_fields=["totp_secret_enc", "totp_enabled", "totp_last_step"])
            request.session.pop("totp_pending", None)
            record("auth.2fa_enabled", user, user)
            messages.success(request, "Two-factor sign-in is on.")
        return redirect("accounts:security")
    if request.method == "POST" and action == "disable" and user.totp_enabled:
        if user.role in settings.REQUIRE_2FA_ROLES:
            messages.error(request, "Two-factor sign-in is required for your role.")
        elif totp.verify(totp.decrypt(user.totp_secret_enc), request.POST.get("code", ""), user.totp_last_step) is None:
            messages.error(request, "Enter a current code from your app to switch it off.")
        else:
            user.totp_secret_enc, user.totp_enabled, user.totp_last_step = "", False, -1
            user.save(update_fields=["totp_secret_enc", "totp_enabled", "totp_last_step"])
            record("auth.2fa_disabled", user, user)
            messages.info(request, "Two-factor sign-in is off.")
        return redirect("accounts:security")
    ctx = {"enabled": user.totp_enabled, "required": user.role in settings.REQUIRE_2FA_ROLES}
    pending_enc = request.session.get("totp_pending")
    if pending_enc and not user.totp_enabled:
        secret = totp.decrypt(pending_enc)
        uri = totp.provisioning_uri(secret, user.email)
        ctx.update(secret=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)), qr=totp.qr_svg(uri))
    return render(request, "accounts/security.html", ctx)


# ---------- One-time link to set a password (invited lawyers) ----------

@require_http_methods(["GET", "POST"])
def set_password(request, uidb64, token):
    from django.contrib.auth.forms import SetPasswordForm
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_str
    from django.utils.http import urlsafe_base64_decode

    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)), is_active=True)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None
    if user is None or not default_token_generator.check_token(user, token):
        messages.error(request, "This link is not valid any more. Ask the Fallbrücke team for a new one.")
        return redirect("accounts:sign_in")
    if request.user.is_authenticated:
        logout(request)
    form = SetPasswordForm(user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()  # changing the password also makes this link stop working
        record("auth.password_set_from_invite", user, user)
        messages.success(request, "Your password is set. Please sign in.")
        return redirect("accounts:sign_in")
    return render(request, "accounts/set_password.html", {"form": form, "person": user})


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
