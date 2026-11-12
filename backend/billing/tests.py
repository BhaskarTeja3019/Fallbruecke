import hashlib
import hmac
import json
import time
from datetime import timedelta
from unittest import mock

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import User
from cases.tests import make_lawyer

from . import services, stripe_api
from .models import Subscription, WebhookEvent

SECRET = "whsec_test_123"


def signed(payload: dict, secret=SECRET, ts=None):
    body = json.dumps(payload).encode()
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return body, f"t={ts},v1={sig}"


class PlanTests(TestCase):
    def setUp(self):
        self.lp = make_lawyer("kessler")
        self.c = Client()
        self.c.force_login(self.lp.user)

    def test_new_lawyer_is_on_free_without_ai_brief(self):
        self.assertEqual(services.effective(self.lp).plan.code, "free")
        self.assertFalse(services.has_feature(self.lp.user, "ai_brief"))

    def test_pro_unlocks_the_brief(self):
        services.set_plan(self.lp, "pro", self.lp.user, Subscription.Source.ADMIN)
        self.assertTrue(services.has_feature(self.lp.user, "ai_brief"))

    def test_people_never_get_lawyer_features(self):
        person = User.objects.create_user("p@example.com", "x" * 12, full_name="P")
        self.assertFalse(services.has_feature(person, "ai_brief"))

    def test_failed_payment_falls_back_to_free(self):
        services.set_plan(self.lp, "pro", None, Subscription.Source.STRIPE, status=Subscription.Status.PAST_DUE)
        self.assertEqual(services.effective(self.lp).plan.code, "free")

    def test_expired_stripe_period_falls_back_to_free(self):
        services.set_plan(self.lp, "pro", None, Subscription.Source.STRIPE, current_period_end=timezone.now() - timedelta(days=2))
        self.assertEqual(services.effective(self.lp).plan.code, "free")

    @override_settings(BILLING_PILOT_FREE_PRO=True)
    def test_pilot_gives_pro_free(self):
        eff = services.effective(self.lp)
        self.assertEqual((eff.plan.code, eff.how, eff.label), ("pro", "pilot", "Pilot"))

    def test_kanzlei_shares_pro_features_with_colleagues(self):
        colleague = make_lawyer("berger")
        sub = services.set_plan(self.lp, "kanzlei", self.lp.user, Subscription.Source.ADMIN)
        self.assertIsNone(services.add_member(sub, "berger@example.com", self.lp.user))
        eff = services.effective(colleague)
        self.assertEqual((eff.plan.code, eff.how), ("kanzlei", "team"))
        self.assertIn("no lawyer account", services.add_member(sub, "nobody@example.com", self.lp.user).lower())
        services.set_plan(self.lp, "free", self.lp.user, Subscription.Source.FREE)
        self.assertEqual(services.effective(colleague).plan.code, "free")

    def test_plan_page_shows_flat_prices(self):
        r = self.c.get("/lawyer/plan/")
        self.assertContains(r, "€79")
        self.assertContains(r, "never changes your ranking")

    @override_settings(DEMO_MODE=True, STRIPE_SECRET_KEY="")
    def test_demo_switch_without_stripe(self):
        self.c.post("/lawyer/plan/checkout/", {"plan": "pro"})
        self.assertEqual(services.effective(self.lp).plan.code, "pro")
        self.assertEqual(Subscription.objects.get(lawyer=self.lp).source, Subscription.Source.DEMO)

    @override_settings(DEMO_MODE=False, STRIPE_SECRET_KEY="")
    def test_no_switch_without_stripe_outside_demo(self):
        self.c.post("/lawyer/plan/checkout/", {"plan": "pro"})
        self.assertEqual(services.effective(self.lp).plan.code, "free")

    def test_free_lawyer_cannot_start_a_brief(self):
        r = self.c.post("/lawyer/cases/00000000-0000-0000-0000-000000000000/agents/brief/")
        self.assertIn(r.status_code, (302, 404))  # 404: no mandate; never a started job


class StripeTests(TestCase):
    def setUp(self):
        self.lp = make_lawyer("kessler")

    @override_settings(STRIPE_SECRET_KEY="sk_live_abc", STRIPE_PRICE_PRO="price_1", STRIPE_PRICE_KANZLEI="price_2")
    def test_live_keys_are_refused(self):
        self.assertFalse(stripe_api.ready())
        with self.assertRaises(stripe_api.StripeError):
            stripe_api.create_portal("cus_1", "https://example.com")

    @override_settings(STRIPE_SECRET_KEY="sk_test_abc", STRIPE_PRICE_PRO="price_pro", STRIPE_PRICE_KANZLEI="price_k", DEMO_MODE=False)
    def test_checkout_redirects_to_stripe(self):
        c = Client()
        c.force_login(self.lp.user)
        with mock.patch.object(stripe_api, "_call", return_value={"url": "https://checkout.stripe.com/c/pay/cs_test_1"}) as call:
            r = c.post("/lawyer/plan/checkout/", {"plan": "pro"})
        self.assertEqual(r["Location"], "https://checkout.stripe.com/c/pay/cs_test_1")
        data = call.call_args.args[2]
        self.assertEqual(data["line_items"][0]["price"], "price_pro")
        self.assertEqual(data["client_reference_id"], str(self.lp.pk))

    def test_flatten_matches_stripe_form_encoding(self):
        flat = dict(stripe_api._flatten({"line_items": [{"price": "p", "quantity": 1}], "metadata": {"plan": "pro"}, "x": True}))
        self.assertEqual(flat, {"line_items[0][price]": "p", "line_items[0][quantity]": "1", "metadata[plan]": "pro", "x": "true"})

    def test_signature_check(self):
        body, header = signed({"id": "evt_1"})
        self.assertTrue(stripe_api.verify_signature(body, header, SECRET))
        self.assertFalse(stripe_api.verify_signature(body, header, "whsec_other"))
        old_body, old_header = signed({"id": "evt_1"}, ts=int(time.time()) - 3600)
        self.assertFalse(stripe_api.verify_signature(old_body, old_header, SECRET))

    @override_settings(STRIPE_WEBHOOK_SECRET=SECRET, STRIPE_PRICE_PRO="price_pro", STRIPE_PRICE_KANZLEI="price_k")
    def test_webhook_flow(self):
        c = Client()
        bad = c.post("/billing/stripe/webhook/", data=b"{}", content_type="application/json", HTTP_STRIPE_SIGNATURE="t=1,v1=x")
        self.assertEqual(bad.status_code, 400)
        done = {"id": "evt_a", "type": "checkout.session.completed", "livemode": False,
                "data": {"object": {"client_reference_id": str(self.lp.pk), "customer": "cus_9", "subscription": "sub_9", "metadata": {"plan": "pro"}}}}
        body, header = signed(done)
        self.assertEqual(c.post("/billing/stripe/webhook/", data=body, content_type="application/json", HTTP_STRIPE_SIGNATURE=header).status_code, 200)
        self.assertEqual(services.effective(self.lp).plan.code, "pro")
        # the same event again changes nothing
        c.post("/billing/stripe/webhook/", data=body, content_type="application/json", HTTP_STRIPE_SIGNATURE=header)
        self.assertEqual(WebhookEvent.objects.count(), 1)
        cancelled = {"id": "evt_b", "type": "customer.subscription.deleted", "livemode": False,
                     "data": {"object": {"id": "sub_9", "customer": "cus_9", "status": "canceled", "items": {"data": [{"price": {"id": "price_pro"}}]}}}}
        body, header = signed(cancelled)
        c.post("/billing/stripe/webhook/", data=body, content_type="application/json", HTTP_STRIPE_SIGNATURE=header)
        self.assertEqual(services.effective(self.lp).plan.code, "free")

    @override_settings(STRIPE_WEBHOOK_SECRET=SECRET)
    def test_live_events_are_refused(self):
        body, header = signed({"id": "evt_live", "type": "checkout.session.completed", "livemode": True, "data": {"object": {}}})
        r = Client().post("/billing/stripe/webhook/", data=body, content_type="application/json", HTTP_STRIPE_SIGNATURE=header)
        self.assertEqual(r.status_code, 400)
