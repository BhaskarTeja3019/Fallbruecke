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
