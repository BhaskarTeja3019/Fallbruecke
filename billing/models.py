from django.db import models
from django.utils import timezone

from . import plans


class Subscription(models.Model):
    """A lawyer's plan. One per lawyer; a Kanzlei plan can include colleagues as members."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        TRIALING = "trialing", "Trial"
        PAST_DUE = "past_due", "Payment failed"
        CANCELED = "canceled", "Cancelled"

    class Source(models.TextChoices):
        FREE = "free", "Free plan"
        STRIPE = "stripe", "Stripe (test mode)"
        DEMO = "demo", "Demo switch"
        ADMIN = "admin", "Set by an admin"

    lawyer = models.OneToOneField("lawyers.LawyerProfile", on_delete=models.CASCADE, related_name="subscription")
    plan = models.CharField(max_length=20, default="free")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.FREE)
    stripe_customer_id = models.CharField(max_length=64, blank=True)
    stripe_subscription_id = models.CharField(max_length=64, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    members = models.ManyToManyField("lawyers.LawyerProfile", blank=True, related_name="team_plans")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.lawyer} · {self.plan}"

    @property
    def plan_obj(self) -> "plans.Plan":
        return plans.get(self.plan)

    @property
    def is_good_standing(self) -> bool:
        if self.status not in (self.Status.ACTIVE, self.Status.TRIALING):
            return False
        return not (self.current_period_end and self.current_period_end < timezone.now() and self.source == self.Source.STRIPE)


class WebhookEvent(models.Model):
    """Stripe events already handled (Stripe can send the same event more than once)."""

    id = models.CharField(primary_key=True, max_length=80)
    type = models.CharField(max_length=80)
    received_at = models.DateTimeField(auto_now_add=True)
