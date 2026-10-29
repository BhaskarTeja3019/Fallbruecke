# AI Advocate — Python version

Legal case preparation platform: a person describes their problem and uploads their letter; the platform reads the
document, sorts the case into one of **66 case types**, asks the right questions, cross-checks the facts, calculates
legal deadlines and shows **verified lawyers** who fit. Lawyers receive a ready, organised case file.

Built with **Django 5.2 + HTMX + Tailwind** (compiled, no Node.js needed). All code is Python.
All demo data is **invented**. Do not enter real personal data until the legal review and DPIA are done.

---

## Run it on Windows (step by step)

You need **Python 3.11 or newer**. Check in Command Prompt: `python --version`.
If it is missing, install it from https://www.python.org/downloads/ and tick **"Add python.exe to PATH"** in the installer.

1. Unzip `ai-advocate-py.zip` to `C:\Users\<you>\Projects\ai-advocate-py`
2. Open **Command Prompt** and go to the folder:
   ```
   cd C:\Users\<you>\Projects\ai-advocate-py
   ```
3. Create a virtual environment (once):
   ```
   python -m venv .venv
   ```
4. Activate it (every time you open a new Command Prompt):
   ```
   .venv\Scripts\activate
   ```
   You now see `(.venv)` at the start of the line.
5. Install the packages (once):
   ```
   pip install -r requirements.txt
   ```
6. Create the database (once, and after updates):
   ```
   python manage.py migrate
   ```
7. Load the demo data (once; `--reset` starts again from scratch):
   ```
   python manage.py seed_demo
   ```
8. Start the server:
   ```
   python manage.py runserver
   ```
9. Open **http://127.0.0.1:8000** in your browser. Sign in with a demo account (one click) or create your own.
   Password for all demo accounts: `advocate-demo-2026`.

Stop the server with **Ctrl + C**. Next time you only need steps 2, 4 and 8.

On macOS/Linux use `python3` and `source .venv/bin/activate` instead.

### Demo accounts

| Account | Who | What to try |
| --- | --- | --- |
| lena.demo@example.com | Person, dismissal | Summary with cross-check → "Use this" → confirm → choose a lawyer |
| jonas.demo@example.com | Person, rent increase | Waiting for the lawyer |
| aylin.demo@example.com | Person, child support | Lawyer accepted, messages |
| kessler.demo@example.com | Employment lawyer | Accept Lena's case after she sends it |
| berger.demo@example.com | Tenancy lawyer | Decide on Jonas's request |
| yilmaz.demo@example.com | Family lawyer | Active mandate with messages |
| admin.demo@example.com | Platform admin | Verification, AI review, data requests, audit log |

Sample letters to upload are in `samples/` (PDF and TXT).

---

## Connect a free AI model (optional)

Without AI the platform uses built-in rules (keyword classification and a template summary). To use an AI model,
copy `.env.example` to `.env` and choose one option, then restart the server:

- **Ollama (free, on your computer, nothing leaves it):** install from https://ollama.com, run `ollama pull qwen2.5:7b`,
  then in `.env`: `AI_PROVIDER=llm`, `AI_BASE_URL=http://localhost:11434/v1`, `AI_MODEL=qwen2.5:7b`.
- **Mistral (free API key, EU company):** create a key at https://console.mistral.ai, switch off "Anonymous improvement
  data", then: `AI_PROVIDER=llm`, `AI_BASE_URL=https://api.mistral.ai/v1`, `AI_MODEL=mistral-small-latest`, `AI_API_KEY=...`.

Check it under **Admin → Overview → AI service → Test connection**. If the AI is unreachable, the rules are used and the
summary says so.

---

## How a case is triangulated

```
story + letter ──► document reading (rules: dates, sender, amounts)  ─┐
                   + AI reading (optional, pseudonymised)              │
story + answers ─► classification: rules + AI, fixed list of 66 types ├─► cross-check ─► person confirms ─► matching
dates ──────────► deadline engine (fixed legal rules only)            ─┘   (ok / from document /             (filters + published score,
                                                                             conflict / check / missing)       person chooses)
```

- **The AI never sees names.** Names, emails, phone numbers, IBANs and street addresses are replaced before sending.
- **The AI cannot invent categories or laws.** Unknown case types and citations not in the whitelist are dropped.
- **The AI cannot give advice.** Sentences that assess the case are removed and sent to the admin review queue (without names).
- **Conflicts are never resolved silently.** The person corrects them or confirms they checked them.
- **Deadlines never come from AI.** If the date of receipt is missing, the letter date is used (earliest possible start).
- **No AI picks lawyers.** Hard filters (verified, area, language, capacity, urgency) + a published 100-point score.

---

## Security

| Area | What is done |
| --- | --- |
| Passwords | Argon2id, minimum 10 characters, common-password check |
| Sign-in | Lock after 5 failed attempts (per account and per IP), session cookie HttpOnly + SameSite, 8 h sessions, no open redirects |
| Access | Deny by default: a person sees only their cases; a lawyer only cases they hold a request for, and only the consented parts; admins see no case content (404, so nothing is revealed) |
| Encryption at rest | Each case has its own key (Fernet/AES), wrapped by a rotatable master key. Story, answers, document text, files and messages are encrypted. Deleting a case destroys its key |
| Uploads | Real file type checked from the content (PDF/PNG/JPG/TXT), size limit, PDFs with scripts rejected, random file names outside any public folder, downloads only through an authorised view with `Content-Disposition: attachment` and a sandbox CSP |
| Integrity | SHA-256 per file (browser + server compared), per-case hash-chained evidence ledger, re-checked on every download |
| Audit | Append-only, hash-chained audit log for every write, view and export; tampering is detected in the admin console |
| Web | CSRF on every form, strict Content-Security-Policy (no inline scripts or styles), X-Frame-Options DENY, no-store caching for signed-in pages, HSTS + secure cookies when `DEBUG=false` |
| AI | Pseudonymisation, prompt-injection fencing, JSON validation, HTTPS required for remote AI, no redirects followed |
| Secrets | Only from environment variables; local keys are generated into `instance/` (never commit or share this folder) |

`python manage.py check --deploy` (with `DEBUG=false` and real keys) shows no security issues apart from an optional
HSTS preload note.

---

## Tests

```
python manage.py test
```

48 tests: deadline rules (holidays, month ends, fallbacks), catalogue, guardrails, pseudonymisation, upload checks,
document reading, classification, cross-check, the AI path with a fake AI server (names never sent, advice removed,
fake citations and categories dropped, fallback to rules), encryption at rest, tamper detection, access control,
CSRF, sign-in lockout, open-redirect protection, matching filters and the full request → accept → message flow.

---

## Project structure

```
config/        settings (security, database switch, AI settings), URLs
accounts/      users with roles (person, lawyer, admin), sign-in with lockout, registration
cases/         cases, evidence, analyses, mandates, messages, consents, data requests
               crypto.py (per-case encryption) · services.py (all writes) · access.py (who sees what)
lawyers/       lawyer profiles, matching.py (filters + score), lawyer inbox and case file
console/       admin console: overview, AI status, verification, AI review, data requests, audit log
audit/         hash-chained audit log
legal/         catalog.py (25 lawyer types, 66 case types) · questions.py · deadlines.py · statutes.py · documents.py
intelligence/  extract.py (upload checks, PDF text, facts) · classify.py · crosscheck.py · guardrails.py · llm.py · analyse.py
templates/     HTML (Django templates + HTMX)
static/        compiled CSS, HTMX, fonts, icons — no build step needed
assets/        Tailwind source (only needed if you change the design)
samples/       invented letters to upload
```

## Switch to PostgreSQL

1. `pip install "psycopg[binary]>=3.2"`
2. Create a free database (Neon or Supabase, region Frankfurt) and put its address in `.env`:
   `DATABASE_URL=postgres://...` and `DATABASE_SSL=true`
3. `python manage.py migrate` and `python manage.py seed_demo`

## Before any real person's data

- Legal review of the RDG boundary and the §43e BRAO terms; DPIA (GDPR Art. 35); data processing agreements (Art. 28)
- Real lawyer verification against the BRAK register; real email notifications; malware scanning; managed key storage (KMS)
- Hosting in the EU with `DEBUG=false`, real `SECRET_KEY` and `FIELD_ENCRYPTION_KEY`, HTTPS
