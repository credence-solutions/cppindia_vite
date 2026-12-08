# Event Registration & Call for Speakers Backend Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a small FastAPI + Postgres backend so visitors can register for events and submit talk proposals from the site, staff (moderator/admin) can act on them from a `/dashboard` inside the existing Vue app, and every email is safe, wanted and unsubscribable — all running on local dev only.

**Architecture:** A new `backend/` (FastAPI, async SQLAlchemy 2, Alembic, Postgres) runs in Docker Compose next to Postgres and Mailpit. The existing Vue site stays static; the Vite dev server proxies `/api` to the backend so the browser sees one origin and the httpOnly session cookie just works. Public users have no accounts: every form is confirmed by a single-use email link. Staff log in with password + mandatory TOTP.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2 (async, psycopg 3), Alembic, PostgreSQL 16, Pydantic v2 + pydantic-settings, argon2-cffi, pyotp, cryptography (Fernet), segno (QR SVG), Jinja2, pytest + pytest-asyncio + httpx; Vue 3 (plain JS), Pinia, Vue Router, `node --test`; Docker Compose, Mailpit.

**Spec:** `docs/superpowers/specs/2026-12-08-registration-and-cfp-backend-design.md` — read it alongside this plan. Where this plan and the spec disagree, this plan's "Deviations from spec" section wins.

## Global Constraints

- Python 3.12; PostgreSQL 16 (`postgres:16`); every table has a UUID PK and `created_at`/`updated_at` `timestamptz`, except `staff_sessions` (PK `id_hash`) and `events` (PK = text id).
- All timestamps stored in UTC (`timestamptz`); the frontend displays IST (`Asia/Kolkata`).
- Every API error body is `{"error": {"code": "...", "message": "..."}}` (validation errors may add `"fields": {name: message}`), including FastAPI 422s and unhandled 500s.
- `backend/src/settings.py` = env vars only (infra, secrets, base URLs). `backend/config/default.json` = feature policy (limits, lifetimes, allowlist). Never mix.
- Every new SQLAlchemy model is imported in `backend/migrations/env.py`.
- Emails are stored and compared **lower-cased and trimmed** (`normalize_email`).
- Field limits: name 80, organisation 120, heard_from 120, proposal title 150, abstract 2000, bio 1000, co_speakers 200, previous_talks_url 300, note 2000, announcement subject 120, body 5000. Limits count **Unicode code points** on both backend (`len(str)`) and frontend (`[...str].length`).
- Fixed sender `CppIndia <noreply@cppindia.co.in>`, reply-to `info@cppindia.co.in`; never settable from input. Every link in an email is built from `SITE_BASE_URL`/`API_BASE_URL` + a token.
- Emails to an unverified address (`verify_registration`, `verify_proposal`) contain **no** user-typed text.
- Session cookie: name `cppindia_session`, httpOnly, SameSite=Lax, host-only, path `/api`, `Secure` = `settings.cookie_secure`, 12h sliding. CSRF header `X-CSRF-Token` on every non-GET/HEAD staff request.
- Rate limits (from `config/default.json`): form submit 5/600s per IP; verification-type emails 3/3600s per address; token endpoints 20/600s per IP; login 10/900s per IP; account lockout after 5 failures for 15 min.
- Link allowlist (default): `cppindia.co.in`, `discord.gg`, `discord.com`, `youtube.com`, `youtu.be`, `zoom.us`, `meet.google.com`, `github.com`, `linkedin.com` — https only, exact host or subdomain.
- Request body limit 64 KB → 413. API security headers: `Content-Security-Policy: default-src 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.
- Backend secrets go in `backend/.env` (gitignored); `backend/.env.example` is committed. Never put secrets in `docker/.env` (it is committed).
- Frontend: plain JavaScript, existing SCSS/Tailwind class vocabulary, `useHead` for titles; dashboard and token pages set `robots: noindex`. User/staff text is rendered with `{{ }}` only — never `v-html`.
- The live GitHub Pages build must behave exactly as today unless `VITE_FORMS_BACKEND=true`.

Shorthand used in commands below: `DC="docker compose -f docker/docker-compose.yml"`; backend tests run as `$DC exec api pytest ...` (working dir `/app` in the container = `backend/`).

## Deviations from spec

Small additions the spec implies but doesn't name; implement them as written here.

1. `staff_sessions` gains `public_id uuid unique` so `DELETE /auth/sessions/{public_id}` never exposes the hash.
2. `registrations` and `proposals` gain `announcements_opt_in_requested bool` — the ticked box is stored at submit and applied to `email_preferences` only on verify.
3. `POST /auth/invite/start {token}` (not in spec) validates an invite token **without consuming it**, generates/stores the TOTP secret, and returns `{email, name, totp_uri, totp_qr_svg}`. `POST /auth/invite/accept` then completes it.
4. `events` gains `archived_confirmed_count int null`, filled before old registrations are purged ("keeping counts only").
5. `POST /admin/events/{id}/notify-change {kind: "updated"|"cancelled", expected_recipients}` sends the spec's "event updated"/"event cancelled" emails. `/reminder` also takes `expected_recipients`; a mismatch with the live count → 409 `RECIPIENTS_CHANGED`.
6. `GET /admin/email-log?related_type=&related_id=` and `POST /admin/email-log/{id}/resend` (permission `proposal.notify` for proposal rows, `event.manage` for registration rows) implement the spec's "Resend" button. `POST /admin/email-preferences/suppress {email}` (permission `announcement.send`) implements "admin marks an address suppressed".
7. `cookie_secure=false` is allowed when `ENVIRONMENT` is `dev` **or `test`** (the test client is plain http).
8. Submitting faster than `forms.min_fill_seconds` returns **422 `TOO_FAST`** ("Please take a moment and submit again") instead of being silently dropped — autofill users must not lose their submission. The honeypot stays silent (202 with no effect).
9. Dashboard routes live in `frontend/src/router/dashboardRoutes.js`, not `router/index.js`, because `scripts/spa-routes.js` turns every relative `path:` literal in `index.js` into a top-level static page.
10. `/events/:id/register` has a param, so on the static host it is served through the existing `404.html` fallback (renders fine, status 404). Acceptable: it's a noindex form page and the live site keeps `VITE_FORMS_BACKEND=false` until hosting exists.
11. `.gitignore` ignores `.env.*`, so add `!backend/.env.example` and `!frontend/.env.development`.

## Review Focus

1. **Email clients' one-click unsubscribe** sends `POST` with body `List-Unsubscribe=One-Click` as `application/x-www-form-urlencoded`, token in the query string. The endpoint must accept that (not demand JSON) and return 200, or Gmail's button silently fails. → test in Task 9.
2. **Autofill + quick click** submits within 3 seconds. The person must see a retry message, not a fake "check your email" that never arrives. → test in Task 12 (and Task 10 shares the helper).
3. **Names in Devanagari, Tamil, accented Latin** (`"मुकेश कुमार"`, `"Zoë O'Neil"`) must survive `clean_name` unchanged; only control chars, URLs and emails are removed. → test in Task 3.
4. **Admin enters an event time in IST from a browser not set to IST** — `19:00` typed for a 14 Jan 2027 talk must be stored as `2027-01-14T13:30:00Z` and shown back as `19:00`. → test in Task 16 (`ist.js`).
5. **Emoji and non-BMP characters at a length limit** — an abstract of exactly 2000 emoji is accepted by both the frontend validator and the API; 2001 is rejected by both (JS `string.length` would count 4000). → tests in Task 10 and Task 17.

---

## File Structure

```
backend/
  Dockerfile                    dev image (python:3.12-slim), uvicorn --reload
  requirements.txt / requirements-dev.txt
  pyproject.toml                pytest config (asyncio_mode=auto, testpaths=tests)
  alembic.ini
  .env.example
  config/default.json, config/test.json
  migrations/env.py, script.py.mako, versions/
  src/
    main.py                     create_app(): middleware, handlers, routers, lifespan
    settings.py, config.py, database.py
    cli.py                      create-admin, seed-dev, forget
    common/  errors.py  models.py (Base, mixins)  middleware.py  text.py  tokens.py
             links.py  csv_safe.py  rate_limit.py  request.py (client_ip)  forms.py (honeypot/time-trap)
    audit/   models.py service.py router.py
    tokens/  models.py service.py                (email_tokens)
    email/   models.py sender.py templates.py service.py bulk.py resend.py
             router_public.py (unsubscribe)  router_admin.py (stats, log, resend, suppress)
             templates/*.subject.txt|*.txt|*.html, _base.html, _base.txt
    auth/    models.py permissions.py passwords.py totp.py sessions.py dependencies.py
             router.py (auth/*)  staff_router.py (admin/staff)
    public/  verify.py                            (POST /public/verify + verifier registry)
    cfp/     models.py schemas.py service.py router_public.py router_admin.py topics.py
    events/  models.py schemas.py service.py router_admin.py
    registrations/ models.py schemas.py service.py router_public.py ics.py
    announcements/ models.py schemas.py service.py router.py
    maintenance/ retention.py scheduler.py
  tests/   conftest.py, factories.py, test_*.py per module
docker/
  docker-compose.yml            + postgres, api, mailpit, pgadmin
  postgres-init/01-test-db.sql  creates cppindia_test
.github/workflows/backend-ci.yml
frontend/
  .env.development              VITE_FORMS_BACKEND=true
  vite.config.js                + server.proxy /api
  src/config/features.js
  src/services/api/client.js, index.js, public.js, dashboard.js
  src/stores/auth.js
  src/router/dashboardRoutes.js, dashboardGuard.js
  src/utils/formRules.js, ist.js
  src/views/Events/RegisterView.vue
  src/views/Tokens/TokenActionView.vue
  src/views/Dashboard/*.vue, src/components/dashboard/DashboardLayout.vue
  src/composables/useRegistrationStatus.js
docs/dev-test-checklist.md
```

---

## Phase A — Backend foundation

### Task 1: Backend skeleton, settings, config, error envelope

**Files:**
- Create: `backend/requirements.txt`, `backend/requirements-dev.txt`, `backend/pyproject.toml`, `backend/src/__init__.py`, `backend/src/settings.py`, `backend/src/config.py`, `backend/config/default.json`, `backend/config/test.json`, `backend/src/common/__init__.py`, `backend/src/common/errors.py`, `backend/src/common/middleware.py`, `backend/src/main.py`
- Test: `backend/tests/test_foundation.py`

**Interfaces:**
- Produces:
  - `class Settings(BaseSettings)`: `environment: Literal["dev","test","prod"]`, `database_url: str`, `session_secret: str`, `unsubscribe_secret: str`, `totp_encryption_key: str` (Fernet key), `cookie_secure: bool = True`, `email_backend: Literal["smtp","memory"] = "smtp"`, `smtp_host: str = "mailpit"`, `smtp_port: int = 1025`, `smtp_user: str | None`, `smtp_password: str | None`, `smtp_starttls: bool = False`, `site_base_url: str`, `api_base_url: str`, `mail_from: str = "CppIndia <noreply@cppindia.co.in>"`, `mail_reply_to: str = "info@cppindia.co.in"`, `trusted_proxies: list[str] = []`. Model validator raises if `cookie_secure is False and environment == "prod"`.
  - `get_settings() -> Settings` (lru_cached).
  - `get_config() -> Config`; `Config.get(dotted: str, default=None)`; loads `config/default.json`, deep-merges `config/test.json` when `environment == "test"`.
  - `class APIError(Exception)` `__init__(self, status: int, code: str, message: str, fields: dict[str,str] | None = None)`; `install_error_handlers(app: FastAPI) -> None`.
  - `create_app() -> FastAPI`; module-level `app = create_app()`. `GET /api/v1/health` → `{"status": "ok"}`.

`config/default.json` keys (exact):
```json
{
  "rate_limits": {
    "form_submit": {"limit": 5, "window_seconds": 600},
    "verify_email_per_address": {"limit": 3, "window_seconds": 3600},
    "token_endpoints": {"limit": 20, "window_seconds": 600},
    "login_per_ip": {"limit": 10, "window_seconds": 900}
  },
  "auth": {"session_hours": 12, "max_failed_logins": 5, "lockout_minutes": 15, "login_challenge_seconds": 300, "min_password_length": 12},
  "tokens": {"verify_hours": 24, "invite_hours": 72, "reset_hours": 1, "withdraw_default_days": 365},
  "forms": {"min_fill_seconds": 3},
  "retention": {"pending_hours": 48, "registration_months": 12},
  "announcements": {"batch_size": 50, "batch_pause_seconds": 2},
  "links": {"allowed_domains": ["cppindia.co.in", "discord.gg", "discord.com", "youtube.com", "youtu.be", "zoom.us", "meet.google.com", "github.com", "linkedin.com"]}
}
```
`config/test.json`: `{"announcements": {"batch_size": 2, "batch_pause_seconds": 0}}` (rate limits keep default values; the limiter is reset per test).

- [ ] **Step 1: Write the failing tests** in `backend/tests/test_foundation.py`

```python
async def test_health(client):
    r = await client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}

async def test_unknown_route_uses_error_envelope(client):
    r = await client.get("/api/v1/nope")
    assert r.status_code == 404
    assert set(r.json()["error"]) >= {"code", "message"}

async def test_security_headers(client):
    r = await client.get("/api/v1/health")
    assert r.headers["content-security-policy"] == "default-src 'none'"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"

async def test_body_over_64kb_rejected(client):
    r = await client.post("/api/v1/health", content=b"x" * (64 * 1024 + 1))
    assert r.status_code == 413 and r.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

def test_cookie_secure_false_refused_in_prod(monkeypatch):
    with pytest.raises(ValueError):
        Settings(environment="prod", cookie_secure=False, **REQUIRED_SETTINGS)

def test_test_config_overlays_default():
    assert get_config().get("announcements.batch_size") == 2
    assert get_config().get("rate_limits.form_submit.limit") == 5
```
(A minimal `tests/conftest.py` with an httpx `AsyncClient(transport=ASGITransport(app))` `client` fixture and `ENVIRONMENT=test` set before importing `src` is created here; Task 2 extends it with the database.)

- [ ] **Step 2: Run to verify failure** — `cd backend && pip install -r requirements-dev.txt && pytest tests/test_foundation.py -v` → FAIL (`ModuleNotFoundError: src.main`). (Docker arrives in Task 2; run locally in a venv for this task only.)
- [ ] **Step 3: Implement** settings, config, `APIError` + handlers (HTTPException → envelope with code from status, `RequestValidationError` → 422 `VALIDATION_ERROR` with `fields`, `Exception` → 500 `INTERNAL_ERROR` without details), `SecurityHeadersMiddleware` and `BodySizeLimitMiddleware` (checks `Content-Length` and streamed size) in `common/middleware.py`, `create_app()`.
- [ ] **Step 4: Run** `pytest tests/test_foundation.py -v` → PASS.
- [ ] **Step 5: Commit** `git add backend && git commit -m "feat(backend): FastAPI skeleton with settings, config and error envelope"`

### Task 2: Database, Alembic, Docker Compose dev stack, CI

**Files:**
- Create: `backend/src/database.py`, `backend/src/common/models.py`, `backend/alembic.ini`, `backend/migrations/env.py`, `backend/migrations/script.py.mako`, `backend/migrations/versions/0001_baseline.py` (empty upgrade/downgrade), `backend/Dockerfile`, `backend/.env.example`, `docker/postgres-init/01-test-db.sql`, `.github/workflows/backend-ci.yml`
- Modify: `docker/docker-compose.yml` (add `postgres`, `api`, `mailpit`, `pgadmin`), `.gitignore` (add `!backend/.env.example`, `!frontend/.env.development`), `backend/tests/conftest.py`
- Test: `backend/tests/test_database.py`

**Interfaces:**
- Produces:
  - `class Base(DeclarativeBase)`; `UUIDPKMixin` (`id: Mapped[uuid.UUID]`, default `uuid4`); `TimestampMixin` (`created_at`, `updated_at`, timezone-aware, Python-side `datetime.now(timezone.utc)` defaults).
  - `engine`, `SessionLocal: async_sessionmaker[AsyncSession]`, `async def get_db() -> AsyncIterator[AsyncSession]`.
  - Test fixtures in `conftest.py`: `db_session` (connection-level transaction, `join_transaction_mode="create_savepoint"`, always rolled back), `client` (overrides `get_db` with `db_session`), `real_sessionmaker` (unwrapped sessions against the test DB; the fixture TRUNCATEs all tables except `alembic_version` afterwards). Session-scoped autouse fixture runs `alembic upgrade head` against `cppindia_test` once.
- Compose: `postgres` (`postgres:16`, env `POSTGRES_DB=cppindia`, `POSTGRES_USER=cppindia`, `POSTGRES_PASSWORD=cppindia`, volume `pgdata`, mounts `postgres-init/`, port 5432, healthcheck `pg_isready`), `api` (build `../backend`, `env_file: ../backend/.env`, mounts `../backend:/app`, port 8000, depends_on postgres healthy, command `sh -c "alembic upgrade head && uvicorn src.main:app --host 0.0.0.0 --port 8000 --reload"`), `mailpit` (`axllent/mailpit`, ports 8025, 1025), `pgadmin` (`dpage/pgadmin4`, port 5050, `profiles: ["tools"]` so it's optional).
- `.env.example` holds every Settings field with dev values: `ENVIRONMENT=dev`, `DATABASE_URL=postgresql+psycopg://cppindia:cppindia@postgres:5432/cppindia`, `TEST_DATABASE_URL=postgresql+psycopg://cppindia:cppindia@postgres:5432/cppindia_test`, `COOKIE_SECURE=false`, `EMAIL_BACKEND=smtp`, `SMTP_HOST=mailpit`, `SITE_BASE_URL=http://localhost:5173`, `API_BASE_URL=http://localhost:5173`, and `change-me` placeholders for the three secrets plus a comment with the command to generate a Fernet key.
- CI: `ubuntu-latest`, service `postgres:16`, Python 3.12, `pip install -r requirements-dev.txt`, `alembic upgrade head && alembic downgrade base && alembic upgrade head`, `pytest -q`. Triggers on changes under `backend/**`.

- [ ] **Step 1: Write failing tests** in `backend/tests/test_database.py`

```python
async def test_db_session_round_trip(db_session):
    assert (await db_session.execute(text("select 1"))).scalar_one() == 1

def test_alembic_head_and_base(alembic_config):
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
```
- [ ] **Step 2: Bring up the stack and run** — `cp backend/.env.example backend/.env` (fill the secrets), `$DC up -d --build postgres api mailpit`, `$DC exec api pytest tests/test_database.py -v` → FAIL until implemented.
- [ ] **Step 3: Implement** database module, mixins, Alembic (async `env.py` that imports every model module — keep an explicit list with a comment), baseline revision, compose services, Dockerfile, init SQL (`CREATE DATABASE cppindia_test OWNER cppindia;`), CI workflow, `.gitignore` lines.
- [ ] **Step 4: Run** `$DC exec api pytest -v` → all PASS; `curl localhost:8000/api/v1/health` → `{"status":"ok"}`; open http://localhost:8025 → Mailpit loads.
- [ ] **Step 5: Commit** `git commit -m "feat(backend): Postgres, Alembic, dev compose stack and CI"`

### Task 3: Common security utilities

**Files:**
- Create: `backend/src/common/text.py`, `tokens.py`, `links.py`, `csv_safe.py`, `rate_limit.py`, `request.py`, `forms.py`
- Test: `backend/tests/test_common.py`

**Interfaces:**
- Produces:
  - `normalize_email(raw: str) -> str` — strip + lower.
  - `clean_name(raw: str, max_len: int = 80) -> str` — remove Unicode category `C*` chars, remove tokens matching URL (`https?://`, `www.`, or `\S+\.(com|in|org|net|io|xyz|co|ly|me|app)\b`) or email (`\S+@\S+`), collapse whitespace, strip, truncate to `max_len` code points.
  - `greeting_name(cleaned: str) -> str` — `cleaned or "there"`.
  - `mask_email(email: str) -> str` — keep first 2 chars of local part (1 if local part ≤ 2), then `***@domain`.
  - `new_token() -> tuple[str, str]` — `(raw, sha256_hex(raw))`, raw = `secrets.token_urlsafe(32)`; `hash_token(raw: str) -> str`.
  - `sign_value(value: str, *, secret: str, salt: str, expires_at: int | None = None) -> str`; `unsign_value(token: str, *, secret: str, salt: str, now: int | None = None) -> str | None` — HMAC-SHA256 over `salt|value|expires_at`, base64url, `hmac.compare_digest`, `None` if bad/expired.
  - `is_allowed_url(url: str, allowed_domains: list[str]) -> bool` — https only; host equals or ends with `.` + domain; no userinfo; no IP hosts. `find_disallowed_links(text: str, allowed_domains: list[str]) -> list[str]`.
  - `escape_cell(value: object) -> str` — prefix `'` when the string starts with `=`, `+`, `-`, `@`, tab or CR. `to_csv(header: list[str], rows: Iterable[Sequence[object]]) -> str`.
  - `class RateLimiter`: `hit(key: str, limit: int, window_seconds: int, now: float | None = None) -> bool` (sliding window, True = allowed), `reset() -> None`; module singleton `limiter`. Dependency factory `rate_limit(rule: str) -> Callable` keyed on `f"{rule}:{client_ip(request)}"`, raising `APIError(429, "RATE_LIMITED", "Too many requests. Please try again later.")`. Helper `check_address_limit(email: str) -> bool` for rule `verify_email_per_address`.
  - `client_ip(request: Request) -> str` — first `X-Forwarded-For` hop only when `request.client.host in settings.trusted_proxies`, else `request.client.host`.
  - `check_form_guard(website: str, form_started_at_ms: int, now_ms: int | None = None) -> Literal["ok", "honeypot"]`, raising `APIError(422, "TOO_FAST", "Please take a moment and submit again.")` when under `forms.min_fill_seconds`.
- Autouse fixture in `conftest.py`: `limiter.reset()` before each test.

- [ ] **Step 1: Write failing tests** (selection — every function gets at least one):

```python
@pytest.mark.parametrize("raw", ["मुकेश कुमार", "Zoë O'Neil", "தமிழ் செல்வன்"])
def test_clean_name_keeps_non_latin_names(raw):
    assert clean_name(raw) == raw

def test_clean_name_strips_links_emails_and_controls():
    assert clean_name("Bob‮ visit https://evil.example now") == "Bob visit now"
    assert clean_name("call me a@b.com") == "call me"
    assert clean_name("www.evil.xyz") == ""
    assert greeting_name(clean_name("http://x.io")) == "there"

def test_clean_name_truncates_by_code_points():
    assert clean_name("😀" * 100) == "😀" * 80

def test_mask_email():
    assert mask_email("jayu@gmail.com") == "ja***@gmail.com"
    assert mask_email("ab@x.in") == "a***@x.in"

def test_sign_value_roundtrip_tamper_and_expiry():
    t = sign_value("a@b.com|announcements", secret="s", salt="unsubscribe")
    assert unsign_value(t, secret="s", salt="unsubscribe") == "a@b.com|announcements"
    assert unsign_value(t + "x", secret="s", salt="unsubscribe") is None
    assert unsign_value(t, secret="s", salt="other") is None
    e = sign_value("u1", secret="s", salt="login", expires_at=100)
    assert unsign_value(e, secret="s", salt="login", now=101) is None

@pytest.mark.parametrize("url,ok", [
    ("https://zoom.us/j/1", True), ("https://us02web.zoom.us/j/1", True),
    ("http://zoom.us/j/1", False), ("https://zoom.us.evil.com/", False),
    ("https://user@zoom.us/", False), ("https://1.2.3.4/", False), ("javascript:alert(1)", False)])
def test_is_allowed_url(url, ok):
    assert is_allowed_url(url, ["zoom.us"]) is ok

def test_escape_cell():
    assert [escape_cell(v) for v in ["=1+1", "+9", "-x", "@a", "ok", 5]] == ["'=1+1", "'+9", "'-x", "'@a", "ok", "5"]

def test_rate_limiter_window():
    rl = RateLimiter()
    assert all(rl.hit("k", 2, 10, now=t) for t in (0, 1))
    assert rl.hit("k", 2, 10, now=2) is False
    assert rl.hit("k", 2, 10, now=11) is True

def test_form_guard():
    assert check_form_guard("spam", 0, now_ms=10_000) == "honeypot"
    with pytest.raises(APIError) as e:
        check_form_guard("", 9_000, now_ms=10_000)
    assert e.value.code == "TOO_FAST"
    assert check_form_guard("", 0, now_ms=10_000) == "ok"
```
- [ ] **Step 2: Run** `$DC exec api pytest tests/test_common.py -v` → FAIL (imports).
- [ ] **Step 3: Implement** the modules above.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(backend): text cleaning, signed tokens, link allowlist, CSV escaping, rate limiting"`

### Task 4: Audit log and email tokens

**Files:**
- Create: `backend/src/audit/{__init__,models,service}.py`, `backend/src/tokens/{__init__,models,service}.py`, migration `0002_audit_and_tokens.py`
- Modify: `backend/migrations/env.py`
- Test: `backend/tests/test_audit_tokens.py`

**Interfaces:**
- Produces:
  - `AuditLog` model per spec (`details` JSONB, `ip` text, no `updated_at`).
  - `async def record_audit(db: AsyncSession, *, action: str, staff_user_id: uuid.UUID | None, target_type: str | None = None, target_id: str | None = None, details: dict | None = None, ip: str | None = None) -> None` — adds and flushes; the caller commits.
  - `class TokenPurpose(StrEnum)`: `verify_registration`, `verify_proposal`, `cancel_registration`, `withdraw_proposal`, `staff_invite`, `password_reset`. `EmailToken` model per spec.
  - `async def issue_token(db, *, purpose: TokenPurpose, target_id: uuid.UUID, email: str, expires_at: datetime) -> str` — returns the raw token; stores only the hash.
  - `async def use_token(db, raw: str, *, purposes: set[TokenPurpose], consume: bool = True) -> tuple[EmailToken, bool]` — returns `(token, first_use)`; raises `APIError(400, "TOKEN_INVALID", "This link isn't valid.")` for unknown hash or wrong purpose, `APIError(410, "TOKEN_EXPIRED", "This link has expired. Please submit the form again.")` when expired and unused. With `consume=False` it validates without marking used.
  - `async def invalidate_tokens(db, *, target_id: uuid.UUID, purpose: TokenPurpose) -> None` — marks every unused token for that target/purpose used.

- [ ] **Step 1: Write failing tests**

```python
async def test_issue_and_use_token_once(db_session):
    raw = await issue_token(db_session, purpose=TokenPurpose.verify_proposal, target_id=uuid4(), email="a@b.com", expires_at=in_hours(1))
    tok, first = await use_token(db_session, raw, purposes={TokenPurpose.verify_proposal})
    assert first is True
    tok2, first2 = await use_token(db_session, raw, purposes={TokenPurpose.verify_proposal})
    assert first2 is False and tok2.id == tok.id

async def test_token_stored_hashed(db_session):
    raw = await issue_token(...)
    assert (await db_session.scalar(select(EmailToken.token_hash))) == hash_token(raw) != raw

async def test_wrong_purpose_expired_and_unknown(db_session): ...  # codes TOKEN_INVALID, TOKEN_EXPIRED, TOKEN_INVALID

async def test_peek_does_not_consume(db_session): ...  # consume=False twice → first_use True both times

async def test_invalidate_tokens(db_session): ...  # after invalidate, use_token returns first_use False

async def test_record_audit(db_session):
    await record_audit(db_session, action="login.failed", staff_user_id=None, details={"reason": "bad_password"}, ip="1.2.3.4")
    row = await db_session.scalar(select(AuditLog))
    assert row.action == "login.failed" and row.details == {"reason": "bad_password"}
```
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** models, services, migration (autogenerate, then review).
- [ ] **Step 4: Run** `$DC exec api pytest tests/test_audit_tokens.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(backend): audit log and single-use email tokens"`

### Task 5: Email core (sender, templates, preferences, log)

**Files:**
- Create: `backend/src/email/{__init__,models,sender,templates,service,bulk,resend}.py`, `backend/src/email/templates/_base.html`, `_base.txt`, `staff_invite.*`, `password_reset.*`, migration `0003_email.py`
- Test: `backend/tests/test_email_core.py`

**Interfaces:**
- Produces:
  - Models `EmailPreference`, `EmailLog` per spec, enums `SuppressedReason`, `ChangedVia`, `EmailStatus` (`queued`, `sent`, `failed`, `skipped_preference`, `skipped_suppressed`). `EmailLog.related_id` is text.
  - `@dataclass Attachment(filename: str, content: bytes, mime_type: str)`; `@dataclass OutgoingEmail(to: str, subject: str, text: str, html: str, headers: dict[str, str], attachments: list[Attachment])`.
  - `class EmailSender(Protocol): async def deliver(self, msg: OutgoingEmail) -> str` (provider message id). `SmtpEmailSender` (stdlib `smtplib` via `asyncio.to_thread`; From/Reply-To from settings; multipart alternative + attachments). `MemoryEmailSender` with `outbox: list[OutgoingEmail]`, `fail_next: bool`. `get_email_sender() -> EmailSender` (singleton per `settings.email_backend`; tests override to a fresh `MemoryEmailSender` via fixture `outbox`).
  - `TEMPLATES: dict[str, Literal["required", "optional"]]` — the registry; this task registers `staff_invite`, `password_reset` (required). Later tasks add theirs. `STAFF_TEMPLATES = {"staff_invite", "password_reset"}` ignore suppression.
  - `render(template: str, context: dict) -> tuple[str, str, str]` — `(subject, text, html)`; Jinja2 `Environment(autoescape=select_autoescape(["html"]), undefined=StrictUndefined)`; subject is single-line (newlines stripped).
  - `async def send_email(db, sender: EmailSender, *, to: str, template: str, context: dict, related_type: str | None = None, related_id: str | None = None, attachments: Sequence[Attachment] = (), log_row: EmailLog | None = None, bypass_preferences: bool = False) -> EmailLog` — normalizes `to`; checks `email_preferences` (suppressed → `skipped_suppressed` unless staff template; optional template and not opted in → `skipped_preference`, unless `bypass_preferences`); for optional templates adds `unsubscribe_url` to context and the two `List-Unsubscribe*` headers; delivers; writes/updates the log row (`sent` + `provider_message_id`, or `failed` + `error[:500]`); commits. Never raises on delivery failure.
  - `unsubscribe_token(email: str) -> str` = `sign_value(f"{email}|announcements", secret=settings.unsubscribe_secret, salt="unsubscribe")`.
  - `async def set_preference(db, email: str, *, via: ChangedVia, opt_in: bool | None = None, suppressed: bool | None = None, reason: SuppressedReason | None = None) -> EmailPreference` — upsert, sets `changed_at`.
  - `async def deliver_batches(items: Sequence[T], send_one: Callable[[T], Awaitable[None]]) -> None` — chunks of `announcements.batch_size`, `asyncio.sleep(batch_pause_seconds)` between chunks.
  - Resend registry: `register_resender(template: str, related_type: str, permission: str, fn: Callable[[AsyncSession, EmailSender, str], Awaitable[EmailLog]]) -> None`; `get_resender(template: str) -> Resender | None`.
- Template context rule: links are passed as full URLs built by the caller from `settings.site_base_url`; templates never build URLs from other fields.

- [ ] **Step 1: Write failing tests**

```python
async def test_required_email_sent_and_logged(db_session, outbox):
    log = await send_email(db_session, outbox, to=" A@B.com ", template="password_reset", context={"link": "http://localhost:5173/dashboard/reset-password?t=x"})
    assert log.status == EmailStatus.sent and log.email == "a@b.com"
    assert outbox.outbox[0].to == "a@b.com" and "reset-password?t=x" in outbox.outbox[0].text

async def test_suppressed_address_skipped(db_session, outbox): ...   # set_preference(suppressed=True) then send a non-staff required template → skipped_suppressed, outbox empty

async def test_staff_template_ignores_suppression(db_session, outbox): ...

async def test_optional_template_needs_opt_in_and_gets_headers(db_session, outbox):
    TEMPLATES["_test_optional"] = "optional"  # fixture template files in tests/fixtures/templates
    log = await send_email(db_session, outbox, to="x@y.com", template="_test_optional", context={})
    assert log.status == EmailStatus.skipped_preference
    await set_preference(db_session, "x@y.com", via=ChangedVia.form, opt_in=True)
    await send_email(db_session, outbox, to="x@y.com", template="_test_optional", context={})
    h = outbox.outbox[-1].headers
    assert h["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert h["List-Unsubscribe"].startswith("<http://localhost:5173/api/v1/public/unsubscribe/one-click?t=")
    assert "/unsubscribe?t=" in outbox.outbox[-1].text

async def test_delivery_failure_logged_not_raised(db_session, outbox):
    outbox.fail_next = True
    log = await send_email(db_session, outbox, to="a@b.com", template="password_reset", context={"link": "x"})
    assert log.status == EmailStatus.failed and log.error

def test_html_is_autoescaped():
    _, _, html = render("_test_echo", {"value": "<script>"})
    assert "<script>" not in html and "&lt;script&gt;" in html

async def test_deliver_batches_chunks(monkeypatch): ...  # 5 items, batch 2 → sleep called twice
```
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the module, `_base` layouts (plain, accessible HTML; footer slot used only by optional templates), the two staff templates (link only), migration.
- [ ] **Step 4: Run** `$DC exec api pytest tests/test_email_core.py -v` → PASS. Manual: in a Python shell in the container, send `password_reset` through `SmtpEmailSender` → appears in Mailpit.
- [ ] **Step 5: Commit** `git commit -m "feat(backend): email sender, templates, preferences and email log"`

## Phase B — Staff authentication

### Task 6: Staff users, sessions, permissions, CSRF

**Files:**
- Create: `backend/src/auth/{__init__,models,permissions,passwords,totp,sessions,dependencies,router}.py`, migration `0004_staff.py`, `backend/tests/factories.py`
- Modify: `backend/src/main.py` (include auth router), `backend/tests/conftest.py` (staff fixtures)
- Test: `backend/tests/test_auth_core.py`, `backend/tests/test_route_permissions.py`

**Interfaces:**
- Produces:
  - `class Role(StrEnum)`: `moderator`, `admin`. `StaffUser`, `StaffSession` (`id_hash` PK, `public_id` uuid unique) per spec.
  - `PERMISSIONS: dict[Role, frozenset[str]]` — exactly the spec table; `has_permission(role: Role, perm: str) -> bool`.
  - `hash_password(pw: str) -> str` / `verify_password(pw: str, hashed: str) -> bool` (argon2-cffi); `validate_password(pw: str) -> None` raises `APIError(422, "WEAK_PASSWORD", ...)` when shorter than `auth.min_password_length`.
  - `new_totp_secret() -> str`, `encrypt_secret(s: str) -> str`, `decrypt_secret(s: str) -> str` (Fernet, `settings.totp_encryption_key`), `verify_totp(secret: str, code: str) -> bool` (`valid_window=1`), `provisioning_uri(secret: str, email: str) -> str` (issuer `CppIndia`), `qr_svg(uri: str) -> str` (segno).
  - `async def create_session(db, user: StaffUser, *, ip: str, user_agent: str) -> tuple[str, str]` → `(raw_cookie_value, csrf_token)`; `async def load_session(db, raw: str) -> StaffSession | None` (not revoked, not expired, user active; slides `expires_at`); `async def revoke_all_sessions(db, user_id: uuid.UUID) -> None`; `set_session_cookie(response: Response, raw: str) -> None`; `clear_session_cookie(response: Response) -> None`.
  - `@dataclass CurrentStaff(id: uuid.UUID, email: str, name: str, role: Role, permissions: frozenset[str], session_id_hash: str)`.
  - `async def get_current_staff(request: Request, db = Depends(get_db)) -> CurrentStaff` — 401 `UNAUTHENTICATED` without a valid session; for non-GET/HEAD, 403 `CSRF_FAILED` unless `X-CSRF-Token` matches (`hmac.compare_digest`).
  - `def require_permission(perm: str) -> Callable` — returns a dependency yielding `CurrentStaff`; 403 `FORBIDDEN`. The returned callable has attribute `__permission__ = perm`.
  - Routes: `GET /api/v1/auth/me` → `{id, email, name, role, permissions: [..], csrf_token}`; `POST /auth/logout` (revokes current session, clears cookie); `GET /auth/sessions` → `[{public_id, ip, user_agent, created_at, expires_at, current: bool}]`; `DELETE /auth/sessions/{public_id}` (own sessions only).
  - Test helpers: `async def make_staff(db, role: Role, *, email: str | None = None, password: str = "correct horse battery", totp: bool = True, active: bool = True) -> tuple[StaffUser, str | None]` (returns TOTP secret); fixture `staff_client(role)` → an `AsyncClient` with cookie set and `X-CSRF-Token` default header.
  - Route-coverage helper `admin_routes_without_permission(app) -> list[str]` walks `route.dependant` recursively for any call with `__permission__`.

- [ ] **Step 1: Write failing tests**

```python
async def test_me_requires_session(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401

async def test_me_returns_role_permissions_and_csrf(staff_client):
    c = await staff_client(Role.moderator)
    body = (await c.get("/api/v1/auth/me")).json()
    assert body["role"] == "moderator" and "proposal.view" in body["permissions"]
    assert "staff.manage" not in body["permissions"] and body["csrf_token"]

async def test_post_without_csrf_rejected(staff_client):
    c = await staff_client(Role.admin)
    r = await c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "wrong"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"

async def test_logout_revokes(staff_client): ...           # after logout, /me → 401
async def test_deactivated_user_session_dead(...): ...     # set is_active False → /me 401
async def test_cookie_flags(...): ...                      # Set-Cookie has HttpOnly, SameSite=lax, Path=/api; no Secure in test env

def test_permission_table_matches_spec():
    assert PERMISSIONS[Role.moderator] == {"proposal.view", "proposal.note", "registration.view"}
    assert PERMISSIONS[Role.admin] >= PERMISSIONS[Role.moderator] | {"proposal.decide", "proposal.notify", "proposal.view_contact", "event.manage", "cfp.manage", "registration.export", "announcement.send", "staff.manage", "audit.view"}

def test_every_admin_route_declares_a_permission():
    assert admin_routes_without_permission(app) == []

def test_totp_secret_encrypted_roundtrip(): ...
```
`test_route_permissions.py` holds the coverage test and a parametrized **permission matrix** `MATRIX: list[tuple[method, path, expected_for_moderator]]` that every later task appends to; for each row: no session → 401, moderator → expected, admin → not 401/403.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `$DC exec api pytest tests/test_auth_core.py tests/test_route_permissions.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(auth): staff users, server-side sessions, CSRF and permissions"`

### Task 7: Login with TOTP, invite, password reset, `create-admin`

**Files:**
- Modify: `backend/src/auth/router.py`
- Create: `backend/src/cli.py`, templates already exist (Task 5)
- Test: `backend/tests/test_auth_flows.py`, `backend/tests/test_cli.py`

**Interfaces:**
- Consumes: Task 3 `sign_value/unsign_value`, `rate_limit`; Task 4 tokens + `record_audit`; Task 5 `send_email`; Task 6 sessions/passwords/totp.
- Produces:
  - `POST /auth/login {email, password}` (rate rule `login_per_ip`) → 200 `{"step": "totp", "login_token": str}` where `login_token = sign_value(str(user.id), secret=session_secret, salt="login-totp", expires_at=now+login_challenge_seconds)`. Unknown email, wrong password, inactive → 401 `INVALID_CREDENTIALS` "Email or password is incorrect." (same body). Locked → 429 `ACCOUNT_LOCKED`. No TOTP enrolled → 403 `TOTP_NOT_ENROLLED` "Finish setting up your account from the invite email."
  - `POST /auth/totp {login_token, code}` (rate rule `login_per_ip`) → creates session, sets cookie, 200 `{csrf_token, user: {..same as /me..}}`. Bad code → 401 `INVALID_CODE`, counts as a failed login.
  - Failures increment `failed_logins`; reaching `max_failed_logins` sets `locked_until = now + lockout_minutes`; success resets and sets `last_login_at`. Audit `login.success` / `login.failed` with `details.reason` ∈ `unknown_email|bad_password|bad_totp|locked|inactive|not_enrolled`, committed before raising.
  - `POST /auth/invite/start {token}` (rate `token_endpoints`) → `use_token(consume=False, purposes={staff_invite})`; generates and stores an encrypted TOTP secret if none pending; → `{email, name, totp_uri, totp_qr_svg}`.
  - `POST /auth/invite/accept {token, password, code}` → validates password and TOTP, sets `password_hash`, `totp_enabled=True`, consumes token, audit `staff.invite_accepted`. → 204.
  - `POST /auth/password-reset/request {email}` (rate `token_endpoints`) → always 202 `{"status": "check_email"}`; for an active enrolled user, invalidates older reset tokens, issues a 1h token, sends `password_reset` with `{site}/dashboard/reset-password?t=`.
  - `POST /auth/password-reset/confirm {token, password}` → sets hash, `revoke_all_sessions`, audit `staff.password_reset`, 204.
  - `async def invite_staff(db, sender, *, email: str, name: str, role: Role, invited_by: uuid.UUID | None) -> str` (returns the invite URL `{site}/dashboard/accept-invite?t=`; creates the user with no password; sends `staff_invite`) — used by CLI and Task 8.
  - CLI `python -m src.cli create-admin --email E --name N` → calls `invite_staff(role=admin)`, prints the invite URL; exits 1 with a message if the email already exists.

- [ ] **Step 1: Write failing tests**

```python
async def test_full_login(client, db_session):
    user, secret = await make_staff(db_session, Role.admin, email="a@x.in")
    r = await client.post("/api/v1/auth/login", json={"email": "A@x.in ", "password": "correct horse battery"})
    tok = r.json()["login_token"]
    r = await client.post("/api/v1/auth/totp", json={"login_token": tok, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200 and "cppindia_session" in r.headers["set-cookie"]

async def test_unknown_email_and_bad_password_look_identical(client, db_session): ...
async def test_lockout_after_five_failures(client, db_session): ...   # 6th attempt with right password → 429 ACCOUNT_LOCKED
async def test_login_token_expires(client, db_session, freezer): ...
async def test_every_attempt_audited(client, db_session): ...         # 1 failed + 1 success → 2 audit rows with reasons
async def test_invite_start_does_not_consume_and_accept_enables(client, db_session, outbox): ...
async def test_invite_accept_rejects_bad_code_and_weak_password(client, db_session): ...
async def test_reset_request_same_response_for_unknown_email(client, db_session, outbox):
    r1 = await client.post("/api/v1/auth/password-reset/request", json={"email": "nobody@x.in"})
    r2 = await client.post("/api/v1/auth/password-reset/request", json={"email": "a@x.in"})
    assert r1.status_code == r2.status_code == 202 and r1.json() == r2.json()
    assert len(outbox.outbox) == 1
async def test_reset_confirm_revokes_sessions(...): ...

def test_cli_create_admin_prints_invite(capsys, ...): ...
```
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `$DC exec api pytest tests/test_auth_flows.py tests/test_cli.py -v` → PASS. Manual: `$DC exec api python -m src.cli create-admin --email you@example.com --name You` → invite email visible in Mailpit.
- [ ] **Step 5: Commit** `git commit -m "feat(auth): password + TOTP login, lockout, invites, password reset, create-admin CLI"`

### Task 8: Admin staff management, audit view, email admin endpoints

**Files:**
- Create: `backend/src/auth/staff_router.py`, `backend/src/audit/router.py`, `backend/src/email/router_admin.py`
- Modify: `backend/src/main.py`, `backend/tests/test_route_permissions.py` (matrix rows)
- Test: `backend/tests/test_staff_admin.py`, `backend/tests/test_email_admin.py`

**Interfaces:**
- Consumes: `invite_staff` (Task 7), `require_permission`, `revoke_all_sessions` (Task 6), resend registry (Task 5).
- Produces (all under `/api/v1/admin`):
  - `GET /staff` [`staff.manage`] → `[{id, email, name, role, is_active, totp_enabled, last_login_at}]`.
  - `POST /staff {email, name, role}` [`staff.manage`] → 201; 409 `STAFF_EXISTS`. Audit `staff.invite`.
  - `PATCH /staff/{id} {role?, is_active?}` [`staff.manage`] → self → 409 `CANNOT_MODIFY_SELF`; would leave zero active admins → 409 `LAST_ADMIN`; deactivation revokes sessions. Audit `staff.role_change` / `staff.deactivate` / `staff.reactivate`.
  - `POST /staff/{id}/reset-2fa` [`staff.manage`] → self → 409; clears `totp_secret`, `totp_enabled=False`, `password_hash=None`, revokes sessions, re-sends invite. Audit `staff.reset_2fa`.
  - `GET /audit?action=&before=&limit=50` [`audit.view`] → newest first, keyset pagination on `created_at`.
  - `GET /email-stats` [`audit.view`] → `{subscribed, unsubscribed, suppressed}` (unsubscribed = has a row with `announcements_opt_in=false` and not suppressed).
  - `POST /email-preferences/suppress {email}` [`announcement.send`] → `set_preference(suppressed=True, reason=manual, via=admin)`, audit `email.suppress`.
  - `GET /email-log?related_type=&related_id=` [`proposal.view` or `registration.view` depending on `related_type`; implement as a dependency that checks the matching permission] → `[{id, template, status, error, created_at}]` (no email body).
  - `POST /email-log/{id}/resend` → looks up resender by template; checks the resender's permission on the current staff (403 otherwise); 409 `NOT_RESENDABLE` if none registered or the log row isn't `failed`. Audit `email.resend`.

- [ ] **Step 1: Write failing tests**

```python
async def test_moderator_cannot_list_staff(staff_client): ...           # 403
async def test_admin_invites_staff_and_email_sent(...): ...
async def test_cannot_demote_or_deactivate_self(...): ...               # 409 CANNOT_MODIFY_SELF
async def test_last_admin_protected(...): ...                           # admins A and B: A deactivates B → ok; reactivate B; B demotes A → ok; now A (moderator) can't act and B is the only admin; a direct service call demoting B → 409 LAST_ADMIN
async def test_deactivate_revokes_sessions(...): ...
async def test_reset_2fa_requires_reenrolment(...): ...                 # login → 403 TOTP_NOT_ENROLLED
async def test_audit_list_paginates(...): ...
async def test_email_stats_counts(...): ...
async def test_manual_suppress_blocks_sends(...): ...
async def test_resend_only_failed_rows_with_registered_resender(...): ...
```
Add every new route to `MATRIX`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4: Run** `$DC exec api pytest -v` → all PASS (including route coverage).
- [ ] **Step 5: Commit** `git commit -m "feat(admin): staff management, audit log view and email admin endpoints"`

### Task 9: Unsubscribe endpoints

**Files:**
- Create: `backend/src/email/router_public.py`
- Test: `backend/tests/test_unsubscribe.py`

**Interfaces:**
- Consumes: `unsubscribe_token`, `set_preference`, `mask_email`, `rate_limit("token_endpoints")`.
- Produces (under `/api/v1/public`):
  - `GET /unsubscribe?t=` → `{masked_email, subscribed: bool}`; bad token → 400 `TOKEN_INVALID`. Never changes anything.
  - `POST /unsubscribe {token}` → `set_preference(opt_in=False, via=unsubscribe_link)` → `{"status": "unsubscribed"}`.
  - `POST /unsubscribe/one-click?t=` → accepts any body/content type (reads and ignores it), `set_preference(opt_in=False, via=one_click)`, returns 200 with empty body. Bad token → 400.
  - Address with no preferences row → row created with `announcements_opt_in=False`.

- [ ] **Step 1: Write failing tests**

```python
async def test_get_shows_masked_and_changes_nothing(client, db_session): ...

async def test_one_click_accepts_form_encoded_body(client, db_session):
    await set_preference(db_session, "jayu@gmail.com", via=ChangedVia.form, opt_in=True)
    t = unsubscribe_token("jayu@gmail.com")
    r = await client.post(f"/api/v1/public/unsubscribe/one-click?t={t}",
                          content="List-Unsubscribe=One-Click",
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 200 and r.content == b""
    pref = await get_pref(db_session, "jayu@gmail.com")
    assert pref.announcements_opt_in is False and pref.changed_via == ChangedVia.one_click

async def test_unsubscribe_twice_is_harmless(client, db_session): ...
async def test_unknown_address_gets_row_opted_out(client, db_session): ...
async def test_tampered_token_400(client): ...
async def test_unsubscribed_address_skipped_by_send_email(db_session, outbox): ...
```
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_unsubscribe.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(email): unsubscribe page endpoints and one-click unsubscribe"`

## Phase C — Call for Speakers

### Task 10: CFP models and public submission, verify, withdraw

**Files:**
- Create: `backend/src/cfp/{__init__,models,schemas,service,router_public,topics}.py`, `backend/src/public/{__init__,verify}.py`, templates `verify_proposal.*`, `proposal_received.*`, migration `0005_cfp.py`
- Test: `backend/tests/test_cfp_public.py`

**Interfaces:**
- Produces:
  - Models `CfpCall`, `Proposal` (+ `announcements_opt_in_requested`), `ProposalNote`; enums `ProposalFormat`, `ProposalLevel`, `ProposalStatus` (values from spec).
  - `TOPICS: tuple[str, ...]` — exactly the 12 strings in `CallForSpeakersView.vue` (`'Modern C++ (C++20/23)'` … `'Memory Management'`).
  - `cfp_is_open(call: CfpCall, now: datetime) -> bool` — enabled, `opens_at` null or ≤ now, `closes_at` null or > now.
  - `class ProposalIn(BaseModel)`: `name` (1–80), `email: EmailStr`, `title` (1–150), `abstract` (1–2000), `format: ProposalFormat`, `level: ProposalLevel`, `bio` (1–1000), `co_speakers: str | None` (≤200), `previous_talks_url: HttpUrl | None` (≤300, http/https only), `topics: list[str]` (subset of `TOPICS`, ≤5), `coc_accepted: Literal[True]`, `recording_consent: bool`, `announcements_opt_in: bool = False`, `website: str = ""`, `form_started_at: int`. Text fields stripped; `name` passed through `clean_name` and must be non-empty after cleaning.
  - `GET /public/cfp` → `[{slug, title, closes_at}]` open calls only.
  - `POST /public/cfp/{slug}/proposals` (rate `form_submit`) → unknown/closed call → 409 `CFP_CLOSED`; `check_form_guard` (honeypot → 202 with no effect); proposals for (call, email) with status ≠ `withdrawn` ≥ `max_per_email` → 409 `PROPOSAL_LIMIT` "You've reached the maximum number of proposals for this call."; otherwise create `pending_verification` row, commit, and — if `check_address_limit(email)` — invalidate older verify tokens for nothing (new row) and send `verify_proposal` with `{cfp_title, link: {site}/verify?t=}` → 202 `{"status": "check_email"}`.
  - Verifier registry in `public/verify.py`: `register_verifier(purpose: TokenPurpose, fn: Callable[[AsyncSession, EmailSender, EmailToken, bool], Awaitable[dict]]) -> None`; `POST /public/verify {token}` (rate `token_endpoints`) → `use_token(purposes=all registered)` → dispatch → returns the verifier's dict.
  - `async def confirm_proposal(db, sender, token, first_use) -> dict` → `{"kind": "proposal", "result": "confirmed"|"already_confirmed"|"closed"}`. On first use: if the call is no longer open → delete row, `closed`; else status `submitted`, apply opt-in via `set_preference(opt_in=True, via=form)` if requested, commit, issue `withdraw_proposal` token (expires `closes_at` or now + `withdraw_default_days`), send `proposal_received` with `{name: greeting_name(...), proposal_title, withdraw_link}`.
  - `POST /public/proposals/withdraw {token}` (rate `token_endpoints`) → `{"result": "withdrawn"|"already_withdrawn"}`; 409 `WITHDRAW_NOT_ALLOWED` if `decision_notified_at` set or the call has closed.
  - Templates registered as required: `verify_proposal`, `proposal_received`.

- [ ] **Step 1: Write failing tests**

```python
async def test_submit_creates_pending_and_sends_verify_without_user_text(client, db_session, outbox, open_cfp):
    payload = proposal_payload(name="Evil https://phish.example", title="Click http://phish.example now")
    r = await client.post(f"/api/v1/public/cfp/{open_cfp.slug}/proposals", json=payload)
    assert r.status_code == 202 and r.json() == {"status": "check_email"}
    mail = outbox.outbox[0]
    for s in ("phish", "Evil", "Click"):
        assert s not in mail.text and s not in mail.html and s not in mail.subject
    assert "/verify?t=" in mail.text

async def test_honeypot_silent(client, db_session, outbox, open_cfp): ...      # 202, no row, no mail
async def test_too_fast_returns_422(client, open_cfp): ...                     # code TOO_FAST
async def test_closed_cfp_409(client, closed_cfp): ...
async def test_proposal_limit_counts_pending(client, db_session, open_cfp): ... # max 3 → 4th is 409 PROPOSAL_LIMIT; withdrawn ones don't count
async def test_address_email_limit(client, outbox, open_cfp): ...              # 4 submits (different titles, limit raised) → only 3 verify mails
async def test_email_normalised(client, db_session, open_cfp): ...             # " A@B.COM " stored as "a@b.com"
async def test_unknown_topic_rejected(client, open_cfp): ...                    # 422

async def test_abstract_limit_counts_code_points(client, open_cfp):
    ok = await client.post(..., json=proposal_payload(abstract="😀" * 2000))
    bad = await client.post(..., json=proposal_payload(abstract="😀" * 2001))
    assert ok.status_code == 202 and bad.status_code == 422

async def test_verify_then_received_mail_and_opt_in(client, db_session, outbox, open_cfp): ...
async def test_verify_twice_already_confirmed(client, ...): ...
async def test_verify_after_cfp_closed(client, ...): ...                        # result "closed", row deleted
async def test_withdraw_and_rules(client, ...): ...                             # withdrawn; after decision_notified_at → 409
```
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_cfp_public.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(cfp): public proposal submission with email verification and withdraw"`

### Task 11: CFP admin — calls, review, decisions, notify

**Files:**
- Create: `backend/src/cfp/router_admin.py`, templates `proposal_accepted.*`, `proposal_rejected.*`
- Modify: `backend/src/main.py`, `backend/tests/test_route_permissions.py`
- Test: `backend/tests/test_cfp_admin.py`

**Interfaces:**
- Produces (under `/api/v1/admin`):
  - `GET /cfp`, `POST /cfp {slug, title, opens_at?, closes_at?, is_enabled, max_per_email}`, `PATCH /cfp/{slug}` [`cfp.manage`]. Slug `^[a-z0-9-]{3,60}$`; `closes_at > opens_at`; `max_per_email` 1–10. Audit `cfp.create`/`cfp.update`.
  - `GET /proposals?cfp=&status=` [`proposal.view`] → excludes `pending_verification`; items `{id, cfp_slug, title, speaker_name, format, level, topics, status, notes_count, created_at, decision_notified_at}` — never `email`.
  - `GET /proposals/{id}` [`proposal.view`] → all fields + `notes: [{author_name, body, created_at}]`; includes `email` only when the caller has `proposal.view_contact`.
  - `POST /proposals/{id}/notes {body}` [`proposal.note`] (1–2000).
  - `PATCH /proposals/{id} {status}` [`proposal.decide`] — `status` ∈ `submitted|accepted|rejected|maybe`; 409 `DECISION_ALREADY_SENT` once `decision_notified_at` is set; 409 `NOT_DECIDABLE` for `pending_verification`/`withdrawn`. Sends nothing. Audit `proposal.decide` with `{from, to}`.
  - `POST /proposals/notify {ids: list[uuid]}` [`proposal.notify`] → for each id with status `accepted`/`rejected` and no `decision_notified_at`: set it, commit, send `proposal_accepted`/`proposal_rejected` with `{name, proposal_title}`. Returns `{"sent": [ids], "skipped": [ids]}`. One audit row `proposal.notify` with both lists.
  - Resenders registered (permission `proposal.notify`, related_type `proposal`): `proposal_received` (issues a fresh withdraw token), `proposal_accepted`, `proposal_rejected`.

- [ ] **Step 1: Write failing tests**

```python
async def test_moderator_list_hides_email_and_pending(...): ...
async def test_detail_email_only_for_admin(...): ...
async def test_moderator_can_note_but_not_decide(...): ...               # notes 201; PATCH 403
async def test_decide_sends_nothing(...): ...                            # outbox empty
async def test_notify_sends_once_and_skips_maybe(...): ...               # second notify → all skipped
async def test_decision_locked_after_notify(...): ...                    # PATCH → 409 DECISION_ALREADY_SENT
async def test_cfp_call_validation(...): ...
async def test_resend_failed_decision_mail(...): ...                     # fail_next then /email-log/{id}/resend → sent
```
Add rows to `MATRIX`.
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_cfp_admin.py tests/test_route_permissions.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(cfp): admin review, notes, decisions and decision emails"`

## Phase D — Event registration

### Task 12: Events and public registration

**Files:**
- Create: `backend/src/events/{__init__,models,schemas,service}.py`, `backend/src/registrations/{__init__,models,schemas,service,router_public,ics}.py`, templates `verify_registration.*`, `already_registered.*`, `registration_confirmed.*`, migration `0006_events_registrations.py`
- Test: `backend/tests/test_registration_public.py`, `backend/tests/test_registration_concurrency.py`, `backend/tests/test_ics.py`

**Interfaces:**
- Produces:
  - `Event` model (text PK, plus `archived_confirmed_count`), `Registration` model (+ `announcements_opt_in_requested`), enums `ExperienceLevel`, `RegistrationStatus`. Partial unique index `uq_registration_event_email` on `(event_id, email) WHERE status <> 'cancelled'`.
  - `registration_status(event: Event, now: datetime, confirmed_count: int) -> Literal["open","closed","full","not_started"]` — disabled → `closed`; `opens_at` > now → `not_started`; now ≥ (`registration_closes_at` or `starts_at`) → `closed`; capacity reached → `full`; else `open`.
  - `async def confirmed_count(db, event_id: str) -> int`.
  - `GET /public/events/{id}/registration` → `{status, title, starts_at, ends_at, location_text}`; 404 `EVENT_NOT_FOUND`.
  - `class RegistrationIn(BaseModel)`: `name` (1–80, `clean_name`, non-empty), `email: EmailStr`, `organisation` (≤120), `experience_level: ExperienceLevel | None`, `heard_from` (≤120), `coc_accepted: Literal[True]`, `recording_consent: bool`, `announcements_opt_in: bool = False`, `website: str = ""`, `form_started_at: int`.
  - `POST /public/events/{id}/registrations` (rate `form_submit`) → status ≠ `open` → 409 `REGISTRATION_NOT_OPEN` with `message` per status ("Registration has closed." / "This event is full." / "Registration hasn't opened yet."); honeypot → silent 202; otherwise:
    - existing `confirmed` → send `already_registered` `{event_title, starts_at_ist, cancel_link}` (new cancel token);
    - existing `pending_verification` → update its fields, invalidate old verify tokens, send a new `verify_registration`;
    - none → create pending, send `verify_registration` `{event_title, link}`.
    All mail gated by `check_address_limit`. Always 202 `{"status": "check_email"}`.
  - `async def confirm_registration(db, sender, token, first_use) -> dict` → `{"kind": "registration", "result": "confirmed"|"already_confirmed"|"full"|"closed"}`. First use: `SELECT ... FROM events WHERE id = :id FOR UPDATE`; recompute status with the live confirmed count; `closed`/`full` → delete row; else confirm, apply opt-in, commit, issue `cancel_registration` token (expires `ends_at`), send `registration_confirmed` `{name, event_title, starts_at_ist, location_text, cancel_link}` with `.ics` attachment. Registered as verifier for `verify_registration`.
  - `POST /public/registrations/cancel {token}` (rate `token_endpoints`) → `{"result": "cancelled"|"already_cancelled"}`; after `ends_at` → 409 `EVENT_ENDED`.
  - `build_ics(event: Event, uid: str) -> bytes` — `VCALENDAR` / `VEVENT` with `UID`, `DTSTAMP`, `DTSTART`/`DTEND` in UTC (`YYYYMMDDTHHMMSSZ`), `SUMMARY` (title, escaped `\\ ; ,` and newlines), `LOCATION` (location_text); CRLF line endings; lines folded at 75 octets. No URL field.
  - `format_ist(dt: datetime) -> str` → e.g. `"Thu, 14 Jan 2027, 7:00 PM IST"` (in `events/service.py`, shared by templates).
  - Templates registered as required: `verify_registration`, `already_registered`, `registration_confirmed`.

- [ ] **Step 1: Write failing tests**

```python
def test_registration_status_matrix(): ...  # each branch incl. closes_at defaulting to starts_at

async def test_submit_then_verify_confirms_with_ics(client, db_session, outbox, open_event):
    await client.post(f"/api/v1/public/events/{open_event.id}/registrations", json=reg_payload())
    token = link_token(outbox.outbox[0].text)
    r = await client.post("/api/v1/public/verify", json={"token": token})
    assert r.json() == {"kind": "registration", "result": "confirmed"}
    mail = outbox.outbox[1]
    assert mail.attachments[0].filename.endswith(".ics") and "7:00 PM IST" in mail.text

async def test_verify_email_has_no_user_text(...): ...
async def test_already_confirmed_gets_already_registered_mail_same_response(...): ...
async def test_pending_resubmit_reissues_and_old_link_dead(...):
    # submit twice while pending → two verify mails; the first link → 400 TOKEN_INVALID; the second → "confirmed"
async def test_too_fast_422_not_silent(client, open_event):
    p = reg_payload(form_started_at=now_ms() - 1000)
    r = await client.post(f"/api/v1/public/events/{open_event.id}/registrations", json=p)
    assert r.status_code == 422 and r.json()["error"]["code"] == "TOO_FAST"
async def test_not_open_statuses_409(...): ...
async def test_cancel_then_register_again(...): ...
async def test_event_closed_between_submit_and_verify(...): ...       # result "closed"
async def test_opt_in_applied_only_on_verify(...): ...

# test_registration_concurrency.py — uses real_sessionmaker (two separate sessions)
async def test_last_seat_two_confirms(real_sessionmaker, outbox):
    # event capacity 1, two pending registrations with tokens t1, t2
    results = await asyncio.gather(confirm_in_own_session(t1), confirm_in_own_session(t2))
    assert sorted(r["result"] for r in results) == ["confirmed", "full"]

def test_ics_escaping_and_utc(): ...   # title "A, B; C" → "A\\, B\\; C"; DTSTART:20270114T133000Z
```
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_registration_public.py tests/test_registration_concurrency.py tests/test_ics.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(registrations): public event registration with verification, capacity lock and .ics"`

> Note for the implementer: in `test_pending_resubmit_reissues_and_old_link_dead`, `invalidate_tokens` marks the old token used, so `use_token` returns `first_use=False`; `confirm_registration` must then report `already_confirmed` **only if** the row really is confirmed, otherwise raise `APIError(400, "TOKEN_INVALID", ...)`. Apply the same rule in `confirm_proposal`.

### Task 13: Event admin — settings, registrations, CSV, reminder, change notices

**Files:**
- Create: `backend/src/events/router_admin.py`, templates `event_reminder.*`, `event_updated.*`, `event_cancelled.*`
- Modify: `backend/src/main.py`, `backend/tests/test_route_permissions.py`
- Test: `backend/tests/test_events_admin.py`

**Interfaces:**
- Produces (under `/api/v1/admin`):
  - `GET /events` [`registration.view`] → `[{id, title, starts_at, registration_enabled, capacity, counts: {confirmed, pending, cancelled}, is_past}]`, newest first.
  - `PUT /events/{id}` [`event.manage`] body `{title (1–150), starts_at, ends_at, registration_opens_at?, registration_closes_at?, registration_enabled, capacity? (≥1), join_url?, location_text (1–120)}`; id `^[a-z0-9-]{3,100}$`; `ends_at > starts_at`; `join_url` must pass `is_allowed_url` (422 `fields.join_url`). → `{event, time_changed: bool, confirmed_count}` (`time_changed` when an existing event's `starts_at`/`ends_at` changed). Audit `event.upsert`.
  - `GET /events/{id}/registrations` [`registration.view`] → `[{name, organisation, experience_level, status, created_at}]` — no email.
  - `GET /events/{id}/registrations.csv` [`registration.export`] → `text/csv`, `Content-Disposition: attachment; filename="{id}-registrations.csv"`, header `name,email,organisation,experience_level,heard_from,status,registered_at`, confirmed + cancelled rows, every cell through `escape_cell`; no opt-in column. Audit `registration.export` with row count.
  - `POST /events/{id}/reminder {expected_recipients}` [`event.manage`] and `POST /events/{id}/notify-change {kind: "updated"|"cancelled", expected_recipients}` [`event.manage`] → 409 `RECIPIENTS_CHANGED` when `expected_recipients` ≠ live confirmed count; otherwise schedule a `BackgroundTasks` job that opens its own session and uses `deliver_batches` to send `event_reminder` `{name, event_title, starts_at_ist, join_url?, cancel_link}` / `event_updated` `{name, event_title, starts_at_ist, location_text, cancel_link}` / `event_cancelled` `{name, event_title}` to each confirmed registration; returns 202 `{"recipients": n}`. Audit `event.reminder` / `event.notify_change`.
  - Resenders (permission `event.manage`, related_type `registration`): `registration_confirmed`, `event_reminder`.

- [ ] **Step 1: Write failing tests**

```python
async def test_moderator_sees_names_not_emails(...): ...
async def test_csv_escapes_formulas_and_is_audited(...):
    # registration with organisation "=HYPERLINK(\"x\")" → CSV cell starts with "'="
async def test_join_url_allowlist(...): ...                  # https://evil.example → 422; https://zoom.us/j/1 → 200
async def test_time_changed_flag(...): ...
async def test_reminder_requires_matching_count(...): ...    # stale count → 409 RECIPIENTS_CHANGED
async def test_reminder_sends_to_confirmed_only(...): ...    # pending and cancelled get nothing
async def test_cancelled_notice_template(...): ...
```
Add rows to `MATRIX`.
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_events_admin.py tests/test_route_permissions.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(events): admin event settings, registrant list, CSV export, reminders and change notices"`

## Phase E — Announcements, retention, dev seed

### Task 14: Announcements

**Files:**
- Create: `backend/src/announcements/{__init__,models,schemas,service,router}.py`, template `announcement.*` (optional), migration `0007_announcements.py`
- Modify: `backend/src/main.py` (lifespan: resume), `backend/tests/test_route_permissions.py`
- Test: `backend/tests/test_announcements.py`

**Interfaces:**
- Produces (under `/api/v1/admin`, all [`announcement.send`]):
  - `POST /announcements {subject (1–120), body_text (1–5000)}` → 422 `DISALLOWED_LINKS` with `fields.body_text` listing the URLs when `find_disallowed_links` is non-empty; creates `draft`. `PATCH /announcements/{id}` (draft only, 409 `NOT_DRAFT`). `GET /announcements`, `GET /announcements/{id}` → includes `recipient_count` (live).
  - `POST /announcements/{id}/test` → `send_email(..., to=current_staff.email, template="announcement", bypass_preferences=True)`.
  - `POST /announcements/{id}/send {confirm: "SEND"}` → anything else → 422 `CONFIRMATION_REQUIRED`; not draft → 409 `NOT_DRAFT`; in one transaction: status `sending`, `sent_by`, insert one `queued` `EmailLog` per recipient (`announcements_opt_in = true AND suppressed = false`) with `announcement_id`, `recipient_count`; audit `announcement.send`; commit; schedule `run_announcement(id)`; → 202 `{"recipients": n}`.
  - `async def run_announcement(announcement_id: uuid.UUID) -> None` — own session; loads queued log rows; `deliver_batches` → `send_email(..., log_row=row)` (preferences re-checked at send time, so someone who unsubscribes mid-send is skipped); then status `sent`, `sent_at`.
  - `async def resume_announcements() -> None` — called from the app lifespan (skipped when `environment == "test"`); runs `run_announcement` for each `sending` announcement.
  - Template `announcement` renders subject/body as plain text (body paragraphs split on blank lines, HTML-escaped) plus the unsubscribe footer from Task 5.

- [ ] **Step 1: Write failing tests**

```python
async def test_disallowed_link_rejected(...): ...           # "see https://evil.example" → 422 DISALLOWED_LINKS
async def test_recipients_exclude_opted_out_and_suppressed(...): ...
async def test_send_requires_typed_confirmation(...): ...
async def test_run_sends_and_marks_sent(...): ...            # call run_announcement directly; outbox has n mails each with List-Unsubscribe
async def test_resume_sends_only_queued(...): ...            # 3 queued, 1 already sent → resume sends 2
async def test_unsubscribe_mid_send_skipped(...): ...
async def test_test_send_goes_to_staff_only(...): ...
```
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_announcements.py -v` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(announcements): drafts, test send, confirmed batched send with resume"`

### Task 15: Retention job, `forget` and `seed-dev` CLI

**Files:**
- Create: `backend/src/maintenance/{__init__,retention,scheduler}.py`
- Modify: `backend/src/cli.py`, `backend/src/main.py` (lifespan starts scheduler unless test)
- Test: `backend/tests/test_maintenance.py`

**Interfaces:**
- Produces:
  - `async def purge_pending(db, now: datetime) -> int` — deletes `pending_verification` registrations and proposals older than `retention.pending_hours`, plus their unused tokens.
  - `async def purge_old_registrations(db, now: datetime) -> int` — for events whose `ends_at` is older than `retention.registration_months` and `archived_confirmed_count` is null: store the confirmed count, delete the registrations and their tokens.
  - `async def run_daily(db, now) -> dict` — runs both and records audit `retention.run` with counts. `start_scheduler(app)` runs it at startup and every 24h as an asyncio task; cancelled on shutdown.
  - CLI `forget --email E --yes` — deletes registrations, proposals (+notes), tokens, email_preferences, email_log rows for the normalized email; audit `data.forget` with `details.email_sha256` (never the raw email); prints counts. Without `--yes` prints what would be deleted and exits 1.
  - CLI `seed-dev` — exits 1 unless `environment == "dev"`; idempotent upserts: event `talk-2027-01-14-mahendra-garodi` (title "CppIndia Tech Talk — January 2027", `starts_at 2027-01-14T13:30Z`, `ends_at 2027-01-14T14:30Z`, location "Online", enabled, capacity 100), CFP call `tech-talks` (title "CppIndia Tech Talks", open, rolling, max 3), moderator `moderator@example.com` via `invite_staff` (prints the invite link).

- [ ] **Step 1: Write failing tests**

```python
async def test_purge_pending_only_old(...): ...             # 47h kept, 49h deleted, confirmed untouched
async def test_purge_old_registrations_keeps_count(...): ...
async def test_forget_removes_everything_and_audits_hash(...): ...
def test_seed_dev_refuses_outside_dev(...): ...
async def test_seed_dev_idempotent(...): ...
```
- [ ] **Step 2–4:** Run → FAIL, implement, `$DC exec api pytest tests/test_maintenance.py -v` → PASS. Full suite `$DC exec api pytest -q` → PASS.
- [ ] **Step 5: Commit** `git commit -m "feat(maintenance): data retention job, forget and seed-dev commands"`

## Phase F — Frontend

### Task 16: Frontend foundation — proxy, feature flag, API client, auth store, guard, IST helpers

**Files:**
- Create: `frontend/.env.development`, `frontend/src/config/features.js`, `frontend/src/services/api/client.js`, `frontend/src/services/api/index.js`, `frontend/src/stores/auth.js`, `frontend/src/router/dashboardRoutes.js` (empty array for now), `frontend/src/router/dashboardGuard.js`, `frontend/src/utils/ist.js`
- Modify: `frontend/vite.config.js` (`server.proxy`), `frontend/src/router/index.js` (spread `dashboardRoutes`, `beforeEach` guard)
- Test: `frontend/src/services/api/client.test.js`, `frontend/src/router/dashboardGuard.test.js`, `frontend/src/utils/ist.test.js`, extend `frontend/scripts/spa-routes.test.js`

**Interfaces:**
- Produces:
  - `vite.config.js`: `server.proxy = { '/api': { target: process.env.VITE_API_PROXY_TARGET || 'http://localhost:8000', xfwd: true } }`.
  - `FORMS_BACKEND: boolean` = `import.meta.env.VITE_FORMS_BACKEND === 'true'` (`.env.development` sets it `true`; production builds leave it unset).
  - `class ApiError extends Error { status, code, fields }`. `createApiClient({ baseUrl = '/api/v1', fetchImpl = fetch, getCsrfToken = () => null, onUnauthorized = () => {} })` → `{ get(path, { query }), post(path, body), put(path, body), patch(path, body), del(path), download(path) }`. Always `credentials: 'include'`; JSON body; adds `X-CSRF-Token` on non-GET when a token exists; parses the error envelope into `ApiError`; 401 calls `onUnauthorized()` then throws; network failure → `ApiError` with `status: 0, code: 'NETWORK_ERROR'`; 204/empty → `null`. `download(path)` returns a `Blob` and filename from `Content-Disposition`.
  - `api` singleton in `index.js` wired to `useAuthStore()` lazily (`getCsrfToken`, `onUnauthorized` → `auth.reset()`).
  - Pinia `useAuthStore`: state `{ user: null, csrfToken: null, loaded: false }`; getters `isStaff`, `can(permission)`; actions `loadMe()` (401 → logged out, sets `loaded`), `startLogin(email, password)` → `loginToken`, `completeTotp(loginToken, code)`, `logout()`, `reset()`.
  - `dashboardGuard(to, auth) -> true | { name: 'DashboardLogin', query: { next: to.fullPath } } | { name: 'DashboardHome' }` — routes with `meta.public` (login, accept-invite, reset-password) always pass; otherwise must be staff and hold `meta.permission` if set (lacking it → `DashboardHome`).
  - `istInputToUtcIso(local: string) -> string` (`'2027-01-14T19:00'` → `'2027-01-14T13:30:00.000Z'`, independent of the browser's timezone — IST is a fixed +05:30); `utcIsoToIstInput(iso: string) -> string` (inverse); `formatIst(iso: string) -> string` (`'Thu, 14 Jan 2027, 7:00 PM IST'`).

- [ ] **Step 1: Write failing tests** (`node --test`)

```js
test('adds CSRF header on POST, not GET', async () => {
  const calls = []
  const api = createApiClient({ fetchImpl: fakeFetch(calls, 200, {}), getCsrfToken: () => 'tok' })
  await api.get('/x'); await api.post('/y', { a: 1 })
  assert.equal(calls[0].init.headers['X-CSRF-Token'], undefined)
  assert.equal(calls[1].init.headers['X-CSRF-Token'], 'tok')
  assert.equal(calls[1].init.credentials, 'include')
})
test('parses error envelope', ...)          // 409 {"error":{"code":"PROPOSAL_LIMIT","message":"m"}} → ApiError code/message/status
test('401 calls onUnauthorized', ...)
test('network failure becomes NETWORK_ERROR', ...)

test('guard sends anonymous user to login with next', ...)
test('guard lets public dashboard pages through', ...)
test('guard sends moderator without permission home', ...)

test('IST input converts independent of TZ', () => {
  assert.equal(istInputToUtcIso('2027-01-14T19:00'), '2027-01-14T13:30:00.000Z')
  assert.equal(utcIsoToIstInput('2027-01-14T13:30:00Z'), '2027-01-14T19:00')
})  // run once more with TZ=America/New_York in the npm script to prove independence

test('dashboard routes never become static pages', () => {
  const paths = staticRoutePaths(readFileSync('src/router/index.js', 'utf8'))
  for (const p of ['login', 'totp', 'proposals', 'staff']) assert.ok(!paths.includes(p))
})
```
- [ ] **Step 2: Run** `cd frontend && npm test` → FAIL.
- [ ] **Step 3: Implement.** Add `"test:tz": "TZ=America/New_York node --test src/utils/ist.test.js"` and chain it into `npm test`.
- [ ] **Step 4: Run** `npm test` → PASS; `npm run build` → succeeds; `npm run dev` + `curl localhost:5173/api/v1/health` → `{"status":"ok"}` through the proxy.
- [ ] **Step 5: Commit** `git commit -m "feat(frontend): API client, auth store, dashboard guard, IST helpers and dev proxy"`

### Task 17: Public forms and token pages

**Files:**
- Create: `frontend/src/services/api/public.js`, `frontend/src/utils/formRules.js`, `frontend/src/views/Events/RegisterView.vue`, `frontend/src/views/Tokens/TokenActionView.vue`, `frontend/src/composables/useRegistrationStatus.js`
- Modify: `frontend/src/router/index.js` (children `events/:id/register`, `verify`, `cancel`, `withdraw`, `unsubscribe`), `frontend/src/views/CallForSpeakers/CallForSpeakersView.vue`, `frontend/src/views/Events/EventsView.vue`, `frontend/src/components/sections/home/UpcomingTalkCard.vue`
- Test: `frontend/src/utils/formRules.test.js`

**Interfaces:**
- Consumes: `api`, `FORMS_BACKEND`, `formatIst` (Task 16).
- Produces:
  - `public.js`: `getRegistrationStatus(eventId)`, `submitRegistration(eventId, payload)`, `getOpenCfps()`, `submitProposal(slug, payload)`, `verifyToken(token)`, `cancelRegistration(token)`, `withdrawProposal(token)`, `getUnsubscribe(token)`, `unsubscribe(token)`.
  - `LIMITS` (the Global Constraints numbers) and `charCount(s) = [...s].length`; `validateRegistration(form) -> Record<string,string>` and `validateProposal(form) -> Record<string,string>` (required fields, limits by `charCount`, email shape, `coc_accepted` true, topics ≤ 5, URL starts with `http://` or `https://`). Messages are plain English sentences.
  - `useRegistrationStatus(eventId)` → `{ status, loading }` (`status` null when `FORMS_BACKEND` is false or the API fails).
  - `TokenActionView` props: `action: 'verify'|'cancel'|'withdraw'|'unsubscribe'`. Reads `?t=`; for `unsubscribe` first calls `getUnsubscribe` to show the masked address; shows **one** button (labels: "Confirm", "Cancel my registration", "Withdraw my proposal", "Unsubscribe"); on click POSTs and shows the result text. Result copy: confirmed → "You're confirmed. Check your inbox for the details."; already_confirmed → "Already confirmed."; full → "Sorry, this event is full."; closed → "Registration has closed." (proposal: "This call for speakers has closed."); `TOKEN_EXPIRED` → "This link has expired. Please submit the form again."; `TOKEN_INVALID` → "This link isn't valid."; unsubscribed → "You've been unsubscribed from CppIndia announcements." Never navigates anywhere based on the URL.
  - Every form: hidden honeypot input `website` (off-screen, `tabindex="-1"`, `autocomplete="off"`, `aria-hidden="true"`), `form_started_at` set on mount, submit disabled while sending, field errors from `ApiError.fields` and from the validator, unticked opt-in checkbox "Email me about future CppIndia events", required Code of Conduct checkbox linking to `/code-of-conduct`, recording consent checkbox. `TOO_FAST` shows its message next to the button.
  - Success copy: registration "Check your inbox to confirm your registration."; proposal "Check your inbox to confirm your proposal."
  - Fallbacks: `FORMS_BACKEND` false → CFP keeps today's mailto behaviour untouched; API unreachable (`NETWORK_ERROR`) → "Online registration is temporarily unavailable. Email info@cppindia.co.in" (CFP: same wording with "Online submission"). `RegisterView` on 404 or network error → link to the event's static `registrationUrl` if present, else "Registration isn't available online. Email info@cppindia.co.in".
  - Register buttons (EventsView, UpcomingTalkCard): when `useRegistrationStatus(id).status === 'open'` link to `/events/:id/register`; otherwise current behaviour.
  - Token and register routes set `meta.robots = 'noindex'` (extend `useHead` if it lacks robots support).

- [ ] **Step 1: Write failing tests**

```js
test('limits count code points', () => {
  const base = validProposal()
  assert.deepEqual(validateProposal({ ...base, abstract: '😀'.repeat(2000) }), {})
  assert.ok(validateProposal({ ...base, abstract: '😀'.repeat(2001) }).abstract)
})
test('coc must be accepted', ...)
test('more than 5 topics rejected', ...)
test('non-http previous talks url rejected', ...)
test('registration requires name and valid email', ...)
```
- [ ] **Step 2: Run** `npm test` → FAIL. **Step 3: Implement.**
- [ ] **Step 4: Verify** `npm test` → PASS; `npm run build` (no `VITE_FORMS_BACKEND`) → succeeds; `npm run preview` → the CFP form still opens mailto and event Register buttons behave as today. Manual on dev (stack up, `seed-dev` run): submit both forms → verification mails in Mailpit → confirm → confirmation mails; cancel and withdraw links work; stop the `api` container → forms show the unavailable message.
- [ ] **Step 5: Commit** `git commit -m "feat(frontend): registration and CFP forms on the API, token action pages"`

### Task 18: Dashboard shell and staff auth pages

**Files:**
- Create: `frontend/src/components/dashboard/DashboardLayout.vue`, `frontend/src/services/api/dashboard.js`, `frontend/src/views/Dashboard/{DashboardHomeView,LoginView,AcceptInviteView,ResetPasswordView}.vue`
- Modify: `frontend/src/router/dashboardRoutes.js`

**Interfaces:**
- Consumes: `useAuthStore`, `dashboardGuard`, `api`.
- Produces:
  - Route `/dashboard` (component `DashboardLayout`, lazy, `meta.robots='noindex'`) with children named `DashboardHome` (`''`), `DashboardLogin` (`login`, public), `DashboardAcceptInvite` (`accept-invite`, public), `DashboardResetPassword` (`reset-password`, public; request mode without `?t=`, confirm mode with it). Later tasks add children here.
  - `dashboard.js` grows per task; this task: `inviteStart(token)`, `inviteAccept(token, password, code)`, `resetRequest(email)`, `resetConfirm(token, password)`, `listSessions()`, `revokeSession(publicId)`.
  - `DashboardLayout`: sidebar nav items each with a `permission` and filtered by `auth.can`; shows the user name and role; Logout button; a slot-style `<RouterView>`. Nav items (added as their pages land): Proposals (`proposal.view`), CFP calls (`cfp.manage`), Events (`registration.view`), Announcements (`announcement.send`), Staff (`staff.manage`), Audit log (`audit.view`).
  - Login: step 1 email + password → step 2 6-digit code input (`inputmode="numeric"`, `autocomplete="one-time-code"`); on success go to `?next` if it starts with `/dashboard`, else home. Error codes mapped to their API messages.
  - AcceptInvite: shows the QR as `<img :src="'data:image/svg+xml;utf8,' + encodeURIComponent(svg)" alt="TOTP QR code">` plus the `totp_uri` secret text for manual entry; password (min 12) + confirm + code.
  - DashboardHome: greeting, role, and the active sessions list with "Sign out" per non-current session.

- [ ] **Step 1: Verify the guard wiring with the existing guard tests** — add one test in `dashboardGuard.test.js` that loads `dashboardRoutes` and asserts every non-public child has `meta` and every public one has `meta.public === true`. Run `npm test` → FAIL.
- [ ] **Step 2: Implement** the routes, layout and pages.
- [ ] **Step 3: Verify** `npm test` → PASS; `npm run build` → the dashboard is in its own chunk (check `dist/assets` names include `Dashboard`); the home page's network tab on `npm run preview` loads no dashboard chunk. Manual on dev: run `create-admin`, open the invite link from Mailpit, enrol with an authenticator app, log in, see sessions, log out; password reset flow end to end.
- [ ] **Step 4: Commit** `git commit -m "feat(dashboard): layout, staff login with TOTP, invite enrolment and password reset"`

### Task 19: Dashboard — proposals and CFP calls

**Files:**
- Create: `frontend/src/views/Dashboard/{ProposalsView,ProposalDetailView,CfpCallsView}.vue`, `frontend/src/components/dashboard/EmailHistory.vue`
- Modify: `frontend/src/router/dashboardRoutes.js`, `frontend/src/services/api/dashboard.js`

**Interfaces:**
- Produces:
  - Routes `proposals` (`proposal.view`), `proposals/:id` (`proposal.view`), `cfp` (`cfp.manage`).
  - `dashboard.js`: `listProposals({ cfp, status })`, `getProposal(id)`, `addNote(id, body)`, `decideProposal(id, status)`, `notifyProposals(ids)`, `listCfps()`, `createCfp(data)`, `updateCfp(slug, data)`, `getEmailLog(relatedType, relatedId)`, `resendEmail(logId)`.
  - ProposalsView: filters (CFP, status), table, checkbox selection (admins only, `auth.can('proposal.notify')`), "Send decision emails" → confirm dialog listing how many accepted/rejected will be emailed and that `maybe` are skipped → shows sent/skipped counts.
  - ProposalDetailView: all fields as text (`previous_talks_url` as plain text, not a link), email shown only if returned, notes list + add note, status buttons for `proposal.decide` (disabled after decision sent, with the reason), `EmailHistory` with "Resend" on `failed` rows.
  - CfpCallsView: list + create/edit form (datetimes via `istInputToUtcIso`/`utcIsoToIstInput`).
- [ ] **Step 1:** Add `node --test` coverage only for any non-trivial pure helper you extract (e.g. `summariseNotify(proposals, selectedIds) -> { accepted, rejected, skipped }`); write it first and run `npm test` → FAIL.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Verify** `npm test`, `npm run build` → PASS. Manual on dev as moderator (no email visible, no decide buttons, notes work) and as admin (decide, notify, decision mails in Mailpit, second notify sends nothing).
- [ ] **Step 4: Commit** `git commit -m "feat(dashboard): proposal review, decisions and CFP call management"`

### Task 20: Dashboard — events, announcements, staff, audit

**Files:**
- Create: `frontend/src/views/Dashboard/{EventsView,EventDetailView,AnnouncementsView,StaffView,AuditView}.vue`
- Modify: `frontend/src/router/dashboardRoutes.js`, `frontend/src/services/api/dashboard.js`

**Interfaces:**
- Produces:
  - Routes `events` (`registration.view`), `events/:id` (`registration.view`), `announcements` (`announcement.send`), `staff` (`staff.manage`), `audit` (`audit.view`).
  - `dashboard.js`: `listEvents()`, `upsertEvent(id, data)`, `listRegistrations(id)`, `downloadRegistrationsCsv(id)`, `sendReminder(id, expectedRecipients)`, `notifyChange(id, kind, expectedRecipients)`, `listAnnouncements()`, `createAnnouncement(data)`, `updateAnnouncement(id, data)`, `getAnnouncement(id)`, `testAnnouncement(id)`, `sendAnnouncement(id)`, `listStaff()`, `inviteStaff(data)`, `updateStaff(id, data)`, `resetStaff2fa(id)`, `listAudit({ action, before })`, `getEmailStats()`, `suppressEmail(email)`.
  - EventsView: list with counts and a "past" badge; "New event" form whose id field says "must match the event id in events.json".
  - EventDetailView: settings form (IST inputs via `ist.js`; `join_url` field error from the API), after save with `time_changed` and `confirmed_count > 0` → prompt "Email registrants about the change?" → `notifyChange('updated', count)`; "Cancel event" → disable registration + `notifyChange('cancelled', count)` after confirm; registrations table (no emails); "Download CSV" (needs `registration.export`); "Send reminder" confirm dialog showing the count; 409 `RECIPIENTS_CHANGED` → reload the count and ask again.
  - AnnouncementsView: draft editor (subject/body counters by `charCount`), plain-text preview (`white-space: pre-wrap`, no HTML), "Send test to myself", "Send" dialog showing the recipient count and requiring typing `SEND`; list of past announcements with status and counts.
  - StaffView: list, invite form, role select, activate/deactivate, "Reset 2FA" — buttons hidden for the current user; API 409 messages shown.
  - AuditView: email stats tiles (subscribed / unsubscribed / suppressed), "Mark address as suppressed" form (only with `announcement.send`), audit table with action filter and "Load more".
- [ ] **Step 1:** Write a failing `node --test` for any extracted pure helper (e.g. `needsChangePrompt(result) -> boolean`); `npm test` → FAIL.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Verify** `npm test`, `npm run build` → PASS. Manual on dev: edit the seeded event time → prompt → update mails in Mailpit; reminder; CSV opens in a spreadsheet with a `=` value shown as text; announcement to an opted-in address has the unsubscribe footer and `List-Unsubscribe` headers in Mailpit; staff invite/deactivate; audit shows every action.
- [ ] **Step 4: Commit** `git commit -m "feat(dashboard): events, registrations, announcements, staff and audit pages"`

### Task 21: Dev documentation and full dev test pass

**Files:**
- Create: `backend/README.md`, `docs/dev-test-checklist.md`
- Modify: `README.md` (short "Backend (dev)" section linking to `backend/README.md`)

**Interfaces:** none (docs and verification).

- [ ] **Step 1: Write `backend/README.md`** — the spec's "Day-to-day" commands, how to create `backend/.env` from the example (including generating the Fernet key with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`), how to run tests, Mailpit and pgAdmin URLs, and that the live site keeps `VITE_FORMS_BACKEND` unset.
- [ ] **Step 2: Write `docs/dev-test-checklist.md`** — one checkbox per spec flow and per row of the spec's edge-case table, plus the five Review Focus items.
- [ ] **Step 3: Run everything** — `$DC exec api pytest -q` → all pass; `$DC exec api alembic downgrade base && $DC exec api alembic upgrade head` → clean; `cd frontend && npm test && npm run lint && npm run build` → pass; `VITE_BASE_PATH=/cppindia_vite/ npm run build` → pass (subpath build unaffected).
- [ ] **Step 4: Walk the checklist on dev** (fresh volume: `$DC down -v && $DC up -d --build`), ticking each item; open the forms from a phone on the local network (`npm run dev -- --host`). Record anything that fails as an issue in the checklist with what happened; fix before committing.
- [ ] **Step 5: Commit** `git commit -m "docs: backend dev guide and dev test checklist"`

---

## Spec coverage map

| Spec section | Task(s) |
|---|---|
| Decided: stack, settings/config split, error envelope | 1, 2 |
| Roles and permissions, route coverage test, last-admin/self rules, create-admin | 6, 7, 8 |
| Data model: staff_users, staff_sessions | 6 |
| events, registrations | 12 (+13) |
| cfp_calls, proposals, proposal_notes | 10, 11 |
| email_tokens, audit_log | 4 |
| email_preferences, email_log | 5 |
| announcements | 14 |
| Data retention, forget | 15 |
| Flow 1 Registration (incl. reminder) | 12, 13, 17 |
| Flow 2 CFP | 10, 11, 17, 19 |
| Flow 3 Staff login, invite, reset, lost 2FA | 7, 8, 18 |
| Flow 4 Unsubscribe | 5, 9, 17 |
| Flow 5 Announcements | 14, 20 |
| API table (public, auth, admin) | 6–14 |
| CSV rules | 3, 13 |
| Emails: templates, sender, cleaned name, fixed sender | 3, 5, 10–14 |
| Frontend changes table | 16–20 |
| Security 1–12 | 1, 3, 6, 7, 9, 10, 12, 13, 14 |
| Edge cases table | 10, 12, 13, 8 (deactivation), 21 (checklist) |
| Testing section | every task; Alembic up/down in 2 and CI |
| Development environment, seed-dev, CI, `VITE_FORMS_BACKEND` | 2, 15, 16, 17, 21 |
| Before going live | out of scope (listed in spec) |
