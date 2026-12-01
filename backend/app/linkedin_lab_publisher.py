"""Admin-only LinkedIn Lab member publisher. One approved workflow = one send attempt."""
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ForeignKey, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, Run, Approval, Audit, SessionLocal
from .security import Principal, require_admin

router = APIRouter(prefix="/api/linkedin-lab/publisher", tags=["linkedin-lab-publisher"])
TOKEN_PATH = Path(os.getenv("LINKEDIN_LAB_TOKEN_FILE", "/run/secrets/linkedin_access_token"))
VERSION = os.getenv("LINKEDIN_API_VERSION", "202610")

class PostAttempt(Base):
    __tablename__ = "linkedin_lab_post_attempts"
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("runs.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    post_urn: Mapped[str | None] = mapped_column(String(255))

class ConfirmPublish(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    confirm_publish: bool


def _token():
    if not TOKEN_PATH.is_file():
        raise HTTPException(503, "LinkedIn token is not mounted in the lab API")
    value = TOKEN_PATH.read_text().strip()
    if not value:
        raise HTTPException(503, "LinkedIn token file is empty")
    return value


def _fetch_member(token):
    request = Request("https://api.linkedin.com/v2/userinfo", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        data = json.load(response)
    member_id = data.get("sub", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", member_id):
        raise ValueError("Member identifier is not available")
    return {"sub": member_id, "name": data.get("name", "LinkedIn member")[:100]}


def _send_post(token, member_id, text):
    # Current LinkedIn Posts API. Do not retry an uncertain result.
    body = {
        "author": f"urn:li:person:{member_id}",
        "commentary": text,
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }
    req = Request("https://api.linkedin.com/rest/posts",
                  data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Restli-Protocol-Version": "2.0.0",
        "Linkedin-Version": VERSION,
    })
    with urlopen(req, timeout=25) as response:
        urn = response.headers.get("x-restli-id", "")
        if response.status != 201 or not urn.startswith(("urn:li:share:", "urn:li:ugcPost:")):
            raise ValueError("LinkedIn did not return a confirmed post identifier")
        return urn


@router.get("/status")
def status(_: Principal = Depends(require_admin)):
    try:
        member = _fetch_member(_token())
        return {"connected": True, "name": member["name"],
                "identity_verified": True, "posting_verified": False}
    except HTTPException:
        return {"connected": False, "message": "Token mount missing"}
    except Exception:
        return {"connected": False, "message": "LinkedIn API identity check failed"}


@router.get("/eligible")
def eligible(_: Principal = Depends(require_admin)):
    with SessionLocal() as session:
        approved = list(session.execute(
            select(Run, Approval).join(Approval, Approval.run_id == Run.id).where(
                Run.kind == "linkedin", Run.state == "completed",
                Approval.status == "approved").order_by(Run.created_at.desc()).limit(60)
        ))
        items = []
        for run, approval in approved:
            attempt = session.get(PostAttempt, run.id)
            draft = (run.result or {}).get("draft", "")
            if isinstance(draft, str) and draft.strip():
                items.append({"run_id": run.id, "draft": draft,
                              "publish_status": attempt.status if attempt else "not_published",
                              "post_urn": attempt.post_urn if attempt else None})
        return {"items": items}


@router.post("/publish")
def publish(body: ConfirmPublish, actor: Principal = Depends(require_admin)):
    if body.confirm_publish is not True:
        raise HTTPException(422, "Explicit publishing confirmation is required")
    # Check the token and identity BEFORE reserving the workflow.
    token = _token()
    try:
        member = _fetch_member(token)
    except Exception:
        raise HTTPException(503, "LinkedIn identity check failed") from None
    with SessionLocal.begin() as session:
        run = session.scalar(select(Run).where(Run.id == body.run_id).with_for_update())
        if run is None or run.kind != "linkedin":
            raise HTTPException(404, "LinkedIn workflow not found")
        approval = session.scalar(select(Approval).where(Approval.run_id == run.id))
        if not approval or approval.status != "approved" or run.state != "completed":
            raise HTTPException(409, "Workflow must be approved and completed first")
        if (run.result or {}).get("execution_status") != "ready_for_manual_action":
            raise HTTPException(409, "Workflow not ready for publishing")
        draft = (run.result or {}).get("draft")
        if not isinstance(draft, str) or not 1 <= len(draft.strip()) <= 3000:
            raise HTTPException(422, "Approved post text must be between 1 and 3000 characters")
        if session.get(PostAttempt, run.id):
            raise HTTPException(409, "This workflow already has a publishing attempt. Check LinkedIn before any new action")
        session.add(PostAttempt(run_id=run.id, status="unknown", post_urn=None))
        session.add(Audit(run_id=run.id, actor=actor.username,
                          event="linkedin_publish_requested", detail={"provider": "linkedin"}))
        content = draft.strip()
    # Never automatically retry this request. A timeout may occur after LinkedIn published.
    try:
        urn = _send_post(token, member["sub"], content)
    except (HTTPError, URLError, OSError, ValueError) as exc:
        with SessionLocal.begin() as session:
            attempt = session.get(PostAttempt, body.run_id)
            attempt.status = "unknown"
            session.add(Audit(run_id=body.run_id, actor="linkedin", event="linkedin_publish_unconfirmed",
                              detail={"http_status": getattr(exc, "code", None)}))
        raise HTTPException(502, "Posting not confirmed. Check LinkedIn manually; do not retry this workflow") from None
    with SessionLocal.begin() as session:
        attempt = session.get(PostAttempt, body.run_id)
        attempt.status = "published"
        attempt.post_urn = urn
        session.add(Audit(run_id=body.run_id, actor="linkedin", event="linkedin_published",
                          detail={"post_urn": urn}))
    return {"status": "published", "post_urn": urn, "run_id": body.run_id}
