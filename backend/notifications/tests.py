from datetime import timedelta
from django.urls import reverse

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from cases import followups, services
from cases.models import Case, Mandate, Proposal
from cases.tests import H, Base, make_lawyer

from .models import Notification


@override_settings(MAX_PARALLEL_REQUESTS=3, REQUEST_RESPONSE_HOURS=72, REMINDER_AFTER_HOURS=(24, 48))
class FollowupTests(Base):
    def setUp(self):
        super().setUp()
        self.a, self.b, self.c = make_lawyer("kessler"), make_lawyer("berger"), make_lawyer("yilmaz")

    def send_to_all(self):
        with self.captureOnCommitCallbacks(execute=True):
            return [services.request_lawyer(self.case, self.owner, lp, ["summary", "messages"], 80, []) for lp in (self.a, self.b, self.c)]

    def test_up_to_three_lawyers_at_once_and_each_is_emailed(self):
        ms = self.send_to_all()
        self.assertTrue(all(m.expires_at for m in ms))
        self.assertEqual(len(mail.outbox), 3)
        with self.assertRaisesMessage(ValueError, "up to 3 lawyers"):
            services.request_lawyer(self.case, self.owner, make_lawyer("nowak"), ["summary"], 70, [])
        with self.assertRaisesMessage(ValueError, "already sent"):
            services.request_lawyer(self.case, self.owner, self.a, ["summary"], 70, [])

    def test_emails_contain_no_case_content(self):
        self.send_to_all()
        for m in mail.outbox:
            self.assertNotIn("dismissed by my employer", m.body)
            self.assertNotIn("Olga", m.body)
            self.assertIn("http://", m.body)

    def test_first_accept_wins_and_the_others_are_told(self):
        ma, mb, mc = self.send_to_all()
        services.clear_conflict(ma, self.a.user)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            services.decide_mandate(ma, self.a.user, True, "employment.dismissal")
        self.assertEqual(Mandate.objects.get(pk=mb.pk).status, Mandate.Status.TAKEN)
        self.assertEqual(Mandate.objects.get(pk=mc.pk).status, Mandate.Status.TAKEN)
        self.assertEqual({m.to[0] for m in mail.outbox}, {self.owner.email, self.b.user.email, self.c.user.email})
        self.assertTrue(Notification.objects.filter(user=self.b.user, kind="request.taken").exists())
        # the late lawyer can no longer open the file, and cannot accept any more
        late = self.client_for(self.b.user)
        self.assertEqual(late.get(f"/lawyer/cases/{self.case.pk}/", **H).status_code, 404)
        with self.assertRaises(ValueError):
            services.decide_mandate(Mandate.objects.get(pk=mb.pk), self.b.user, True)

    def test_late_lawyer_can_send_a_proposal_the_person_sees(self):
        ma, mb, _ = self.send_to_all()
        services.clear_conflict(ma, self.a.user)
        services.decide_mandate(ma, self.a.user, True)
        late = self.client_for(self.b.user)
        self.assertContains(late.get("/lawyer/", **H), "also interested")
        r = late.post(f"/lawyer/requests/{mb.pk}/interest/", {"proposal": "too short"}, **H)
        self.assertFalse(Proposal.objects.exists())
        text = "I could start next week and have handled many dismissal cases like this one in Berlin."
        late.post(f"/lawyer/requests/{mb.pk}/interest/", {"proposal": text}, **H)
        p = Proposal.objects.get()
        self.assertNotIn("handled many", p.body_enc)  # stored encrypted
        page = self.client_for(self.owner).get(f"/app/cases/{self.case.pk}/lawyers/", **H)
        self.assertContains(page, "handled many dismissal cases")
        self.assertTrue(Notification.objects.filter(user=self.owner, kind="proposal.new").exists())
        with self.assertRaises(ValueError):
            followups.submit_proposal(Mandate.objects.get(pk=mb.pk), self.b.user, text)
        self.assertEqual(r.status_code, 200)

    def test_decline_needs_a_reason_the_person_sees(self):
        ma, mb, _ = self.send_to_all()
        with self.assertRaisesMessage(ValueError, "choose a reason"):
            services.decide_mandate(ma, self.a.user, False)
        with self.assertRaisesMessage(ValueError, "at least"):
            services.decide_mandate(ma, self.a.user, False, reason="busy", reason_code="other")
        services.decide_mandate(ma, self.a.user, False, reason="Fully booked until March.", reason_code="capacity")
        ma.refresh_from_db()
        self.assertEqual(ma.decline_reason, "No capacity at the moment: Fully booked until March.")
        note = Notification.objects.get(user=self.owner, kind="request.declined")
        self.assertIn("Fully booked", note.body)
        self.assertEqual(Case.objects.get(pk=self.case.pk).status, Case.Status.SHARED)  # two requests still open

    def test_reminders_then_expiry(self):
        (ma,) = [services.request_lawyer(self.case, self.owner, self.a, ["summary"], 80, [])]
        start = ma.created_at
        self.assertEqual(followups.sweep(start + timedelta(hours=10)), {"reminded": 0, "expired": 0})
        self.assertEqual(followups.sweep(start + timedelta(hours=25))["reminded"], 1)
        self.assertEqual(followups.sweep(start + timedelta(hours=26))["reminded"], 0)  # not twice for the same step
        self.assertEqual(followups.sweep(start + timedelta(hours=49))["reminded"], 1)
        self.assertEqual(Notification.objects.filter(user=self.a.user, kind="request.reminder").count(), 2)
        self.assertEqual(followups.sweep(start + timedelta(hours=73))["expired"], 1)
        ma.refresh_from_db()
        self.assertEqual(ma.status, Mandate.Status.EXPIRED)
        self.assertEqual(Case.objects.get(pk=self.case.pk).status, Case.Status.CONFIRMED)
        self.assertTrue(Notification.objects.filter(user=self.owner, kind="request.expired_person").exists())

    def test_withdraw_one_keeps_the_others(self):
        ma, mb, _ = self.send_to_all()
        r = self.client_for(self.owner).post(f"/app/cases/{self.case.pk}/lawyers/withdraw/", {"mandate": mb.pk}, **H)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Mandate.objects.get(pk=mb.pk).status, Mandate.Status.WITHDRAWN)
        self.assertEqual(Mandate.objects.get(pk=ma.pk).status, Mandate.Status.REQUESTED)
        self.assertTrue(Notification.objects.filter(user=self.b.user, kind="request.withdrawn").exists())

    def test_notification_page_and_bell(self):
        self.send_to_all()
        c = self.client_for(self.a.user)
        page = c.get("/notifications/", **H)
        self.assertContains(page, "New case request")
        note = Notification.objects.filter(user=self.a.user).first()
        r = c.get(f"/notifications/{note.pk}/", **H)
        self.assertEqual(r["Location"], f"/lawyer/cases/{self.case.pk}/")
        self.assertIsNotNone(Notification.objects.get(pk=note.pk).read_at)
        other = Notification.objects.create(user=self.owner, kind="x", title="Not yours")
        self.assertEqual(c.get(f"/notifications/{other.pk}/", **H)["Location"], "/notifications/")


class SendFollowupsCommandTests(Base):
    def test_command_runs(self):
        from io import StringIO

        from django.core.management import call_command

        out = StringIO()
        call_command("send_followups", stdout=out)
        self.assertIn("Reminders sent: 0", out.getvalue())
        self.assertLess(timezone.now(), timezone.now() + timedelta(seconds=1))


@override_settings(MAX_PARALLEL_REQUESTS=6, REQUEST_RESPONSE_HOURS=72, REMINDER_AFTER_HOURS=(24, 48),
                   URGENT_DEADLINE_DAYS=7, URGENT_RESPONSE_HOURS=24, URGENT_REMINDER_AFTER_HOURS=(4, 12))
class LawyerAlertTests(Base):
    """Every chosen lawyer is told at once by email and in the app; urgent cases get a shorter window and earlier reminders."""

    def setUp(self):
        super().setUp()
        self.lawyers = [make_lawyer(f"alert{i}") for i in range(6)]

    def send(self):
        with self.captureOnCommitCallbacks(execute=True):
            return [services.request_lawyer(self.case, self.owner, lp, ["summary"], 80, []) for lp in self.lawyers]

    def test_six_lawyers_get_an_email_and_an_in_app_notice(self):
        ms = self.send()
        self.assertEqual(len(mail.outbox), 6)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), sorted(lp.user.email for lp in self.lawyers))
        for m in ms:
            n = m.notice
            self.assertIsNotNone(n)
            self.assertIsNotNone(n.emailed_at)
            self.assertIn("first to accept", n.body)

    def test_urgent_case_has_24h_window_and_early_reminders(self):
        today = timezone.localdate()
        services.save_answers(self.case, self.owner, {"received_date": (today - timedelta(days=18)).isoformat()})
        self.case.refresh_from_db()
        self.assertTrue(followups.is_urgent(self.case))
        (m, *_) = self.send()
        self.assertLessEqual((m.expires_at - m.created_at), timedelta(hours=24, minutes=1))
        self.assertIn("URGENT", m.notice.title)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            stats = followups.sweep(now=m.created_at + timedelta(hours=5))
        self.assertEqual(stats["reminded"], 6)
        self.assertEqual(len(mail.outbox), 6)
        self.assertIn("URGENT Reminder", mail.outbox[0].subject)

    def test_normal_case_keeps_72h_and_first_reminder_after_24h(self):
        (m, *_) = self.send()
        self.assertGreater(m.expires_at - m.created_at, timedelta(hours=70))
        self.assertEqual(followups.sweep(now=m.created_at + timedelta(hours=5))["reminded"], 0)
        self.assertEqual(followups.sweep(now=m.created_at + timedelta(hours=25))["reminded"], 6)

    def test_person_sees_that_lawyers_were_emailed(self):
        self.send()
        c = self.client_for(self.owner)
        page = c.get(reverse("cases:lawyers", args=[self.case.pk])).content.decode()
        self.assertIn("Email sent", page)
        self.assertIn("In-app notice", page)
