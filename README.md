# CovenantIQ Customer Success Command Center

Phase 1 implementation of the attached PRD as a dependency-free Python web app. It includes:

- Private sign-in for a Brian/Rohit MainStreet workspace
- MainStreet Bank customers, borrowers, and approved email contacts
- Borrower Onboarding dashboard with stage, owner, target go-live, and next step
- Jira-style issue management and internal notes
- Issue Intake with approve, link, dismiss, and informational review actions
- Portfolio, Follow-up Queue, Weekly Review, and Administration screens
- Scoped MainStreet Gmail intake plus the Brian/Rohit Slack DM
- CSV export for issues
- A lightweight standard-library stack that runs without extra installs

## Run locally

```bash
python3 app.py
```

The app starts at `http://127.0.0.1:8876`.

If you want to run it on a different port on macOS:

```bash
COMMAND_CENTER_PORT=9000 python3 app.py
```

Local credentials:

- Admin: `rohit.vashistha@covenantiq.test` / `CovenantIQ!2026`
- Member: `brian.camposano@covenantiq.test` / `CovenantIQ!2026`

## Upload to GitHub

Create a new private GitHub repository without adding a README or `.gitignore`,
then upload the contents of this project folder. Keep the included `.gitignore`
so local databases, Slack exports, caches, and `.env` secrets are not uploaded.

Using the GitHub website:

1. Open the empty repository and select **Add file > Upload files**.
2. Upload the project files and folders, including the hidden `.gitignore`,
   `.dockerignore`, and `.env.example` files.
3. Do not upload the `work`, `outputs`, `__pycache__`, or `.env` paths.
4. Commit the upload to the repository's default branch.

Using Git from this project folder:

```bash
git remote add origin https://github.com/<account>/<repository>.git
git add .
git commit -m "Add CovenantIQ CS Command Center"
git branch -M main
git push -u origin main
```

## Permanent production deployment

This app is a dynamic Python web service with SQLite persistence. It should be
deployed to a backend host, not static hosting. The repository includes:

- `Dockerfile` for container-based hosts
- `render.yaml` for a Render Blueprint web service
- a 1 GB persistent disk mounted at `/data`
- `COMMAND_CENTER_DEFAULT_PASSWORD` as a required production secret

Recommended first production path:

1. Push this project to a private GitHub repository.
2. In Render, create a new Blueprint from the repository, or create a Web
   Service manually using the settings below.
3. Set `COMMAND_CENTER_DEFAULT_PASSWORD` to a strong shared launch password.
4. Optionally set `SLACK_BOT_TOKEN` if you want the hosted app to refresh live
   Slack messages instead of relying on local/cache imports.
5. Deploy the service; Render will provide the permanent HTTPS URL.
6. After first login, keep the Render persistent disk attached so SQLite data
   survives deploys and restarts.

Render settings if creating the Web Service manually:

- Runtime: `Python`
- Build command: `pip install -r requirements.txt`
- Start command: `python3 app.py`
- Health check path: `/login`
- Persistent disk: mount `/data`, 1 GB or larger
- Environment variables:
  - `COMMAND_CENTER_DATA_DIR=/data`
  - `COMMAND_CENTER_HOST=0.0.0.0`
  - `COMMAND_CENTER_DEFAULT_PASSWORD=<strong-password>`
  - `PYTHONUNBUFFERED=1`
  - `PYTHON_VERSION=3.13.7`
  - `SLACK_BOT_TOKEN=<optional Slack bot token>`
  - `MAINSTREET_SLACK_CHANNEL_ID=D08E9PMMSDR`

Optional production environment variables:

- `SLACK_BOT_TOKEN` or `SLACK_USER_TOKEN`: enables live Slack refresh.
- `MAINSTREET_SLACK_CHANNEL_ID`: overrides the Brian/Rohit DM channel ID.
- `SLACK_IMPORT_PATH`: uses an imported Slack JSON cache when live Slack is not configured.
- `COMMAND_CENTER_DB`: overrides the SQLite database file.
- `COMMAND_CENTER_DATA_DIR`: controls where production data is stored.

Important caveats before wider rollout:

- Production currently seeds only Rohit and Brian as users.
- Gmail ingestion is modeled from the scoped MainStreet feed; live Gmail OAuth is
  not implemented inside the hosted Python app yet.
- SQLite with a persistent disk is fine for an internal pilot, but Postgres and
  user administration should be added before broad multi-company usage.

## Repository structure

```text
app.py
src/command_center/
  auth.py
  constants.py
  db.py
  schema.sql
  seed.py
  server.py
  services.py
  templates.py
  validation.py
  static/
tests/
```

## Notes

- The database is created at `work/command_center.db`.
- The app includes a manual MainStreet Slack + email refresh action in `Issue Intake` and `Administration`.
- Slack import reads real exported Brian/Rohit DM records from `work/slack_mainstreet_messages.json` when present and uses Slack message `ts` as the idempotency key.
- Prefix Slack to-dos with `CS:` when you want to make a Customer Success task explicit; clear borrower-specific to-do language is still detected without the prefix.
- The CultureWise example from Brian is intentionally modeled so the app asks whether it should become an issue.
- The project uses only Python standard-library modules so it runs in constrained environments without additional installs.
