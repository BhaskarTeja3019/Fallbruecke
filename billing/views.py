import json
import logging

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from audit.models import record
from core.decorators import role_required

from . import plans, services, stripe_api
from .models import Subscription, WebhookEvent

log = logging.getLogger("aiadvocate")
lawyer_only = role_required("lawyer")


def _apply_stripe_subscription(sub: Subscription, stripe_sub: dict, plan_code: str | None = None):
    """Copies the state of a Stripe subscription onto ours."""
    price = ((stripe_sub.get("items") or {}).get("data") or [{}])[0].get("price", {}).get("id", "")
    plan = plans.by_stripe_price(price) or (plans.get(plan_code) if plan_code else None)
    status = stripe_sub.get("status", "")
    mapped = {"active": Subscription.Status.ACTIVE, "trialing": Subscription.Status.TRIALING,
              "past_due": Subscription.Status.PAST_DUE, "unpaid": Subscription.Status.PAST_DUE}.get(status, Subscription.Status.CANCELED)
    services.set_plan(
        sub.lawyer, plan.code if plan and mapped != Subscription.Status.CANCELED else "free", None, Subscription.Source.STRIPE,
        status=mapped if mapped != Subscription.Status.CANCELED else Subscription.Status.ACTIVE,
        stripe_subscription_id=stripe_sub.get("id", "") if mapped != Subscription.Status.CANCELED else "",
        stripe_customer_id=stripe_sub.get("customer", "") or sub.stripe_customer_id,
        current_period_end=services.from_timestamp(stripe_sub.get("current_period_end")),
        cancel_at_period_end=bool(stripe_sub.get("cancel_at_period_end")),
    )


@lawyer_only
@require_GET
def plan(request):
    lawyer = request.user.lawyer
    sub = services.subscription_for(lawyer)
    session_id = request.GET.get("session_id", "")
    if session_id and stripe_api.ready():
        # Back from Stripe Checkout: read the session so the plan updates even without a webhook (local laptop).
        try:
            session = stripe_api.get_checkout(session_id)
            if session.get("client_reference_id") == str(lawyer.pk) and session.get("status") == "complete" and isinstance(session.get("subscription"), dict):
                _apply_stripe_subscription(sub, session["subscription"], (session.get("metadata") or {}).get("plan"))
                messages.success(request, "Thank you. Your plan is active.")
            return redirect("billing:plan")
        except stripe_api.StripeError as exc:
            messages.error(request, str(exc))
    eff = services.effective(lawyer)
    ready, why = stripe_api.key_status()
    return render(request, "billing/plan.html", {
        "eff": eff, "sub": sub, "plans": [plans.PLANS[c] for c in plans.ORDER], "features": plans.FEATURES,
        "stripe_ready": ready, "stripe_status": why, "pilot": settings.BILLING_PILOT_FREE_PRO,
        "members": sub.members.select_related("user") if sub.plan == "kanzlei" else [],
        "team_owner": eff.subscription.lawyer.user if eff.how == "team" and eff.subscription else None,
    })


@lawyer_only
@require_POST
def checkout(request):
    plan_obj = plans.get(request.POST.get("plan", ""))
    if not plan_obj.is_paid:
        return redirect("billing:plan")
    lawyer = request.user.lawyer
    sub = services.subscription_for(lawyer)
    if not stripe_api.ready():
        if settings.DEMO_MODE:
            services.set_plan(lawyer, plan_obj.code, request.user, Subscription.Source.DEMO)
            messages.success(request, f"Demo: you are now on {plan_obj.name}. No payment was taken.")
        else:
            messages.error(request, stripe_api.key_status()[1])
        return redirect("billing:plan")
    if sub.stripe_subscription_id and sub.plan != "free":
        messages.info(request, "You already have a paid plan. Use “Manage billing” to change it.")
        return redirect("billing:plan")
    base = request.build_absolute_uri(reverse("billing:plan"))
    try:
        session = stripe_api.create_checkout(price=plan_obj.stripe_price, lawyer_id=str(lawyer.pk), email=request.user.email,
                                             customer=sub.stripe_customer_id, plan=plan_obj.code,
                                             success_url=base + "?session_id={CHECKOUT_SESSION_ID}", cancel_url=base + "?cancelled=1")
    except stripe_api.StripeError as exc:
        messages.error(request, str(exc))
        return redirect("billing:plan")
    record("billing.checkout_started", request.user, None, plan=plan_obj.code)
    return redirect(session["url"])


@lawyer_only
@require_POST
def portal(request):
    sub = services.subscription_for(request.user.lawyer)
    if not (stripe_api.ready() and sub.stripe_customer_id):
        messages.error(request, "There is no Stripe billing account for you yet.")
        return redirect("billing:plan")
    try:
        session = stripe_api.create_portal(sub.stripe_customer_id, request.build_absolute_uri(reverse("billing:plan")))
    except stripe_api.StripeError as exc:
        messages.error(request, str(exc))
        return redirect("billing:plan")
    return redirect(session["url"])


@lawyer_only
@require_POST
def downgrade(request):
    """Back to Free. With Stripe, cancelling happens in the Stripe portal instead."""
    sub = services.subscription_for(request.user.lawyer)
    if sub.source == Subscription.Source.STRIPE and sub.stripe_subscription_id:
        messages.info(request, "Cancel your paid plan under “Manage billing”. It stays active until the end of the paid month.")
    else:
        services.set_plan(request.user.lawyer, "free", request.user, Subscription.Source.FREE)
        messages.info(request, "You are on the Free plan now.")
    return redirect("billing:plan")


@lawyer_only
@require_POST
def team(request):
    sub = services.subscription_for(request.user.lawyer)
    if request.POST.get("remove"):
        services.remove_member(sub, request.POST["remove"], request.user)
        messages.info(request, "Colleague removed from your plan.")
    else:
        error = services.add_member(sub, request.POST.get("email", ""), request.user)
        if error:
            messages.error(request, error)
        else:
            messages.success(request, "Colleague added. They have the Kanzlei features now.")
    return redirect(reverse("billing:plan") + "#team")


@csrf_exempt
@require_POST
def webhook(request):
    payload = request.body
    if not stripe_api.verify_signature(payload, request.headers.get("Stripe-Signature", ""), settings.STRIPE_WEBHOOK_SECRET):
        return HttpResponseBadRequest("bad signature")
    try:
        event = json.loads(payload.decode())
    except ValueError:
        return HttpResponseBadRequest("bad payload")
    if event.get("livemode"):
        log.warning("Stripe live-mode event refused: %s", event.get("id"))
        return HttpResponseBadRequest("live mode is not allowed")
    with transaction.atomic():
        _, created = WebhookEvent.objects.get_or_create(id=str(event.get("id", ""))[:80], defaults={"type": str(event.get("type", ""))[:80]})
        if not created:
            return HttpResponse("already handled")
        obj = (event.get("data") or {}).get("object") or {}
        kind = event.get("type", "")
        from lawyers.models import LawyerProfile

        if kind == "checkout.session.completed":
            lawyer = LawyerProfile.objects.filter(pk=obj.get("client_reference_id") or 0).first()
            if lawyer:
                sub = services.subscription_for(lawyer)
                sub.stripe_customer_id = obj.get("customer") or sub.stripe_customer_id
                sub.stripe_subscription_id = obj.get("subscription") or sub.stripe_subscription_id
                sub.save(update_fields=["stripe_customer_id", "stripe_subscription_id", "updated_at"])
                services.set_plan(lawyer, (obj.get("metadata") or {}).get("plan", "free"), None, Subscription.Source.STRIPE,
                                  stripe_customer_id=sub.stripe_customer_id, stripe_subscription_id=sub.stripe_subscription_id)
        elif kind in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted"):
            sub = Subscription.objects.filter(stripe_subscription_id=obj.get("id", "-")).first()
            if sub is None:
                lawyer = LawyerProfile.objects.filter(pk=(obj.get("metadata") or {}).get("lawyer") or 0).first()
                sub = services.subscription_for(lawyer) if lawyer else None
            if sub:
                if kind.endswith("deleted"):
                    obj = {**obj, "status": "canceled"}
                _apply_stripe_subscription(sub, obj, (obj.get("metadata") or {}).get("plan"))
        elif kind == "invoice.payment_failed":
            Subscription.objects.filter(stripe_subscription_id=obj.get("subscription", "-")).update(status=Subscription.Status.PAST_DUE)
    return HttpResponse("ok")
