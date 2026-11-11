"""Which plan applies to a lawyer, and what it unlocks."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone as dt_tz

from django.conf import settings

from audit.models import record

from . import plans
from .models import Subscription


@dataclass
class Effective:
    plan: plans.Plan
    how: str  # own | team | pilot | free
    subscription: Subscription | None = None

    @property
    def label(self) -> str:
        return "Pilot" if self.how == "pilot" else self.plan.name


def subscription_for(lawyer) -> Subscription:
    sub, _ = Subscription.objects.get_or_create(lawyer=lawyer)
    return sub


def effective(lawyer) -> Effective:
    if lawyer is None:
        return Effective(plans.PLANS["free"], "free")
    if settings.BILLING_PILOT_FREE_PRO:
        return Effective(plans.PLANS["pro"], "pilot", getattr(lawyer, "subscription", None))
    sub = Subscription.objects.filter(lawyer=lawyer).first()
    if sub and sub.plan != "free" and sub.is_good_standing:
        return Effective(sub.plan_obj, "own", sub)
    team = (Subscription.objects.filter(members=lawyer, plan="kanzlei", status__in=[Subscription.Status.ACTIVE, Subscription.Status.TRIALING])
            .select_related("lawyer__user").first())
    if team and team.is_good_standing:
        return Effective(team.plan_obj, "team", team)
    return Effective(plans.PLANS["free"], "free", sub)


def has_feature(user, feature: str) -> bool:
    if not getattr(user, "is_authenticated", False) or not user.is_lawyer:
        return False
    lawyer = getattr(user, "lawyer", None)
    return feature in effective(lawyer).plan.features


def set_plan(lawyer, plan_code: str, actor, source: str, **fields) -> Subscription:
    sub = subscription_for(lawyer)
    before = sub.plan
    sub.plan = plans.get(plan_code).code
    sub.source = source if sub.plan != "free" else Subscription.Source.FREE
    sub.status = fields.pop("status", Subscription.Status.ACTIVE)
    for key, value in fields.items():
        setattr(sub, key, value)
    sub.save()
    if sub.plan != "kanzlei":
        sub.members.clear()
    record("billing.plan_changed", actor, None, lawyer=str(lawyer.pk), before=before, after=sub.plan, source=source)
    return sub


def add_member(sub: Subscription, email: str, actor) -> str | None:
    """Adds a colleague to a Kanzlei plan. Returns an error message, or None."""
    from lawyers.models import LawyerProfile

    if sub.plan != "kanzlei":
        return "Only the Kanzlei plan can include colleagues."
    member = LawyerProfile.objects.filter(user__email__iexact=email.strip(), user__is_active=True).first()
    if not member:
        return "No lawyer account with this email. Your colleague needs to register as a lawyer first."
    if member.pk == sub.lawyer_id:
        return "You are already on this plan."
    if sub.members.count() + 1 >= sub.plan_obj.seats:
        return f"The Kanzlei plan includes up to {sub.plan_obj.seats} lawyers."
    sub.members.add(member)
    record("billing.member_added", actor, None, lawyer=str(sub.lawyer_id), member=str(member.pk))
    return None


def remove_member(sub: Subscription, member_id, actor) -> None:
    sub.members.remove(*sub.members.filter(pk=member_id))
    record("billing.member_removed", actor, None, lawyer=str(sub.lawyer_id), member=str(member_id))


def from_timestamp(value) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(value), tz=dt_tz.utc)
    except (TypeError, ValueError):
        return None
