"""
Fallbrücke settings.

Everything secret or environment-specific comes from environment variables (or a .env file).
Local development works without any setup: missing keys are generated once and stored in
instance/dev_keys.json (git-ignored). With DEBUG off, missing keys stop the server instead.
"""
import json
import secrets
from pathlib import Path

import dj_database_url
from cryptography.fernet import Fernet
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv
import os

# Project layout:  frontend/ (pages, design)  ·  backend/ (Python code)  ·  database/ (migrations, data, backups)
BACKEND_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = BACKEND_DIR.parent
FRONTEND_DIR = BASE_DIR / "frontend"
DATABASE_DIR = BASE_DIR / "database"
load_dotenv(BASE_DIR / ".env")


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def env_bool(name: str, default: bool = False) -> bool:
    return (env(name, str(default)) or "").strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("DEBUG", True)
DEMO_MODE = env_bool("DEMO_MODE", DEBUG)  # demo sign-in buttons and demo reset; never enable in production

# Local data (SQLite file, uploaded evidence, dev keys). Git-ignored. An older top-level instance/ is still used if present.
INSTANCE_DIR = DATABASE_DIR / "instance"
if not INSTANCE_DIR.exists() and (BASE_DIR / "instance").exists():
    INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(exist_ok=True)


def _dev_keys() -> dict:
    """Generate local keys once, so the app runs out of the box on a laptop."""
    path = INSTANCE_DIR / "dev_keys.json"
    if path.exists():
        return json.loads(path.read_text())
    keys = {"SECRET_KEY": secrets.token_urlsafe(50), "FIELD_ENCRYPTION_KEY": Fernet.generate_key().decode()}
    path.write_text(json.dumps(keys, indent=2))
    return keys


def _dev_keys_with_vault() -> dict:
    keys = _dev_keys()
    if "VAULT_KEY" not in keys:  # added later: older dev key files get one once
        keys["VAULT_KEY"] = Fernet.generate_key().decode()
        (INSTANCE_DIR / "dev_keys.json").write_text(json.dumps(keys, indent=2))
    return keys


_local = _dev_keys_with_vault() if DEBUG else {}

SECRET_KEY = env("SECRET_KEY") or _local.get("SECRET_KEY")
# Master key(s) that wrap each case's own key. Several keys separated by commas = key rotation (first is used to encrypt).
FIELD_ENCRYPTION_KEYS = [k.strip() for k in (env("FIELD_ENCRYPTION_KEY") or _local.get("FIELD_ENCRYPTION_KEY") or "").split(",") if k.strip()]
# Separate key for the token vault (personal identifiers). Never the same as FIELD_ENCRYPTION_KEY.
VAULT_KEYS = [k.strip() for k in (env("VAULT_KEY") or _local.get("VAULT_KEY") or "").split(",") if k.strip()]
if not SECRET_KEY or not FIELD_ENCRYPTION_KEYS or not VAULT_KEYS:
    raise ImproperlyConfigured("Set SECRET_KEY, FIELD_ENCRYPTION_KEY and VAULT_KEY in the environment (see .env.example).")
if set(VAULT_KEYS) & set(FIELD_ENCRYPTION_KEYS):
    raise ImproperlyConfigured("VAULT_KEY must be different from FIELD_ENCRYPTION_KEY.")

ALLOWED_HOSTS = [h.strip() for h in (env("ALLOWED_HOSTS", "localhost,127.0.0.1") or "").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in (env("CSRF_TRUSTED_ORIGINS", "") or "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "core",
    "audit",
    "lawyers",
    "cases",
    "console",
    "agents",
    "billing",
    "notifications",
]

# All database migrations live in database/migrations/<app>/ instead of inside each app.
MIGRATION_MODULES = {app: f"database.migrations.{app}" for app in
                     ("accounts", "agents", "audit", "billing", "cases", "console", "core", "lawyers", "notifications")}
BACKUP_DIR = DATABASE_DIR / "backups"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.middleware.IdleTimeoutMiddleware",
    "notifications.middleware.FollowupTickMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

if not DEBUG:  # serves compressed static files in production; runserver handles them in development
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [FRONTEND_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.site",
                "notifications.context_processors.unread",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------- Database: SQLite by default, PostgreSQL by setting DATABASE_URL ----------
DATABASES = {
    "default": dj_database_url.parse(
        env("DATABASE_URL", f"sqlite:///{(INSTANCE_DIR / 'db.sqlite3').as_posix()}"),
        conn_max_age=60,
        ssl_require=env_bool("DATABASE_SSL", False),
    )
}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    DATABASES["default"].setdefault("OPTIONS", {})["timeout"] = 20  # background agent jobs write too

TEST_RUNNER = "core.test_runner.BackendRunner"
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:sign_in"
LOGIN_REDIRECT_URL = "core:home"

# Argon2id first (OWASP recommendation); others kept only to verify older hashes.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]

# Federal lawyer directory (Bundesweites Amtliches Anwaltsverzeichnis), used by admins to check lawyers by hand.
LAWYER_DIRECTORY_URL = env("LAWYER_DIRECTORY_URL", "https://www.bea-brak.de/bravsearch/")

# Text recognition (Tesseract OCR) for scanned documents. Found automatically in the usual Windows folder.
_TESS_WIN = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
TESSERACT_CMD = env("TESSERACT_CMD", str(_TESS_WIN) if _TESS_WIN.exists() else "")

# One-time invite / set-password links stay valid for 7 days.
PASSWORD_RESET_TIMEOUT = 7 * 24 * 3600

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Europe/Berlin"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [FRONTEND_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        if DEBUG
        else "whitenoise.storage.CompressedManifestStaticFilesStorage"
    },
}

# Evidence files: encrypted, outside any public folder, only served through an authorised view.
EVIDENCE_ROOT = Path(env("EVIDENCE_ROOT", str(INSTANCE_DIR / "evidence")))
EVIDENCE_ROOT.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_MB = int(env("MAX_UPLOAD_MB", "10"))
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = MAX_UPLOAD_MB * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------- Sessions and cookies ----------
SESSION_COOKIE_AGE = 60 * 60 * 8  # 8 hours
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # HTMX reads the token from the page, not the cookie; kept default for forms
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_NAME = "aia_session"
CSRF_COOKIE_NAME = "aia_csrf"

# ---------- Transport security (active when DEBUG is off) ----------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# ---------- Sign-in protection ----------
LOGIN_MAX_ATTEMPTS = int(env("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_MINUTES = int(env("LOGIN_LOCKOUT_MINUTES", "15"))

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# ---------- AI ----------
# AI_PROVIDER: rules (no AI, default) | llm (OpenAI-compatible API: Ollama on your computer, or an EU cloud service)
AI_PROVIDER = env("AI_PROVIDER", "rules")
AI_BASE_URL = (env("AI_BASE_URL", "http://localhost:11434/v1") or "").rstrip("/")
# Default model fits a laptop with 8 GB RAM. With 16 GB+ use qwen2.5:7b.
AI_MODEL = env("AI_MODEL", "qwen2.5:3b")
AI_API_KEY = env("AI_API_KEY")
AI_TIMEOUT_SECONDS = int(env("AI_TIMEOUT_SECONDS", "240"))
# Cloud AI is refused unless explicitly allowed, and then only for hosts on this list (EU providers).
AI_ALLOW_REMOTE = env_bool("AI_ALLOW_REMOTE", False)
AI_REMOTE_HOSTS = [h.strip().lower() for h in (env("AI_REMOTE_HOSTS", "api.mistral.ai") or "").split(",") if h.strip()]
# How much of each document goes into one AI request (small models have small context windows).
AI_DOC_CHARS = int(env("AI_DOC_CHARS", "1800"))
# Limits per person, to protect a small machine and to stop abuse.
AI_JOBS_PER_HOUR = int(env("AI_JOBS_PER_HOUR", "20"))
# Agent jobs run in a background thread; tests set this to run them inline.
AGENT_JOBS_SYNC = env_bool("AGENT_JOBS_SYNC", False) or "test" in __import__("sys").argv[1:2]

# ---------- Email ----------
# Without SMTP settings, emails are printed in the terminal (runserver) instead of being sent.
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
EMAIL_TIMEOUT = 15
EMAIL_BACKEND = env("EMAIL_BACKEND", "") or (
    "django.core.mail.backends.smtp.EmailBackend" if EMAIL_HOST else "django.core.mail.backends.console.EmailBackend")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Fallbrücke <no-reply@fallbruecke.de>")
SITE_URL = (env("SITE_URL", "http://127.0.0.1:8000") or "").rstrip("/")

# ---------- Lawyer requests and follow-ups ----------
MAX_PARALLEL_REQUESTS = int(env("MAX_PARALLEL_REQUESTS", "6"))   # lawyers a person can ask at the same time
REQUEST_RESPONSE_HOURS = int(env("REQUEST_RESPONSE_HOURS", "72"))  # then the request expires
REMINDER_AFTER_HOURS = tuple(int(h) for h in (env("REMINDER_AFTER_HOURS", "24,48") or "").split(",") if h.strip())
# Urgent cases (legal deadline within URGENT_DEADLINE_DAYS): shorter answer window and earlier reminders.
URGENT_DEADLINE_DAYS = int(env("URGENT_DEADLINE_DAYS", "7"))
URGENT_RESPONSE_HOURS = int(env("URGENT_RESPONSE_HOURS", "24"))
URGENT_REMINDER_AFTER_HOURS = tuple(int(h) for h in (env("URGENT_REMINDER_AFTER_HOURS", "4,12") or "").split(",") if h.strip())
# Reminders and expiry run by themselves every few minutes while the app is used, or with `manage.py send_followups`.
FOLLOWUPS_AUTORUN = env_bool("FOLLOWUPS_AUTORUN", True) and "test" not in __import__("sys").argv[1:2]
FOLLOWUP_TICK_SECONDS = int(env("FOLLOWUP_TICK_SECONDS", "300"))

# ---------- Voice input ----------
# Speech is turned into text on this server with Whisper (pip install -r requirements-voice.txt). Recordings are
# never stored. The browser's own speech recognition is offered only after the person agrees, because Chrome sends
# the audio to Google and Safari to Apple.
SPEECH_ENABLED = env_bool("SPEECH_ENABLED", True)
SPEECH_MODEL = env("SPEECH_MODEL", "small")              # tiny, base, small, medium: bigger = better and slower
SPEECH_DEVICE = env("SPEECH_DEVICE", "cpu")
SPEECH_COMPUTE_TYPE = env("SPEECH_COMPUTE_TYPE", "int8")  # int8 keeps memory low on an 8 GB laptop
SPEECH_MAX_SECONDS = int(env("SPEECH_MAX_SECONDS", "300"))  # one recording, at most 5 minutes
SPEECH_MAX_MB = int(env("SPEECH_MAX_MB", "15"))
SPEECH_PER_HOUR = int(env("SPEECH_PER_HOUR", "40"))        # recordings per person per hour
BROWSER_SPEECH_ALLOWED = env_bool("BROWSER_SPEECH_ALLOWED", True)

# ---------- Two-factor sign-in ----------
# Roles that must set up an authenticator app before using the platform (off in demo mode).
REQUIRE_2FA_ROLES = [r.strip() for r in (env("REQUIRE_2FA_ROLES", "" if DEMO_MODE else "lawyer,admin") or "").split(",") if r.strip()]

# ---------- Sessions: sign out after inactivity ----------
IDLE_TIMEOUT_MINUTES = int(env("IDLE_TIMEOUT_MINUTES", "30"))

# ---------- Plans and billing (flat monthly fees only: no fee per client, §49b(3) BRAO) ----------
# Stripe is used in TEST MODE ONLY. Live keys are refused until the legal opinion on the price model is done.
STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY", "")
STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET", "")
STRIPE_PRICE_PRO = env("STRIPE_PRICE_PRO", "")
STRIPE_PRICE_KANZLEI = env("STRIPE_PRICE_KANZLEI", "")
# Pilot phase: every lawyer gets the Pro features free (no payment at all).
BILLING_PILOT_FREE_PRO = env_bool("BILLING_PILOT_FREE_PRO", False)
KANZLEI_SEATS = int(env("KANZLEI_SEATS", "5"))

# ---------- Sign in with LinkedIn (OpenID Connect). Off until both values are set. ----------
LINKEDIN_CLIENT_ID = env("LINKEDIN_CLIENT_ID", "")
LINKEDIN_CLIENT_SECRET = env("LINKEDIN_CLIENT_SECRET", "")

# Public holidays used for deadline shifting (§193 BGB). Only Berlin is implemented for now.
HOLIDAY_STATE = "BE"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO" if not DEBUG else "WARNING"},
    "loggers": {"aiadvocate": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
