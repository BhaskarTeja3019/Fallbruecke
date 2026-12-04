from unittest import mock
import json

import httpx
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings

from accounts.models import User
from cases import services

from . import llm
from .analyse import run_analysis
from .classify import rule_candidates
from .crosscheck import crosscheck
from .extract import UploadRejected, extract_facts, validate_upload
from .guardrails import filter_advice, is_advice, pseudonymise, reidentify


class GuardrailTests(SimpleTestCase):
    def test_advice_is_detected(self):
        for s in ["The dismissal is invalid because the works council was not heard.",
                  "You will win this case.", "Die Kündigung ist unwirksam.", "You are entitled to a severance of 3 monthly salaries.",
                  "You should not sign the agreement."]:
            self.assertTrue(is_advice(s), s)
        for s in ["The lawyer may want to check whether the works council was heard.", "The letter is dated 10 October 2026."]:
            self.assertFalse(is_advice(s), s)

    def test_filter_keeps_neutral_sentences(self):
        kept, blocked = filter_advice("The letter is dated 10 October. The dismissal is invalid. The lawyer may check the signature.")
        self.assertEqual(len(blocked), 1)
        self.assertIn("signature", kept)

    def test_pseudonymise_and_reidentify(self):
        text = "Lena Fischer (lena@example.com, 0151 2345678) lives at Beispielweg 3. IBAN DE89 3704 0044 0532 0130 00. Fischer was told."
        out, mapping = pseudonymise(text, ["Lena Fischer"])
        for secret in ["Lena", "Fischer", "lena@example.com", "2345678", "Beispielweg", "DE89"]:
            self.assertNotIn(secret, out)
        self.assertIn("[PERSON_1]", out)
        self.assertEqual(reidentify("[PERSON_1] received it.", mapping), "Lena Fischer received it.")


class ExtractTests(SimpleTestCase):
    def test_rejects_disguised_files(self):
        with self.assertRaises(UploadRejected):
            validate_upload("letter.pdf", b"MZ\x90\x00 this is an exe", 10)
        with self.assertRaises(UploadRejected):
            validate_upload("letter.exe", b"%PDF-1.4", 10)
        with self.assertRaises(UploadRejected):
            validate_upload("letter.pdf", b"%PDF-1.4 /JavaScript (app.alert(1))", 10)
        with self.assertRaises(UploadRejected):
            validate_upload("big.txt", b"a" * (2 * 1024 * 1024), 1)

    def test_safe_name(self):
        checked = validate_upload("../../etc/pass<wd>.txt", b"hello", 10)
        self.assertEqual(checked.safe_name, "pass_wd_.txt")

    def test_facts_from_letter(self):
        text = "Nordlicht Logistik GmbH\nBerlin, den 10.10.2026\n\nhiermit kündigen wir das Arbeitsverhältnis fristgerecht zum 31.12.2026."
        f = extract_facts(text)
        self.assertEqual(f["letter_date"], "2026-10-10")
        self.assertEqual(f["end_date"], "2026-12-31")
        self.assertEqual(f["sender"], "Nordlicht Logistik GmbH")
        self.assertEqual(f["kind_hint"], "employment.dismissal")

    def test_german_month_names(self):
        f = extract_facts("Hausverwaltung Spree\nBerlin, 5. Oktober 2026\nMieterhöhung ab dem 1. Januar 2027 auf € 980,00")
        self.assertEqual(f["letter_date"], "2026-10-05")
        self.assertEqual(f["effective_date"], "2027-01-01")
        self.assertIn(980.0, f["amounts"])


class ClassifyTests(SimpleTestCase):
    def test_dismissal(self):
        c = rule_candidates("My employer fired me, I got a termination letter.", "Kündigung")
        self.assertEqual(c[0]["case_type"], "employment.dismissal")
        self.assertGreaterEqual(c[0]["confidence"], 0.6)

    def test_common_words_do_not_trigger(self):
        c = rule_candidates("He will call me later, I have to go weg.")
        self.assertFalse(any(x["case_type"] in ("inheritance.will", "tenancy.condo") for x in c))


class CrosscheckTests(SimpleTestCase):
    def test_conflicts_and_document_values(self):
        rows = {r["key"]: r for r in crosscheck("employment.dismissal",
                                                  {"letter_date": "2026-10-09", "received_date": "2026-10-08", "other_party": "Nordlicht"},
                                                  {"letter_date": "2026-10-10", "sender": "Nordlicht Logistik GmbH", "end_date": "2026-12-31"})}
        self.assertEqual(rows["letter_date"]["status"], "conflict")
        self.assertEqual(rows["received_date"]["status"], "conflict")  # received before the letter date
        self.assertEqual(rows["other_party"]["status"], "ok")
        self.assertEqual(rows["employment_end_date"]["status"], "from_document")
        self.assertEqual(rows["company_size"]["status"], "missing")

    def test_other_area_document_is_flagged(self):
        rows = crosscheck("employment.dismissal", {}, {"kind_hint": "tenancy.rent_increase"})
        self.assertEqual(rows[0]["key"], "case_type")
        self.assertEqual(rows[0]["status"], "conflict")


def _mock(answer: dict | None = None, status: int = 200, seen: list | None = None):
    def handler(request: httpx.Request):
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        if status != 200:
            return httpx.Response(status, text="server error")
        content = json.dumps(answer) if answer is not None else "ok"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return httpx.MockTransport(handler)


@override_settings(AI_PROVIDER="llm", AI_BASE_URL="http://localhost:11434/v1", AI_MODEL="test-model")
class LlmPipelineTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("lena@example.com", "x" * 12, full_name="Lena Fischer")
        self.case = services.create_case(self.user, "Test", "Lena Fischer was dismissed by Nordlicht Logistik GmbH. Call 0151 2345678.", "en", "Berlin")
        services.save_answers(self.case, self.user, {"other_party": "Nordlicht Logistik GmbH", "received_date": "2026-10-12"})
        services.upload_evidence(self.case, self.user, SimpleUploadedFile("k.txt", "Nordlicht Logistik GmbH\nBerlin, den 10.10.2026\nKündigung".encode()), "letter")

    def tearDown(self):
        llm._transport = None

    def test_names_stay_private_and_output_is_checked(self):
        seen = []
        llm._transport = _mock({
            "case_types": [{"id": "employment.dismissal", "confidence": 0.9, "evidence": ["[PERSON_1] was dismissed"]},
                           {"id": "made.up_type", "confidence": 0.8}],
            "document_facts": {"letter_date": "2026-10-10", "sender": "[PERSON_2]"},
            "summary": "[PERSON_1] received a dismissal letter. The dismissal is invalid because no reason was given.",
            "timeline": [{"date": "2026-10-10", "event": "Letter dated", "source": "k.txt"}],
            "missing_documents": ["Employment contract"], "facts_to_clarify": [], "questions_for_lawyer": [],
            "flags": ["You will win this case."], "citations": ["§ 4 KSchG", "§ 999 XYZ"],
        }, seen=seen)
        analysis = run_analysis(self.case, self.user)
        sent = json.dumps(seen[0], ensure_ascii=False)
        for secret in ["Lena", "Fischer", "2345678", "Nordlicht"]:
            self.assertNotIn(secret, sent)
        r = analysis.result
        self.assertTrue(analysis.provider.startswith("ai"))
        self.assertIn("Lena Fischer received", r["summary"])          # re-identified on the platform
        self.assertNotIn("invalid", r["summary"])                      # advice removed
        self.assertEqual(analysis.blocked_count, 2)
        self.assertTrue(all("Lena" not in b for b in r["blocked"]))    # review queue stays pseudonymised
        self.assertEqual([c["ref"] for c in r["citations"]], ["§ 4 KSchG"])  # unknown provision dropped
        self.assertEqual([c["case_type"] for c in r["candidates"]], ["employment.dismissal"])  # invented type dropped
        self.assertTrue(analysis.needs_review)

    def test_falls_back_to_rules_when_ai_fails(self):
        llm._transport = _mock(status=500)
        analysis = run_analysis(self.case, self.user)
        self.assertTrue(analysis.provider.startswith("rules (AI unavailable"))
        self.assertEqual(analysis.top_case_type, "employment.dismissal")

    @override_settings(AI_BASE_URL="http://evil.example.com/v1")
    def test_remote_ai_must_use_https(self):
        with self.assertRaises(llm.LlmError):
            llm.chat_completion(llm.llm_config(), [{"role": "user", "content": "x"}])


class AccuracyTests(TestCase):
    def test_rules_run_scores_every_letter(self):
        from intelligence.evals.dataset import CASES
        from intelligence.evals.runner import run

        result = run(use_ai=False)
        s = result["summary"]
        self.assertEqual(s["cases"], len(CASES))
        self.assertEqual(len(result["items"]), len(CASES))
        self.assertIsNone(s["ai"])
        self.assertGreaterEqual(s["rules"]["score"], 80)
        self.assertEqual(s["advice"]["recall"], 100)  # every advice sentence must be removed
        self.assertGreaterEqual(s["spoken"]["score"], 90)  # everyday spoken stories (voice input) are sorted right

    def test_judge(self):
        from intelligence.evals.runner import judge

        self.assertEqual(judge("sender", "Nordwind GmbH", "Nordwind GmbH, Personal"), "correct")
        self.assertEqual(judge("letter_date", "2026-11-14", "2026-11-15"), "wrong")
        self.assertEqual(judge("amounts", [9600.0], [9600.0, 12.0]), "correct")
        self.assertEqual(judge("end_date", "2026-12-31", None), "missed")

    def test_ai_reader_answers_are_scored(self):
        from intelligence.evals.runner import run

        def fake_read(text, names):
            # A model that always quotes the first line as sender and gives a wrong date with a real quote
            first = text.splitlines()[0]
            return {"sender": {"value": first, "quote": first}}

        with override_settings(AI_PROVIDER="llm"), mock.patch("agents.reader.read_with_ai", side_effect=fake_read):
            s = run(use_ai=True)["summary"]
        self.assertIsNotNone(s["ai"])
        self.assertGreater(s["ai"]["correct"], 0)
        self.assertGreater(s["ai"]["missed"], 0)

    def test_console_page_and_run(self):
        from django.test import Client

        from accounts.models import User
        from agents.models import EvalRun

        admin = User.objects.create_user("a@example.com", "x" * 12, full_name="Admin", role="admin")
        c = Client()
        c.force_login(admin)
        self.assertContains(c.get("/console/ai/accuracy/"), "No runs yet")
        c.post("/console/ai/accuracy/run/")
        run = EvalRun.objects.get()
        self.assertEqual(run.status, EvalRun.Status.DONE)
        self.assertContains(c.get("/console/ai/accuracy/"), "overall score")
        person = User.objects.create_user("p@example.com", "x" * 12, full_name="P")
        c.force_login(person)
        self.assertEqual(c.get("/console/ai/accuracy/").status_code, 404)


class ClassifierContextTests(TestCase):
    def top(self, story, letter=""):
        from intelligence.classify import rule_candidates

        return rule_candidates(story, letter)[0]["case_type"]

    def test_kuendigung_about_a_flat_is_tenancy(self):
        self.assertEqual(self.top("My landlord wants me out of the flat.", "Kündigung wegen Eigenbedarfs. Hiermit kündige ich das Mietverhältnis."), "tenancy.notice")

    def test_kuendigung_about_a_job_stays_employment(self):
        self.assertEqual(self.top("My employer fired me.", "Hiermit kündigen wir das Arbeitsverhältnis zum 31.01.2027."), "employment.dismissal")

    def test_german_compounds_are_found(self):
        from intelligence.classify import keyword_pattern

        self.assertTrue(keyword_pattern("kaution").search("Ihre Mietkaution"))
        self.assertFalse(keyword_pattern("alg").search("Algorithmus"))

    def test_overlapping_keywords_count_once(self):
        from intelligence.classify import _hit_spans

        self.assertEqual(len(_hit_spans(("nebenkosten", "nebenkostenabrechnung"), "die Nebenkostenabrechnung 2025")), 1)

    def test_event_beats_institution(self):
        self.assertEqual(self.top("The Jobcenter cut my Bürgergeld.", "Bescheid über eine Leistungsminderung. Ihr Bürgergeld wird gemindert."), "social.sanction")

    def test_whether_is_not_an_assessment(self):
        from intelligence.guardrails import is_advice

        self.assertFalse(is_advice("A lawyer can check whether the dismissal was lawful."))
        self.assertTrue(is_advice("The dismissal was unlawful."))


class DocumentPrecisionTests(TestCase):
    """Found with the invented test packs: the right letter wins, and authorities are recognised as senders."""

    def test_newest_main_letter_wins_over_an_old_contract(self):
        from intelligence.crosscheck import merge_document_facts

        merged = merge_document_facts([
            {"name": "Arbeitsvertrag.pdf", "doc_type": "letter", "letter_date": "2019-02-12", "sender": "Havelpark Spedition GmbH"},
            {"name": "Kuendigung.pdf", "doc_type": "letter", "letter_date": "2026-11-16", "end_date": "2027-01-31", "sender": "Havelpark Spedition GmbH"},
        ])
        self.assertEqual(merged["letter_date"], "2026-11-16")
        self.assertEqual(merged["letter_date__source"], "Kuendigung.pdf")
        # a letter still wins over a newer non-letter document
        merged = merge_document_facts([{"name": "photo.jpg", "doc_type": "other", "letter_date": "2026-11-20"},
                                       {"name": "Bescheid.pdf", "doc_type": "authority", "letter_date": "2026-11-10"}])
        self.assertEqual(merged["letter_date"], "2026-11-10")

    def test_authorities_are_found_as_sender(self):
        from intelligence.extract import extract_facts

        for head in ("Polizei Berlin – Bußgeldstelle", "Versorgungsamt Hamburg", "Landesamt für Gesundheit und Soziales", "Familienkasse Berlin"):
            facts = extract_facts(f"{head}\nMagazinstraße 3\n10179 Berlin\nBerlin, 13.11.2026\nBußgeldbescheid")
            self.assertEqual(facts.get("sender"), head, head)
