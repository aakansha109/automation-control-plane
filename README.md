# Linux Multi-Agent Automation Control Plane

See [USER_GUIDE.md](USER_GUIDE.md) for operator instructions and installation handover, and [TEST_REPORT.md](TEST_REPORT.md) for the verification record.

A self-hosted React + FastAPI application that turns authorized source material into reviewable workflow results. A separate worker processes queued runs, while the dashboard keeps approvals and an audit trail. The Compose stack serves the interface over HTTPS on a Linux host with a static public IP.

This repository is a **working control-plane MVP**. The email, LinkedIn, and recruitment agents prepare drafts or keyword evidence. The SkillFelix lane prepares a synthetic VLSI article, social copy, SEO checklist, and a real MP4 rendered on the Linux worker. Approval marks a result **ready for manual action**; it does not send mail, publish posts, scrape sites, or contact candidates. The real SkillFelix source library, website CMS, and publishing accounts are not connected.

## Deployment

The stack is designed for a Linux host running Podman or Docker, with Caddy as the only public endpoint and PostgreSQL kept on the internal network. Copy `.env.example` to `.env`, fill in your own secrets (`chmod 600 .env`), then bring the stack up with Compose. On first sign-in, use the configured admin password together with the TOTP secret added to an authenticator app. Never commit `.env` or any credential file.


## What works now

- Admin and HR password sign-in with TOTP authenticator codes. Admin can create HR logins, choose permissions, and deactivate accounts; changes revoke active HR sessions.
- Email triage, LinkedIn post draft, resume review, and combined candidate outreach workflows.
- Durable PostgreSQL queue in the Linux deployment; SQLite for local development.
- Separate worker process with retry and lease recovery. Runs and approvals survive browser or VNC disconnects and service restarts.
- Editable drafts, approve/reject decisions, and per-run audit events.
- Account labels and filtered API listing. The API enforces separate permissions for workflow view/create/approve, SkillFelix view/create/approve, and integration view.
- SkillFelix synthetic pilot with a generated MP4, hash-checked media, article/social draft, SEO checklist, review queue, and audit trail.
- Admin-managed OpenAI and Anthropic **API key** connections, with provider verification and encrypted storage. A small test prompt is available after connecting. These API connections are distinct from Codex CLI and Claude Code subscription sign-in.
- Agent Reach public GitHub research through the dashboard, plus repository and host-tool status. REA is installed for authorized software diagnostics.
- Hourly synthetic end-to-end validation can run from a systemd timer; reports are saved under `/var/log/automation-control`.
- Responsive dashboard and health endpoint.

## Local development

Prerequisites: Python 3.12, Node.js 22, and pnpm 11.

1. In `backend/`, create a virtual environment and install dependencies:

   ```bash
   python3.12 -m venv .venv
   . .venv/bin/activate
   pip install -r requirements-dev.txt
   ```

   On Windows PowerShell, activate with `.\.venv\Scripts\Activate.ps1`.

2. Set local credentials and start the API. Use your own random secret:

   ```bash
   export APP_PASSWORD='local-development-password'
   export APP_SECRET='replace-with-a-random-string-longer-than-32-characters'
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

   On PowerShell, use `$env:APP_PASSWORD='...'` and `$env:APP_SECRET='...'`. The development database is `backend/automation.db`.

3. In another terminal in `backend/`, use the same environment variables and start the worker:

   ```bash
   python -m app.worker
   ```

4. In `frontend/`, run:

   ```bash
   pnpm install
   pnpm dev
   ```

5. Open `http://localhost:5173`. Vite proxies `/api` to the local FastAPI process. The API reference is at `http://127.0.0.1:8000/docs`.

## User guide

1. Sign in as `admin` with the password and current six-digit authenticator code from the root-only first-login file. An HR user signs in with the username, password, and one-time authenticator key supplied by the admin.
2. Choose **New workflow**. Select a lane and enter an account or workspace ID and source material you have permission to process.
3. Submit the run. The background worker creates a draft or evidence report. The overview updates every three seconds.
4. Open the run, read the original context and agent output, and edit a draft where present. A resume score is only a keyword overlap aid; a recruiter must inspect the resume and criteria.
5. Choose **Approve draft** or **Reject** and optionally add a decision note. Approval makes the result ready for a human to perform the action in the relevant authorized service.
6. Open the run again to see its full audit trail. Closing the browser does not stop a queued run.

### SkillFelix synthetic pilot

1. Open **SkillFelix** and choose **Run synthetic pilot**. The fixed sample text is generated by the app; no real recording is used.
2. Wait for the worker to prepare the article, social draft, SEO checklist, and 12-second MP4. Select the run to preview the video and see its SHA-256 hash.
3. Choose **Open approval & audit**. Review the exact packet and approve or reject. SkillFelix content is immutable after rendering; start a new run for a revised packet. Approval records a review decision only.
4. Add a licensed recording, brand assets, a CMS destination, and publishing permissions before processing or posting real SkillFelix material. The pilot does not perform transcription, full-library indexing, site crawling, or platform publishing.

### Team and AI connections

1. As admin, open **Team access**, choose HR permissions, enter a temporary password, and create the user. Save the displayed TOTP setup key once in the HR user's authenticator app. Grant only the needed actions.
2. Open **Integrations** and choose **Check GitHub versions** to see the current Agent Reach and REA repository commits. Agent Reach is for public-source discovery; REA is a software inspection tool.
3. To use model APIs, obtain an API key from the provider's own console and enter it in the dashboard as admin. The dashboard verifies the key before saving it. Use **Test with prompt** for a short bounded response. Provider API billing applies.
4. Codex CLI and Claude Code account login are separate. The dashboard does not collect subscription passwords or tokens, and it does not claim an unconnected CLI is active. Configure each CLI using its official login flow on the Linux host before adding CLI execution to the service.

### Overnight validation

`automation-validation.timer` runs the synthetic end-to-end check hourly once installed and enabled. It verifies HTTPS, React, database health, login, team/integration endpoints, SkillFelix worker, MP4 hash, approval, and audit. A failure exits nonzero and the report records the failing check. Use `systemctl status automation-validation.timer` and inspect the newest JSON file in `/var/log/automation-control`. The timer should be disabled when repeated validation is no longer needed.

## Deploy on an Ubuntu 24.04 host with a static IP

1. Reserve a public static IP with your cloud or network provider. Point an `A` record such as `automation.example.com` to that IP. The example uses a hostname for HTTPS certificate issuance. Set firewall rules to allow TCP 80 and 443; restrict SSH to trusted addresses. Keep PostgreSQL private. If you add VNC, expose it only through a VPN or SSH tunnel.

   To use the Linux desktop over an SSH tunnel, run `ssh -N -L 5901:127.0.0.1:5901 USER@HOST` from your computer, then connect the VNC viewer to `127.0.0.1:5901`. Replace `USER` and `HOST` with the Ubuntu SSH username and host address. Once that works, close the public 5901 port and keep VNC bound to loopback on the server.
2. Install Docker Engine and the Compose plugin from the official Docker packages. Copy this repository to `/opt/automation-control`.
3. Copy `.env.example` to `.env`, then set `PUBLIC_HOST`, a URL-safe random `DB_PASSWORD`, a strong `APP_PASSWORD`, and random `APP_SECRET` of at least 32 characters. Generate a base32 `APP_TOTP_SECRET` and add it as a manual entry in your authenticator app. Keep `.env` readable only by the service administrator (`chmod 600 .env`). Example generators:

   ```bash
   python3 -c 'import secrets; print(secrets.token_urlsafe(36))'
   python3 -c 'import secrets,base64; print(base64.b32encode(secrets.token_bytes(20)).decode().rstrip("="))'
   ```

4. Verify and launch:

   ```bash
   docker compose config -q
   docker compose up -d --build
   docker compose ps
   curl https://automation.example.com/api/health
   ```

   `PUBLIC_HOST` is read by Caddy. Replace the example URL with your actual hostname. First certificate issuance requires the DNS record and inbound network access to be correct.

5. For explicit systemd management, copy `deploy/automation-control.service` to `/etc/systemd/system/` and run:

   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable --now automation-control.service
   ```

   Docker restart policies also keep the services running when a browser or VNC session disconnects.

6. Check worker logs with `docker compose logs -f worker`. The database, API, and worker have no host port bindings; Caddy is the only public service.

The DNS and port requirements follow the [Caddy HTTPS guide](https://caddyserver.com/docs/quick-starts/https). The database health dependency follows the [Docker Compose startup guide](https://docs.docker.com/compose/how-tos/startup-order/).

### IP-only HTTPS when no domain is available

The default Caddy configuration expects a domain. For a raw public IP, use the provided IP override and a publicly trusted short-lived IP certificate. Caddy's automatic IP certificate is locally signed, so the IP override loads a certificate issued by Certbot. This path requires **Certbot 5.4 or newer**, inbound ports 80 and 443, and working automatic renewal. [Let's Encrypt's IP certificate guide](https://letsencrypt.org/2026/03/11/shorter-certs-certbot) explains the six-day certificate lifetime.

1. Set `PUBLIC_HOST` in `.env` to the public IP. Create `certbot-webroot/` if needed and keep it writable by root. Open/forward TCP 80 and 443 to this Ubuntu host.
2. Start the HTTP challenge server:

   ```bash
   docker compose -f compose.yaml -f compose.ip-bootstrap.yaml up -d --build
   ```

3. Issue the certificate, replacing the example IP with your own:

   ```bash
   sudo certbot certonly --preferred-profile shortlived --webroot \
     --webroot-path /opt/automation-control/certbot-webroot \
     --ip-address YOUR_SERVER_IP
   ```

   Use `--staging` first if you need to test validation; staging certificates are not browser-trusted. Certbot stores the live certificate under `/etc/letsencrypt/live/<IP>/`.

4. Switch the web container to HTTPS:

   ```bash
   docker compose -f compose.yaml -f compose.ip.yaml up -d --force-recreate web
   curl https://YOUR_SERVER_IP/api/health
   ```

5. Install the renewal reload hook and verify the Certbot timer:

   ```bash
   sudo install -m 755 deploy/reload-ip-certificate.sh /etc/letsencrypt/renewal-hooks/deploy/reload-ip-certificate.sh
   sudo systemctl status certbot.timer
   sudo certbot renew --dry-run
   ```

   The hook reloads Caddy after a renewed certificate. If you use the optional systemd unit for this IP-only deployment, change its three `docker compose` commands to include `-f compose.yaml -f compose.ip.yaml` before enabling it.

### Backup and restore

Back up the database with `docker compose exec -T db pg_dump -U automation automation > automation.sql` and encrypt the resulting file before storing it off-host. Test a restore on a separate server with `psql -U automation -d automation < automation.sql`. Back up `.env` separately in a secret manager. Schedule a backup and a restore drill before production use.

### Updates

Review dependency and image updates, run the test commands below, then run `docker compose up -d --build`. This MVP creates database tables automatically; schema changes need Alembic migrations before real data is retained long term.

## Tests

```bash
cd backend
python -m pytest -q
cd ../frontend
pnpm test
pnpm run build
```

The backend tests cover authentication, HR permissions and revocation, approval, audit identity, synthetic media, encrypted provider keys, and scoped research jobs. UI component tests cover sign-in errors, role navigation, workflow submission, SkillFelix, team setup, integrations, research, and Operations. These are component tests, separate from visual browser testing. `deploy/acceptance_validate.py` exercises live admin/HR access and all four draft lanes. Real provider account access requires user credentials.

## API summary

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Database readiness |
| `POST` | `/api/login` | Password and optional TOTP sign-in |
| `GET` | `/api/workflows` | Available lanes and required fields |
| `POST` | `/api/runs` | Queue a workflow |
| `GET` | `/api/runs` | List the latest 100 runs, optionally filtered by `account_id` |
| `GET` | `/api/runs/{id}` | Run detail and audit trail |
| `POST` | `/api/runs/{id}/decision` | Approve or reject a pending result |

Authenticated endpoints require `Authorization: Bearer <token>`. Tokens expire after eight hours. Admin can configure individual HR logins and permissions; each person should use their own login.
