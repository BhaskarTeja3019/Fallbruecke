import json
import time

import httpx
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings

from accounts import totp
from accounts.models import User
from cases import services
from cases.models import Case
from intelligence import llm
from lawyers.models import LawyerProfile

from . import interviewer, jobs
from .models import AgentJob, InterviewTurn
from .reader import read_with_ai
from .reviewer import Reviewer

H = {"HTTP_HOST": "localhost"}


def mock_llm(answer):
    def handler(request):
        content = json.dumps(answer) if not isinstance(answer, str) else answer
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return httpx.MockTransport(handler)


class ReviewerTests(TestCase):
    def test_removes_advice_invented_facts_and_links(self):
        r = Reviewer("Letter dated 10.10.2026. Rent 890,00 EUR to 980,00 EUR.")
        out = r.text("The letter is dated 10 October 2026. The new rent is 980,00 €. Your landlord must pay 500 €. "
                     "The increase is invalid. See https://evil.example for details. The meeting was on 3 March 2026.")
        self.assertIn("10 October 2026", out)
        self.assertIn("980,00", out)
        self.assertNotIn("500", out)
        self.assertNotIn("invalid", out)
        self.assertNotIn("evil", out)
        self.assertNotIn("3 March", out)
        self.assertEqual(len(r.review.removed_advice), 1)
        self.assertEqual(len(r.review.removed_unsupported), 2)


@override_settings(AI_PROVIDER="llm", AI_BASE_URL="http://localhost:11434/v1", AI_MODEL="test")
class ReaderTests(TestCase):
    def tearDown(self):
        llm._transport = None

    def test_keeps_only_fields_backed_by_quotes(self):
        llm._transport = mock_llm({
            "letter_date": {"value": "2026-10-10", "quote": "Berlin, den 10.10.2026"},
            "sender": {"value": "Nordlicht Logistik GmbH", "quote": "Nordlicht Logistik GmbH"},
            "end_date": {"value": "2026-12-31", "quote": "zum 30.11.2026"},  # value not in quote -> dropped
            "effective_date": {"value": "2027-01-01", "quote": "words that are not in the letter"},  # invented -> dropped
        })
        fields = read_with_ai("Nordlicht Logistik GmbH\nBerlin, den 10.10.2026\nKündigung zum 30.11.2026", [])
        self.assertEqual(set(fields), {"letter_date", "sender"})


class InterviewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("p@example.com", "x" * 12, full_name="Paula Person")
        self.case = services.create_case(self.user, "Dismissal", "I was dismissed by my employer.", "en", "Berlin")
        services.update_story_and_type(self.case, self.user, self.case.story, "employment.dismissal")

    def test_answer_confirm_save_and_advice_question(self):
        first = interviewer.start(self.case)
        self.assertEqual(first.question_key, "other_party")
        interviewer.answer(self.case, "Nordlicht Logistik GmbH")
        self.assertIsNotNone(interviewer.proposed_turn(self.case))
        self.assertNotIn("other_party", Case.objects.get(pk=self.case.pk).facts)  # nothing saved before confirmation
        interviewer.confirm(self.case, True)
        case = Case.objects.get(pk=self.case.pk)
        self.assertEqual(case.facts["other_party"], "Nordlicht Logistik GmbH")
        interviewer.answer(case, "Will I win this case?")
        case = Case.objects.get(pk=self.case.pk)
        self.assertIn("Will I win this case?", case.facts["questions_for_lawyer_from_person"])
        last = case.interview.filter(role="assistant").last()
        self.assertIn("can't judge your chances", last.text)

    def test_skip_and_sensitive_consent(self):
        interviewer.start(self.case)
        for _ in range(12):  # skip until the sensitive question
            asked = self.case.interview.filter(state=InterviewTurn.State.ASKED).last()
            if not asked or asked.question_key == "special_protection":
                break
            interviewer.answer(self.case, "skip")
        interviewer.answer(self.case, "I am pregnant")
        error = interviewer.confirm(self.case, True, sensitive_ok=False)
        self.assertIn("sensitive", error)
        interviewer.confirm(self.case, True, sensitive_ok=True)
        case = Case.objects.get(pk=self.case.pk)
        self.assertEqual(case.facts["special_protection"], "pregnancy")
        self.assertIsNotNone(case.sensitive_consent_at)

    def test_chat_endpoint(self):
        c = Client()
        c.force_login(self.user)
        r = c.get(f"/app/cases/{self.case.pk}/interview/", **H)
        self.assertContains(r, "Intake assistant")
        r = c.post(f"/app/cases/{self.case.pk}/interview/answer/", {"action": "answer", "text": "Nordlicht GmbH"}, HTTP_HX_REQUEST="true", **H)
        self.assertContains(r, "I understood: Nordlicht GmbH")


class JobTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("p@example.com", "x" * 12, full_name="Paula Person")
        self.case = services.create_case(self.user, "My case", "My employer fired me with a termination letter.", "en", "Berlin")
        services.upload_evidence(self.case, self.user, SimpleUploadedFile("k.txt", "Nordlicht GmbH\nBerlin, den 10.10.2026\nKündigung".encode()), "letter")

    def test_case_prep_runs_all_steps(self):
        job = jobs.start(self.case, AgentJob.Kind.CASE_PREP, self.user)
        self.assertEqual(job.status, AgentJob.Status.DONE)
        self.assertTrue(all(s["status"] == "done" for s in job.steps), job.steps)
        self.assertIsNotNone(job.analysis)
        case = Case.objects.get(pk=self.case.pk)
        self.assertEqual(case.case_type, "employment.dismissal")
        self.assertEqual(case.title, "A letter from your employer ending your job")

    @override_settings(AI_JOBS_PER_HOUR=1)
    def test_rate_limit(self):
        jobs.start(self.case, AgentJob.Kind.CASE_PREP, self.user)
        with self.assertRaises(jobs.TooManyJobs):
            jobs.start(self.case, AgentJob.Kind.CASE_PREP, self.user)

    def test_lawyer_brief_needs_conflict_check(self):
        u = User.objects.create_user("l@example.com", "x" * 12, full_name="Lara Lawyer", role="lawyer")
        lp = LawyerProfile.objects.create(user=u, firm_name="F", areas=["employment"], languages=["en"], verification="verified")
        from billing.models import Subscription

        Subscription.objects.create(lawyer=lp, plan="pro")  # the brief is a Lawyer Pro feature
        jobs.start(self.case, AgentJob.Kind.CASE_PREP, self.user)
        m = services.request_lawyer(Case.objects.get(pk=self.case.pk), self.user, lp, ["summary", "messages"], 80, [])
        c = Client()
        c.force_login(u)
        self.assertEqual(c.post(f"/lawyer/cases/{self.case.pk}/agents/brief/", **H).status_code, 404)
        services.clear_conflict(m, u)
        c.post(f"/lawyer/cases/{self.case.pk}/agents/brief/", **H)
        job = AgentJob.objects.get(kind=AgentJob.Kind.LAWYER_BRIEF)
        self.assertEqual(job.status, AgentJob.Status.DONE)
        self.assertIn("Dear Paula Person", job.result["draft_message"])
        r = c.get(f"/lawyer/cases/{self.case.pk}/", **H)
        self.assertContains(r, "Draft first message to the client")

    def test_brief_is_locked_on_the_free_plan(self):
        u = User.objects.create_user("f@example.com", "x" * 12, full_name="Fritz Free", role="lawyer")
        lp = LawyerProfile.objects.create(user=u, firm_name="F", areas=["employment"], languages=["en"], verification="verified")
        jobs.start(self.case, AgentJob.Kind.CASE_PREP, self.user)
        m = services.request_lawyer(Case.objects.get(pk=self.case.pk), self.user, lp, ["summary", "messages"], 80, [])
        services.clear_conflict(m, u)
        c = Client()
        c.force_login(u)
        r = c.post(f"/lawyer/cases/{self.case.pk}/agents/brief/", **H)
        self.assertRedirects(r, "/lawyer/plan/", fetch_redirect_response=False)
        self.assertFalse(AgentJob.objects.filter(kind=AgentJob.Kind.LAWYER_BRIEF).exists())
        self.assertContains(c.get(f"/lawyer/cases/{self.case.pk}/", **H), "Part of Lawyer Pro")


class CloudGuardTests(TestCase):
    @override_settings(AI_PROVIDER="llm", AI_BASE_URL="https://api.mistral.ai/v1", AI_ALLOW_REMOTE=False)
    def test_cloud_blocked_unless_allowed(self):
        with self.assertRaises(llm.LlmError):
            llm.chat_completion(llm.llm_config(), [{"role": "user", "content": "x"}])

    @override_settings(AI_PROVIDER="llm", AI_BASE_URL="https://api.example-us.com/v1", AI_ALLOW_REMOTE=True, AI_REMOTE_HOSTS=["api.mistral.ai"])
    def test_cloud_host_must_be_listed(self):
        ok, why = llm.remote_allowed(llm.llm_config())
        self.assertFalse(ok)
        self.assertIn("not on the allowed list", why)

    @override_settings(AI_PROVIDER="llm", AI_BASE_URL="http://localhost.attacker.example/v1", AI_ALLOW_REMOTE=False)
    def test_lookalike_localhost_is_not_local(self):
        self.assertFalse(llm.llm_config().is_local)
        self.assertFalse(llm.remote_allowed(llm.llm_config())[0])

    @override_settings(AI_PROVIDER="llm", AI_BASE_URL="https://api.mistral.ai/v1", AI_ALLOW_REMOTE=True, AI_REMOTE_HOSTS=["api.mistral.ai"])
    def test_listed_eu_host_allowed(self):
        self.assertTrue(llm.remote_allowed(llm.llm_config())[0])


class TwoFactorTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("law@example.com", "Sturdy-Pass-4821", full_name="Lara", role="lawyer")
        LawyerProfile.objects.create(user=self.user, firm_name="F", areas=["employment"], languages=["en"])
        self.secret = totp.new_secret()
        self.user.totp_secret_enc, self.user.totp_enabled = totp.encrypt(self.secret), True
        self.user.save()

    def test_totp_known_vector(self):
        # RFC 6238 test secret "12345678901234567890" at T=59 -> 94287082 (8 digits); 6-digit form = 287082
        secret = __import__("base64").b32encode(b"12345678901234567890").decode()
        self.assertIsNotNone(totp.verify(secret, "287082", now=59))

    def test_sign_in_needs_code_and_blocks_reuse(self):
        c = Client()
        r = c.post("/accounts/sign-in/", {"email": "law@example.com", "password": "Sturdy-Pass-4821"}, **H)
        self.assertEqual(r["Location"], "/accounts/sign-in/verify/")
        self.assertNotIn("_auth_user_id", c.session)
        code = totp._code(self.secret, totp.current_step())
        c.post("/accounts/sign-in/verify/", {"code": "000000" if code != "000000" else "111111"}, **H)
        self.assertNotIn("_auth_user_id", c.session)
        c.post("/accounts/sign-in/verify/", {"code": code}, **H)
        self.assertIn("_auth_user_id", c.session)
        c2 = Client()  # the same code cannot be used twice
        c2.post("/accounts/sign-in/", {"email": "law@example.com", "password": "Sturdy-Pass-4821"}, **H)
        c2.post("/accounts/sign-in/verify/", {"code": code}, **H)
        self.assertNotIn("_auth_user_id", c2.session)

    @override_settings(REQUIRE_2FA_ROLES=["lawyer"])
    def test_required_role_without_2fa_is_sent_to_setup(self):
        u = User.objects.create_user("new@example.com", "x" * 12, full_name="New", role="lawyer")
        LawyerProfile.objects.create(user=u, firm_name="F", areas=["employment"], languages=["en"])
        c = Client()
        c.force_login(u)
        r = c.get("/lawyer/", **H)
        self.assertEqual(r["Location"], "/accounts/security/")


class IdleTimeoutTests(TestCase):
    def test_signed_out_after_inactivity(self):
        u = User.objects.create_user("p@example.com", "x" * 12, full_name="P")
        c = Client()
        c.force_login(u)
        s = c.session
        s["last_seen"] = int(time.time()) - 3 * 3600
        s.save()
        r = c.get("/app/", **H)
        self.assertEqual(r["Location"], "/accounts/sign-in/")


class SpokenDateTests(TestCase):
    """Dates said out loud, as a voice transcript writes them."""

    def test_spoken_dates(self):
        from datetime import date

        from agents.interviewer import _parse_date
        from intelligence.extract import find_dates

        today = date(2026, 11, 24)
        for said in ("on the 18th of November 2026", "November 18th, 2026", "am 18. November 2026"):
            self.assertEqual(find_dates(said)[0][0], date(2026, 11, 18), said)
        self.assertEqual(_parse_date("it was the 18th of November", today), date(2026, 11, 18))
        self.assertEqual(_parse_date("am 18. November", today), date(2026, 11, 18))
        self.assertEqual(_parse_date("December 3rd", today), date(2025, 12, 3))  # not in the future
        self.assertEqual(_parse_date("vorgestern", today), date(2026, 11, 22))
        self.assertIsNone(_parse_date("may I ask something", today))
