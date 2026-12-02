# Fallbrücke: map for AI coding assistants

Read this first, then open only the files you need. Do not scan the whole repository.

## Layout
| Folder | Holds | Python? |
|---|---|---|
| `frontend/` | `templates/` (HTML), `static/` (compiled CSS, JS, fonts, icons, logo), `assets/tailwind.css` (design source), `brand/` (logo tools) | no app code |
| `backend/` | Django apps, one folder per area (below), `config/` (settings, URLs) | all app code |
| `database/` | `migrations/<app>/`, `seed/samples/`, `instance/` (SQLite, evidence, dev keys; git-ignored), `backups/` (git-ignored) | migrations only |

`manage.py` (project root) puts `backend/` and the root on the import path. Imports stay short: `from cases.models import Case`.

## Where things are (backend/)
- `accounts/` users, sign-in, 2FA (`views.py`), LinkedIn (`linkedin.py` + `linkedin_views.py`)
- `cases/` cases, documents, messages; `crypto.py` per-case encryption; `vault.py` tokenised identifiers; `services.py` all writes; `access.py` who sees what
- `lawyers/` profiles, `matching.py`, `verification.py`, `doccheck.py`, lawyer inbox
- `billing/` plans (`plans.py`), feature gate `services.has_feature()`, Stripe test mode (`stripe_api.py`)
- `agents/` AI agents (reader, interviewer, reviewer, brief) and background jobs
- `intelligence/` rules: `extract.py`, `classify.py`, `guardrails.py` (advice filter, pseudonymise), `llm.py`; `evals/` accuracy test set
- `legal/` case types, questions, deadline rules, statutes
- `console/` admin pages (`accuracy_views.py` for the test set)
- `core/` landing page, help bot (`helpbot.py`: approved answers only, refuses legal questions; panel `partials/helpbot.html`, `/help/`), CSP middleware, `templatetags/ui.py` (`{% icon %}`, `{% badge %}`), management commands
- `audit/` hash-chained audit log
- `notifications/` in-app notifications + emails (`services.notify`); `cases/followups.py` reminders, expiry, taken, proposals
- Gestures (small animations): CSS at the end of `frontend/assets/tailwind.css`, script at the end of `frontend/static/js/app.js`; landing page loop `data-loop` / `data-scene` / `data-goto`; other hooks `data-tabs` (switch), `data-count`, `.cta-pulse`, `data-reveal`, `data-countdown`, `data-grow`, `.hl`, `.envelope`. All switch off for reduced motion. Landing page stays short; display font is Inter 700/800.
- Voice: `intelligence/speech.py` (Whisper, optional), `cases/voice_views.py`, `partials/voice.html` + `{% voice_input %}`, `{% speak_button %}`

A page = `backend/<app>/urls.py` → `views.py` → `frontend/templates/<app>/<page>.html`.

## Commands (project root, venv on)
`python manage.py runserver` · `test` · `migrate` · `makemigrations` (writes into database/migrations) ·
`seed_demo --reset` · `ai_accuracy` · `backup_db` · `send_followups` · `speech_setup` ·
CSS: `npx @tailwindcss/cli@4.1.18 -i frontend/assets/tailwind.css -o frontend/static/css/app.css --minify`

## Rules that must not break
- The AI organises facts and never gives legal advice. Deadlines come from rules, never AI.
- Case content is encrypted per case; personal identifiers are tokenised into the vault (separate VAULT_KEY).
- Strict CSP: no inline `<script>` or `style=""`. JS goes in `frontend/static/js/app.js`.
- Lawyers pay flat monthly fees only, never per client (§49b(3) BRAO). Plans never change ranking. Stripe test keys only.
- Invented demo data only. Never commit `.env`, `database/instance/`, backups or bundles.
- Every change gets tests in the app's `tests.py`. Run `ai_accuracy` after changing AI prompts or rules.

## Save tokens
- Never open: `frontend/static/css/app.css`, `frontend/static/js/htmx.min.js`, fonts, `database/instance/`, backups.
- Migrations are generated: create them with `makemigrations`, don't read them.
- Find before reading: search for a function name instead of opening whole folders.
