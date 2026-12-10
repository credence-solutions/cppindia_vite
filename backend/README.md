# CppIndia backend (dev)

FastAPI + Postgres + Alembic. Handles event registration, Call for Speakers proposals,
staff login (password, plus TOTP when switched on), the dashboard API, and email. Local development only for now.
The design is in `docs/superpowers/specs/2026-12-08-registration-and-cfp-backend-design.md`.

## First-time setup

```bash
cp backend/.env.example backend/.env
# generate a Fernet key and put it in TOTP_ENCRYPTION_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# also replace SESSION_SECRET and UNSUBSCRIBE_SECRET with long random strings, e.g.
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

`backend/.env` is not committed. The defaults in `.env.example` already point at the
compose services (`postgres`, `mailpit`) and enable `ENVIRONMENT=dev`, `COOKIE_SECURE=false`.
The API refuses to start with `COOKIE_SECURE=false` unless `ENVIRONMENT=dev`.

## Day-to-day

All commands run from the repo root. `DC` is a shorthand for the compose file:

```bash
DC="docker compose -f docker/docker-compose.yml"

$DC up -d postgres api mailpit           # api runs `alembic upgrade head` on start, with --reload
$DC exec api python -m src.cli create-admin --email you@example.com --name "Your Name"
$DC exec api python -m src.cli seed-dev  # sample event, "tech-talks" CFP call, a moderator account
cd frontend && npm run dev               # http://localhost:5173 (proxies /api to the API)
```

`create-admin` sends an invite email (read it in Mailpit) and prints the invite link. Open it,
set a password. While 2FA is switched off (see below) that is all; with it on, you also scan the QR
code with any authenticator app.

### 2FA switch

Staff 2FA (TOTP codes) is **off for now**: `auth.require_totp` is `false` in `backend/config/default.json`,
so staff log in with email and password only and invites only ask for a password. To turn it back on, set
it to `true` and restart the API (`$DC restart api`). Accounts set up while it was off have no
authenticator yet, so they are refused with "Finish setting up your account"; an admin presses
**Reset 2FA** on the Staff page to send them a new invite. The test suite always runs with 2FA on
(`config/test.json`).

Other CLI commands:

```bash
$DC exec api python -m src.cli forget --email someone@example.com          # dry run
$DC exec api python -m src.cli forget --email someone@example.com --yes    # delete everything held for that email
```

## URLs

| What | URL |
|---|---|
| Site | http://localhost:5173 |
| Dashboard | http://localhost:5173/dashboard |
| API (direct) | http://localhost:8000 (`/api/v1/health`) |
| Mailpit (all outgoing email) | http://localhost:8025 |
| pgAdmin (optional) | http://localhost:5050, login `admin@example.com` / `admin` |

pgAdmin is behind a compose profile: `$DC --profile tools up -d pgadmin`. Add a server with host
`postgres`, user/password/database `cppindia`.

## Tests

```bash
$DC exec api pytest -q                      # whole suite (uses the cppindia_test database)
$DC exec api pytest tests/test_database.py -v   # includes the Alembic upgrade head / downgrade base check
cd frontend && npm test                     # node --test, plus a run under TZ=America/New_York
```

Do not run `alembic downgrade base` against the dev database; it drops your data. The test
above runs the same up/down cycle on the test database.

Manual end-to-end walkthrough: `docs/dev-test-checklist.md`.

## Frontend flag

`frontend/.env.development` sets `VITE_FORMS_BACKEND=true`, so `npm run dev` uses the API.
The live GitHub Pages build keeps `VITE_FORMS_BACKEND` **unset**, so the live site keeps the old
behaviour (mailto Call for Speakers, static registration links) until the backend is hosted.
Check the subpath build still works with `VITE_BASE_PATH=/cppindia_vite/ npm run build`.

## Notes

- Rate limits are in-process memory and stay on in dev. If you trip one while testing, restart the
  API (`$DC restart api`) to reset them. Limits are in `backend/config/default.json`.
- Every email goes to Mailpit; nothing leaves your machine.

## Known issues

- `npm run lint` fails on `main` already (no `frontend/.gitignore` for `--ignore-path`, and
  `@rushstack/eslint-patch` cannot be loaded). Not caused by the backend work.
