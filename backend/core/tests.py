import sqlite3
import tempfile
import zipfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings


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
    """Landing-page animations: markup hooks, the script and the styles are all there, and nothing is inline (strict CSP)."""

    def test_landing_has_the_gesture_hooks(self):
        html = self.client.get("/", HTTP_HOST="localhost").content.decode()
        for hook in ('class="hl"', "data-tilt", "data-rail", "data-reveal", "data-countdown", "draw-check", "hero-in", "nudge"):
            self.assertIn(hook, html)
        self.assertNotIn("style=", html)
        self.assertNotIn("<script>", html)

    def test_script_respects_reduced_motion_and_marks_js(self):
        js = (settings.BASE_DIR / "frontend" / "static" / "js" / "app.js").read_text()
        self.assertIn("prefers-reduced-motion: reduce", js)
        self.assertIn("function roll(", js)
        theme = (settings.BASE_DIR / "frontend" / "static" / "js" / "theme.js").read_text()
        self.assertIn('classList.add("js")', theme)

    def test_compiled_css_has_the_gesture_styles(self):
        css = (settings.BASE_DIR / "frontend" / "static" / "css" / "app.css").read_text()
        for name in (".envelope", ".reading-dots", ".odo-col", "data-rail", ".draw-check", ".hl"):
            self.assertIn(name, css)
        self.assertIn("animation-delay:0s!important", css.replace(" ", ""))  # reduced motion also drops delays
