import hashlib
import json

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from audit.models import AuditEvent, verify_chain
from lawyers.matching import match_lawyers
from lawyers.models import LawyerProfile

from . import services
from .models import Case, Evidence, Mandate

H = {"HTTP_HOST": "localhost"}


def make_lawyer(key, areas=("employment",), types=("employment.dismissal",), langs=("de", "en"), verified=True, **kw):
    u = User.objects.create_user(f"{key}@example.com", "x" * 12, full_name=key.title(), role="lawyer")
    defaults = dict(firm_name=f"{key} firm", areas=list(areas), specialist_titles=list(areas), case_types=list(types), languages=list(langs),
                    verification="verified" if verified else "pending")
    defaults.update(kw)
    lp = LawyerProfile.objects.create(user=u, **defaults)
    if verified:  # both checks done, as the admin workflow requires
        from datetime import date, timedelta

        from django.utils import timezone

        from lawyers.models import Verification

        Verification.objects.create(profile=lp, admitted_on=date(2015, 1, 1), chamber="Berlin", confirmed_titles=lp.specialist_titles,
                                    no_restrictions=True, directory_checked_at=timezone.now(), contact_channel="bea",
                                    contact_confirmed_at=timezone.now(), valid_until=date.today() + timedelta(days=365))
    return lp


class Base(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user("owner@example.com", "Sturdy-Pass-4821", full_name="Olga Owner")
        self.other = User.objects.create_user("other@example.com", "Sturdy-Pass-4821", full_name="Otto Other")
        self.case = services.create_case(self.owner, "Dismissal", "I was dismissed by my employer last week.", "en", "Berlin")
        services.update_story_and_type(self.case, self.owner, self.case.story, "employment.dismissal")
        services.save_answers(self.case, self.owner, {"received_date": "2026-10-20"})

    def client_for(self, user):
        c = Client()
        c.force_login(user)
        return c


class EncryptionTests(Base):
    def test_story_is_encrypted_at_rest(self):
        with connection.cursor() as cur:
            cur.execute("SELECT story_enc, facts_enc FROM cases_case WHERE id = %s", [self.case.pk.hex])
            story_enc, facts_enc = cur.fetchone()
        self.assertNotIn("dismissed", story_enc)
        self.assertNotIn("2026-10-20", facts_enc)
        self.assertIn("dismissed", Case.objects.get(pk=self.case.pk).story)

    def test_files_are_encrypted_and_fingerprinted(self):
        data = b"Kuendigung zum 31.12.2026"
        ev = services.upload_evidence(self.case, self.owner, SimpleUploadedFile("k.txt", data), "letter", hashlib.sha256(data).hexdigest())
        raw = (settings.EVIDENCE_ROOT / ev.stored_name).read_bytes()
        self.assertNotIn(b"Kuendigung", raw)
        self.assertEqual(services.read_evidence_file(ev), data)
        self.assertTrue(services.verify_ledger(self.case)["ok"])

    def test_fingerprint_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            services.upload_evidence(self.case, self.owner, SimpleUploadedFile("k.txt", b"abc"), "letter", "0" * 64)

    def test_tampered_file_is_detected(self):
        ev = services.upload_evidence(self.case, self.owner, SimpleUploadedFile("k.txt", b"original"), "letter")
        other = Case.objects.get(pk=self.case.pk)
        (settings.EVIDENCE_ROOT / ev.stored_name).write_bytes(other.cipher.encrypt_bytes(b"changed"))
        self.assertFalse(services.verify_ledger(self.case)["ok"])

    def test_delete_destroys_key_and_files(self):
        ev = services.upload_evidence(self.case, self.owner, SimpleUploadedFile("k.txt", b"secret"), "letter")
        path = settings.EVIDENCE_ROOT / ev.stored_name
        services.delete_case(self.case, self.owner)
        self.assertFalse(path.exists())
        self.assertFalse(Case.objects.filter(pk=self.case.pk).exists())


class AccessTests(Base):
    def test_owner_only(self):
        url = f"/app/cases/{self.case.pk}/"
        self.assertEqual(self.client_for(self.owner).get(url, **H).status_code, 200)
        self.assertEqual(self.client_for(self.other).get(url, **H).status_code, 404)
        self.assertEqual(Client().get(url, **H).status_code, 302)  # sign-in first

    def test_lawyer_needs_a_request_and_loses_access_on_withdraw(self):
        lp = make_lawyer("kessler")
        url = f"/lawyer/cases/{self.case.pk}/"
        lawyer = self.client_for(lp.user)
        self.assertEqual(lawyer.get(url, **H).status_code, 404)
        m = services.request_lawyer(self.case, self.owner, lp, ["summary"], 90, [])
        self.assertEqual(lawyer.get(url, **H).status_code, 200)
        ev = services.upload_evidence(self.case, self.owner, SimpleUploadedFile("k.txt", b"doc"), "letter")
        self.assertEqual(lawyer.get(f"{url}documents/{ev.pk}/download/", **H).status_code, 404)  # documents not in scope
        services.withdraw_mandate(m, self.owner)
        self.assertEqual(lawyer.get(url, **H).status_code, 404)

    def test_admin_cannot_open_case_content(self):
        admin = User.objects.create_user("admin@example.com", "x" * 12, full_name="Admin", role="admin")
        c = self.client_for(admin)
        self.assertEqual(c.get(f"/app/cases/{self.case.pk}/", **H).status_code, 404)
        self.assertEqual(c.get("/console/", **H).status_code, 200)
        self.assertEqual(self.client_for(self.owner).get("/console/", **H).status_code, 404)

    def test_csrf_is_enforced(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.owner)
        self.assertEqual(c.post(f"/app/cases/{self.case.pk}/analyse/", **H).status_code, 403)

    def test_security_headers(self):
        r = Client().get("/", **H)
        self.assertIn("default-src 'self'", r["Content-Security-Policy"])
        self.assertEqual(r["X-Frame-Options"], "DENY")
        r2 = self.client_for(self.owner).get("/app/", **H)
        self.assertEqual(r2["Cache-Control"], "no-store")


class SignInTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("p@example.com", "Sturdy-Pass-4821", full_name="P")

    def test_lockout_after_failed_attempts(self):
        c = Client()
        for _ in range(settings.LOGIN_MAX_ATTEMPTS):
            c.post("/accounts/sign-in/", {"email": "p@example.com", "password": "wrong"}, **H)
        r = c.post("/accounts/sign-in/", {"email": "p@example.com", "password": "Sturdy-Pass-4821"}, **H)
        self.assertContains(r, "Too many attempts")
        self.assertNotIn("_auth_user_id", c.session)

    def test_sign_in_and_open_redirect_blocked(self):
        c = Client()
        r = c.post("/accounts/sign-in/?next=https://evil.example.com/", {"email": "p@example.com", "password": "Sturdy-Pass-4821", "next": "https://evil.example.com/"}, **H)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r["Location"], "/app/")

    @override_settings(DEMO_MODE=False)
    def test_demo_buttons_off_outside_demo_mode(self):
        User.objects.create_user("d@example.com", "x" * 12, full_name="D", is_demo=True)
        c = Client()
        c.post("/accounts/sign-in/", {"demo": "d@example.com"}, **H)
        self.assertNotIn("_auth_user_id", c.session)

    def test_password_hashed_with_argon2(self):
        self.assertTrue(User.objects.get(email="p@example.com").password.startswith("argon2"))


class MatchingTests(Base):
    def test_filters_and_ranking(self):
        best = make_lawyer("best", typical_response_hours=12)
        make_lawyer("pending", verified=False)
        make_lawyer("german_only", langs=("de",))
        make_lawyer("tenancy", areas=("tenancy",), types=())
        make_lawyer("full", weekly_capacity=0)
        no_title = make_lawyer("notitle", specialist_titles=[], city="Hamburg")
        self.owner.preferred_language = "en"
        self.owner.save()
        matches, excluded, info = match_lawyers(Case.objects.get(pk=self.case.pk))
        names = [m.lawyer.user.email for m in matches]
        self.assertEqual(names[0], best.user.email)
        self.assertIn(no_title.user.email, names)
        self.assertEqual(len(matches), 2)
        reasons = {e.lawyer.user.email: e.reason for e in excluded}
        self.assertEqual(reasons["pending@example.com"], "Not verified yet")
        self.assertEqual(reasons["german_only@example.com"], "Does not speak the case language")
        self.assertEqual(reasons["tenancy@example.com"], "Does not handle this area")
        self.assertEqual(reasons["full@example.com"], "No free capacity this week")


class PreviewTests(Base):
    def test_lawyer_sees_only_a_preview_until_conflict_check(self):
        lp = make_lawyer("kessler")
        ev = services.upload_evidence(self.case, self.owner, SimpleUploadedFile("k.txt", b"doc"), "letter")
        services.save_answers(self.case, self.owner, {"other_party": "Nordlicht Logistik GmbH"})
        services.request_lawyer(self.case, self.owner, lp, ["summary", "documents", "messages"], 90, [])
        lawyer = self.client_for(lp.user)
        url = f"/lawyer/cases/{self.case.pk}/"
        r = lawyer.get(url, **H)
        self.assertContains(r, "Conflict check")
        self.assertContains(r, "Nordlicht Logistik GmbH")
        self.assertNotContains(r, "I was dismissed")  # the story stays hidden
        self.assertEqual(lawyer.get(f"{url}documents/{ev.pk}/download/", **H).status_code, 404)
        lawyer.post(f"{url}conflict-check/", {"no_conflict": "yes"}, **H)
        r = lawyer.get(url, **H)
        self.assertContains(r, "I was dismissed")
        self.assertEqual(lawyer.get(f"{url}documents/{ev.pk}/download/", **H).status_code, 200)


class TopicTests(Base):
    def test_person_sees_plain_topic_not_legal_type(self):
        r = self.client_for(self.owner).get(f"/app/cases/{self.case.pk}/", **H)
        self.assertContains(r, "A letter from your employer ending your job")
        self.assertNotContains(r, "Employment law · Dismissal")

    def test_deadlines_show_their_start_date_and_warning(self):
        r = self.client_for(self.owner).get(f"/app/cases/{self.case.pk}/", **H)
        self.assertContains(r, "Confirm these dates with a lawyer now")
        self.assertContains(r, "the day you received the letter")


class AuditTests(Base):
    def test_chain_detects_tampering(self):
        self.assertTrue(verify_chain()["ok"])
        first = AuditEvent.objects.order_by("id").first()
        AuditEvent.objects.filter(pk=first.pk).update(action="something.else")
        self.assertFalse(verify_chain()["ok"])

    def test_events_cannot_be_edited_through_the_app(self):
        ev = AuditEvent.objects.first()
        with self.assertRaises(PermissionError):
            ev.save()
        with self.assertRaises(PermissionError):
            ev.delete()


class FlowTests(Base):
    def test_request_accept_message(self):
        lp = make_lawyer("kessler")
        owner = self.client_for(self.owner)
        a = services.run_analysis if False else None  # noqa: F841
        from intelligence.analyse import run_analysis

        analysis = run_analysis(Case.objects.get(pk=self.case.pk), self.owner)
        r = owner.post(f"/app/cases/{self.case.pk}/confirm/", {"analysis": analysis.pk, "case_type": "employment.dismissal"}, **H)
        self.assertEqual(r.status_code, 302)
        r = owner.post(f"/app/cases/{self.case.pk}/lawyers/request/", {"lawyer": lp.pk, "scope": ["summary", "messages"], "consent": "on"}, **H)
        self.assertEqual(Case.objects.get(pk=self.case.pk).status, "shared")
        lawyer = self.client_for(lp.user)
        r = lawyer.post(f"/lawyer/cases/{self.case.pk}/decide/", {"decision": "accept", "case_type": "employment.dismissal"}, **H)
        self.assertEqual(Case.objects.get(pk=self.case.pk).status, "shared")  # conflict check must come first
        lawyer.post(f"/lawyer/cases/{self.case.pk}/conflict-check/", {"no_conflict": "yes"}, **H)
        lawyer.post(f"/lawyer/cases/{self.case.pk}/decide/", {"decision": "accept", "case_type": "employment.dismissal"}, **H)
        self.assertEqual(Case.objects.get(pk=self.case.pk).status, "active")
        lawyer.post(f"/lawyer/cases/{self.case.pk}/messages/", {"body": "Hello"}, **H)
        r = owner.get(f"/app/cases/{self.case.pk}/messages/list/", **H)
        self.assertContains(r, "Hello")
        # the person cannot pick a lawyer who did not pass the filters
        other_case = services.create_case(self.owner, "Second", "Another dismissal story here.", "en", "Berlin")
        pending = make_lawyer("pending", verified=False)
        r = owner.post(f"/app/cases/{other_case.pk}/lawyers/request/", {"lawyer": pending.pk, "scope": ["summary"], "consent": "on"}, **H)
        self.assertFalse(other_case.mandates.exists())


class TokenVaultTests(TestCase):
    """Personal identifiers are stored as tokens; the real values sit in the vault under a separate key."""

    def setUp(self):
        from accounts.models import User

        self.person = User.objects.create_user("lena.v@example.com", "x" * 12, full_name="Lena Fischer")
        self.story = ("I am Lena Fischer. Write to lena.private@mail.de or call 0176 1234 5678. "
                      "I live at Musterstraße 12. My IBAN is DE89 3704 0044 0532 0130 00. Lena was fired.")

    def make(self):
        case = Case(owner=self.person, title="Dismissal")
        case.story = self.story  # set before the case exists: entries are written on save
        case.save()
        return Case.objects.get(pk=case.pk)

    def test_database_holds_tokens_not_identifiers(self):
        case = self.make()
        raw = case.cipher.decrypt_raw(case.story_enc)
        for secret in ("Lena", "Fischer", "lena.private@mail.de", "0176 1234 5678", "Musterstraße 12", "DE89 3704"):
            self.assertNotIn(secret, raw)
        self.assertIn("⟦EMAIL:", raw)
        self.assertIn("⟦NAME:", raw)
        self.assertEqual(case.story, self.story)  # reading puts the real values back

    def test_same_value_same_token_and_values_use_the_vault_key(self):
        from .models import VaultEntry

        case = self.make()
        raw = case.cipher.decrypt_raw(case.story_enc)
        self.assertEqual(raw.count("⟦NAME:"), 2)  # "Lena Fischer" and "Lena"
        entries = VaultEntry.objects.filter(case=case)
        self.assertEqual(set(entries.values_list("kind", flat=True)), {"NAME", "EMAIL", "PHONE", "ADDRESS", "IBAN"})
        with self.assertRaises(Exception):
            case.cipher._f.decrypt(bytes(entries.first().value_enc))  # the case key cannot open the vault

    def test_messages_and_json_are_tokenised_too(self):
        case = self.make()
        enc = case.cipher.encrypt_json({"sender": "Lena Fischer", "mail": "lena.private@mail.de", "n": [1, 2]})
        self.assertNotIn("lena.private", case.cipher.decrypt_raw(enc))
        fresh = Case.objects.get(pk=case.pk)  # a new object (another request or thread) can read it
        self.assertEqual(fresh.cipher.decrypt_json(enc), {"sender": "Lena Fischer", "mail": "lena.private@mail.de", "n": [1, 2]})

    def test_forget_erases_identifiers_but_keeps_the_case(self):
        case = self.make()
        self.assertGreater(case.cipher.vault.forget(), 0)
        story = Case.objects.get(pk=case.pk).story
        self.assertNotIn("lena.private@mail.de", story)
        self.assertIn("was fired", story)

    def test_text_without_identifiers_is_unchanged(self):
        case = self.make()
        plain = "The letter is dated 14.11.2026 and the amount is 9.600,00 €."
        self.assertEqual(case.cipher.decrypt_raw(case.cipher.encrypt_text(plain)), plain)


class VoiceInputTests(Base):
    """Talking instead of typing: text comes back for the person to check, the recording is never kept."""

    def audio(self, size=2048, name="recording.webm", ctype="audio/webm"):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return SimpleUploadedFile(name, b"\x1a\x45\xdf\xa3" + b"0" * size, content_type=ctype)

    def test_server_transcription_returns_text_and_logs_no_content(self):
        from unittest import mock

        from audit.models import AuditEvent
        from intelligence import speech

        said = "My boss fired me yesterday after six years."
        with mock.patch.object(speech, "available", return_value=True), \
             mock.patch.object(speech, "transcribe", return_value=speech.Transcript(said, "en", 2.1)):
            r = self.client_for(self.owner).post("/app/voice/transcribe/", {"audio": self.audio(), "language": "en"}, **H)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["text"], said)
        event = AuditEvent.objects.filter(action="voice.transcribed").get()
        self.assertNotIn("fired", json.dumps(event.details))
        self.assertEqual(event.details["characters"], len(said))
        # nothing is saved to the case by transcribing: the person saves the text themselves
        self.case.refresh_from_db()
        self.assertNotIn("fired", self.case.story)

    def test_not_set_up_and_errors_are_explained(self):
        from unittest import mock

        from intelligence import speech

        c = self.client_for(self.owner)
        with mock.patch.object(speech, "available", return_value=False):
            self.assertEqual(c.post("/app/voice/transcribe/", {"audio": self.audio()}, **H).status_code, 503)
        with mock.patch.object(speech, "available", return_value=True):
            self.assertEqual(c.post("/app/voice/transcribe/", {}, **H).status_code, 400)
            with mock.patch.object(speech, "transcribe", side_effect=speech.SpeechError("No speech was heard.")):
                r = c.post("/app/voice/transcribe/", {"audio": self.audio()}, **H)
        self.assertEqual(r.status_code, 400)
        self.assertIn("No speech", r.json()["error"])

    @override_settings(SPEECH_PER_HOUR=2)
    def test_rate_limited(self):
        from unittest import mock

        from intelligence import speech

        c = self.client_for(self.owner)
        with mock.patch.object(speech, "available", return_value=True), \
             mock.patch.object(speech, "transcribe", return_value=speech.Transcript("hello there", "en", 1.0)):
            codes = [c.post("/app/voice/transcribe/", {"audio": self.audio()}, **H).status_code for _ in range(3)]
        self.assertEqual(codes, [200, 200, 429])

    def test_only_people_signed_in_can_use_it(self):
        lawyer = make_lawyer("voicelawyer")
        self.assertNotEqual(self.client_for(lawyer.user).post("/app/voice/transcribe/", {"audio": self.audio()}, **H).status_code, 200)
        self.assertNotEqual(Client().post("/app/voice/transcribe/", {"audio": self.audio()}, **H).status_code, 200)

    def test_upload_checks(self):
        from intelligence import speech

        with self.assertRaises(speech.SpeechError):
            speech.check_upload("a.webm", 0, "audio/webm")
        with self.assertRaises(speech.SpeechError):
            speech.check_upload("a.pdf", 100, "application/pdf")
        with override_settings(SPEECH_MAX_MB=1), self.assertRaises(speech.SpeechError):
            speech.check_upload("a.webm", 2 * 1024 * 1024, "audio/webm")
        speech.check_upload("a.ogg", 100, "audio/ogg;codecs=opus")

    def test_recording_file_is_deleted_after_transcribing(self):
        import os
        from types import SimpleNamespace
        from unittest import mock

        from intelligence import speech

        seen = {}

        class FakeModel:
            def transcribe(self, path, **kw):
                seen["path"], seen["prompt"] = path, kw.get("initial_prompt")
                self_exists = os.path.exists(path)
                seen["existed"] = self_exists
                return iter([SimpleNamespace(start=0.0, text=" Mein Vermieter will mehr Miete. ")]), SimpleNamespace(language="de")

        with mock.patch.object(speech, "_get_model", return_value=FakeModel()):
            t = speech.transcribe(self.audio(), "de")
        self.assertEqual(t.text, "Mein Vermieter will mehr Miete.")
        self.assertTrue(seen["existed"])
        self.assertFalse(os.path.exists(seen["path"]))
        self.assertIn("Kündigung", seen["prompt"])  # legal words given as a spelling hint

    def test_browser_option_needs_consent_and_can_be_withdrawn(self):
        from .models import Consent
        from .voice_views import browser_consent_given

        c = self.client_for(self.owner)
        self.assertFalse(browser_consent_given(self.owner))
        self.assertEqual(c.post("/app/voice/browser-consent/", {}, **H).status_code, 400)  # box not ticked
        self.assertEqual(c.post("/app/voice/browser-consent/", {"agree": "yes"}, **H).status_code, 200)
        self.assertTrue(browser_consent_given(self.owner))
        consent = Consent.objects.get(user=self.owner, kind=Consent.Kind.BROWSER_SPEECH)
        self.assertIn("Google", consent.details["text"])
        c.post("/app/voice/browser-consent/", {"action": "withdraw"}, **H)
        self.assertFalse(browser_consent_given(self.owner))
        with override_settings(BROWSER_SPEECH_ALLOWED=False):
            self.assertEqual(c.post("/app/voice/browser-consent/", {"agree": "yes"}, **H).status_code, 403)

    def test_pages_show_microphone_and_read_aloud(self):
        c = self.client_for(self.owner)
        page = c.get("/app/cases/new/", **H)
        self.assertContains(page, "data-voice")
        self.assertContains(page, 'data-target="#id_story"')
        self.assertIn("microphone=(self)", page["Permissions-Policy"])
        facts = c.get(f"/app/cases/{self.case.pk}/facts/", **H)
        self.assertContains(facts, "Speak instead of typing")
        # lawyers never get the person's microphone widget
        lawyer = make_lawyer("voicelawyer2")
        self.assertNotContains(self.client_for(lawyer.user).get("/lawyer/", **H), "data-voice")
        with override_settings(BROWSER_SPEECH_ALLOWED=False, SPEECH_ENABLED=False):
            self.assertNotContains(c.get("/app/cases/new/", **H), "data-voice")


class DashboardGestureTests(Base):
    """The dashboard's small animations are plain markup hooks: they must not need inline styles or scripts."""

    def with_deadline(self, days_ago):
        from datetime import date, timedelta

        services.save_answers(self.case, self.owner, {"received_date": (date.today() - timedelta(days=days_ago)).isoformat()})

    def test_dashboard_with_a_case_has_the_hooks(self):
        self.with_deadline(19)  # about two days left: urgent
        html = self.client_for(self.owner).get("/app/", **H).content.decode()
        self.assertIn("data-grow", html)  # progress bar fills from empty
        self.assertIn("data-countdown", html)  # days-left counter
        self.assertIn("wiggle", html)  # urgent deadline icon nudges once
        self.assertNotIn("style=", html)  # strict CSP: no inline styles

    def test_empty_dashboard_shows_the_envelope(self):
        html = self.client_for(self.other).get("/app/", **H).content.decode()
        self.assertIn("No cases yet", html)
        self.assertIn('class="envelope" aria-hidden="true"', html)  # decorative only, hidden from screen readers

    def test_deadline_cards_have_the_counter_and_reveal_hooks(self):
        self.with_deadline(5)
        html = self.client_for(self.owner).get(f"/app/cases/{self.case.pk}/", **H).content.decode()
        self.assertIn("data-reveal", html)
        self.assertIn("data-countdown", html)


class PickSixLawyersTests(Base):
    """After filing, the person ticks up to 6 lawyers and sends the case to all of them at once."""

    def setUp(self):
        super().setUp()
        Case.objects.filter(pk=self.case.pk).update(status=Case.Status.CONFIRMED)
        self.lawyers = [make_lawyer(f"anwalt{i}") for i in range(8)]
        self.c = self.client_for(self.owner)
        self.url = reverse("cases:request_lawyers", args=[self.case.pk])

    def post(self, lawyers, consent=True):
        data = {"lawyer": [lp.pk for lp in lawyers], "scope": ["summary", "messages"]}
        if consent:
            data["consent"] = "on"
        return self.c.post(self.url, data)

    def test_default_limit_is_six(self):
        from django.conf import settings

        self.assertEqual(settings.MAX_PARALLEL_REQUESTS, 6)

    def test_page_lets_the_person_tick_lawyers(self):
        page = self.c.get(reverse("cases:lawyers", args=[self.case.pk])).content.decode()
        self.assertIn("data-pick", page)
        self.assertEqual(page.count("data-pick-box"), 8)
        self.assertIn("Tick up to 6 lawyers", page)

    def test_six_lawyers_in_one_go(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.post(self.lawyers[:6])
        self.assertEqual(Mandate.objects.filter(case=self.case, status=Mandate.Status.REQUESTED).count(), 6)

    def test_seven_is_refused_and_nothing_is_sent(self):
        self.post(self.lawyers[:7])
        self.assertEqual(Mandate.objects.filter(case=self.case).count(), 0)

    def test_consent_is_required(self):
        self.post(self.lawyers[:2], consent=False)
        self.assertEqual(Mandate.objects.filter(case=self.case).count(), 0)

    def test_a_lawyer_who_does_not_fit_is_skipped(self):
        wrong = make_lawyer("steuer", areas=("tax",), types=("tax.assessment",))
        self.post([self.lawyers[0], wrong])
        self.assertEqual(list(Mandate.objects.filter(case=self.case).values_list("lawyer_id", flat=True)), [self.lawyers[0].pk])
