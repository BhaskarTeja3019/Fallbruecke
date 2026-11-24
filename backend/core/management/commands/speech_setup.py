"""Download and test the speech model once, so the first person who presses Speak does not wait for it."""
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from intelligence import speech


class Command(BaseCommand):
    help = "Downloads the Whisper speech model (once) and checks that voice input works on this computer."

    def handle(self, *args, **options):
        if not settings.SPEECH_ENABLED:
            raise CommandError("Voice input is switched off (SPEECH_ENABLED=false in .env).")
        if not speech.available():
            raise CommandError("Whisper is not installed. Run:  pip install -r requirements-voice.txt")
        self.stdout.write(f"Loading the '{settings.SPEECH_MODEL}' speech model. The first time it is downloaded "
                          "(small: about 500 MB), which can take a few minutes...")
        started = time.monotonic()
        try:
            speech._get_model()
        except Exception as exc:  # noqa: BLE001
            raise CommandError(f"The model could not be loaded: {exc}") from exc
        self.stdout.write(self.style.SUCCESS(f"Voice input is ready ({time.monotonic() - started:.0f} s). "
                                             "Recordings are turned into text on this computer and never stored."))
