from datetime import timedelta
from uuid import uuid4
import hashlib
import json

from sqlalchemy import or_, select

from .agents import prepare
from .db import Approval, Audit, Run, SessionLocal, utcnow


WORKFLOWS = {
    "email": {"label": "Email triage", "fields": ["from_address", "subject", "body"]},
    "linkedin": {"label": "LinkedIn draft", "fields": ["topic"]},
    "recruitment": {"label": "Resume review", "fields": ["job_requirements", "resume_text"]},
    "candidate_outreach": {
        "label": "Candidate outreach",
        "fields": ["candidate_name", "role", "job_requirements", "resume_text"],
    },
    "skillfelix": {"label": "SkillFelix synthetic pilot", "fields": ["source_text", "rights"]},
}


def log(session, run_id: str, event: str, actor: str, detail: dict | None = None) -> None:
    session.add(Audit(run_id=run_id, event=event, actor=actor, detail=detail or {}))


def create_run(kind: str, account_id: str, data: dict[str, str], actor: str = "admin") -> Run:
    if kind not in WORKFLOWS:
        raise ValueError("Unsupported workflow")
    if not account_id.strip() or len(account_id) > 80:
        raise ValueError("Account ID is required and must be 80 characters or fewer")
    required = WORKFLOWS[kind]["fields"]
    if any(not isinstance(data.get(field), str) or not data[field].strip() for field in required):
        raise ValueError("Complete every required field")
    if any(len(value) > 20000 for value in data.values() if isinstance(value, str)):
        raise ValueError("A field exceeds the 20,000 character limit")
    clean = {field: data[field].strip() for field in required}
    if kind == "skillfelix" and (clean["rights"] != "synthetic_demo" or clean["source_text"] != "Setup time is before the clock edge; hold time is after the clock edge. Synthetic teaching sample only."):
        raise ValueError("Use the built-in synthetic pilot source")
    with SessionLocal.begin() as session:
        run = Run(id=str(uuid4()), kind=kind, account_id=account_id.strip(), request=clean)
        session.add(run)
        session.flush()
        log(session, run.id, "run_created", actor, {"kind": kind, "account_id": account_id})
    return run


def run_once() -> bool:
    """Claim one durable job. Run a single worker for SQLite; Postgres supports row locks."""
    now = utcnow()
    with SessionLocal.begin() as session:
        query = (
            select(Run)
            .where(or_(Run.state == "queued", (Run.state == "running") & (Run.lease_until < now)))
            .order_by(Run.created_at)
            .limit(1)
        )
        if session.bind.dialect.name == "postgresql":
            query = query.with_for_update(skip_locked=True)
        run = session.scalar(query)
        if run is None:
            return False
        run.state = "running"
        run.lease_until = now + timedelta(minutes=5)
        run.attempts += 1
        run_id, kind, stage, data = run.id, run.kind, run.stage, run.request
        log(session, run_id, "job_claimed", "worker", {"attempt": run.attempts, "stage": stage})

    try:
        if stage == "prepare":
            if kind == 'linkedin':
                from .linkedin_ai import generate_linkedin
                result = generate_linkedin(data)
            elif kind == "email":
                from .email_ai import generate_email
                result = generate_email(data)
            else:
                result = prepare(kind, data)
            if kind == "skillfelix":
                from .video import render_pilot
                result["video"] = render_pilot(run_id)
            result["packet_sha256"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
            with SessionLocal.begin() as session:
                run = session.get(Run, run_id)
                if run.state != "running" or run.stage != "prepare":
                    return True
                run.result = result
                run.error = None
                run.state = "pending_approval"
                run.lease_until = None
                session.add(Approval(id=str(uuid4()), run_id=run_id))
                for agent in result.get("handoffs", [result["agent"]]):
                    log(session, run_id, "agent_completed", agent)
                log(session, run_id, "approval_requested", "worker")
        elif stage == "finalize":
            with SessionLocal.begin() as session:
                run = session.get(Run, run_id)
                approval = session.scalar(select(Approval).where(Approval.run_id == run_id))
                if run.state != "running" or not approval or approval.status != "approved":
                    return True
                run.state = "completed"
                run.lease_until = None
                run.result = {**run.result, "execution_status": "ready_for_manual_action"}
                log(session, run_id, "manual_action_ready", "worker")
        else:
            raise ValueError("Unknown workflow stage")
    except Exception as exc:
        with SessionLocal.begin() as session:
            run = session.get(Run, run_id)
            run.error = str(exc)[:1000]
            run.state = "failed" if run.attempts >= 3 or kind in {"linkedin", "email"} else "queued"
            run.lease_until = None
            log(session, run_id, "job_failed", "worker", {"attempt": run.attempts})
    return True


def decide_approval(run_id: str, decision: str, note: str | None, edited_draft: str | None, actor: str = "admin") -> Run | None:
    with SessionLocal.begin() as session:
        run = session.get(Run, run_id)
        if run is None:
            return None
        approval = session.scalar(select(Approval).where(Approval.run_id == run_id).with_for_update())
        if not approval or approval.status != "pending" or run.state != "pending_approval":
            raise ValueError("This approval has already been decided")
        if decision not in {"approved", "rejected"}:
            raise ValueError("Decision must be approved or rejected")
        if edited_draft is not None and decision != "approved":
            raise ValueError("Draft editing is only available on approval")
        approval.status = decision
        approval.note = note
        approval.decided_at = utcnow()
        if edited_draft is not None:
            if run.kind == "skillfelix":
                raise ValueError("SkillFelix content is bound to the rendered version; start a new run for edits")
            if not run.result or "draft" not in run.result:
                raise ValueError("This workflow has no editable draft")
            if not edited_draft.strip() or len(edited_draft) > 20000:
                raise ValueError("Edited draft must be 1 to 20,000 characters")
            run.result = {**run.result, "draft": edited_draft.strip()}
            packet = {key: value for key, value in run.result.items() if key != "packet_sha256"}
            run.result = {**run.result, "packet_sha256": hashlib.sha256(json.dumps(packet, sort_keys=True).encode()).hexdigest()}
        if decision == "approved":
            run.stage = "finalize"
            run.state = "queued"
        else:
            run.state = "rejected"
        log(session, run_id, f"approval_{decision}", actor, {"note": note or "", "draft_edited": edited_draft is not None, "packet_sha256": (run.result or {}).get("packet_sha256"), "video_sha256": (run.result or {}).get("video", {}).get("sha256")})
    return run
