"""
Voice input: the person talks, the text appears in the box, the person checks it and saves it.

  * POST voice/transcribe/       a recording -> {"text": ...}; turned into text on this server, never stored
  * POST voice/browser-consent/  the person agrees to use their browser's speech recognition (audio goes to
                                 Google or Apple), or withdraws that agreement

No case content is written to the audit log: only that a recording was transcribed, its length and language.
"""
from __future__ import annotations

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from audit.models import record
from core.decorators import role_required
from intelligence import speech

from .models import Consent

client_only = role_required("client")

BROWSER_CONSENT_TEXT = ("I agree that my browser's speech recognition is used. While I speak, my browser sends the "
                        "recording to its provider (Google for Chrome, Microsoft for Edge, Apple for Safari) to turn it into text. "
                        "I can withdraw this at any time.")


def browser_consent_given(user) -> bool:
    if not settings.BROWSER_SPEECH_ALLOWED or not getattr(user, "is_authenticated", False):
        return False
    return Consent.objects.filter(user=user, kind=Consent.Kind.BROWSER_SPEECH, withdrawn_at__isnull=True).exists()


def _over_limit(user) -> bool:
    key = f"voice:{user.pk}:{timezone.now():%Y%m%d%H}"
    count = cache.get_or_set(key, 0, 3600)
    if count >= settings.SPEECH_PER_HOUR:
        return True
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, 3600)
    return False


@require_POST
@client_only
def transcribe(request):
    if not speech.available():
        return JsonResponse({"error": "Voice input on the server is not set up yet."}, status=503)
    if _over_limit(request.user):
        return JsonResponse({"error": "You have recorded a lot in the last hour. Please type, or try again later."}, status=429)
    upload = request.FILES.get("audio")
    if not upload:
        return JsonResponse({"error": "No recording was received. Please try again."}, status=400)
    language = request.POST.get("language", "auto")
    try:
        result = speech.transcribe(upload, language)
    except speech.SpeechUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)
    except speech.SpeechError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    record("voice.transcribed", request.user, request.user, provider="server", language=result.language,
           characters=len(result.text), seconds=result.seconds)
    return JsonResponse({"text": result.text, "language": result.language})


@require_POST
@client_only
def browser_consent(request):
    if not settings.BROWSER_SPEECH_ALLOWED:
        return JsonResponse({"error": "This option is switched off."}, status=403)
    if request.POST.get("action") == "withdraw":
        n = Consent.objects.filter(user=request.user, kind=Consent.Kind.BROWSER_SPEECH, withdrawn_at__isnull=True).update(withdrawn_at=timezone.now())
        record("consent.withdrawn", request.user, request.user, kind="browser_speech")
        return JsonResponse({"ok": True, "withdrawn": n})
    if request.POST.get("agree") != "yes":
        return JsonResponse({"error": "Please tick the box to agree."}, status=400)
    if not browser_consent_given(request.user):
        Consent.objects.create(user=request.user, kind=Consent.Kind.BROWSER_SPEECH, details={"text": BROWSER_CONSENT_TEXT})
        record("consent.given", request.user, request.user, kind="browser_speech")
    return JsonResponse({"ok": True})
