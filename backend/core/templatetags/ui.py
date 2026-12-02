import re
from functools import lru_cache

from django import template
from django.conf import settings
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

from legal.catalog import AREAS, CASE_TYPES, LANGUAGES
from legal.deadlines import days_left_text, parse_date

register = template.Library()

_ICON_DIR = settings.FRONTEND_DIR / "static" / "icons"
_NAME = re.compile(r"^[a-z0-9-]+$")


@lru_cache(maxsize=128)
def _svg(name: str) -> str:
    if not _NAME.match(name):
        return ""
    path = _ICON_DIR / f"{name}.svg"
    if not path.exists():
        return ""
    svg = path.read_text()
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S).strip()
    # Strip size and class only from the outer <svg> tag; <rect width=…> inside must stay.
    head_end = svg.index(">") + 1
    svg = re.sub(r'\s(width|height|class)="[^"]*"', "", svg[:head_end]) + svg[head_end:]
    return svg


@register.simple_tag
def icon(name: str, css: str = "size-4"):
    svg = _svg(name)
    if not svg:
        return ""
    css = re.sub(r"[^\w\s\-/:\[\].]", "", css)
    return mark_safe(svg.replace("<svg", f'<svg class="{css} shrink-0" aria-hidden="true" focusable="false"', 1))


@register.filter
def nice_date(value):
    d = parse_date(value)
    return d.strftime("%a, %d %b %Y") if d else "—"


@register.filter
def short_date(value):
    d = parse_date(value)
    return d.strftime("%d %b") if d else "—"


@register.filter
def days_left(value):
    try:
        return days_left_text(int(value))
    except (TypeError, ValueError):
        return ""


@register.filter
def case_type_label(value):
    ct = CASE_TYPES.get(value or "")
    return ct.label if ct else "Not classified yet"


@register.filter
def topic_label(value):
    from legal.topics import topic_for

    return topic_for(value)


@register.filter
def area_label(value):
    a = AREAS.get(value or "")
    return a.name if a else value


@register.filter
def language_label(value):
    return LANGUAGES.get(value, value)


@register.filter
def percent(value):
    try:
        return f"{round(float(value) * 100)}%"
    except (TypeError, ValueError):
        return "—"


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


URGENCY_CLASSES = {
    "overdue": "border-destructive/50 bg-danger-soft",
    "critical": "border-destructive/50 bg-danger-soft",
    "soon": "border-warning/50 bg-warning-soft",
    "ok": "border-border bg-card",
    "info": "border-border bg-card",
    "past": "border-border bg-muted",
}
URGENCY_TEXT = {
    "overdue": "text-destructive",
    "critical": "text-destructive",
    "soon": "text-warning",
    "ok": "text-success",
    "info": "text-muted-foreground",
    "past": "text-muted-foreground",
}


@register.filter
def urgency_box(value):
    return URGENCY_CLASSES.get(value, "border-border bg-card")


@register.filter
def urgency_text(value):
    return URGENCY_TEXT.get(value, "text-muted-foreground")


STATUS_BADGES = {
    # case
    "draft": "bg-muted text-muted-foreground",
    "confirmed": "bg-accent text-accent-foreground",
    "shared": "bg-warning-soft text-warning",
    "active": "bg-success-soft text-success",
    "closed": "bg-secondary text-secondary-foreground",
    # mandate
    "requested": "bg-warning-soft text-warning",
    "accepted": "bg-success-soft text-success",
    "declined": "bg-danger-soft text-destructive",
    "withdrawn": "bg-muted text-muted-foreground",
    # verification / requests
    "pending": "bg-warning-soft text-warning",
    "verified": "bg-success-soft text-success",
    "rejected": "bg-danger-soft text-destructive",
    "open": "bg-warning-soft text-warning",
    "done": "bg-success-soft text-success",
    # cross-check
    "ok": "bg-success-soft text-success",
    "from_document": "bg-accent text-accent-foreground",
    "conflict": "bg-danger-soft text-destructive",
    "check": "bg-warning-soft text-warning",
    "missing": "bg-muted text-muted-foreground",
}
CROSSCHECK_LABELS = {"ok": "Matches", "from_document": "From document", "conflict": "Conflict", "check": "Check", "missing": "Missing"}


@register.simple_tag
def badge(status, label=None):
    css = STATUS_BADGES.get(status, "bg-muted text-muted-foreground")
    text = label or CROSSCHECK_LABELS.get(status) or str(status).replace("_", " ").capitalize()
    return format_html('<span class="inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap {}">{}</span>', css, text)


@register.inclusion_tag("partials/voice.html", takes_context=True)
def voice_input(context, target_id: str, compact: bool = False):
    """Microphone for a text box: speech on this server by default, the browser's option only after consent."""
    from django.conf import settings as s

    from cases.voice_views import BROWSER_CONSENT_TEXT, browser_consent_given
    from intelligence import speech

    request = context.get("request")
    user = getattr(request, "user", None)
    server = speech.available()
    browser_allowed = s.BROWSER_SPEECH_ALLOWED
    return {
        "show": bool(user and user.is_authenticated and getattr(user, "role", "") == "client" and (server or browser_allowed)),
        "target_id": target_id,
        "compact": compact,
        "server": server,
        "browser_allowed": browser_allowed,
        "browser_ok": browser_consent_given(user) if user else False,
        "consent_text": BROWSER_CONSENT_TEXT,
        "languages": speech.LANGUAGES,
        "max_seconds": s.SPEECH_MAX_SECONDS,
        "csrf_token": context.get("csrf_token"),
    }


@register.inclusion_tag("partials/speak.html")
def speak_button(target: str, label: str = "Read aloud", lang: str = "", suffix=""):
    """Reads a piece of the page aloud with the browser's own voices. Nothing is sent anywhere."""
    return {"target": f"{target}{suffix}", "label": label, "lang": lang}


@register.filter
def emph(value):
    """Turns *word* into a highlighted key phrase. Everything else is escaped."""
    parts = re.split(r"\*([^*]+)\*", str(value))
    return mark_safe("".join(
        format_html('<strong class="hl font-semibold text-foreground">{}</strong>', p) if i % 2 else conditional_escape(p)
        for i, p in enumerate(parts)
    ))


@register.inclusion_tag("partials/helpbot.html", takes_context=True)
def helpbot(context):
    """The floating help bot: approved answers about how Fallbrücke works, never legal advice."""
    from core.helpbot import BY_KEY, GREETING_REPLY, STARTERS

    return {"greeting": GREETING_REPLY, "starters": [BY_KEY[k] for k in STARTERS], "csrf_token": context.get("csrf_token")}
