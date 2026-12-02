# Fallbrücke — Python version

![Fallbrücke – Ihr Fall. Klar vorbereitet.](frontend/static/brand/fallbruecke-logo-tagline.png)

*Fallbrücke was called "AI Advocate" during early development; folder and file names still use `ai-advocate`.*

Legal case preparation platform: a person describes their problem and uploads their letter; the platform reads the
document, sorts the case into one of **66 case types**, asks the right questions, cross-checks the facts, calculates
legal deadlines and shows **verified lawyers** who fit. Lawyers receive a ready, organised case file.

Built with **Django 5.2 + HTMX + Tailwind** (compiled, no Node.js needed). All code is Python.
All demo data is **invented**. Do not enter real personal data until the legal review and DPIA are done.

**Live demo (invented data only):** https://fallbruecke-demo.onrender.com — use the demo buttons on the sign-in page. The free server sleeps when idle; the first visit can take about a minute.

## Quick start (5 minutes, no accounts or keys needed)

Needs **Python 3.11+**. From the project folder:

```
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Open http://127.0.0.1:8000 and use the demo buttons on the sign-in page (all demo data is invented).
The password for every demo account is `advocate-demo-2026`.

**What to try (the main demo):** sign in as **Dr. Miriam Kessler** (employment lawyer) and open the case from
**Mara Schulz**. It arrives already prepared: facts with their source sentences, deadlines, open questions and a
draft first message. Or sign in as **Lena Fischer** (client) and upload `database/seed/samples/sample-dismissal-letter.pdf`.

**Help bot:** the "Questions?" button on every page answers questions about how Fallbrücke works from a fixed list of approved answers (English, understands common German questions). It never answers legal questions about a person's own situation and points to a lawyer instead; questions are not stored.

**Choosing lawyers:** `seed_demo` also adds about 200 invented lawyers (18 areas of law, 12 cities, mixed languages and plans). After a client confirms a case, the **Lawyer** tab lists up to 12 matching lawyers and the client ticks up to 6 and sends the case to all of them at once; the first to accept gets it. `python manage.py seed_demo --lawyers 0` skips the extra lawyers.

**Run the tests:** `python manage.py test` (193 tests). **AI accuracy test set:** `python manage.py ai_accuracy`.

**What it does:** a person describes a legal problem and uploads a letter. The platform reads it, sorts it into
one of 66 case types, asks the right questions, works out deadlines from legal rules (never from AI) and shows
verified lawyers. The lawyer receives a ready, organised case file. It never gives legal advice. No AI key is needed:
the default mode uses rules; an optional local model can be added (see below).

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
   In **PowerShell** use `.venv\Scripts\Activate.ps1`. If PowerShell refuses ("running scripts is disabled"), run once:
   `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and answer `Y`.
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

Stop the server with **Ctrl + C**. Next time you only need steps 2, 4 and 8. **After an update**, also run steps 5 and 6 (new packages and database changes).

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

Sample letters to upload are in `database/seed/samples/` (PDF and TXT).

---

## Brand

| | |
| --- | --- |
| Name | **Fallbrücke** (written `fallbruecke` in web addresses and code) |
| Tagline | *Ihr Fall. Klar vorbereitet.* |
| Navy | `#13295A` |
| Orange | `#F28C1B` |
| Wordmark font | Montserrat ExtraBold (converted to outlines in the SVG files, so no font is needed) |

Files in `frontend/static/brand/`: `fallbruecke-logo.svg` (light backgrounds), `fallbruecke-logo-dark.svg` (dark backgrounds),
`fallbruecke-logo-tagline(.svg/.png)`, `fallbruecke-mark.svg` (symbol only), `app-icon.svg`, `favicon.svg`, PNG icons
(16–512 px). The original design is in `brand/original-design.png`; `brand/build_logo.py` rebuilds the SVG files.

---

## Working in Cursor

Open the folder `C:\Users\bhask\Projects\ai-advocate-py\ai-advocate-py` in Cursor (File → Open Folder).

- **Terminal:** View → Terminal (`` Ctrl+` ``). It opens in PowerShell with the virtual environment active.
- **Run buttons:** `Ctrl+Shift+P` → **Tasks: Run Task** → Run server, Run tests, Update database (migrate),
  Reset demo data, Install packages, Build CSS. `Ctrl+Shift+B` starts the server.
- **Debugging:** Run and Debug (`Ctrl+Shift+D`) → **Django: run server**, then click left of a line number to set a breakpoint.
- **Cursor's AI** follows the project rules in `.cursor/rules/ai-advocate.mdc` (legal limits, security, style).
- **Git:** Source Control (`Ctrl+Shift+G`) shows changes; commit there. Never commit `.env` or `database/instance/` (already ignored).

---

## Run the AI agents locally (Ollama, offline)

Without AI everything works on built-in rules. To switch on the AI agents **on your own computer** (nothing leaves it):

1. Install Ollama for Windows from https://ollama.com/download and start it (it runs in the system tray).
2. In a new Command Prompt, download a model that fits **8 GB RAM** (about 2 GB, once):
   ```
   ollama pull qwen2.5:3b
   ```
   Test it: `ollama run qwen2.5:3b "Say hello"` (type `/bye` to leave). With 16 GB RAM or more use `qwen2.5:7b`.
3. In the project folder, copy the settings file (once): `copy .env.example .env`
4. Open `.env` in Notepad and set these three lines (remove the `#` in front):
   ```
   AI_PROVIDER=llm
   AI_BASE_URL=http://localhost:11434/v1
   AI_MODEL=qwen2.5:3b
   ```
5. Restart the server (`Ctrl + C`, then `python manage.py runserver`).
6. Sign in as **admin** → **AI and agents**: it shows whether Ollama is reachable and the model is installed.

**On 8 GB:** close other heavy apps (browser tabs, Teams). The first answer takes longer while the model loads
(up to a minute); after that a case-prep run takes about 1-3 minutes. You can keep working; the page updates by itself.

### The agents

| Agent | What it does | Safety rule |
| --- | --- | --- |
| Document reader | Finds letter date, sender, dates and amounts | Keeps a value only if its exact words are in the letter |
| Sorter | Suggests the topic from a fixed list | Rules first; the AI cannot invent a category |
| Summariser | Plain-language summary | No legal labels for the person; names removed before the AI sees text |
| Reviewer | Checks every AI sentence | Removes advice, dates/amounts not in the file, links, injected instructions |
| Intake interviewer | Chat: one question at a time | Rules choose the question; the person confirms every answer; "Will I win?" goes to the lawyer |
| Lawyer assistant | Brief, open questions, draft first message | Only after the conflict check; it never sends anything |

### Optional: EU cloud model (Mistral)

Blocked by default. It runs only if `.env` has `AI_ALLOW_REMOTE=true` **and** the host is in `AI_REMOTE_HOSTS`
(default `api.mistral.ai`), over HTTPS. Names and contact details are removed first. See `.env.example`, Option B.

### Two-factor sign-in

Every user can turn it on under **Sign-in security** (any authenticator app). Outside demo mode it is **required**
for lawyers and admins (`REQUIRE_2FA_ROLES`). **Admin → Security status** shows a live checklist of this installation.

---

## Verifying lawyers (are they real, admitted lawyers?)

Every lawyer needs **two checks** before people can see them. Both are done in **Admin → Lawyer verification → Check**.

1. **Directory check.** The lawyer enters their details under **Verification**. The admin looks them up in the free federal
   lawyer directory (Bundesweites Amtliches Anwaltsverzeichnis, §31 BRAO, https://www.bea-brak.de/bravsearch/) and records
   admission date, chamber, the specialist titles shown there, and that no ban or revocation is listed.
2. **Contact check.** The admin creates a one-time code and sends it to a contact **from the directory** (beA mailbox, firm
   email, phone or address), never to the email used to sign up. The lawyer types it in. This stops someone using a real
   lawyer's name.

Optional: the lawyer uploads their lawyer ID card or Fachanwalt certificate (encrypted, admin-only, every view logged,
deleted 30 days after the decision). Verification lasts **12 months**; the list shows "Re-check due" 30 days before.

What people see on each lawyer card: **Checked by Fallbrücke** (admission, years since admission, confirmed titles, date
checked), **Self-declared** (cases a year, case types) and **On Fallbrücke** (cases accepted, reply time). Only confirmed
specialist titles count in the ranking. The directory has no API for platforms, so the check is done by hand; there is no
scraping.

---

### Document checker (AI reads the licence documents)

When a lawyer uploads their lawyer ID card or Fachanwalt certificate, the document checker reads it on this computer,
compares name, bar association, admission date, specialist titles and expiry with what the lawyer entered and with your
directory check, and flags warning signs (made with an image editor, changed after creation, low resolution). The report
appears under **Documents** on the admin **Check** page. It is an aid, not a decision: it cannot prove a document is
genuine. Licence documents are never sent to a cloud AI; only the local model can help read them.

Text PDFs work out of the box. For **scans and photos** install text recognition (Tesseract) once:

1. Go to https://github.com/UB-Mannheim/tesseract/wiki and download the **Windows 64-bit installer**.
2. Run it. On **Choose Components**, open **Additional language data** and tick **German**.
3. Keep the folder `C:\Program Files\Tesseract-OCR` (the app finds it there automatically; otherwise set `TESSERACT_CMD` in `.env`).
4. Restart the server. **Admin → AI and agents** shows "Text recognition (OCR): Installed".

Try it with the invented samples in `database/seed/samples/`: `sample-lawyer-id-card.png` and `sample-fachanwalt-certificate.pdf`.

---

## Import lawyers (CSV)

Only for lawyers who **agreed** to be listed (keep their email or form). Admin → **Lawyer verification** → **Import lawyers**:

1. **Download template**, fill one lawyer per row in Excel, save as **CSV UTF-8**.
2. **Check file**: every row is checked (email, areas, languages, consent date). Nothing is saved yet.
3. **Import**: lawyers are created as *Waiting for verification*, with no password. Each gets a personal
   one-time link (valid 7 days) that you email to them so they set their own password.
4. Verify each one against the federal lawyer directory (BRAK) before people can see them.

Several values go in one cell separated by `|` (e.g. `employment|tenancy`, `de|en`). Areas accept the code, the English
name or the German name (`Arbeitsrecht`, `Mietrecht`). Existing accounts are never changed.

---

## Plans and billing (lawyers)

People never pay. Lawyers choose a flat monthly plan under **Plan and billing**:

| Plan | Price | Adds |
|---|---|---|
| Free | €0 | Verified profile, matching, case inbox, messages, deadlines |
| Lawyer Pro | €79 / month | AI case brief, open questions, documents to request, draft first message |
| Kanzlei | €199 / month | Pro for up to 5 lawyers of one firm, one invoice |

- **Never a fee per client, case or contact** (§49b(3) BRAO; BGH IX ZR 89/23). A plan never changes the ranking.
- **Demo:** Dr. Kessler has Pro, Selin Yilmaz has Kanzlei, Tobias Berger is on Free and sees the Pro lock on the brief.
  Without Stripe keys, the plan buttons switch plans directly (demo mode only).
- **Pilot:** `BILLING_PILOT_FREE_PRO=true` gives every lawyer Pro for free.

### Stripe in test mode (optional)

1. Create a free account at https://dashboard.stripe.com and stay in **Test mode** (toggle top right).
2. **Product catalog → Add product:** "Lawyer Pro", recurring, €79 monthly. Copy the price ID (`price_...`).
   Do the same for "Kanzlei", €199 monthly.
3. **Developers → API keys:** copy the **Secret key** (`sk_test_...`).
4. Put them in `.env`: `STRIPE_SECRET_KEY`, `STRIPE_PRICE_PRO`, `STRIPE_PRICE_KANZLEI`. Restart the server.
5. Pay with the test card `4242 4242 4242 4242`, any future date, any CVC. Coming back from Stripe activates the plan.
6. Optional, for cancellations and failed payments: install the Stripe CLI and run
   `stripe listen --forward-to 127.0.0.1:8000/billing/stripe/webhook/`, then put the `whsec_...` it prints into `STRIPE_WEBHOOK_SECRET`.

Live keys (`sk_live_...`) are refused on purpose until the legal opinion on the price model is done.

## Sign in with LinkedIn (optional)

Lawyers can register and sign in with LinkedIn. Only the LinkedIn member id, name and **confirmed** email are read;
no LinkedIn token is stored and nothing is posted. Two-factor sign-in still applies, and verification still applies.

1. Go to https://www.linkedin.com/developers/apps → **Create app** (a LinkedIn company page is required; Fallbrücke's or KalpIQ's).
2. Tab **Products** → request **Sign In with LinkedIn using OpenID Connect**.
3. Tab **Auth** → copy **Client ID** and **Client Secret**. Under **Authorized redirect URLs** add
   `http://127.0.0.1:8000/accounts/linkedin/callback/` (and later your real domain).
4. Put them in `.env` as `LINKEDIN_CLIENT_ID` and `LINKEDIN_CLIENT_SECRET`, restart, and open **Sign in**.

People and existing users can connect LinkedIn under **Sign-in security**.

## Requests to lawyers and follow-ups

- A person can send their case to **up to 3 lawyers at once**. The **first to accept** gets it.
- Each lawyer gets an email and an in-app notification, then **reminders after 24 and 48 hours**. After **72 hours** without an answer the request **expires** and the person is told.
- A **decline needs a reason** (no capacity, outside specialisation, conflict, deadline, or other with a note). The person sees it.
- When one lawyer accepts, the other requests become **"Taken by another lawyer"**: those lawyers are told by email and in the app, lose access, and can send the person a short **proposal** ("I'm also interested") from their inbox. The person sees proposals on the case page and can send the case to that lawyer later with one click.
- Emails never contain case content, only what happened and a link. All of it is in the audit log.
- Reminders run by themselves while the app is used. On a server, run `python manage.py send_followups` every 15 minutes and set `FOLLOWUPS_AUTORUN=false`.
- Without email settings, emails are printed in the terminal. Set `EMAIL_HOST` and friends in `.env` to send real mail (see `.env.example`).

## Landing page and gestures (small animations)

The landing page is deliberately short: one promise, a looping five-step picture of how Fallbrücke works (upload, read, check,
deadline, lawyer), three plain promises, five questions and one button. The loop plays by itself, pauses when it is off screen, hovered
or in a hidden tab, and each step label can be clicked. Headings use Inter in bold (700/800); body text uses Inter regular.

Elsewhere a few quiet movements follow what people already do with a letter: key phrases get a highlighter as they scroll into view,
the "days left" number rolls down like a counter, urgent deadlines nudge their icon once, progress bars fill from empty, an envelope opens
in the empty dashboard, and waiting dots show while a letter is read.

- Styles: end of `frontend/assets/tailwind.css` (rebuild the CSS after changing). Script: end of `frontend/static/js/app.js`.
- Hooks you can put on any element: `data-loop` (with `data-scene` and `data-goto` inside), `data-reveal`, `data-countdown`, `data-grow`,
  class `hl`, class `nudge` / `turn` on a button icon.
- No inline styles or scripts (strict CSP). Every page works without JavaScript (the first scene of the loop shows), hidden start states
  have a 3 second fallback, and people whose device asks for reduced motion get no autoplay and the final state straight away.

## The intake assistant (chat interview)

The assistant asks the questions for the case type, one at a time, and helps the person answer them. All of this
is fixed rules and prepared text, so it costs **no AI tokens** (the AI model is only asked when the rules cannot read an answer):

- It says up front what it will ask and which papers to keep nearby, and shows "Question 3 of 12".
- "which date?", "what do you mean?", "wo finde ich das?" get a plain explanation: why it matters and where to find it
  (texts in `legal/questions.py` → `EXPLAIN`).
- Answers it can already see are suggested for a Yes/No: the sender, letter date and end date from uploaded letters,
  and dates in the story ("handed me a letter on the 18th of November", "dated the 16th", "since March 2019").
- If no topic is chosen yet, it suggests one from the story ("this sounds like: a dismissal. Is that right?").
- "I don't know" skips the question and says where to find the answer later.

## Voice input and read aloud

People can **talk instead of typing**: a **Speak** button sits under the story box (new case, Story & questions)
and under the chat interview. The text appears in the box; the person reads it, corrects it and saves it themselves.

- **Private by default:** the recording is turned into text **on this server** with Whisper (open source, offline).
  The recording is deleted straight away and never stored. Only "a recording was transcribed, its length and
  language" goes into the audit log, never the words.
- **Any language:** German, English, Turkish, Arabic, Ukrainian, Russian, Polish, Farsi, Spanish and more ("Detect automatically").
- **Faster browser option**, only after the person ticks "I agree": Chrome, Edge and Safari send the audio to
  Google, Microsoft or Apple. The consent is stored and can be withdrawn with one click. Switch it off with `BROWSER_SPEECH_ALLOWED=false`.
- **Read aloud:** a speaker button reads the interview questions and the case summary with the browser's own voices (nothing is sent anywhere).
- Everyday words are understood: "they fired me", "rausgeschmissen", "kovuldum", "my landlord wants more rent",
  "the job centre cut my money"; spoken dates like "the 18th of November" too. The accuracy test checks this
  with 15 spoken stories.

Set up server voice input once (about 500 MB download the first time):

```powershell
pip install -r requirements-voice.txt
python manage.py speech_setup
```

If it is slow on your laptop, add `SPEECH_MODEL=base` to `.env` (faster, a bit less accurate).

## AI accuracy test set

`intelligence/evals/dataset.py` holds invented letters and sentences with the right answers. It measures:
case type, facts read by the rules, facts read by the AI reader (only quote-checked ones), the advice filter,
and case types found from everyday spoken stories (voice input, no letter).

- **Admin console → AI accuracy → Run the test set** (with or without the AI model), or in the terminal:
  `python manage.py ai_accuracy` (add `--no-ai` for rules only, `--min 80` to fail below 80%).
- **Wrong** is worse than **missed**: a missed fact is asked for, a wrong one could mislead.
- Add a new case by copying an entry in `dataset.py` and writing down what a careful person would find.
  Never copy the expected answers from what the system returns.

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
| Sign-in | Lock after 5 failed attempts (per account and per IP), optional TOTP two-factor (required for lawyers and admins outside demo), sign-out after 30 minutes idle, HttpOnly + SameSite cookies, no open redirects |
| Access | Deny by default: a person sees only their cases; a lawyer only cases they hold a request for, and only the consented parts; admins see no case content (404, so nothing is revealed) |
| Encryption at rest | Each case has its own key (Fernet/AES), wrapped by a rotatable master key. Story, answers, document text, files and messages are encrypted. Deleting a case destroys its key |
| Uploads | Real file type checked from the content (PDF/PNG/JPG/TXT), size limit, PDFs with scripts rejected, random file names outside any public folder, downloads only through an authorised view with `Content-Disposition: attachment` and a sandbox CSP |
| Integrity | SHA-256 per file (browser + server compared), per-case hash-chained evidence ledger, re-checked on every download |
| Audit | Append-only, hash-chained audit log for every write, view and export; tampering is detected in the admin console |
| Web | CSRF on every form, strict Content-Security-Policy (no inline scripts or styles), X-Frame-Options DENY, no-store caching for signed-in pages, HSTS + secure cookies when `DEBUG=false` |
| AI | Local by default; cloud only for allow-listed EU hosts over HTTPS. Pseudonymisation, prompt-injection fencing, JSON validation, reviewer agent, quote-checked extraction, per-user rate limit, every agent run audited |
| Secrets | Only from environment variables; local keys are generated into `database/instance/` (never commit or share this folder) |
| Tokenisation | Names, emails, phone numbers, IBANs and street addresses in case content are stored as tokens; the real values sit in a vault encrypted with a separate `VAULT_KEY` (see `database/README.md`) |
| Backups | `python manage.py backup_db` zips the database and encrypted files into `database/backups/`, without any keys |

`python manage.py check --deploy` (with `DEBUG=false` and real keys) shows no security issues apart from an optional
HSTS preload note.

---

## Tests

```
python manage.py test
```

111 tests: plans and billing (feature lock, Kanzlei team, Stripe test-only, signed webhooks), Sign in with LinkedIn (state check, verified email, 2FA still applies, consent before account), AI accuracy test set, document checker (PDF text, OCR, mismatches, editors, expiry, never to cloud AI), lawyer verification (gates, codes, documents, expiry), lawyer CSV import and invite links, agents (reviewer, quote-checked reading, interview, jobs, rate limit, lawyer brief), cloud AI guard,
two-factor sign-in, idle sign-out, deadline rules (holidays, month ends, fallbacks), catalogue, guardrails, pseudonymisation, upload checks,
document reading, classification, cross-check, the AI path with a fake AI server (names never sent, advice removed,
fake citations and categories dropped, fallback to rules), encryption at rest, tamper detection, access control,
CSRF, sign-in lockout, open-redirect protection, matching filters and the full request → accept → message flow.

---

## Project structure

Three folders, each with its own short README. `AGENTS.md` is the map for Cursor and Claude.

```
manage.py        start here: python manage.py <command>  (finds the code in backend/)
AGENTS.md        one-page map of the code for AI assistants (saves tokens)

frontend/        what people see, no app code
  templates/       HTML pages (Django templates + HTMX), one folder per area
  static/          compiled CSS, JS, fonts, icons, logo (no build step needed)
  assets/          Tailwind design source (only if you change the design)
  brand/           logo design files

backend/         all Python code
  config/          settings, URL routes
  accounts/        users and roles, sign-in, 2FA, Sign in with LinkedIn
  cases/           cases, evidence, messages, consents · crypto.py (per-case encryption) · vault.py (tokenised identifiers)
  lawyers/         profiles, matching, verification, document checker, lawyer inbox
  billing/         lawyer plans, feature gate, Stripe test mode
  agents/          the AI agents and background jobs
  intelligence/    rules: reading letters, case types, advice filter, AI client · evals/ (accuracy test set)
  legal/           66 case types, questions, deadline rules, statutes
  console/         admin console
  core/            landing page, security middleware, icons, management commands
  audit/           hash-chained audit log

database/        everything about stored data
  migrations/      table history per app (generated)
  seed/samples/    invented letters and documents to upload
  instance/        db.sqlite3, encrypted uploads, local keys (git-ignored, never share)
  backups/         python manage.py backup_db (git-ignored)
```

## Switch to PostgreSQL

1. `pip install "psycopg[binary]>=3.2"`
2. Create a free database (Neon or Supabase, region Frankfurt) and put its address in `.env`:
   `DATABASE_URL=postgres://...` and `DATABASE_SSL=true`
3. `python manage.py migrate` and `python manage.py seed_demo`

## Before any real person's data

- Legal review of the RDG boundary and the §43e BRAO terms; DPIA (GDPR Art. 35); data processing agreements (Art. 28)
- Real lawyer verification against the BRAK register; real email notifications; malware scanning; managed key storage (KMS)
- Hosting in the EU with `DEBUG=false`, real `SECRET_KEY`, `FIELD_ENCRYPTION_KEY` and `VAULT_KEY`, HTTPS

## Free public demo (Render, invented data only)
`render.yaml` describes a free demo service in the EU (Frankfurt). The free plan has no permanent disk, so uploaded files are lost whenever it sleeps or restarts. The database is an external free PostgreSQL (Neon, Frankfurt): enter its connection string as `DATABASE_URL` in Render (never commit it). `seed_demo` creates the invented cases and lawyers only when the database is empty, so they survive restarts. Because every provider is standard PostgreSQL, switching later (Supabase, AWS, an EU host) is a new `DATABASE_URL` plus `pg_dump`/`psql`; move `FIELD_ENCRYPTION_KEY` and `VAULT_KEY` with any real data. Keys (`SECRET_KEY`, `FIELD_ENCRYPTION_KEY`, `VAULT_KEY`) and `SITE_URL` are entered in Render, never committed. `DEMO_MODE=true` is allowed here only because all data is invented. Real users need a paid EU server, the legal opinion and the DPIA first.
