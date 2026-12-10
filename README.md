# AI Project Brief Generator

An AI-powered consultant that talks with a customer about their digital project and produces a professional
**Technical Specification (TZ)** as DOCX and PDF.

The customer describes the idea in their own words (Azerbaijani, English or Russian). The assistant works out which
service is needed, asks one question at a time, remembers every answer, and finally lets the customer review, edit,
confirm and download the document.
**Live demo:** [tz-generator-production.up.railway.app](https://tz-generator-production.up.railway.app)


> The assistant never invents requirements, prices or deadlines. Anything the customer did not say is recorded as an
> **open question**, and recommendations are clearly separated from what the customer actually stated.

---

## Features

- **Nine services**, each with its own question flow:
  website / online store, ERP / CRM, mobile app, corporate e-mail, website technical support,
  online payment integration, UI/UX design, SEO, logo and brand identity.
- **Free-text start.** No service form: "I want an online store" or "I need software for my warehouse" is enough.
  The service (and website type) is detected from the first message.
- **Dynamic questions.** One question at a time. A single long answer can fill several fields and skip their questions.
- **Typo tolerant.** Handles missing Azerbaijani letters (`e` for `ə`, `i` for `ı`, `s` for `ş`...), spelling mistakes
  and Latin-script Russian, both in the LLM prompt and in the rule-based fallback.
- **Language handling.** Detects the customer's language from the first messages; can be switched manually (AZ / EN / RU).
- **Explains terms.** "What is ERP?" gets a short plain-language answer from the knowledge base, then the question repeats.
- **Corrections.** "Actually, make it three languages" updates an earlier answer.
- **Structure builder.** Websites get a sitemap; ERP/CRM gets modules; mobile apps get screens. All can be edited
  in chat (add, remove, rename) or with buttons.
- **Live progress panel** with inline editing of any answer, without leaving the chat.
- **Review screen, confirmation and downloads.** DOCX and PDF with branded header, table of contents, page numbers,
  generation date and a status column: *client-provided*, *recommendation* or *open question*.
- **Sessions.** Create, restore, list and delete projects. Expired sessions are handled gracefully.
- **Premium UI.** Landing page, full-screen chat with sidebar, mobile drawer, dark/orange design system.
- **Contact details with validation.** Name, phone and (optionally) the site's contact data are asked separately and
  checked by type (a phone must look like a phone, a name must look like a name). Greetings, placeholder numbers such as
  `0000000000` and "ask the developer" are never stored as an answer. Only the site's own contact details and address may
  be postponed ("I will send later"); they are then recorded as open questions.
- **Developer notification.** When the customer confirms, the team receives an e-mail (DOCX attached) and/or a Telegram
  message. The customer sees on the result screen whether the request reached the developer, and downloads the
  documents there.
- **Admin panel** at `/admin`: view submissions, conversations and generated documents, download or delete them.
- **Honest AI status.** If no LLM key is configured, the UI shows a clear warning and the chat falls back to simple rules.

## How it works

```
 Customer message
        |
        v
 engine.process_turn ──> deterministic handling (chips, skip, confirm)
        |                     |
        | not handled         v
        v               state update
 LLM extractor (LiteLLM)  <── knowledge.yaml + extract_v4.md prompt
  - fills fields (validated against questions.yaml)
  - corrections, page operations, term answers
        |  (all providers failed or no key)
        v
 Heuristic extractor (rule-based fallback)
        |
        v
 rules.next_slot ──> next question (written from YAML, never by the LLM)
        |
        v
 tz_builder ──> sections ──> docgen ──> DOCX / PDF
```

Key design choice: **the LLM only extracts facts.** Questions come from `data/questions.yaml`, so wording is consistent
and the model cannot invent questions or requirements. Extracted values are validated against the schema and the
selected service before they enter the project state.

## Quick start

Requires Python 3.11+ (3.12 recommended).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
# edit .env and add at least one LLM key, e.g. GEMINI_API_KEY=...
python -m uvicorn app.main:app --port 8000
```

Then open:

| URL | What |
|---|---|
| `http://localhost:8000/` | Landing page |
| `http://localhost:8000/chat` | AI project consultant |
| `http://localhost:8000/admin` | Admin panel (needs `ADMIN_TOKEN`) |

Without any LLM key the app still runs in a limited rule-based mode (useful for tests).
Set `MOCK_LLM=1` to force that mode.

### Windows note

Some Windows policies ("Application Control" / Smart App Control) block compiled Python extensions
(`ImportError: DLL load failed ... blocked`). If this happens:

- Remove SQLAlchemy's optional compiled files: `Get-ChildItem .venv\Lib\site-packages\sqlalchemy -Recurse -Filter *.pyd | Remove-Item -Force`
- Keep `litellm` below 1.75 (as pinned in `requirements.txt`), because newer versions ship a native module that may also be blocked.
- If the LLM library cannot be imported, the chat automatically falls back to rule-based mode instead of failing.

## Configuration

All settings are environment variables (see `.env.example`). Never commit `.env`.

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `MISTRAL_API_KEY`, `CEREBRAS_API_KEY`, `OPENROUTER_API_KEY` | Provider keys. Models without a key are skipped. |
| `LLM_MODELS` | Comma-separated priority list, e.g. `gemini/gemini-3.5-flash-lite,groq/llama-3.3-70b-versatile`. Empty = defaults from `app/config.py`. Model names change often; check the provider docs. |
| `LLM_TIMEOUT`, `LLM_COOLDOWN` | Per-call timeout and how long a failing model is skipped (seconds). |
| `MOCK_LLM` | `1` forces the rule-based extractor. |
| `ADMIN_TOKEN` | Password for `/admin`. **Empty = admin disabled (404).** Use a long random value. |
| `DATABASE_URL` | Default `sqlite:///./storage/app.db`. Use PostgreSQL in production. |
| `FILES_DIR` | Upload and generated-file directory. |
| `RATE_LIMIT_PER_MIN` | Per-IP request limit. |
| `RETENTION_DAYS` | Automatic cleanup of old sessions. |
| `TRUST_PROXY` | Set to `1` behind a reverse proxy (Railway, Render, Fly). |
| `NOTIFY_EMAIL`, `RESEND_API_KEY`, `RESEND_FROM`, `SMTP_*`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `CLIENT_EMAIL_COPY` | Notifications after the customer confirms the document. See *Notifications and e-mail*. |
| `AGENCY_NAME`, `AGENCY_TAGLINE`, `AGENCY_SITE`, `AGENCY_PHONE`, `AGENCY_EMAIL`, `AGENCY_COLOR`, `AGENCY_LOGO_PATH` | Document header. Defaults are 166 Tech. |
| `SHOW_ESTIMATES` | `1` shows the sample hours / price / weeks calculation for websites. **Default off**, see below. |

Generate a good admin token:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

### Notifications and e-mail

The current (MVP) behavior is **developer-only**: after the customer presses *Confirm*, the team gets one message with a
summary and the DOCX attached. The customer is **not** asked for an e-mail address and receives nothing by mail; they
download DOCX/PDF on the result screen, which also shows *"Your request has been sent to the developer"* (or a warning if
the notification failed; the request is saved and visible in `/admin` either way).

| Variable | Meaning |
|---|---|
| `NOTIFY_EMAIL` | Where the team notification goes (comma-separated list allowed). **Required** for e-mail. |
| `RESEND_API_KEY` + `RESEND_FROM` | Send through the Resend HTTPS API. **Both** must be set, otherwise Resend is ignored. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_TLS` | Classic SMTP (e.g. Gmail with an App Password, no spaces). Used when Resend is not configured. |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Optional Telegram notification. |
| `CLIENT_EMAIL_COPY` | `1` re-enables the customer e-mail question and sends the customer a copy. Default off. |

Choosing a transport:

- **Railway Free / Trial / Hobby block outgoing SMTP ports**, so Gmail SMTP will time out there. Use Resend (HTTPS).
- **Resend without a verified domain** works only for testing: use `RESEND_FROM=onboarding@resend.dev`, and Resend will
  deliver only to the e-mail address of the Resend account. Set `NOTIFY_EMAIL` to that address. To send to arbitrary
  customers (`CLIENT_EMAIL_COPY=1`), verify a domain in Resend and use a sender on it.
- If both Resend and SMTP are configured, Resend wins.

How to check delivery:

1. Confirm a test project.
2. `/admin` → **System** shows the transport (`resend` / `smtp` / `off`) and the last notification result or error.
3. Deploy logs contain `notify_done` (with `email`, `telegram`, `client` = `ok` / `failed` / `off`) and `notify_failed`
   with the error (secrets are redacted).
4. Delivery status for the current session: `GET /sessions/{id}/mail-status`.

The status is kept in memory and resets on restart. Failures never block the confirmation.

### About price and timeline estimates

The calculation in `data/modules.yaml` uses **placeholder rates**, not 166 Tech's real numbers. To avoid putting
invented figures into customer documents, it is **disabled by default**; documents then state that price and
timeline will be provided by the team after analysis. Enable `SHOW_ESTIMATES=1` only after replacing the sample rates
with real ones. Non-website services never show estimates.

## Customizing the content

Most behavior lives in data files, not code:

| File | What you change |
|---|---|
| `data/knowledge.yaml` | Company facts, service descriptions, FAQ and glossary. Feeds the LLM prompt, term explanations and the landing page. Copied from <https://166tech.az/>. |
| `data/questions.yaml` | All fields, questions, hints, options and the flow order. The `services:` key controls which services a field applies to (missing = website only; `all` = every service). Every text needs `az`, `en` and `ru`. |
| `data/templates.yaml` | Suggested pages (websites), modules (ERP/CRM) and screens (mobile) per type. |
| `data/modules.yaml` | Website module catalog, standard recommendations per service, sample rates. |
| `prompts/extract_v4.md` | The LLM system prompt (rules, extraction schema, safety). |

After editing YAML, run the tests: one of them checks that every question exists in all three languages.

## HTTP API

| Method and path | Purpose |
|---|---|
| `POST /sessions` | Start a project (requires consent) |
| `POST /sessions/{id}/messages` | Send a customer message |
| `POST /sessions/{id}/language` | Switch language |
| `GET /sessions/{id}/state` | Restore a conversation |
| `GET /sessions/{id}/summary` | Full review data |
| `POST /sessions/{id}/answers` | Edit answers from the review screen or side panel |
| `POST /sessions/{id}/page-ops` | Add, remove or rename pages / modules / screens |
| `POST /sessions/{id}/files`, `/logo` | Upload attachments |
| `POST /sessions/{id}/confirm` | Confirm the specification |
| `GET /sessions/{id}/mail-status` | Whether the team notification was sent (`pending` / `done`, `email` = `ok` / `failed` / `off`) |
| `GET /sessions/{id}/download?format=docx\|pdf\|assets` | Download documents |
| `DELETE /sessions/{id}` | Delete all project data |
| `GET /api/config` | Public config (AI status, services); contains no secrets |
| `GET /api/site?lang=az\|en\|ru` | Landing page content |
| `GET /health` | Health check |

A session ID is a random UUID and acts as the access key to that project. Admin endpoints require `ADMIN_TOKEN`.

## Project layout

```
app/
  main.py          FastAPI routes, security headers, rate limiting
  engine.py        Conversation engine (turns, extraction, structure edits)
  llm.py           LiteLLM extractor with provider fallback + rule-based fallback
  rules.py         Field validation, applicability per service, next-question logic
  catalog.py       YAML loaders, localization, knowledge base lookups
  tz_builder.py    Builds the specification sections and progress
  docgen.py        DOCX and PDF generation
  i18n.py          UI strings, language detection
  db.py, files.py  SQLAlchemy models, uploads
  admin.py         Admin API
  notify.py        E-mail / Telegram notifications
data/              Questions, templates, modules, knowledge base (YAML)
prompts/           LLM prompts (extract_v4.md is the active one)
static/
  index.html       Landing page (landing.css, landing.js)
  chat.html        Chat app (app.css, app.js, i18n.js, i18n-extra.js)
  admin.html       Admin panel
tests/             pytest suite
```

The frontend is plain HTML, CSS and JavaScript with no build step.

## Tests

```bash
python -m pytest -q
```

The suite covers the conversation engine, every service flow end to end (including DOCX and PDF), language
detection and switching, typo tolerance, corrections, the estimates flag, the API, the admin panel and notifications.
PDF tests are skipped where WeasyPrint's system libraries are unavailable (common on Windows); DOCX is unaffected.

## Deployment

A `Dockerfile` is included (Python 3.12, WeasyPrint system libraries):

```bash
docker build -t tz-generator .
docker run -p 8000:8000 --env-file .env tz-generator
```

On hosting platforms (Railway, Render, Fly, etc.):

- Set the variables from the table above in the platform's settings, since `.env` is not part of the repository.
- Set `TRUST_PROXY=1`.
- **Persist data.** SQLite inside a container is wiped on redeploy. Attach a volume (mount it where
  `storage/` lives) or use PostgreSQL through `DATABASE_URL`.
- Auto-deploy usually tracks `main`; changes on other branches deploy only after merging.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| A removed model (e.g. `gemini-2.5-flash-lite`) still shows in `/admin` | `LLM_MODELS` is set in the environment (Railway Variables or `.env`) and overrides the defaults in `app/config.py`. Edit or delete that variable. |
| Defaults such as `AGENCY_NAME` are ignored | An **empty** variable (`AGENCY_NAME=`) overrides the default with an empty string. Remove the line instead of leaving it empty. |
| `/admin` returns 404 | `ADMIN_TOKEN` is missing or shorter than 16 characters. |
| Admin shows no sessions, but the chat lists projects | The chat's project list lives in the browser (`localStorage`). The server was started with another database file: a relative `DATABASE_URL` such as `sqlite:///./storage/app.db` depends on the folder you start from. Remove the variable to use the default (`<project>/storage/app.db`), start from the project folder and keep a single server on the port. |
| Projects disappear after a deploy | SQLite inside the container is not persistent. Use PostgreSQL (`DATABASE_URL`) or a volume. |
| No notification e-mail | Open `/admin` → **System** for the transport and the last error. On Railway Free/Hobby use Resend; with SMTP check the App Password (no spaces) and `SMTP_USER`. |
| Resend returns 403 | The sender domain is not verified; use `onboarding@resend.dev` and the account's own address as `NOTIFY_EMAIL` while testing. |
| New CSS/JS does not appear after a deploy | Hard refresh (`Ctrl+Shift+R`); the browser caches `/static`. |
| `git add .` lists your whole home folder | A stray `.git` exists in a parent directory. Run `git rev-parse --show-toplevel`; if it is not the project, clone the repository into a clean folder and work there. |
| "Unexpected error" in the chat | Look at the deploy logs for the request at that time. LLM providers sometimes answer 503; the engine then falls back to the next model and finally to the rule-based extractor. |

## Security notes

- Customer messages are treated as untrusted input. The prompt tells the model to ignore instructions inside them,
  and extracted values are validated against the schema before being stored.
- API keys are read from the environment only; they are never sent to the browser or included in prompts.
- Security headers (CSP and others) and per-IP rate limiting are enabled.
- Customers are told not to enter passwords or card numbers; the support flow asks for access details to be shared
  through a secure channel, never in the chat.
- Customers can delete all their data at any time; old sessions are purged after `RETENTION_DAYS`.

## Known limitations

- The "previous projects" list is stored in the customer's browser (there are no customer accounts).
- By default the customer receives no e-mail (see `CLIENT_EMAIL_COPY`). The delivery status shown to the customer is
  kept in memory and works with a single application instance.
- Pages and modules mentioned in the very first message are not added to the suggested structure automatically; the
  customer can add them in the structure step.
- The admin panel views, downloads and deletes submissions. Editing questions, services and modules is done in the
  YAML files and requires a redeploy.
- Document sections follow a fixed 10-section layout (renumbered per service), not a custom 14-section structure.
- Behavior with a live LLM depends on the provider and model; test a few real conversations in each language
  after changing keys or models.

## Source of business content

Service descriptions, contact details and FAQ were taken from <https://166tech.az/>. Edit `data/knowledge.yaml`
to keep them in sync with the website.
