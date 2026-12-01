from contextlib import asynccontextmanager
from datetime import datetime
import base64
import os
from pathlib import Path
from typing import Literal
from urllib.request import Request, urlopen
import json

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from .config import validate_config
from .db import Approval, Audit, Run, SessionLocal, User, init_db
from .security import PERMISSIONS, Principal, authenticate, current_user, hash_password, issue_token, require_admin, require_permission, verify_password, verify_totp
from .service import WORKFLOWS, create_run, decide_approval
from .integrations import PROVIDERS, ask, connect, status
from . import research
from .db import IntegrationCredential
from . import linkedin_lab_networking
from . import linkedin_lab_publisher
from . import linkedin_notification_digest
from . import linkedin_selected_profiles
from . import linkedin_content_studio
from . import linkedin_engagement_monitor


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_config()
    init_db()
    yield


app = FastAPI(title="Automation Control Plane", version="0.1.0", lifespan=lifespan)
app.include_router(linkedin_lab_networking.router)
app.include_router(linkedin_lab_publisher.router)
app.include_router(linkedin_notification_digest.router)
app.include_router(linkedin_selected_profiles.router)
app.include_router(linkedin_content_studio.router)
app.include_router(linkedin_engagement_monitor.router)

from .gmail_demo import router as gmail_demo_router
app.include_router(gmail_demo_router)


class LoginRequest(BaseModel):
    username: str = "admin"
    password: str
    code: str | None = None


class RunRequest(BaseModel):
    kind: Literal["email", "linkedin", "recruitment", "candidate_outreach", "skillfelix"]
    account_id: str = Field(min_length=1, max_length=80)
    data: dict[str, str]


class DecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(default=None, max_length=2000)
    edited_draft: str | None = None


class UserCreate(BaseModel):
    username: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,39}$")
    password: str = Field(min_length=12, max_length=200)
    permissions: list[str] = Field(default_factory=list)


class UserUpdate(BaseModel):
    permissions: list[str]
    active: bool


class IntegrationConnect(BaseModel):
    api_key: str = Field(min_length=1, max_length=500)


class AgentPrompt(BaseModel):
    prompt: str = Field(min_length=1, max_length=3000)


class ResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=300)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def run_dict(run: Run, approval: Approval | None = None) -> dict:
    return {
        "id": run.id,
        "kind": run.kind,
        "account_id": run.account_id,
        "state": run.state,
        "stage": run.stage,
        "request": run.request,
        "result": run.result,
        "error": run.error,
        "attempts": run.attempts,
        "approval": {"status": approval.status, "note": approval.note} if approval else None,
        "created_at": iso(run.created_at),
        "updated_at": iso(run.updated_at),
    }


@app.get("/api/health")
def health():
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception:
        raise HTTPException(503, "Database unavailable") from None


@app.post("/api/login")
def login(body: LoginRequest):
    if body.username == "admin":
        if not authenticate(body.password) or not verify_totp(body.code):
            raise HTTPException(401, "Invalid credentials")
        return {"token": issue_token(), "expires_in": 28800}
    with SessionLocal() as session:
        user = session.get(User, body.username)
        if not user or not user.active or not verify_password(body.password, user.password_hash) or not verify_totp(body.code, user.totp_secret):
            raise HTTPException(401, "Invalid credentials")
        return {"token": issue_token(user.username, user.token_version), "expires_in": 28800}


@app.get("/api/me")
def me(actor: Principal = Depends(current_user)):
    return {"username": actor.username, "role": actor.role, "permissions": sorted(actor.permissions)}


@app.get("/api/users")
def list_users(_: Principal = Depends(require_admin)):
    with SessionLocal() as session:
        return [{"username": u.username, "role": u.role, "permissions": u.permissions, "active": u.active} for u in session.scalars(select(User).order_by(User.username))]


@app.post("/api/users", status_code=201)
def add_user(body: UserCreate, _: Principal = Depends(require_admin)):
    if body.username == "admin" or not set(body.permissions) <= PERMISSIONS:
        raise HTTPException(422, "Invalid username or permissions")
    secret = base64.b32encode(os.urandom(20)).decode().rstrip("=")
    with SessionLocal.begin() as session:
        if session.get(User, body.username):
            raise HTTPException(409, "Username already exists")
        session.add(User(username=body.username, password_hash=hash_password(body.password), role="hr", permissions=sorted(set(body.permissions)), totp_secret=secret))
    return {"username": body.username, "role": "hr", "permissions": sorted(set(body.permissions)), "active": True, "totp_secret": secret}


@app.put("/api/users/{username}")
def update_user(username: str, body: UserUpdate, _: Principal = Depends(require_admin)):
    if not set(body.permissions) <= PERMISSIONS:
        raise HTTPException(422, "Invalid permissions")
    with SessionLocal.begin() as session:
        user = session.get(User, username)
        if not user:
            raise HTTPException(404, "User not found")
        user.permissions = sorted(set(body.permissions))
        user.active = body.active
        user.token_version += 1
    return {"username": username, "role": "hr", "permissions": sorted(set(body.permissions)), "active": body.active}


@app.get("/api/integrations")
def integrations(_: Principal = Depends(require_permission("integrations_view"))):
    return status()


@app.get("/api/integrations/host")
def host_integrations(_: Principal = Depends(require_permission("integrations_view"))):
    try:
        return json.loads(Path("/status/status.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {"checked_at": None, "codex": {"version": None, "account_connected": False}, "claude": {"version": None, "account_connected": False}, "agent_reach": {"version": None}, "rea": {"version": None}}


@app.post("/api/integrations/{provider}")
def connect_integration(provider: str, body: IntegrationConnect, _: Principal = Depends(require_admin)):
    try:
        connect(provider, body.api_key)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"provider": provider, "connected": True}


@app.delete("/api/integrations/{provider}")
def disconnect_integration(provider: str, _: Principal = Depends(require_admin)):
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    with SessionLocal.begin() as session:
        credential = session.get(IntegrationCredential, provider)
        if credential:
            session.delete(credential)
    return {"provider": provider, "connected": False}


@app.post("/api/integrations/{provider}/ask")
def ask_integration(provider: str, body: AgentPrompt, _: Principal = Depends(require_admin)):
    try:
        return ask(provider, body.prompt)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get("/api/integrations/repos")
def integration_repos(_: Principal = Depends(require_permission("integrations_view"))):
    repos = ["Panniantong/Agent-Reach", "morluto/rea"]
    results = []
    for name in repos:
        try:
            request = Request(f"https://api.github.com/repos/{name}/commits/main", headers={"User-Agent": "AutomationControl/0.2", "Accept": "application/vnd.github+json"})
            with urlopen(request, timeout=8) as response:
                data = json.load(response)
            results.append({"repo": name, "sha": data["sha"][:12], "date": data["commit"]["committer"]["date"], "status": "available"})
        except Exception:
            results.append({"repo": name, "status": "unavailable"})
    return results


@app.post("/api/research", status_code=201)
def new_research(body: ResearchRequest, actor: Principal = Depends(require_permission("research_use"))):
    if not body.query.strip():
        raise HTTPException(422, "Enter a research query")
    try:
        return research.submit(body.query, actor.username)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@app.get("/api/research/{job_id}")
def get_research(job_id: str, actor: Principal = Depends(require_permission("research_use"))):
    result = research.read(job_id, actor.username, actor.role == "admin")
    if result is None:
        raise HTTPException(404, "Research job not found")
    return result


@app.get("/api/workflows")
def workflows(_: Principal = Depends(require_permission("workflows_view"))):
    return WORKFLOWS


@app.post("/api/runs", status_code=201)
def new_run(body: RunRequest, actor: Principal = Depends(current_user)):
    needed = "skillfelix_create" if body.kind == "skillfelix" else "workflows_create"
    if actor.role != "admin" and needed not in actor.permissions:
        raise HTTPException(403, "Permission denied")
    try:
        return run_dict(create_run(body.kind, body.account_id, body.data, actor.username))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get("/api/runs")
def list_runs(account_id: str | None = None, actor: Principal = Depends(current_user)):
    if actor.role != "admin" and not ({"workflows_view", "skillfelix_view"} & actor.permissions):
        raise HTTPException(403, "Permission denied")
    with SessionLocal() as session:
        query = select(Run).order_by(Run.created_at.desc()).limit(100)
        if account_id:
            query = query.where(Run.account_id == account_id)
        if actor.role != "admin" and "workflows_view" not in actor.permissions:
            query = query.where(Run.kind == "skillfelix")
        if actor.role != "admin" and "skillfelix_view" not in actor.permissions:
            query = query.where(Run.kind != "skillfelix")
        runs = session.scalars(query).all()
        approvals = {a.run_id: a for a in session.scalars(select(Approval).where(Approval.run_id.in_([r.id for r in runs])))} if runs else {}
        return [run_dict(run, approvals.get(run.id)) for run in runs]


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, actor: Principal = Depends(current_user)):
    with SessionLocal() as session:
        run = session.get(Run, run_id)
        if run is None:
            raise HTTPException(404, "Run not found")
        if actor.role != "admin" and ("skillfelix_view" if run.kind == "skillfelix" else "workflows_view") not in actor.permissions:
            raise HTTPException(403, "Permission denied")
        approval = session.scalar(select(Approval).where(Approval.run_id == run_id))
        events = session.scalars(select(Audit).where(Audit.run_id == run_id).order_by(Audit.id)).all()
        return {
            **run_dict(run, approval),
            "audit": [
                {"event": item.event, "actor": item.actor, "detail": item.detail, "created_at": iso(item.created_at)}
                for item in events
            ],
        }


@app.post("/api/runs/{run_id}/decision")
def decision(run_id: str, body: DecisionRequest, actor: Principal = Depends(current_user)):
    with SessionLocal() as session:
        source = session.get(Run, run_id)
        if source is None:
            raise HTTPException(404, "Run not found")
        needed = "skillfelix_approve" if source.kind == "skillfelix" else "workflows_approve"
        if actor.role != "admin" and needed not in actor.permissions:
            raise HTTPException(403, "Permission denied")
    try:
        run = decide_approval(run_id, body.decision, body.note, body.edited_draft, actor.username)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    if run is None:
        raise HTTPException(404, "Run not found")
    return run_dict(run)


@app.get("/api/skillfelix/runs/{run_id}/video")
def skillfelix_video(run_id: str, actor: Principal = Depends(require_permission("skillfelix_view"))):
    with SessionLocal() as session:
        run = session.get(Run, run_id)
        if not run or run.kind != "skillfelix" or not run.result or not run.result.get("video"):
            raise HTTPException(404, "Video not found")
    path = Path(os.getenv("MEDIA_ROOT", "/media")) / f"{run_id}.mp4"
    if not path.is_file():
        raise HTTPException(404, "Video file unavailable")
    return FileResponse(path, media_type="video/mp4", filename=f"skillfelix-{run_id}.mp4")


@app.get("/api/validation")
def validation(_: Principal = Depends(require_permission("integrations_view"))):
    try:
        return json.loads(Path("/status/validation.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {"result": "not_run", "checks": [], "started_at": None, "finished_at": None}
