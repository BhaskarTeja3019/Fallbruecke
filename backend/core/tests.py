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
