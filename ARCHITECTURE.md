# Architecture and delivery plan

The supplied reference describes a full Linux automation platform. This project implements its first control-plane slice and keeps provider side effects behind a human decision. The architecture below separates what is implemented from the components that need credentials, permission checks, infrastructure sizing, and later integration work.

```mermaid
flowchart LR
    Browser[React dashboard] -->|HTTPS| Caddy[Caddy on static-IP host]
    Caddy --> API[FastAPI control plane]
    API --> DB[(PostgreSQL)]
    Worker[Durable background worker] --> DB
    Worker --> Email[Email draft agent]
    Worker --> Social[LinkedIn draft agent]
    Worker --> Hiring[Recruitment review agent]
    Worker --> Felix[SkillFelix synthetic content + FFmpeg]
    Email --> Approval[Human approval]
    Social --> Approval
    Hiring --> Approval
    Felix --> Approval
    Approval --> Manual[Authorized manual action]
```

## Implemented data flow

1. The API validates a workflow request and inserts a queued run plus an audit event.
2. The worker claims a queued run. PostgreSQL row locking allows multiple workers; SQLite development should use one worker.
3. An agent prepares a deterministic result. The worker stores it with a pending approval record.
4. An operator reviews, optionally edits a draft, and decides once. The decision and note are audited.
5. On approval, the worker marks the result ready for manual action. No external provider call occurs. Rejection ends the run.
6. A five-minute lease makes interrupted `running` jobs eligible for recovery. A failed preparation is retried up to three times.

## Production extension plan

| Phase | Components | Acceptance gate |
| --- | --- | --- |
| 1. Control plane | Current UI/API/worker, PostgreSQL, Caddy, TOTP, backups | Restart recovery, audit, approval gate, HTTPS on static-IP host |
| 2. Identity and data | HR permissions now implemented; remaining work: per-account OAuth, object storage, retention and deletion, Alembic | No credential crossover; access and deletion tests |
| 3. Email | Gmail API / Microsoft Graph / consented IMAP intake; explicit send adapter | Duplicate suppression, provider reconciliation, approval before send |
| 4. Recruitment | Consent-based file intake, malware scan, Docling, Qdrant, local embeddings | Human-reviewed explainable ranking on 500 synthetic resumes; protected traits excluded |
| 5. LinkedIn | Permission inspection and approved API adapter where available | Draft queue and manual fallback; no scraping or unsupported messaging |
| 6. Advanced orchestration | LangGraph with PostgreSQL checkpoints, Celery + Valkey scheduling, Ollama model, monitoring | Resumable graph, idempotency, queue latency and model evaluation |

## Security and operational boundaries

- External actions need a provider-specific permission check, a recorded approval, an idempotency key, and a reconciliation step before they can be enabled.
- The current demo stores submitted source text in PostgreSQL. Add encryption, retention, deletion, and consent capture before handling sensitive mail or resumes at scale.
- Admin/HR permissions are enforced in the API. Per-account data isolation, password reset, rate limiting, and formal migration management remain for a larger multi-user rollout.
- Keep PostgreSQL, future Valkey/Qdrant/Ollama, and VNC off the public Internet. Serve the dashboard through HTTPS. Route VNC through WireGuard or SSH.
- The keyword score is a triage aid, not a hiring decision. Source documents and recruiter review are required.
- Docker Compose restart policies and the optional systemd unit keep services independent of the desktop session.

## What is not implemented yet

The MVP does not include real source-library ingestion, transcription, CMS or social publishing, OAuth provider connections, email delivery, Naukri integration, resume file parsing, local LLMs, vector search, Prometheus/Grafana, or encrypted backups. It has HR permission controls and optional provider API-key verification, but does not have Codex CLI or Claude Code subscription login from the browser. The UI labels approved output as ready for manual action to avoid implying that a provider action occurred.

## Reference acceptance status

| Reference gate | Current status |
| --- | --- |
| Browser or VNC disconnect does not stop jobs | API and worker run as separate containers managed by a boot service; the browser is not part of job execution. |
| Queue and approval recovery after restart | PostgreSQL persistence and the live approval flow are verified; an expired lease is covered by the local tests. |
| Approval before external side effects | Enforced because the current implementation has no external side-effect adapter. |
| Three mail accounts without credential crossover | Not ready: account IDs are labels and no OAuth credentials are stored yet. |
| 500 synthetic resumes with explainable, reviewed ranking | Not ready: current score is simple keyword overlap; evaluation corpus and vector ranking are future work. |
| HTTPS on a static-IP host | Live on `YOUR_SERVER_IP` with a trusted IP certificate; external UI and API checks passed. |
