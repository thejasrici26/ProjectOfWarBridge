# WarBridge production-readiness report

**Reviewed:** 2026-12-01
**Branch:** `production-readiness-20261201` (`72382e5` includes Stage 1 API URL testability/coverage)
**Scope:** Repository configuration and public deployment responses. No Render/Vercel settings or production database were accessed or changed.

## Architecture and deployment

The existing architecture is preserved:

```text
React/Vite browser app -> Flask API -> PostgreSQL
```

- Canonical frontend: <https://project-of-war-bridge.vercel.app>
- Backend: <https://projectofwarbridge-1.onrender.com>
- Database: Render PostgreSQL
- Vercel frontend variable (operator-reported): `VITE_API_BASE_URL=https://projectofwarbridge-1.onrender.com`
- Backend CORS origin (operator-reported): `https://project-of-war-bridge.vercel.app`

The browser uses `/api/...` endpoints and an optional `VITE_API_BASE_URL` HTTP(S) origin. It contains no PostgreSQL client or credential. `src/apiBaseUrl.ts` validates the backend origin, rejecting credentials, paths, queries/fragments, malformed values, and non-HTTP(S) protocols; an empty value preserves the Vite `/api` proxy for local development. Database URLs are read only by backend `database.py`.

The current app routes requests through Flask. `GET /` now returns API service metadata without depending on the database; existing health routes remain unchanged.

## Audit findings

| Area | Finding |
| --- | --- |
| Frontend API routing | Uses `/api/...`; `VITE_API_BASE_URL` is restricted to a backend origin. |
| Database credentials | No database URL/credential is read by frontend code. Production backend accepts only server-side `WARBRIDGE_DATABASE_URL` or `DATABASE_URL`. Production now fails closed if PostgreSQL is not configured rather than silently using SQLite. |
| HTTPS and secret key | Outside development/test, startup requires `HTTPS_ONLY=1` and a `SECRET_KEY` at least 32 characters long. No value is included in this report or source. |
| CORS | The Flask parser rejects `*`, non-HTTPS production origins, credentials, paths, and malformed entries. Live preflight testing allowed the canonical Vercel origin and did not allow an unrelated origin. Dashboard values were not inspected. |
| PostgreSQL migrations | Schema versions 1–4 use create-if-missing, additive column/index operations, and metadata updates. No migration drops tables or truncates records. Existing rows were tested for preservation; restore testing against a separate production-like database remains operational work. |
| Tracked secrets | Tracked environment-like files contain only `.env.example`; `.gitignore` ignores `.env*` except that template. Gitleaks passed in GitHub Actions run 17 on `main`. No production credentials were accessed. |
| Deployment config | No Vercel- or Render-specific manifest (`vercel.json`, `render.yaml`, Dockerfile, or Procfile) was found. `docker-compose.yml` is only a disposable local PostgreSQL test service. `.figma/make/site.json` is Figma Make page metadata, not a hosting manifest. |
| Canonical domain | The public frontend now serves WarBridge title metadata and a canonical link for `https://project-of-war-bridge.vercel.app/`. The old `warbridge.vercel.app` project/domain remains untouched and requires owner review. |

## Public deployment checks

Read-only requests returned HTTP 200 from the canonical frontend, backend root, liveness endpoint, and readiness endpoint. Readiness reported database availability and current schema version 4. A preflight from the canonical Vercel origin received the expected CORS allow-origin response; an unrelated origin did not. The session cookie included `Secure`, `HttpOnly`, and `SameSite=None`. The frontend bundle included the Render API origin and no PostgreSQL URL or `DATABASE_URL` string.

These public checks do not prove the exact Render/Vercel dashboard settings or identify the frontend deployment's source commit. Do not treat them as verification of private secrets, backup schedules, alert routing, or external provider configuration.

## Required environment variables

### Vercel — frontend

| Variable | Required value |
| --- | --- |
| `VITE_API_BASE_URL` | `https://projectofwarbridge-1.onrender.com` |

All `VITE_*` values are shipped to the browser. Do not put database URLs, passwords, private API keys, notification credentials, or other server secrets in Vercel. A Vercel environment-variable change takes effect only after a new deployment.

### Render — Flask backend

| Variable | Required value or handling |
| --- | --- |
| `WARBRIDGE_ENV` | `production` |
| `HTTPS_ONLY` | `1` |
| `SECRET_KEY` | Private random secret, at least 32 characters; store only in Render's private environment. |
| `WARBRIDGE_DATABASE_URL` | Private Render PostgreSQL URL; server-side only. `DATABASE_URL` is accepted as a server-side fallback. |
| `CORS_ALLOWED_ORIGINS` | `https://project-of-war-bridge.vercel.app` (exact origin, no wildcard). |
| `SESSION_COOKIE_SAMESITE` | `None` for the cross-site Vercel-to-Render session; requires secure HTTPS cookies. |

Expected repository-derived Render settings to confirm manually: Web Service, Python runtime, build command `python -m pip install -r backend_requirements.txt`, start command `gunicorn --workers 2 --bind 0.0.0.0:$PORT app:app`, and readiness check `/api/health/ready`. Expected Vercel values to confirm manually: Vite preset, root directory, `pnpm install --frozen-lockfile`, `pnpm build`, output directory `dist`, and production branch `main`. None of these private dashboard values were inspected or changed.

Keep `WARBRIDGE_EMERGENCY_PROVIDER` and `WARBRIDGE_VERIFICATION_PROVIDER` disabled until their integrations and procedures have been reviewed. Optional metrics access uses `WARBRIDGE_METRICS_TOKEN`; keep it in the monitoring secret store and never in Vite configuration. Confirm actual values and secret lengths in Render without copying secrets into this report.

## Canonical-domain cleanup

`project-of-war-bridge.vercel.app` is the canonical frontend. The repo's generated site metadata and HTML canonical link now use it. No hard-coded `warbridge.vercel.app` application/API origin was found in the app source.

Do not delete, disconnect, transfer, or redirect `warbridge.vercel.app` automatically. A project owner must verify the old project's ownership and intended status, decide whether to retain or redirect it, and approve the exact dashboard change. Its public preview currently labels content fictional, but users could still confuse the domain with the live service.

## Demo data and safe launch procedure

`seed_demo.py` creates only fictional development records: demo resident, NGO, host, pending NGO, and admin accounts; example listings and alert; pending/completed requests; a demonstration SOS; and a sample report. The generated shared temporary password is printed only by the development seed. The command now rejects non-development mode before importing the application/database. Production login excludes `@warbridge.local` demo accounts.

No production/demo record is automatically deleted. Before launch:

1. Confirm production is connected to the expected Render PostgreSQL service and `WARBRIDGE_ENV=production`.
2. Confirm no demo records are being used as live listings or accounts. Review records with an authorized admin; do not run the seed script.
3. If any demo data is identified, take and verify an independent PostgreSQL backup first. Obtain explicit owner approval for a narrowly scoped deletion plan and review its foreign-key impact. This change adds no deletion command or migration.
4. Validate the public app, admin review, data access, and alert procedures using a separate test environment.

The canonical app source has no production labels such as “sample data”, “frontend only”, or “preview only”. The separate old Vercel preview does have sample/preview copy and requires the manual domain review above.

## Backups and recovery

The repository's `db_backup.py` is SQLite-only. It is not a PostgreSQL backup and is not connected to a cloud provider. No PostgreSQL backup provider, schedule, retention, access list, or restore has been verified; backups are a manual operational requirement until confirmed.

Recommended baseline, to be approved and configured by the service owner:

- Daily PostgreSQL backups and a backup before each migration/release.
- 30-day daily retention, adjusted to the Render plan and legal/data-retention requirements.
- Access limited to the designated Render service owner and backup operator; encrypt exports and store them outside the application account.
- Restore exercise quarterly into a separate PostgreSQL instance; record the date, validation, and operator.
- Validate schema readiness, representative record counts, authentication, public listings, SOS privacy, and admin access before any approved cutover.
- If data is lost, pause affected operations, notify the response owner, restore the latest verified backup to a separate instance, validate it, and only cut over with owner approval. Actual RPO/RTO depend on the plan and staff response and are not established.

Manual operator actions: confirm which managed backup/snapshot and point-in-time restore options the current Render plan provides, enable them if available, set and record retention, name authorized operators, schedule any required `pg_dump` export using protected credentials, and test restore to a separate database. Never send a live database URL to this repo or a support channel. The SQLite backup tool is not a PostgreSQL backup.

## Monitoring and operational alerts

No third-party monitoring credentials or alert service are configured in the repository. Configure an HTTPS monitor for:

- `GET /api/health/live` — process liveness.
- `GET /api/health/ready` — database and schema readiness.
- HTTP 5xx increases and database connection failures in Render logs.
- High unresolved SOS count; agree a threshold with the staffed response team (a proposed starting point is any unresolved SOS older than 15 minutes).
- Render service crashes/restarts and Vercel deployment failures.

`GET /api/internal/metrics` is admin-only unless an operator configures a private `WARBRIDGE_METRICS_TOKEN`. The SOS escalation timeout is evaluated when an authorized person opens the queue; it is not a background monitor and does not guarantee a response. Alert thresholds and routing require manual ownership and validation.

## SOS and notification safeguards

The SOS endpoint creates a private database request. Current production behavior does not contact emergency services. The notification adapter supports disabled and development-mock providers only; no real delivery provider is configured.

- **Disabled:** no external send attempt and no delivery claim.
- **Development mock:** development-only simulated success for exercising the workflow; it is not a contacted person.
- **Queued:** an eligible notification record is waiting for an attempt.
- **Sent:** an enabled real provider reports dispatch success; it does not prove a recipient read/responded. A mock may exercise the `Sent` workflow state in development, but that status is simulated.

Before any real email/SMS/WhatsApp/push delivery, choose a provider; configure credentials only in Render/provider secret storage; implement and test recipient routing, opt-in and safeguarding rules, bounded retries/dead-letter handling, delivery monitoring, and a staffed human response procedure; and complete safeguarding review. WarBridge is not a replacement for local emergency services. Users should contact local emergency services when appropriate. SOS response depends on real staffing and notification configuration.

## Identity, privacy, and safeguarding

Partner verification is manual administrator approval unless a real identity provider is separately integrated. The current provider adapter is disabled by default; the development mock records submission only and does not verify identity or documents. Admins remain responsible for review, evidence handling in an approved secure process, notes, expiry, and follow-up. Do not represent account approval as independent identity verification.

The About dialog contains explicit privacy-policy and terms-of-use placeholders, not approved legal documents. Before launch, publish reviewed notices covering data purpose/access, user rights, retention and deletion, an incident contact, and the service's limits. Define a retention schedule and secure deletion process. SOS names, contact details, exact locations, and messages are sensitive; restrict them to authorized responders, keep them out of routine logs, and document access/revocation. Complete safeguarding guidance for consent, children/vulnerable people, escalation, reporting, and incidents before any pilot.

## Localization

English is the complete resource and fallback. Hindi and Arabic are incomplete drafts, not native-speaker-reviewed or production-ready. Missing keys fall back to English. Arabic document language/direction is RTL; the current tests cover direction and locale formatting.

Review checklist: native-language translation; safeguarding review of crisis/verifications wording; interpolated values; error/empty states; dates, numbers, and phone digits; mobile/dialog sizing; Arabic navigation, focus order, mixed-script text, and RTL spacing; reviewer identity/date. Re-run localization tests, typecheck, E2E, and visual RTL review.

## Remaining manual actions (no credentials or deployment changes performed)

1. Verify the expected Vercel build/output/production-branch settings and `VITE_API_BASE_URL` in the dashboard; deploy through the normal provider flow.
2. Verify Render's build/start/health-check settings, required environment values, database URL, and CORS allowlist privately; never share secret values. Confirm the trusted proxy count before changing `TRUSTED_PROXY_COUNT`.
3. Review the old `warbridge.vercel.app` project/domain and decide whether to retain or redirect it; no domain settings were changed.
4. Configure and test Render PostgreSQL backups, retention, access, and restore.
5. Configure health/5xx/database/SOS/service/deployment alert routes and assign a staffed SOS owner.
6. Publish reviewed privacy/terms notices, retention policy, and safeguarding procedures.
7. Keep identity and emergency providers disabled until an approved provider, credentials, routing, monitoring, retries, human response, and safeguarding review are complete.
8. Obtain native-speaker review for Hindi and Arabic before labeling them production-ready.

## Validation status

Previous validation: GitHub Actions run 17 passed on `main`, including PostgreSQL integration, backend tests, localization, E2E, TypeScript, build, and Gitleaks ([run 17](https://github.com/samayamohi-pixel/ProjectOfWarBridge/actions/runs/46560526500)). This implementation pass: backend unittest discovery passed 68 tests with 4 PostgreSQL integration tests skipped because Docker is unavailable; frontend API URL and localization tests passed 9/9; TypeScript and Vite production build passed; Playwright E2E passed 8/8. The database safety tests use isolated subprocess settings and do not connect to production. Check the CI run for the pushed branch before treating the change as fully automated-validated; CI does not replace private dashboard or human review. No production credentials were used. No database rows were deleted; no Render/Vercel settings were changed.
