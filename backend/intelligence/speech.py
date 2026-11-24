"""
Speech to text on this server, with Whisper (faster-whisper, open source, runs offline).

  * The recording is written to a temporary file only while it is transcribed, then deleted. It is never stored.
  * The text goes back to the person's browser, into the text box. Nothing is saved until the person checks
    the text and saves it themselves.
  * Whisper is optional: without `pip install -r requirements-voice.txt` the microphone uses the browser option
    (only after consent) or is hidden.

A short list of legal words is given to Whisper as a hint, so words like "Kündigung", "Jobcenter" or
"Mieterhöhung" are written correctly even when spoken quickly.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
from dataclasses import dataclass

from django.conf import settings

log = logging.getLogger("aiadvocate")

# Languages offered in the picker: code -> name in that language. Whisper understands many more with "auto".
LANGUAGES = [
    ("auto", "Detect automatically"),
    ("de", "Deutsch"),
    ("en", "English"),
    ("tr", "Türkçe"),
    ("ar", "العربية"),
    ("uk", "Українська"),
    ("ru", "Русский"),
    ("pl", "Polski"),
    ("fa", "فارسی"),
    ("es", "Español"),
]
LANGUAGE_CODES = {code for code, _ in LANGUAGES}

# Words people use when they talk about legal problems. Helps Whisper spell them right.
LEGAL_HINT = (
    "Kündigung, Arbeitsvertrag, Abmahnung, Abfindung, Arbeitsgericht, Betriebsrat, Lohn, Gehalt, Mieterhöhung, "
    "Vermieter, Hausverwaltung, Kaution, Nebenkostenabrechnung, Eigenbedarf, Jobcenter, Bürgergeld, Agentur für Arbeit, "
    "Bescheid, Widerspruch, Unterhalt, Sorgerecht, Bußgeldbescheid, Inkasso, Mahnung, Ausländerbehörde, Aufenthaltstitel."
)


class SpeechUnavailable(Exception):
    """Server transcription is not installed or switched off."""


class SpeechError(Exception):
    """The recording could not be turned into text. The message is safe to show."""


@dataclass
class Transcript:
    text: str
    language: str
    seconds: float


_model = None
_model_lock = threading.Lock()


def _import_whisper():
    try:
        from faster_whisper import WhisperModel  # noqa: PLC0415
    except ImportError as exc:
        raise SpeechUnavailable("Voice input on the server is not installed.") from exc
    return WhisperModel


def available() -> bool:
    if not settings.SPEECH_ENABLED:
        return False
    try:
        _import_whisper()
    except SpeechUnavailable:
        return False
    return True


def _get_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                WhisperModel = _import_whisper()
                _model = WhisperModel(settings.SPEECH_MODEL, device=settings.SPEECH_DEVICE, compute_type=settings.SPEECH_COMPUTE_TYPE)
    return _model


def check_upload(name: str, size: int, content_type: str) -> None:
    if size <= 0:
        raise SpeechError("The recording is empty. Please try again.")
    if size > settings.SPEECH_MAX_MB * 1024 * 1024:
        raise SpeechError(f"The recording is too long. Please keep it under {settings.SPEECH_MAX_SECONDS // 60} minutes.")
    ok_type = (content_type or "").split(";")[0].strip().lower()
    if ok_type and not (ok_type.startswith("audio/") or ok_type in {"video/webm", "application/octet-stream"}):
        raise SpeechError("This is not a sound recording.")


def transcribe(upload, language: str = "auto") -> Transcript:
    """Turn an uploaded recording (Django UploadedFile) into text. The audio is deleted afterwards."""
    if not settings.SPEECH_ENABLED:
        raise SpeechUnavailable("Voice input on the server is switched off.")
    check_upload(getattr(upload, "name", ""), getattr(upload, "size", 0), getattr(upload, "content_type", ""))
    lang = language if language in LANGUAGE_CODES and language != "auto" else None
    model = _get_model()
    fd, path = tempfile.mkstemp(suffix=".audio")
    started = time.monotonic()
    try:
        with os.fdopen(fd, "wb") as fh:
            for chunk in upload.chunks():
                fh.write(chunk)
        try:
            segments, info = model.transcribe(path, language=lang, vad_filter=True, beam_size=5,
                                              initial_prompt=LEGAL_HINT, condition_on_previous_text=False)
            parts = []
            for seg in segments:
                if seg.start > settings.SPEECH_MAX_SECONDS:
                    break
                parts.append(seg.text.strip())
        except Exception as exc:  # noqa: BLE001 - decoder errors differ between formats
            log.warning("Speech could not be transcribed: %s", type(exc).__name__)
            raise SpeechError("The recording could not be understood. Please try again in a quieter place.") from exc
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    text = clean(" ".join(p for p in parts if p))
    if not text:
        raise SpeechError("No speech was heard. Please check your microphone and try again.")
    return Transcript(text=text, language=getattr(info, "language", lang or ""), seconds=round(time.monotonic() - started, 1))


def clean(text: str) -> str:
    """Tidy a transcript: single spaces, no repeated hint text, at most 5000 characters."""
    text = " ".join((text or "").split())
    if text.startswith(LEGAL_HINT[:40]):  # Whisper sometimes repeats the hint when it hears silence
        text = text[len(LEGAL_HINT):].strip()
    return text[:5000]
