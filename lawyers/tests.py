import re

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase

from accounts.models import User
from audit.models import AuditEvent
from cases.models import Consent

from . import importer
from .models import LawyerProfile

H = {"HTTP_HOST": "localhost"}
HEADER = "full_name;email;firm_name;areas;specialist_titles;languages;accepts_legal_aid;consent_date;consent_source\n"


class ImporterTests(TestCase):
    def test_template_round_trips(self):
        rows, error = importer.parse(importer.template_csv().encode())
        self.assertEqual(error, "")
        self.assertEqual(rows[0].status, "ok", rows[0].errors)
        self.assertEqual(rows[0].data["areas"], ["employment", "tenancy"])

    def test_excel_semicolons_names_and_errors(self):
        csv = HEADER + (
            "Anna Arbeit;anna@example.de;Kanzlei A;Employment law|Mietrecht;Arbeitsrecht;German|en;ja;2026-11-01;Pilot form\n"
            "Bad Row;not-an-email;Kanzlei B;space law;;klingon;maybe;2099-01-01;\n"
            "Twice;anna@example.de;Kanzlei C;family;;de;;2026-11-01;\n"
        )
        rows, error = importer.parse(csv.encode("cp1252"))
        self.assertEqual(error, "")
        a, b, c = rows
        self.assertEqual(a.status, "ok", a.errors)
        self.assertEqual(a.data["areas"], ["employment", "tenancy"])
        self.assertEqual(a.data["specialist_titles"], ["employment"])
        self.assertEqual(a.data["languages"], ["de", "en"])
        self.assertTrue(a.data["accepts_legal_aid"])
        self.assertEqual(b.status, "error")
        self.assertEqual(len(b.errors), 5)  # email, area, language, yes/no, future consent
        self.assertEqual(c.errors, ["this email appears twice in the file"])

    def test_missing_columns(self):
        rows, error = importer.parse(b"name,email\nA,a@example.de\n")
        self.assertIn("Missing columns", error)


class ImportFlowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("admin@example.com", "x" * 12, full_name="Admin", role="admin")
        User.objects.create_user("taken@example.de", "x" * 12, full_name="Taken", role="client")
        self.c = Client()
        self.c.force_login(self.admin)

    def test_check_then_import_then_set_password(self):
        csv = HEADER + "Lara Law;lara@example.de;Kanzlei L;family;family;de|tr;no;2026-11-02;Email\n" \
                       "Taken;taken@example.de;Kanzlei T;family;;de;;2026-11-02;Email\n"
        r = self.c.post("/console/lawyers/import/", {"action": "check", "file": SimpleUploadedFile("l.csv", csv.encode())}, **H)
        self.assertContains(r, "1 of 2 ready")
        self.assertContains(r, "Already has an account")
        self.assertFalse(User.objects.filter(email="lara@example.de").exists())  # nothing saved yet
        r = self.c.post("/console/lawyers/import/", {"action": "create"}, **H)
        self.assertContains(r, "1 lawyer imported")
        lp = LawyerProfile.objects.get(user__email="lara@example.de")
        self.assertEqual(lp.verification, "pending")
        self.assertFalse(lp.user.has_usable_password())
        self.assertTrue(Consent.objects.filter(user=lp.user, kind="lawyer_listing").exists())
        self.assertTrue(AuditEvent.objects.filter(action="lawyer.imported").exists())
        link = re.search(r"http://localhost(/accounts/set-password/[^<\s]+)", r.content.decode()).group(1)
        # Importing again does nothing: the session data was used up.
        self.assertRedirects(self.c.post("/console/lawyers/import/", {"action": "create"}, **H), "/console/lawyers/import/", fetch_redirect_response=False)
        anon = Client()
        self.assertContains(anon.get(link, **H), "Welcome, Lara Law")
        anon.post(link, {"new_password1": "Sturdy-Pass-4821", "new_password2": "Sturdy-Pass-4821"}, **H)
        self.assertTrue(User.objects.get(email="lara@example.de").check_password("Sturdy-Pass-4821"))
        r = anon.get(link, **H)  # the link works once
        self.assertEqual(r["Location"], "/accounts/sign-in/")

    def test_only_admins(self):
        lawyer = User.objects.create_user("l@example.de", "x" * 12, full_name="L", role="lawyer")
        LawyerProfile.objects.create(user=lawyer, firm_name="F", areas=["family"], languages=["de"])
        c = Client()
        c.force_login(lawyer)
        self.assertNotEqual(c.get("/console/lawyers/import/", **H).status_code, 200)
        self.assertEqual(c.get("/console/lawyers/import/template.csv", **H).status_code in (302, 403, 404), True)


class VerificationTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.admin = User.objects.create_user("admin2@example.com", "x" * 12, full_name="Admin", role="admin")
        self.u = User.objects.create_user("real@kanzlei.de", "x" * 12, full_name="Rita Real", role="lawyer")
        self.lp = LawyerProfile.objects.create(user=self.u, firm_name="Kanzlei Real", areas=["employment", "tenancy"],
                                               specialist_titles=["employment", "tenancy"], languages=["de"], years_experience=30)
        self.lawyer, self.adm = Client(), Client()
        self.lawyer.force_login(self.u)
        self.adm.force_login(self.admin)

    def test_full_flow_and_gates(self):
        from datetime import date

        from .models import VerificationDocument

        # Lawyer sends directory details and a document
        r = self.lawyer.post("/lawyer/verification/", {"action": "details", "claimed_name": "Rita Real", "claimed_chamber": "Berlin",
                                                      "claimed_admitted_on": "2012-03-01", "claimed_address": "Musterstr. 1, Berlin"}, **H)
        self.assertEqual(r.status_code, 302)
        pdf = SimpleUploadedFile("ausweis.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF")
        self.lawyer.post("/lawyer/verification/", {"action": "upload", "kind": "id_card", "file": pdf}, **H)
        doc = VerificationDocument.objects.get()
        self.assertNotIn(b"%PDF", bytes(doc.data_enc))  # encrypted at rest
        # Verify is refused before both checks
        self.adm.post(f"/console/lawyers/{self.lp.pk}/verify/", {"decision": "verify"}, **H)
        self.lp.refresh_from_db()
        self.assertEqual(self.lp.verification, "pending")
        # Admin records the directory check: only the employment title is in the directory
        self.adm.post(f"/console/lawyers/{self.lp.pk}/check/", {"action": "directory", "admitted_on": "2012-03-01", "chamber": "Berlin",
                                                                "titles": ["employment"], "no_restrictions": "on", "note": "found"}, **H)
        # Admin creates a code; the page shows it once
        r = self.adm.post(f"/console/lawyers/{self.lp.pk}/check/", {"action": "code", "channel": "bea"}, **H)
        code = re.search(r"[A-Z2-9]{4}-[A-Z2-9]{4}", r.content.decode().split("shown only now")[1]).group(0)
        self.assertNotIn(code.replace("-", ""), self.lp.vcheck.__class__.objects.get().code_hash)
        # Wrong code, then the right one (lower case and without dash also works)
        r = self.lawyer.post("/lawyer/verification/", {"action": "code", "code": "AAAA-BBBB"}, follow=True, **H)
        self.assertContains(r, "4 tries left")
        self.lawyer.post("/lawyer/verification/", {"action": "code", "code": code.replace("-", "").lower()}, **H)
        # Now verify works
        self.adm.post(f"/console/lawyers/{self.lp.pk}/verify/", {"decision": "verify"}, **H)
        lp = LawyerProfile.objects.get(pk=self.lp.pk)
        self.assertTrue(lp.is_verified)
        self.assertEqual(lp.confirmed_title_codes, ["employment"])  # the unconfirmed tenancy title does not count
        self.assertEqual(lp.years_experience, lp.years_admitted)  # experience now comes from the admission date
        self.assertLess(lp.years_experience, 30)
        self.assertIsNotNone(VerificationDocument.objects.get().delete_after)
        # Admin opening a document is logged; a lawyer cannot open it there
        self.assertEqual(self.adm.get(f"/console/lawyers/{lp.pk}/documents/{doc.pk}/", **H).content[:5], b"%PDF-")
        self.assertTrue(AuditEvent.objects.filter(action="lawyer.verification_document_viewed").exists())
        self.assertNotEqual(self.lawyer.get(f"/console/lawyers/{lp.pk}/documents/{doc.pk}/", **H).status_code, 200)
        # Expiry: after the 12 months the lawyer drops out of matching
        lp.vcheck.valid_until = date(2020, 1, 1)
        lp.vcheck.save()
        self.assertFalse(LawyerProfile.objects.get(pk=lp.pk).is_verified)

    def test_code_attempts_are_limited(self):
        from . import verification as vf

        vf.issue_code(self.lp, self.admin, "email")
        for _ in range(5):
            vf.confirm_code(self.lp, self.u, "WRONG-CODE")
        self.lp.refresh_from_db()
        self.assertIn("Too many", vf.confirm_code(self.lp, self.u, "WRONG-CODE"))

    def test_no_restrictions_required(self):
        from . import verification as vf

        vf.record_directory(self.lp, self.admin, __import__("datetime").date(2012, 1, 1), "Berlin", [], False, "ban listed")
        code = vf.issue_code(self.lp, self.admin, "bea")
        vf.confirm_code(self.lp, self.u, code)
        with self.assertRaises(vf.VerificationError):
            vf.decide(self.lp, self.admin, "verify")

    def test_rejects_non_document_uploads(self):
        r = self.lawyer.post("/lawyer/verification/", {"action": "upload", "kind": "id_card",
                                                      "file": SimpleUploadedFile("x.txt", b"hello")}, follow=True, **H)
        self.assertContains(r, "PDF, PNG or JPG")


class DocumentCheckTests(TestCase):
    """The document checker reads, compares and flags; it never verifies by itself."""

    def setUp(self):
        from datetime import date

        from . import verification as vf

        self.admin = User.objects.create_user("a3@example.com", "x" * 12, full_name="Admin", role="admin")
        u = User.objects.create_user("nowak@example.de", "x" * 12, full_name="Katarzyna Nowak", role="lawyer")
        self.lp = LawyerProfile.objects.create(user=u, firm_name="Kanzlei Nowak", areas=["employment"], specialist_titles=["employment"], languages=["de"])
        vf.save_claim(self.lp, u, "Berlin", date(2023, 4, 1), "Katarzyna Nowak", "Kanzlei Nowak, Berlin")
        self.vf, self.u = vf, u

    def _upload(self, name, data, kind):
        return self.vf.add_document(self.lp, self.u, kind, SimpleUploadedFile(name, data))

    def test_text_pdf_matches_and_directory_comparison(self):
        from . import samplefiles

        self.vf.record_directory(self.lp, self.admin, __import__("datetime").date(2023, 4, 1), "Berlin", [], True, "")
        doc = self._upload("cert.pdf", samplefiles.text_pdf(samplefiles.SPECIALIST), "specialist")
        doc.refresh_from_db()
        self.assertEqual(doc.check_status, "done")
        r = doc.report
        texts = " | ".join(i["text"] for i in r["items"])
        self.assertEqual(r["method"], "PDF text")
        self.assertIn("Name matches", texts)
        self.assertIn("Bar association: Berlin", texts)
        # The title is on the certificate but the admin did not find it in the directory -> flagged
        self.assertIn("Fachanwalt für Arbeitsrecht is on the document but was not found in the directory", texts)
        self.assertTrue(AuditEvent.objects.filter(action="lawyer.document_checked").exists())
        self.assertNotIn(b"Nowak", doc.report_enc.encode())  # the report is encrypted at rest

    def test_wrong_name_editor_and_expiry_are_flagged(self):
        from . import samplefiles

        lines = ["Rechtsanwaltskammer Hamburg", "Anwaltsausweis", "Max Mustermann", "zugelassen seit 01.04.2019", "gueltig bis 31.12.2020"]
        doc = self._upload("card.pdf", samplefiles.text_pdf(lines, producer="Adobe Photoshop 25.0"), "id_card")
        doc.refresh_from_db()
        texts = " | ".join(i["text"] for i in doc.report["items"])
        self.assertIn("Name differs", texts)
        self.assertIn("Hamburg, but Berlin was entered", texts)
        self.assertIn("01.04.2019, but 01.04.2023 was entered", texts)
        self.assertIn("expired on 31.12.2020", texts)
        self.assertIn("image or PDF editor", texts)
        self.assertGreaterEqual(doc.report["warnings"], 5)

    def test_photo_with_ocr(self):
        from . import doccheck, samplefiles

        if not doccheck.ocr_status()["installed"]:
            self.skipTest("Tesseract is not installed here")
        doc = self._upload("card.png", samplefiles.text_png(samplefiles.ID_CARD), "id_card")
        doc.refresh_from_db()
        texts = " | ".join(i["text"] for i in doc.report["items"])
        self.assertEqual(doc.report["method"], "text recognition (OCR)")
        self.assertIn("Name matches", texts)
        self.assertIn("Admission date 01.04.2023 appears", texts)
        self.assertIn("Valid until 31.12.2028", texts)

    def test_never_sent_to_cloud_ai(self):
        from django.test import override_settings

        from intelligence import llm

        from . import doccheck

        calls = []
        llm._transport = __import__("httpx").MockTransport(lambda req: calls.append(req) or __import__("httpx").Response(200, json={}))
        try:
            with override_settings(AI_PROVIDER="llm", AI_BASE_URL="https://api.mistral.ai/v1", AI_ALLOW_REMOTE=True, AI_REMOTE_HOSTS=["api.mistral.ai"]):
                self.assertEqual(doccheck.ai_fields("Rechtsanwaltskammer Berlin Anwaltsausweis Katarzyna Nowak zugelassen seit 01.04.2023"), {})
        finally:
            llm._transport = None
        self.assertEqual(calls, [])

    def test_admin_sees_report_lawyer_does_not(self):
        from . import samplefiles

        doc = self._upload("cert.pdf", samplefiles.text_pdf(samplefiles.SPECIALIST), "specialist")
        adm, law = Client(), Client()
        adm.force_login(self.admin)
        law.force_login(self.u)
        self.assertContains(adm.get(f"/console/lawyers/{self.lp.pk}/check/", **H), "Document checker")
        self.assertNotContains(law.get("/lawyer/verification/", **H), "Document checker")
        self.assertNotEqual(law.get(f"/console/lawyers/{self.lp.pk}/documents/{doc.pk}/report/", **H).status_code, 200)
