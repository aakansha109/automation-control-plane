# Automation Control Plane

A self-hosted, **human-in-the-loop (HITL)** automation platform. AI agents prepare drafts and analyses; a person reviews and approves every result before anything is acted on. Built with FastAPI, React, PostgreSQL and a durable background worker, and deployed behind Caddy on a Linux host with Podman or Docker.

> **Design principle:** the system never sends email, publishes posts or contacts candidates on its own. Approval moves a result to *Ready for action*; a human performs the final step.

**Stack:** Python · FastAPI · React · TypeScript · Vite · PostgreSQL · FFmpeg · Caddy · Podman / Docker Compose · systemd · Anthropic and OpenAI APIs

---

## What it does

| Workflow | What the agent prepares | Human step |
|---|---|---|
| Email triage | Categorised summary and reply draft | Review, edit, approve |
| LinkedIn post drafting | Post copy with quality checks | Review, approve, post manually |
| Resume review | Keyword-overlap evidence against a role (not an automated hiring decision) | Recruiter decides |
| Candidate outreach | Outreach draft and evidence | Review, contact manually |
| Media pilot | Synthetic article, social copy, SEO checklist and a rendered MP4 (FFmpeg) | Review the exact packet, approve |
| LinkedIn Content Studio | Claude-assisted analysis and reply drafts for public posts and comments | Review and edit before use |
| Engagement Monitor | Watchlist, relevance scoring and a reply review queue | Review, dismiss or reply manually |

---

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| C[Caddy reverse proxy]
    C -->|static assets| W[React + Vite dashboard]
    C -->|/api| A[FastAPI backend]
    A <--> D[(PostgreSQL<br/>internal network only)]
    K[Durable worker] <--> D
    K --> F[FFmpeg rendering]
    A -->|drafts and analysis| L[LLM providers<br/>Anthropic / OpenAI]
    T[systemd timers] -.->|validation, certificate renewal,<br/>research bridge| A
```

- **Caddy** is the only public endpoint. PostgreSQL has no published host port.
- **FastAPI** exposes the REST API, authentication, RBAC, approvals and the audit trail.
- **The worker** pulls queued runs from the database, so work survives API restarts, and handles media rendering.
- **systemd timers** run hourly end-to-end validation, TLS certificate renewal and integration status checks.

### Run lifecycle

```mermaid
flowchart LR
    S[Submit workflow] --> Q[Queued]
    Q --> P[Worker processes]
    P --> R{Result}
    R -->|failed| X[Failed]
    R -->|draft ready| V[Pending approval]
    V -->|admin approves| G[Ready for action]
    V -->|admin rejects| J[Rejected]
    G --> H[Human performs the final step]
```

Every transition is written to an audit log with the acting user.

---

## Security model

- **Role-based access control** with `admin` and `hr` roles and fine-grained permissions (view, create, approve, user management, integrations).
- **TOTP multi-factor authentication** on every sign-in.
- **Approval is admin-only.** An `hr` user can start workflows but cannot approve them or change settings; this is covered by automated tests.
- **Secrets stay out of the repo.** Configuration is supplied through `.env` (`chmod 600`) or root-owned secret files mounted read-only into containers. Provider API keys are stored encrypted.
- **Integrity checks.** Rendered media is verified by SHA-256 and content is immutable after rendering.
- **Network exposure.** Database on an internal network only; HTTPS with automated certificate renewal.
- **Third-party data collection is opt-in.** Optional public-data retrieval (Apify) is disabled by default, needs its own token, and is intended only after reviewing platform terms and costs.

---

## Testing

- **Backend** tests cover authentication, HR permissions and revocation, approval and audit identity, synthetic media, encrypted provider keys, and the LinkedIn modules. LLM and provider calls are mocked.
- **Frontend** Vitest component tests cover sign-in errors, role-based navigation and workflow submission.
- **End-to-end:** `deploy/acceptance_validate.py` and `deploy/nightly_validate.py` exercise the live stack with synthetic data.

---

## Repository layout

```
backend/        FastAPI app, worker, agents, LinkedIn modules, tests
frontend/       React + TypeScript dashboard (Vite), Caddyfiles, UI tests
deploy/         Compose overrides, systemd units, certificate and validation scripts
compose*.yaml   Compose stacks (standard, IP-based HTTPS, LinkedIn lab)
ARCHITECTURE.md Design notes
USER_GUIDE.md   Operator guide
```

---

## Quick start

```bash
git clone https://github.com/aakansha109/automation-control-plane.git
cd automation-control-plane
cp .env.example .env && chmod 600 .env
```

Edit `.env` and set your own values:

```bash
# random secrets
openssl rand -hex 32                                                    # APP_SECRET, DB_PASSWORD
python3 -c "import base64,os;print(base64.b32encode(os.urandom(20)).decode())"   # APP_TOTP_SECRET
```

Add `APP_TOTP_SECRET` to an authenticator app, then start the stack:

```bash
docker compose up -d --build          # or: podman-compose up -d --build
curl -k https://localhost/api/health  # {"status":"ok"}
```

Open the dashboard, sign in as `admin` with your password and the six-digit code, and run a workflow with synthetic data first.

**Local development**

```bash
# backend
cd backend && python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
export APP_PASSWORD='local-dev-password' APP_SECRET='replace-with-a-random-string-longer-than-32-characters'
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# frontend
cd frontend && pnpm install && pnpm dev
```

---

## Status and scope

This is a working MVP. Approved results stay as drafts for manual action; automatic sending, publishing and scraping are intentionally not enabled. Before broader production use, add tested database migrations, encrypted off-host backups, retention controls and a dependency-update process.

## Licence

MIT, see `LICENSE`.
