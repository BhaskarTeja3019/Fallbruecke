"""
Send due reminders to lawyers and expire unanswered case requests.

    python manage.py send_followups

The app also does this by itself every few minutes while it is used (FOLLOWUPS_AUTORUN). On a server,
run this command every 15 minutes (cron or Windows Task Scheduler) and set FOLLOWUPS_AUTORUN=false.
"""
from django.core.management.base import BaseCommand

from cases.followups import sweep


class Command(BaseCommand):
    help = "Send reminders for open case requests and expire old ones."

    def handle(self, *args, **opts):
        stats = sweep()
        self.stdout.write(self.style.SUCCESS(f"Reminders sent: {stats['reminded']} · requests expired: {stats['expired']}"))
