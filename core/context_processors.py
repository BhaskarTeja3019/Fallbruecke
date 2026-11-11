from django.conf import settings


def site(request):
    return {
        "DEMO_MODE": settings.DEMO_MODE,
        "AI_PROVIDER": settings.AI_PROVIDER,
        "LINKEDIN_ENABLED": bool(settings.LINKEDIN_CLIENT_ID and settings.LINKEDIN_CLIENT_SECRET),
    }
