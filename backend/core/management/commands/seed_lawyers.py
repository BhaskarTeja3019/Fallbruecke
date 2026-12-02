"""Add invented demo lawyers (default 200) to an existing demo database."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from core.demo_lawyers import build_demo_lawyers
from lawyers.models import LawyerProfile


class Command(BaseCommand):
    help = "Add about 200 invented lawyers across many areas of law and cities (demo mode only)."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=200)

    def handle(self, *args, count=200, **opts):
        if not settings.DEMO_MODE:
            raise CommandError("seed_lawyers creates invented people and only runs with DEMO_MODE on.")
        if LawyerProfile.objects.filter(user__email__regex=r"\.\d{3}\.demo@example\.com$").exists():
            self.stdout.write("Invented demo lawyers already exist. Nothing added.")
            return
        admin = User.objects.filter(role="admin").first()
        made = build_demo_lawyers(count, admin=admin, start=100)
        self.stdout.write(self.style.SUCCESS(f"Added {len(made)} invented lawyers."))
