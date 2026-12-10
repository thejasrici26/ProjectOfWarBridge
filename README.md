# WarBridge

A responsive React + Vite frontend with a Flask backend implementing the WarBridge workflow. SQLite is available only for explicit local development and tests; production requires PostgreSQL.

## Deployment configuration

Deployment dashboard settings are managed outside this repository and are not verified here. Configure the deployed frontend's `VITE_API_BASE_URL` with the backend's HTTP(S) origin, and configure the backend CORS allowlist with the exact deployed frontend origin. Do not put database URLs or credentials in frontend settings.

## Run locally

```bash
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

In a second terminal, set explicit development configuration and start the backend:

```powershell
$env:WARBRIDGE_ENV = "development"
$env:WARBRIDGE_DB = ".\warbridge-demo.db"
$env:SECRET_KEY = "local-development-only-change-this"
python -m pip install -r backend_requirements.txt
python seed_demo.py
python app.py
```

The browser talks to the Flask backend through `/api/...`; it never connects to SQLite or PostgreSQL directly. During local development, Vite proxies `/api` requests to `http://127.0.0.1:5000`, so leave `VITE_API_BASE_URL` empty. Start the frontend and backend in separate terminals. The known fallback key is available only in explicit development mode. Never use it in a deployment.

For a separately deployed frontend, set `VITE_API_BASE_URL` to the backend's HTTP(S) origin, for example `https://api.example.com`. This is public browser configuration, not a secret. Do not put `DATABASE_URL`, `WARBRIDGE_DB`, a PostgreSQL connection string, or any database credential in a `VITE_*` variable because Vite exposes those values to the browser. Configure the backend's `CORS_ALLOWED_ORIGINS` with the exact frontend origin and use `SESSION_COOKIE_SAMESITE=None` only with HTTPS when the frontend and backend are on different sites.

`seed_demo.py` creates fictional sample records for the full walkthrough: demo resident, NGO, host and administrator accounts; pending/completed requests; public and pending listings; a private SOS queue entry; an alert; and an open report. The generated temporary password is for local development only. The command exits before connecting to a database unless `WARBRIDGE_ENV=development`, and demo accounts using `@warbridge.local` cannot sign in outside development/test. Rerunning it leaves existing records unchanged. Never run it against production. Existing records are not automatically removed; obtain a verified backup and explicit approval before any demo-data deletion.

Create the first administrator account with:

```bash
python create_admin.py
```

The script asks for a username, email, and password and stores only a password hash. Set the same environment variables before running it.

Displaced people, hosts, and NGOs can register through the sign-in form. Host and NGO accounts require administrator verification. New shelters and accommodations also require separate administrator listing approval before they appear publicly.

## API areas

- `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`
- `GET /api/public/shelters`, `GET /api/public/accommodations`, `GET /api/public/services`, `GET /api/public/alerts`
- `POST /api/sos`, `GET /api/admin/sos`, `POST /api/requests`
- Verified NGO SOS queue: `GET /api/sos/incoming`, `POST /api/sos/<id>/claim`, `POST /api/sos/<id>/escalate`, `POST /api/sos/<id>/resolve`
- Partner verification: `GET /api/verification/status`, `POST /api/verification/submit`; Admin review/approval/rejection uses `/api/admin/users/<id>/review`, `/verify`, and `/reject`
- Admin notification visibility and retry: `GET /api/admin/notifications/failed`, `POST /api/admin/notifications/<id>/retry`
- NGO/host request handling; `POST /api/shelters`, `/api/accommodations`, `/api/services`, `GET /api/listings/mine`, `PATCH /api/listings/<type>/<id>`, and listing close/reopen actions
- Alert create/edit/archive with expiry and type management; `POST /api/ratings` and `GET /api/ratings/mine` for completed shelter/host requests
- Admin verification, listing moderation, reports, SOS monitoring, audit log, and Admin-only analytics via `GET /api/admin/analytics`
- Health checks: `GET /api/health/live`, `GET /api/health/ready`; internal metrics: `GET /api/internal/metrics`
- API information: `GET /`

Mutating API requests require the CSRF token from `GET /api/csrf`.

## Production

Production startup requires a private, randomly generated `SECRET_KEY` of at least 32 characters, `HTTPS_ONLY=1`, and a PostgreSQL URL. SQLite is rejected outside development/test. Session cookies are secure outside development/test. Run behind HTTPS termination with Gunicorn; do not use `python app.py` in production. If a trusted reverse proxy forwards client IP headers, set `TRUSTED_PROXY_COUNT` to the exact number of trusted proxy hops; forwarded headers are not trusted by default. Do not copy secrets into shell history, documentation, build logs, or this repository.

```bash
gunicorn --workers 2 --bind 0.0.0.0:$PORT app:app
```

For Render, `$PORT` is supplied by the web service. Confirm the command and service settings in the Render dashboard; repository documentation does not change hosting configuration.

### Database configuration

SQLite remains the default for local development and demo data. For PostgreSQL development or production (including a managed provider such as Neon or Render), install the backend requirements and configure the PostgreSQL URL only in the backend environment. The app creates missing tables and applies additive, versioned schema migrations when the readiness endpoint or a database-backed API request initializes the database; migrations are not a separate release job. Current data is retained, and migration version 3 adds query indexes. Migration version 4 adds partner verification review metadata and the provider-neutral emergency-notification queue without removing existing records. Take and verify a PostgreSQL backup before a release that may migrate the schema.

Development can use either SQLite or PostgreSQL:

```powershell
# SQLite (default)
$env:WARBRIDGE_ENV = "development"
$env:WARBRIDGE_DB = ".\warbridge-demo.db"

# Or PostgreSQL
$env:WARBRIDGE_ENV = "development"
$env:WARBRIDGE_DEVELOPMENT_DATABASE_URL = "postgresql://localhost:5432/warbridge_dev"
$env:WARBRIDGE_DB_POOL_SIZE = "5"
$env:WARBRIDGE_DB_CONNECTION_TIMEOUT = "10"
```

In production, set `WARBRIDGE_DATABASE_URL` (or server-side `DATABASE_URL`) to the PostgreSQL URL in the hosting provider's private backend environment; it must never be set in Vercel or a `VITE_*` variable. In tests, only `WARBRIDGE_TEST_DATABASE_URL` is used for PostgreSQL, and it is rejected if it matches the production URL. SQLite at `WARBRIDGE_DB` is allowed only in explicit development/test mode.

### Local PostgreSQL integration tests

`docker-compose.yml` starts only a disposable PostgreSQL 16 test service. It binds to loopback port `54329`, uses trust authentication only inside this local test container, and has no persistent volume. Do not reuse this configuration for production. The PostgreSQL test URL is deliberately separate from production settings.

Run the full backend suite with PostgreSQL enabled, then the frontend checks and build:

```powershell
docker compose up -d --wait postgres
python -m pip install -r backend_requirements.txt
$env:WARBRIDGE_ENV = "test"
$env:WARBRIDGE_TEST_DATABASE_URL = "postgresql://warbridge_test@localhost:54329/warbridge_test"
$env:SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")
python -m unittest discover -s tests -p "test_postgres.py" -v
python run_tests.py
node --test tests/frontend-localization.test.mjs
corepack pnpm exec tsc --noEmit
corepack pnpm install --frozen-lockfile
corepack pnpm exec playwright install chromium
corepack pnpm test:e2e
corepack pnpm build
docker compose down -v
```

`run_tests.py` fails if any test is skipped, including PostgreSQL tests. Keep the PostgreSQL service running while executing the commands; `docker compose down -v` removes the disposable container and its data when finished. GitHub Actions runs the same PostgreSQL integration tests and checks against its own disposable PostgreSQL service.

The Playwright suite starts its own temporary SQLite backend and generates ephemeral test accounts and administrator credentials for each run. It does not use real credentials or connect to a production database.

To preserve records when moving an existing SQLite demo database to a new, empty PostgreSQL database, set the PostgreSQL target URL and run the importer before switching the application over:

```powershell
$env:WARBRIDGE_ENV = "production"
$env:SECRET_KEY = "<private-random-value-at-least-32-characters>"
$env:HTTPS_ONLY = "1"
$env:WARBRIDGE_DATABASE_URL = "postgresql://localhost:5432/warbridge"
python migrate_sqlite_to_postgres.py --source .\warbridge-demo.db
```

The importer refuses to copy into tables that already contain records, preserves existing IDs and related records, and commits the copy as one transaction. Back up the source database first. Do not point the importer at a production target containing data.

### SQLite backups

The backup utility creates timestamped SQLite snapshots, runs `PRAGMA integrity_check`, and verifies each archive by restoring it into an isolated temporary database. It supports authenticated AES-256-GCM encrypted output. Backups remain unencrypted unless `--encrypt` is passed.

Configure the backup location, log file, and retention. Retention keeps backups within the configured age plus the newest configured count (defaults: 30 days and 14 files):

```powershell
$env:WARBRIDGE_ENV = "development"
$env:WARBRIDGE_DB = ".\warbridge.db"
$env:WARBRIDGE_BACKUP_DIR = "D:\secure-backups"
$env:WARBRIDGE_BACKUP_RETENTION_DAYS = "30"
$env:WARBRIDGE_BACKUP_RETENTION_COUNT = "14"
$env:WARBRIDGE_BACKUP_ENCRYPTION_KEY = "<URL-safe-base64-32-byte-key>"
python db_backup.py backup --encrypt
```

Generate a key once and store it outside the repository in a protected secret store; never put it in source control or beside the encrypted archives:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Backup commands emit structured JSON logs to the console and to `warbridge-backup.log` in the backup directory; override the file location with `WARBRIDGE_BACKUP_LOG`. To test an archive without changing the live database, run:

```powershell
$env:WARBRIDGE_ENV = "development"
$env:WARBRIDGE_DB = ".\warbridge.db"
python db_backup.py verify --input D:\secure-backups\warbridge-backup-20261126T001200Z.sqlite3.enc
```

The verifier decrypts when needed, restores into a temporary database, and checks its integrity. Encrypted archives require the same key used to create them; losing or rotating that key makes those archives unrecoverable.

Schedule the one-shot `backup` command with the operating system scheduler so failures and process restarts are managed outside the web app. On Windows, create a daily Task Scheduler task that runs the project's `.venv\Scripts\python.exe` with arguments `db_backup.py backup --encrypt`, set the working directory to the project folder, and run it as the account that owns the backup configuration. On Linux, a cron entry can source a protected environment file:

```cron
15 2 * * * . /etc/warbridge/backup.env && cd /srv/warbridge && WARBRIDGE_ENV=development /srv/warbridge/.venv/bin/python db_backup.py backup --encrypt
```

Before restoring, stop the application and explicitly confirm replacement. The utility makes and verifies a timestamped safety copy of the current database before atomically installing the restored file:

```powershell
$env:WARBRIDGE_ENV = "development"
$env:WARBRIDGE_DB = ".\warbridge.db"
python db_backup.py --database .\warbridge.db restore --input D:\secure-backups\warbridge-backup-20261126T001200Z.sqlite3.enc --confirm-restore
```

The backup utility is SQLite-only and refuses to run when PostgreSQL is configured. For PostgreSQL, use the managed provider's backup/restore tooling or PostgreSQL-native backups. Backups contain sensitive contact and SOS data; encrypt them and store them only in access-controlled, off-site storage. The code prepares local encrypted archives but does not connect to a cloud backup provider.

### Logs and monitoring

The application writes JSON structured logs to stdout. Set `WARBRIDGE_LOG_LEVEL` to `DEBUG`, `INFO` (default), `WARNING`, `ERROR`, or `CRITICAL`. Each request gets a validated `X-Request-ID` (or `X-Correlation-ID`) and returns it in the `X-Request-ID` response header. Request logs include the method, path (not query string), status, and duration. Authentication, account-block, SOS lifecycle, listing moderation, report-decision, and database failure events use safe event fields; request bodies, passwords, CSRF tokens, contact details, addresses, and SOS text are not logged.

`GET /api/health/live` is a database-independent process liveness check. `GET /api/health/ready` checks database connectivity and the current schema migration version. `GET /api/internal/metrics` returns aggregate Prometheus-format metrics and is Admin-only by default. To allow an internal scraper without an Admin session, configure a random `WARBRIDGE_METRICS_TOKEN` of at least 32 characters and send it as `Authorization: Bearer <token>`. Keep the endpoint on a private network or behind HTTPS and store the token in the monitoring service's secret store.

Connect the JSON stdout stream and health/metrics endpoints to an external monitoring service such as your deployment platform's log collector and Prometheus-compatible scraper. Configure alerting for repeated database errors, non-2xx readiness checks, elevated 5xx responses, and unresolved SOS counts. Keep request-body and query-string logging disabled in proxies and monitoring agents as well; do not attach raw request/response payloads.

### Localization

The language selector supports English, Hindi, and Arabic. English is the complete fallback resource. Hindi and Arabic resources are draft structures with missing entries falling back to English; they are not production-ready translations and require native-language and safeguarding review. Arabic sets the document direction to RTL and uses locale-aware number, date, and phone formatting. Review the rendered dashboards, dialogs, mobile layout, and right-to-left spacing after any translation changes.

Run the focused localization checks and frontend type/build checks with:

```powershell
node --test tests/frontend-api-url.test.mjs tests/frontend-localization.test.mjs
corepack pnpm exec tsc --noEmit
corepack pnpm build
```

### Identity verification adapter

New NGO/Host registrations enter `Submitted`; administrators can mark a case `Under review`, approve it with an optional expiry, or reject it with review notes. Review changes and expiry events are audited. `/api/verification/status` returns the signed-in partner's state, and `/api/verification/submit` is available only when a provider is configured. `WARBRIDGE_VERIFICATION_PROVIDER=mock` is development-only; the default is `disabled`. The mock records a submission only. It does not collect documents or verify identity. Unsupported provider values, or `mock` outside development, fail application configuration rather than silently pretending to verify identity. Approval remains a manual administrator decision, and expired approvals lose access to partner actions and public listings.

### Emergency notification adapter

The adapter exposes Email, SMS, WhatsApp, and push-notification channels and Queued, Sent, Failed, and Retried states. Notifications are queued only when a development mock is explicitly selected and a channel recipient is configured. Administrators can inspect failed delivery metadata at `GET /api/admin/notifications/failed` and retry eligible records at `POST /api/admin/notifications/<id>/retry`; recipient values and SOS details are never returned by that endpoint or written to structured logs. Retries use bounded exponential backoff. The development mock is not a real dispatch service and must not be used to claim that a person was contacted.

`WARBRIDGE_SOS_ESCALATION_TIMEOUT_SECONDS` defaults to 900 seconds. The timeout is checked when an Admin or verified NGO opens the SOS queue; overdue unclaimed SOS records are marked escalated and become visible to administrators. This is not a continuously running scheduler and does not guarantee a response. Real email/SMS/WhatsApp/push delivery, credentials, recipient routing, monitoring, and a staffed response procedure must be selected and tested before any pilot. WarBridge is not an emergency service; call local emergency services when appropriate.

Production still needs an external monitoring/alerting service, a supported shared database, encrypted off-site backup storage, locally reviewed emergency escalation procedures, native-language review, and a safeguarding/security review. Partner approval is a manual administrative decision only: WarBridge does not collect identity documents or independently verify identity.

### Embedded preview and session cookies

Framing and cross-origin API access are deny-by-default. Configure exact origins for the deployment; do not use wildcards:

```text
FRAME_ANCESTORS="'self',https://your-preview.example"
CORS_ALLOWED_ORIGINS=https://your-preview.example
SESSION_COOKIE_SAMESITE=None
```

`FRAME_ANCESTORS` accepts `'none'` (the default), `'self'`, or comma-separated HTTP(S) origins. `CORS_ALLOWED_ORIGINS` accepts comma-separated HTTP(S) origins. Cross-site session cookies require HTTPS, `HTTPS_ONLY=1`, and `SESSION_COOKIE_SAMESITE=None`; the application rejects `SameSite=None` without secure cookies. In production, set `CORS_ALLOWED_ORIGINS` to the exact frontend origin only. The frontend sends credentials, and the backend responds with credentialed CORS headers only for this explicit allowlist.

## Production operational requirements

These are recommended operational settings, not claims that a provider feature is configured:

- **Backend host (for example, Render):** `WARBRIDGE_ENV=production`, `HTTPS_ONLY=1`, a private `SECRET_KEY` of at least 32 random characters, `WARBRIDGE_DATABASE_URL` (private PostgreSQL URL), an exact `CORS_ALLOWED_ORIGINS` frontend origin, and `SESSION_COOKIE_SAMESITE=None`. Keep emergency/identity providers disabled until separately configured and reviewed.
- **Frontend host (for example, Vercel):** set `VITE_API_BASE_URL` to the backend HTTP(S) origin, such as `https://api.example.com`. Every `VITE_*` value is bundled into browser code. Never put database credentials or private keys in the frontend host. Any environment-variable change requires a new deployment.
- **No deployment settings are changed by repository edits.** Confirm the active values in each provider's private dashboard; this repo has no checked-in `vercel.json` or `render.yaml`.

### Vercel frontend settings

The following values are derived from this repository and are the expected project settings, **not verified dashboard values**. Confirm them in the Vercel project before relying on them:

| Setting | Expected value |
| --- | --- |
| Root directory | Repository root |
| Framework preset | Vite |
| Install command | `corepack pnpm install --frozen-lockfile` |
| Build command | `corepack pnpm build` |
| Output directory | `dist` |
| Production branch | `main` (confirm in Vercel; no Vercel settings were inspected) |
| Production environment variable | `VITE_API_BASE_URL=https://api.example.com` (replace with the configured backend origin) |

`VITE_API_BASE_URL` is public browser configuration, not a secret. Do not add a database URL, password, or private token to any `VITE_*` variable. If preview deployments need API access, give them a deliberate backend origin and add only that exact origin to the backend CORS allowlist; never use a wildcard. Vercel environment-variable changes require a new deployment.

### Render Flask service settings

These are repository-derived settings to confirm against the existing Render service, **not changes made to Render**:

| Setting | Expected value |
| --- | --- |
| Service type/runtime | Web Service / Python |
| Root directory | Repository root |
| Build command | `python -m pip install -r backend_requirements.txt` |
| Start command | `gunicorn --workers 2 --bind 0.0.0.0:$PORT app:app` |
| Readiness health-check path | `/api/health/ready` |
| Liveness monitor path | `/api/health/live` |

The readiness endpoint checks PostgreSQL and the schema version and can apply pending migrations. Keep a verified database backup before a release. The service must use Render's HTTPS termination and bind to the Render-provided `$PORT`; do not bind the production web service to localhost or hard-code a port.

Configure these values in Render's private service environment. The database URL must be a PostgreSQL connection string and must remain server-side. Set either `WARBRIDGE_DATABASE_URL` or the supported server-side `DATABASE_URL`; do not copy it into Vercel, `.env.example`, build arguments, logs, or source control.

| Variable | Expected handling |
| --- | --- |
| `WARBRIDGE_ENV` | `production` |
| `HTTPS_ONLY` | `1` |
| `SECRET_KEY` | Private randomly generated value, at least 32 characters |
| `WARBRIDGE_DATABASE_URL` or `DATABASE_URL` | Render PostgreSQL URL, private to the backend |
| `CORS_ALLOWED_ORIGINS` | The exact deployed frontend origin only |
| `SESSION_COOKIE_SAMESITE` | `None` for the cross-site frontend/API session; requires HTTPS |
| `WARBRIDGE_EMERGENCY_PROVIDER` | `disabled` until an approved real provider is implemented and tested |
| `WARBRIDGE_VERIFICATION_PROVIDER` | `disabled` until an approved real provider is implemented and tested |
| `TRUSTED_PROXY_COUNT` | Leave at the safe default unless the actual trusted proxy hop count is confirmed |

The PostgreSQL pool defaults to five connections **per application process**. With the documented two Gunicorn workers that can allow up to ten pooled connections per service instance, plus other instances and operators. Check the Render database connection limit before increasing workers, pool size, or instance count.

### Deployment verification and rollback

Before declaring a release healthy, confirm the frontend deployment points to the intended commit, open the public frontend, and check both backend health routes. `/api/health/ready` must report database availability and current migrations; test login, public listings, and an authorized admin flow without using real SOS test messages or real contact data.

If a deployment fails:

1. Use the Vercel dashboard to restore the previous successful frontend deployment and the Render dashboard to redeploy the previous successful backend deployment.
2. Check liveness, readiness, CORS/session behavior, and critical read-only workflows.
3. Do not roll back by overwriting/restoring the production database. Schema migrations have no automatic downgrade; verify compatibility before running old application code against a newer schema.
4. If data recovery is needed, restore a verified backup to a separate PostgreSQL instance, validate it there, and cut over only after explicit owner approval.

The active dashboard build/start commands, branch, environment values, and health-check configuration remain manual verification items. This repository has no Vercel or Render deployment manifest.

### PostgreSQL backup and recovery

The `db_backup.py` utility is SQLite-only and is not a Render PostgreSQL backup. Until the Render plan's managed snapshot/restore capability is confirmed and tested, PostgreSQL backups are a manual operational requirement.

**Operational status: not verified as configured.** In the Render dashboard, have the service owner check the PostgreSQL plan's available snapshots, point-in-time recovery, restore options, schedule, and retention. Enable a daily backup where supported and take a backup before each migration/release. Aim for 30-day retention only if the plan and data-retention policy permit it. Record the named owner/operator and restrict access; backups contain sensitive SOS and contact data. If managed backups are unavailable, an authorized operator can use PostgreSQL-native export tooling from a secured machine with credentials sourced from a private secret store. Never paste a URL or credential into command history, repository files, support messages, or logs.

**Backup/restore verification checklist:**

- Confirm a recent backup completed and its timestamp, scope, retention expiry, encryption, and authorized access.
- At least quarterly, restore that backup to a separate PostgreSQL instance; never test by overwriting the production database.
- Check `/api/health/ready`, applied schema version, representative counts, authentication, public listings, and restricted SOS/admin visibility using approved test accounts. Do not export real contact data for review.
- Record the restore date, backup identifier, operator, duration, validation results, and any corrective action.
- If the database is lost, pause affected operations, notify the response owner, restore the latest verified backup to a separate instance, validate it, and cut over only with owner approval. Establish target recovery point/time from the actual Render plan and restore exercises; neither is asserted here.

### Monitoring and alerts

**Operational status: no external monitoring/alerting configuration was verified.** Assign an owner and configure an HTTPS monitor to poll `GET /api/health/live` and `GET /api/health/ready` (for example, once per minute). Alert on repeated non-2xx readiness results, HTTP 5xx increases, database connection failures in Render logs, Render crashes/restarts, and Vercel deployment failures. Also monitor `warbridge_unresolved_sos_total` through the Admin-only metrics route or a protected scraper; have the staffed response owner define and test the threshold and routing. A count/age threshold must not be presented as a guarantee of response.

Keep monitoring credentials only in the monitor's secret store. `GET /api/internal/metrics` is Admin-only unless a private `WARBRIDGE_METRICS_TOKEN` is configured; restrict network access and do not expose raw requests or query strings to log collectors. The application's SOS escalation timeout is evaluated when an authorized person opens the queue; it is not a scheduler or monitoring alert.

### Emergency notification and human response

The production provider is disabled by default; disabled means no notification is queued, no external send is attempted, and no contact is confirmed. A development `mock` provider is allowed only in development and simulates success for testing; any `Sent` status from that mock is not proof that a person was contacted. `Queued` means a notification record awaits an attempt; `Sent` means an enabled real provider reported successful dispatch, not that the recipient read or acted on it. Unsupported provider values, or `mock` outside development, fail application configuration. No real email, SMS, WhatsApp, or push provider is configured in this repository.

Before enabling delivery, select a provider, configure private credentials and recipient routing, verify consent and escalation rules, define bounded retry/dead-letter handling, monitor delivery failures, assign a staffed human response owner and backup, and complete safeguarding review. WarBridge is not a replacement for local emergency services. Users should contact local emergency services when appropriate. SOS response depends on real staffing and notification configuration.

### Privacy, terms, retention, and safeguarding

The About dialog contains explicit **placeholder** privacy and terms notices, not legal advice or a published policy. Before launch, replace them with reviewed notices defining data controller/contact, purpose and lawful basis, user rights, retention/deletion, incident reporting, and terms/limitations. Minimize retention of SOS/contact details; define a retention schedule and secure deletion process with the safeguarding owner. SOS names, phone numbers, precise locations, and messages are sensitive: restrict access to authorized, assigned responders, never expose them in routine logs, and document access/revocation. Admins are responsible for manual NGO/host review, approval notes, expiration, and follow-up. Approval is not independent identity verification. Establish safeguarding escalation, consent, child/vulnerable-person handling, and incident-response procedures before any pilot.

**Human review required before a pilot:** identify the accountable service owner and safeguarding lead; approve privacy/terms and data-retention language with qualified reviewers; define consent and access rules for SOS/contact/location data; document an incident and breach-response process; define who reviews NGO/host evidence and records approval/expiry (the application does not independently verify identity); and establish a staffed SOS response, escalation, and backup rota. Review translated emergency and verification copy with native speakers and safeguarding reviewers. Do not enable a real notification or identity provider until provider documentation, consent/routing rules, private credentials, retries, delivery monitoring, and human response tests have been approved.

### Localization review checklist

English (`en.json`) is the complete source language. Hindi and Arabic are drafts and fall back per key to English; they are not reviewed/production-ready. Before launch, have native speakers and safeguarding reviewers check meaning and safety language, placeholders and interpolation, dates/numbers/phone numbers, every dialog and error state, mobile widths, and Arabic RTL alignment, navigation, focus order, and mixed-script content. Record reviewer/date and rerun localization, type, E2E, and RTL checks after changes.

## Safety and implementation boundaries

An SOS is stored in a private database queue; it is not sent to emergency services, and no response is guaranteed. A verified NGO must explicitly claim it before contact/location details are released. Escalation changes its state and exposes it to administrators; it does not dispatch an external alert.

The app cannot determine identity or intent. NGOs, hosts, and shelters must make access decisions and screen people in person. Women-only eligibility is self-declared, not identity verification. Alerts are in-app only, not SMS or push. Listing freshness depends on partner updates. A real identity/document-check integration, managed production monitoring and encrypted backup storage, human-reviewed translations, and a security and safeguarding review are still required before real deployment.

## Development

The Make environment already manages the preview server.

- `python run_tests.py` — full backend regression suite; requires the disposable PostgreSQL test service above and fails on skipped tests
- `node --test tests/frontend-api-url.test.mjs tests/frontend-localization.test.mjs` — API URL and localization behavior
- `corepack pnpm exec tsc --noEmit` — frontend type check
- `corepack pnpm build` — production frontend build
- `corepack pnpm test:e2e` — Playwright workflows, accessibility, responsive, reduced-motion, and RTL checks; uses a temporary SQLite database
- `corepack pnpm format` — project formatter

Set local environment variables in your shell or a private, untracked local file after reviewing `.env.example`; do not assume deployment examples match your environment. Never commit environment files, credentials, or real recipient addresses.

## External setup and integration limits

- **Neon/PostgreSQL:** Provision and configure the database separately. PostgreSQL integration tests use the disposable local PostgreSQL service, never a production or Neon database.
- **Render/Vercel:** Service creation, domains, environment variables, CORS allowlists, and deployments must be configured and verified in the provider dashboards. This repository does not include deployment manifests or change provider settings.
- **SMS/TextBee:** `POST /api/sms/incoming` parses structured (`SHELTER 04`, `FOOD 04`, `FIRSTAID ...`, `ALERTS`, `SOS`) and free-text SMS commands (with optional `WARBRIDGE_TEXTBEE_WEBHOOK_SECRET` verification). Outbound telecom SMS delivery requires external provider credentials in the backend environment.
- **AI providers:** Built-in NLP, statistical, and constrained-allocation AI workflows run out of the box (`WARBRIDGE_AI_PROVIDER=auto`, falling back to `local`), and automatically use Gemini (`GEMINI_API_KEY`) or OpenAI (`OPENAI_API_KEY`) when configured in the backend environment. Never place AI API keys in `VITE_*` variables or source control.
- **Production credentials and operations:** Set private database URLs, `SECRET_KEY`, provider credentials, monitoring, backups, and response procedures through the appropriate private systems. Never place secrets in `VITE_*` variables or source control.

## Demo and deployment checklists

### College demo

- Start the Flask API and Vite frontend with the development settings above.
- Seed only the isolated demo database, then sign in using the temporary credentials printed by the seed command.
- Walk through a displaced-user shelter/accommodation request, NGO or host acceptance, SOS claim/escalation/resolution, Admin verification and listing moderation, reports, ratings, analytics, and the audit log.
- Confirm public listings exclude unverified/blocked owners and that SOS contact/location details remain hidden until claim or escalation.
- Run backend tests, localization tests, TypeScript checking, and the frontend build before presenting.

### Pilot or production

- Use the deployment settings and rollback checklist below. Confirm the actual provider dashboard values; do not assume this repository can inspect or update them.
- Configure HTTPS, cookies, exact CORS/frame origin allowlists, secret storage, encrypted off-site backups, retention, health monitoring, metrics scraping, and alert routing.
- Complete administrator/NGO onboarding, safeguarding review, privacy notice/consent/retention procedures, real verification-provider selection, and a staffed SOS response runbook.
- Keep identity and emergency providers disabled until credentials, recipients, human ownership, and failure/retry behavior have been verified in a non-production environment.
- Obtain native-language review for Hindi and Arabic; validate RTL layout on mobile and desktop.

### Migration rollback

Migrations are additive and the application has no automatic schema downgrade. Before a release, verify a current backup and confirm whether the new schema is compatible with the previous application version. If a deployment fails, use the hosting dashboard to redeploy the previous successful Vercel and Render deployments, then check health, readiness, login, and critical workflows. Do not restore or overwrite the production database merely to roll back application code. If data recovery is actually required, restore to a separate database first, validate it, and perform any cutover only with explicit owner approval.

The background image is included at `public/warbridge-camp.png`; the app does not depend on an expiring generated-image URL.
