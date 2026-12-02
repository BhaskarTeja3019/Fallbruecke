from html import unescape
import sqlite3
import tempfile
import zipfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse


class LayoutAndBackupTests(SimpleTestCase):
    def test_three_folder_layout(self):
        self.assertTrue((settings.FRONTEND_DIR / "templates" / "base.html").exists())
        self.assertTrue((settings.BACKEND_DIR / "cases" / "models.py").exists())
        self.assertTrue((settings.DATABASE_DIR / "migrations" / "cases" / "0001_initial.py").exists())
        app_code = [p for d in ("templates", "static", "assets") for p in (settings.FRONTEND_DIR / d).rglob("*.py")]
        self.assertFalse(app_code, "the frontend holds no app code (only the logo design scripts in frontend/brand)")

    def test_backup_has_data_but_no_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "db.sqlite3"
            with sqlite3.connect(db) as c:
                c.execute("create table t (x int)")
            evidence = Path(tmp) / "evidence"
            (evidence / "case1").mkdir(parents=True)
            (evidence / "case1" / "file.bin").write_bytes(b"encrypted")
            dbs = {"default": {**settings.DATABASES["default"], "NAME": str(db)}}
            with override_settings(BACKUP_DIR=Path(tmp) / "backups", DATABASES=dbs, EVIDENCE_ROOT=str(evidence)):
                call_command("backup_db", stdout=StringIO())
            names = zipfile.ZipFile(next((Path(tmp) / "backups").glob("*.zip"))).namelist()
        self.assertIn("db.sqlite3", names)
        self.assertIn("evidence/case1/file.bin", names)
        self.assertFalse(any("key" in n for n in names))


class LandingGestureTests(SimpleTestCase):
    """Landing page: short, with a looping "how it works" instead of an example case. Nothing inline (strict CSP)."""

    def html(self):
        return self.client.get("/", HTTP_HOST="localhost").content.decode()

    def test_landing_has_separate_sign_in_and_get_started_buttons(self):
        html = self.html()
        self.assertIn("/sign-in/", html)
        self.assertIn("Get started", html)
        self.assertGreaterEqual(html.count("Sign in"), 2)  # header button and hero link
        self.assertIn("btn-gavel", html)  # the animated gavel button

    def test_landing_shows_the_case_preview_and_the_lawyer_with_invented_data(self):
        html = self.html()
        for text in ("21", "days left", "Dr. Miriam Kessler", "Verified", "Not legal advice"):
            self.assertIn(text, html)
        self.assertIn("data-grow", html)

    def test_landing_is_short_and_has_the_loop(self):
        html = self.html()
        for hook in ('class="hl"', "data-loop", "data-reveal", "nudge", "Start your case", "I'm a lawyer"):
            self.assertIn(hook, html)
        self.assertEqual(html.count("data-scene"), 5)  # upload, read, check, deadline, lawyer
        self.assertEqual(html.count("data-goto"), 5)  # one clickable step label per scene
        self.assertNotIn("Example case", html)  # the old example card is gone
        self.assertLess(len(html), 60000)

    def test_landing_keeps_the_three_sections_in_short_form(self):
        html = unescape(self.html())
        self.assertIn("I don't know which lawyer to pick.", html)  # people, first person
        self.assertIn("First calls take unpaid hours.", html)  # law firms
        self.assertIn("And the courts:", html)
        self.assertIn('id="areas"', html)
        for name in ("Employment", "Tenancy", "Family"):
            self.assertIn(name, html)
        self.assertNotIn("Areas of law</h2>", html)

    def test_switch_shows_both_lists_without_javascript(self):
        html = self.html()
        self.assertIn("data-tabs", html)
        self.assertIn('data-panel="people"', html)
        self.assertIn('data-panel="firms"', html)
        self.assertIn("one flat monthly fee, never a fee per client", html.lower())
        css = (settings.BASE_DIR / "frontend" / "assets" / "tailwind.css").read_text()
        self.assertIn("[data-tabs]:not(.is-tabbed) .switch { display: none; }", css)  # no script, no switch, both lists show
        js = (settings.BASE_DIR / "frontend" / "static" / "js" / "app.js").read_text()
        self.assertIn("function tabs(", js)

    def test_key_phrases_are_highlighted_and_escaped(self):
        from core.templatetags.ui import emph
        self.assertEqual(str(emph("Say *this* <b>now</b>")), 'Say <strong class="hl font-semibold text-foreground">this</strong> &lt;b&gt;now&lt;/b&gt;')
        html = self.html()
        self.assertIn('class="hl font-semibold text-foreground">You choose.', html)
        self.assertIn('data-count="66"', html)  # the number counts up, and is already correct without script
        self.assertGreaterEqual(html.count("cta-pulse"), 3)  # the buttons that matter breathe softly

    def test_privacy_and_data_flow_sit_behind_a_button(self):
        html = self.html()
        self.assertIn('<details class="privacy', html)
        self.assertNotIn("<details class=\"privacy mt-8\" open", html)  # closed until asked
        self.assertIn("How your data and the law are handled", html)
        self.assertIn("The lawyer you choose", html)
        self.assertEqual(html.count('class="grid gap-1 py-4 md:grid-cols-[1fr_2fr] md:gap-10"'), 7)  # the seven stages

    def test_landing_has_no_inline_styles_or_scripts(self):
        html = self.html()
        self.assertNotIn("style=", html)
        self.assertNotIn("<script>", html)

    def test_first_scene_shows_without_javascript(self):
        html = self.html()
        self.assertIn('class="scene is-active" data-scene', html)  # only the first one is active in the markup
        self.assertEqual(html.count("is-active"), 2)  # the first scene and the first step label

    def test_script_respects_reduced_motion_and_marks_js(self):
        js = (settings.BASE_DIR / "frontend" / "static" / "js" / "app.js").read_text()
        self.assertIn("prefers-reduced-motion: reduce", js)
        self.assertIn("function loop(", js)
        self.assertIn("function roll(", js)
        theme = (settings.BASE_DIR / "frontend" / "static" / "js" / "theme.js").read_text()
        self.assertIn('classList.add("js")', theme)

    def test_compiled_css_has_the_gesture_and_loop_styles(self):
        css = (settings.BASE_DIR / "frontend" / "static" / "css" / "app.css").read_text()
        for name in (".envelope", ".reading-dots", ".odo-col", ".loop-nav", ".scene.is-active", ".hl"):
            self.assertIn(name, css)
        self.assertIn("animation-delay:0s!important", css.replace(" ", ""))  # reduced motion also drops delays

    def test_bold_font_is_shipped(self):
        fonts = settings.BASE_DIR / "frontend" / "static" / "fonts"
        for weight in (400, 500, 600, 700, 800):
            self.assertTrue((fonts / f"inter-latin-{weight}-normal.woff2").exists(), weight)


@override_settings(DEMO_MODE=True)
class DemoFirstCaseTests(TestCase):
    """The main demo moment: a lawyer opens a case that is already prepared."""

    def test_kessler_opens_prepared_case_with_brief(self):
        from accounts.models import User
        from cases.models import Mandate

        call_command("seed_demo", stdout=StringIO())
        kessler = User.objects.get(email="kessler.demo@example.com")
        mandate = Mandate.objects.get(lawyer__user=kessler, case__owner__email="mara.demo@example.com")
        self.assertEqual(mandate.status, Mandate.Status.REQUESTED)
        self.assertFalse(mandate.in_preview)
        self.client.force_login(kessler)
        page = unescape(self.client.get(reverse("lawyers:case", args=[mandate.case_id])).content.decode())
        self.assertIn("Assistant brief", page)
        self.assertIn("Open questions", page)
        self.assertIn("Draft first message to the client", page)
        self.assertIn("Decide on this request", page)


class RenderDemoConfigTests(SimpleTestCase):
    """The free demo blueprint must stay a demo: EU region, no real secrets in the file, invented data only."""

    def blueprint(self):
        return (settings.BASE_DIR / "render.yaml").read_text()

    def test_blueprint_is_free_eu_and_demo(self):
        text = self.blueprint()
        self.assertIn("plan: free", text)
        self.assertIn("region: frankfurt", text)
        self.assertIn("seed_demo", text)  # invented data is created again on each start
        self.assertIn("--workers 1", text)  # one worker on the small free instance
        self.assertIn("DATABASE_SSL", text)  # external PostgreSQL needs TLS
        self.assertIn("AI_PROVIDER", text)
        self.assertIn("value: rules", text)

    def test_blueprint_holds_no_secrets(self):
        text = self.blueprint()
        for key in ("DATABASE_URL", "SECRET_KEY", "FIELD_ENCRYPTION_KEY", "VAULT_KEY", "SITE_URL"):
            block = text.split(f"key: {key}")[1].split("- key:")[0]
            self.assertIn("sync: false", block, key)  # entered in Render, never committed

    def test_postgres_driver_is_installed(self):
        self.assertIn("psycopg[binary]==", (settings.BASE_DIR / "requirements.txt").read_text())
        import psycopg  # noqa: F401

    def test_gunicorn_is_installed_and_app_object_exists(self):
        self.assertIn("gunicorn==", (settings.BASE_DIR / "requirements.txt").read_text())
        from config import wsgi

        self.assertTrue(callable(wsgi.application))


@override_settings(DEMO_MODE=True)
class DemoLawyerListTests(TestCase):
    def test_seed_adds_about_200_invented_lawyers_in_many_areas(self):
        from collections import Counter

        from lawyers.models import LawyerProfile

        call_command("seed_demo", stdout=StringIO())
        invented = LawyerProfile.objects.filter(user__email__regex=r"\.\d{3}\.demo@example\.com$")
        self.assertEqual(invented.count(), 200)
        self.assertTrue(all(lp.user.email.endswith("@example.com") for lp in invented))
        self.assertEqual(len({lp.user.email for lp in invented}), 200)
        self.assertGreaterEqual(len({a for lp in invented for a in lp.areas}), 15)
        self.assertGreaterEqual(len({lp.city for lp in invented}), 8)
        self.assertGreater(invented.filter(verification="verified").count(), 180)
        self.assertTrue(all("Invented demo profile" in lp.bio for lp in invented))
        plans = Counter(lp.subscription.plan for lp in invented if hasattr(lp, "subscription"))
        self.assertTrue(plans)  # some have paid plans; plans never change ranking (matching has no plan input)

    def test_the_prepared_demo_cases_are_unchanged(self):
        from cases.models import Mandate

        call_command("seed_demo", stdout=StringIO())
        self.assertTrue(Mandate.objects.filter(lawyer__user__email="kessler.demo@example.com", case__owner__email="mara.demo@example.com").exists())

    def test_a_new_client_case_shows_at_least_six_lawyers_to_pick_from(self):
        from accounts.models import User
        from cases import services
        from cases.models import Case

        call_command("seed_demo", stdout=StringIO())
        lena = User.objects.get(email="jonas.demo@example.com")
        case = Case.objects.filter(owner=lena).first()
        self.client.force_login(lena)
        page = self.client.get(reverse("cases:lawyers", args=[case.pk])).content.decode()
        self.assertGreaterEqual(page.count("data-pick-box"), 6)
