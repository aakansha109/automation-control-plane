# Operator and installation guide

## Open the installed system

The current Linux installation is at **https://YOUR_SERVER_IP**. It runs independently of VNC and your browser. Use the browser to operate the dashboard; use VNC only for Linux desktop and provider CLI sign-in tasks.

### First sign-in

An administrator with server access can SSH as `appuser`, run `su -`, and read the following root-only files:

| Login | Credential file |
| --- | --- |
| `admin` | `/etc/automation-control/first-login.txt` |
| `hr` | `/etc/automation-control/hr-first-login.json` |

Add each login's TOTP setup key to that person's authenticator app as a time-based code. Enter the username, password, and current six-digit code on the dashboard. Keep these files and setup keys private. Dashboard sessions expire after eight hours.

The initial HR role can view and start operations and SkillFelix runs. It cannot approve, manage users, or manage model connections. Admin has every permission.

## Everyday use

### Operations workflows

1. Open **New workflow** and select Email triage, LinkedIn draft, Resume review, or Candidate outreach.
2. Enter authorized source text and a workspace label. Choose **Start workflow**.
3. In **Overview**, select the run. The worker prepares a draft or keyword evidence, then waits for review.
4. An authorized reviewer reads the source and output, edits a draft where supported, and approves or rejects it.
5. An approved run becomes **Ready for action**. Sending email, posting, and contacting candidates remain manual. The audit shows the actual operator and approved packet hash.

Resume scoring is keyword overlap, not an automated hiring decision. Start with synthetic material while establishing your real-data retention and access procedures.

### SkillFelix pilot

1. Open **SkillFelix → Run synthetic pilot**.
2. Wait for the Linux worker to create the article, social copy, SEO checklist, and 12-second MP4. Select the run to preview the video and its hash.
3. Open **Approval & audit**, review the exact packet, and approve or reject it. A new run is required for a changed SkillFelix packet.

The pilot is a generated teaching sample. Real recording ingestion, transcription, branded editing, CMS updates, social publishing, and full-library indexing are not enabled. To proceed with real SkillFelix work, supply an approved recording, brand assets, source rights, and the intended CMS/social destinations. These require additional adapters and acceptance tests; adding credentials alone does not enable them.

### Public research with Agent Reach

1. Admin opens **Integrations** and enters a public GitHub research query.
2. Choose **Search public sources**. The Linux host processes the request and returns up to five repository results, usually within a minute.
3. Follow the source links and review evidence before adopting a tool. Search results do not install repositories or publish content.

Admin can grant an HR operator **View integrations** and **Use public research** under Team access. Agent Reach is installed under the `appuser` account. REA is installed separately for software inspection; it requires an authorized analysis target and has no general execution button in the dashboard.

### Connect model APIs

1. As admin, open **Integrations**.
2. Use **Get API key** to open the provider's own console. Create or obtain a key in your provider account.
3. Enter the API key directly in the dashboard and choose **Connect**. The backend verifies the key before encrypting and saving it.
4. Enter a short test prompt and choose **Test with prompt**. Provider API billing applies. Disconnect removes the stored key.

The OpenAI and Anthropic API connections are separate from Codex CLI and Claude Code subscriptions. They provide bounded text responses through the dashboard. Real provider tests require your key; automated tests use fixtures and do not certify your provider account.

### Codex CLI and Claude Code accounts

Both CLIs are installed on the Linux host. They are not signed in. In a VNC terminal as `appuser`, run:

```bash
codex login --device-auth
claude
```

Complete the provider's own sign-in flow yourself. Do not paste account passwords or OAuth tokens into chat. The dashboard displays host readiness after its next status refresh, which runs every 15 minutes. This release does not launch coding tasks through those subscription accounts from the dashboard; that execution bridge remains to be implemented and tested after sign-in.

### Configure HR access

As admin, open **Team access**. Create another HR login if required, save its one-time TOTP setup key, and choose its permissions. For an existing HR user, select permissions and **Save access**. Saving access revokes that user's active sessions. Clearing **Active** disables the login. Password/TOTP recovery is an administrator operation on the server in this release.

## Overnight checks and troubleshooting

Open **Operations** to see API health and the latest recorded validation checks. The hourly timer exercises synthetic content, rendering, approval, audit, and public research. These checks do not send mail, publish content, or use paid model inference.

Server commands as root:

```bash
systemctl status automation-control.service
systemctl status automation-validation.timer
systemctl status automation-research.timer
systemctl status automation-integration-status.timer
systemctl status automation-cert-renew.timer
podman ps
python3 /opt/automation-control/deploy/nightly_validate.py
cat /var/log/automation-control/acceptance-latest.json
```

If a run fails, inspect its displayed error and audit trail, then check `podman logs --tail 100 automation-control_worker_1`. If the site is unavailable, check Caddy, the API container, and certificate renewal. Repeated validation reports are under `/var/log/automation-control` with root-only permissions. Stop hourly validation when no longer needed with `systemctl disable --now automation-validation.timer`.

## Install on another Linux server

The downloadable source archive is generated by `python deploy/package.py`. It excludes deployment credentials, databases, local media, caches, and research results. Keep the existing host's `.env` and database backups separate.

For a new Ubuntu 24.04 server, follow the complete Docker Compose steps in **README.md → Deploy on an Ubuntu 24.04 host with a static IP**. Use a hostname with DNS pointing to the static IP where possible. The README also covers IP-only certificates. A fresh-host installation has not been executed as an automated installation test in this delivery.

For the current RHEL host, source is in `/opt/automation-control`; rootful Podman storage is in `/home/.automation-containers/storage`. To update this tested installation:

1. Back up PostgreSQL and the root-only `.env`.
2. Unpack the source archive into `/opt/automation-control` without overwriting `.env`.
3. Run `podman-compose -f compose.yaml -f compose.ip.yaml build`.
4. Run `systemctl restart automation-control.service`. The restart recreates containers using the new images while preserving volumes.
5. Run the backend/UI tests before rollout and the live validation script after rollout.

The current host uses short-lived IP certificates with automatic renewal. Preserve `/etc/letsencrypt` and the renewal timer. Preserve VNC account files when maintaining the host.

Before broad production use, add tested database migrations, encrypted off-host backups, retention/deletion controls, account-specific provider authorization, and the real source/publishing adapters. Rotate the SSH/root/VNC credentials that were disclosed in chat. See **TEST_REPORT.md** for executed and blocked verification.
