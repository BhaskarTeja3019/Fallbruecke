"""
Back up the local database into database/backups/ (git-ignored).

    python manage.py backup_db            # keeps the 10 newest backups
    python manage.py backup_db --keep 30

The backup holds the SQLite file and the encrypted evidence files. It does NOT hold the keys
(database/instance/dev_keys.json or .env): keep those somewhere else, so a stolen backup stays unreadable.
For PostgreSQL use pg_dump instead (see README).
"""
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = "Back up the SQLite database and encrypted evidence files into database/backups/."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=10, help="How many backups to keep.")

    def handle(self, *args, keep=10, **opts):
        if connection.vendor != "sqlite":
            raise CommandError("This command backs up SQLite only. For PostgreSQL run: pg_dump --format=custom $DATABASE_URL > backup.dump")
        source = Path(settings.DATABASES["default"]["NAME"])
        backup_dir = Path(settings.BACKUP_DIR)
        backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        snapshot = backup_dir / f"db-{stamp}.sqlite3"
        with sqlite3.connect(source) as src, sqlite3.connect(snapshot) as dst:
            src.backup(dst)  # consistent copy even while the app is running
        archive = backup_dir / f"fallbruecke-backup-{stamp}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snapshot, "db.sqlite3")
            evidence = Path(settings.EVIDENCE_ROOT)
            if evidence.exists():
                for f in evidence.rglob("*"):
                    if f.is_file():
                        z.write(f, Path("evidence") / f.relative_to(evidence))
        snapshot.unlink()
        old = sorted(backup_dir.glob("fallbruecke-backup-*.zip"))[:-keep] if keep > 0 else []
        for f in old:
            f.unlink()
        self.stdout.write(self.style.SUCCESS(f"Backup saved: {archive}"))
        self.stdout.write("Keys are not in the backup. Keep .env / dev_keys.json safe separately.")
