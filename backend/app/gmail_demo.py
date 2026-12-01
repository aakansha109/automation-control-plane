"""Admin-only Gmail demo: real inbox, approved AI replies and explicit send."""
import base64
import json
import os
import re
from email.header import decode_header, make_header
from pathlib import Path
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession
from .security import Principal, require_admin
from .service import create_run, log
from .db import SessionLocal, Run, Approval
from .gmail_sender import build_raw_email, recipient_from_header
from sqlalchemy import select

router = APIRouter(prefix="/api/gmail-demo", tags=["Gmail demo"])
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly", "https://www.googleapis.com/auth/gmail.send"]
VAULT = Path(os.environ.get("GMAIL_DEMO_VAULT", "/gmail-private"))
BASE = "https://gmail.googleapis.com/gmail/v1/users/me"


def session_for_gmail():
    try:
        key = (VAULT / "gmail.key").read_bytes()
        encrypted = (VAULT / "gmail.token").read_bytes()
        record = json.loads(Fernet(key).decrypt(encrypted))
        if set(record.get("scopes", [])) != set(SCOPES):
            raise ValueError("Unexpected OAuth scope")
        credentials = Credentials.from_authorized_user_info(record, scopes=SCOPES)
        return AuthorizedSession(credentials)
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Gmail demo is not connected; run the local OAuth bootstrap") from None


def request_gmail(session, path, params=None):
    try:
        response = session.get(BASE + path, params=params, timeout=20)
        response.raise_for_status()
        return response.json()
    except Exception:
        raise HTTPException(502, "Gmail request failed; check OAuth authorization") from None


def safe_headers(data):
    values = {}
    for item in data.get("payload", {}).get("headers", []):
        name = item.get("name", "").lower()
        if name in {"from", "subject", "date"}:
            raw = item.get("value", "")
            try:
                raw = str(make_header(decode_header(raw)))
            except Exception:
                pass
            values[name] = raw[:300]
    return values


@router.get("/status")
def status(_: Principal = Depends(require_admin)):
    return {"connected": (VAULT / "gmail.token").is_file(), "mode": "read-and-approved-send", "limit": 5}


@router.get("/messages")
def messages(_: Principal = Depends(require_admin)):
    session = session_for_gmail()
    ids = request_gmail(session, "/messages", {"maxResults": 5, "labelIds": "INBOX"}).get("messages", [])[:5]
    result = []
    for item in ids:
        mid = item.get("id", "")
        if not mid or not mid.isalnum():
            continue
        data = request_gmail(session, "/messages/" + mid, {"format": "metadata", "metadataHeaders": ["From", "Subject", "Date"]})
        result.append({"id": mid, **safe_headers(data)})
    return {"messages": result, "limit": 5}


class QueueRequest(BaseModel):
    message_id: str
    consent_to_claude: bool


@router.post("/queue", status_code=201)
def queue(body: QueueRequest, actor: Principal = Depends(require_admin)):
    if not body.consent_to_claude:
        raise HTTPException(422, "Explicit consent is required before AI processing")
    session = session_for_gmail()
    inbox = request_gmail(session, "/messages", {"maxResults": 5, "labelIds": "INBOX"})
    allowed = {item.get("id") for item in inbox.get("messages", [])[:5]}
    if body.message_id not in allowed or not body.message_id.isalnum():
        raise HTTPException(403, "Message not in the current five-message inbox selection")
    data = request_gmail(session, "/messages/" + body.message_id, {"format": "full"})
    headers = safe_headers(data)
    parts = []
    def visit(part):
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            try:
                parts.append(base64.urlsafe_b64decode(part["body"]["data"] + "===").decode("utf-8", "replace"))
            except Exception:
                pass
        for child in part.get("parts", []):
            visit(child)
    visit(data.get("payload", {}))
    body_text = "\n".join(parts).strip()[:15000]
    if not body_text:
        raise HTTPException(422, "No plain-text body available; HTML and attachments are not processed")
    run = create_run("email", "gmail-demo:" + body.message_id, {
        "from_address": headers.get("from", "Unknown sender"),
        "subject": headers.get("subject", "(no subject)"),
        "body": body_text,
    }, actor.username)
    return {"run_id": run.id, "state": run.state, "message": "Queued for Claude and human approval; no email sent until separately confirmed"}


class SendRequest(BaseModel):
    confirm_send: bool = False


def send_gmail_raw(session, raw: str, thread_id: str | None = None) -> dict:
    payload = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    response = session.post(BASE + "/messages/send", json=payload, timeout=30)
    response.raise_for_status()
    data = response.json()
    if not data.get("id"):
        raise ValueError("Gmail did not return a sent message ID")
    return data


@router.post("/send/{run_id}")
def send_approved(run_id: str, body: SendRequest, actor: Principal = Depends(require_admin)):
    """Send ONCE after a second explicit confirmation, never on workflow approval."""
    if not body.confirm_send:
        raise HTTPException(422, "Confirm the recipient and approved draft before sending")

    # Load and validate before claiming the one-shot send.
    with SessionLocal() as db:
        run = db.get(Run, run_id)
        approval = db.scalar(select(Approval).where(Approval.run_id == run_id))
        if not run:
            raise HTTPException(404, "Run not found")
        if run.kind != "email" or not (run.account_id == "gmail-demo" or run.account_id.startswith("gmail-demo:")):
            raise HTTPException(403, "Only Gmail-created email workflows can be sent")
        if run.state != "completed" or not approval or approval.status != "approved":
            raise HTTPException(409, "Email draft must be fully approved before sending")
        if run.result and run.result.get("gmail_send_status"):
            raise HTTPException(409, "Send already initiated; check the Gmail Sent folder")
        from_header = run.request.get("from_address", "")
        original_subject = run.request.get("subject", "")
        draft = (run.result or {}).get("draft", "")
        source_id = run.account_id.partition(":")[2]

    # For new Gmail workflows, preserve the Gmail thread and verify source sender.
    gmail = session_for_gmail()
    thread_id = None
    message_id = ""
    references = ""
    if source_id:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", source_id):
            raise HTTPException(422, "Invalid Gmail source ID")
        original = request_gmail(gmail, "/messages/" + source_id,
                                 {"format": "metadata", "metadataHeaders": ["From", "Message-ID", "References"]})
        headers = {h.get("name", "").lower(): h.get("value", "") for h in original.get("payload", {}).get("headers", [])}
        try:
            if recipient_from_header(headers.get("from", "")) != recipient_from_header(from_header):
                raise HTTPException(409, "Source Gmail sender does not match approved request")
        except ValueError:
            raise HTTPException(422, "Invalid sender address in original Gmail message") from None
        message_id = headers.get("message-id", "")
        references = headers.get("references", "")
        if message_id:
            thread_id = original.get("threadId")

    try:
        raw, to, subject = build_raw_email(from_header, original_subject, draft,
                                            message_id=message_id, references=references)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

    # Lock and record the attempt before calling Gmail. No blind retries after timeouts.
    with SessionLocal.begin() as db:
        run = db.scalar(select(Run).where(Run.id == run_id).with_for_update())
        if not run or run.state != "completed" or run.kind != "email" or not (run.account_id == "gmail-demo" or run.account_id.startswith("gmail-demo:")):
            raise HTTPException(409, "Run is no longer eligible")
        approval = db.scalar(select(Approval).where(Approval.run_id == run_id))
        if not approval or approval.status != "approved" or (run.result or {}).get("gmail_send_status"):
            raise HTTPException(409, "Send already initiated or not approved")
        run.result = {**run.result, "gmail_send_status": "sending", "gmail_send_to": to,
                      "gmail_send_subject": subject}
        log(db, run_id, "gmail_send_started", actor.username, {"to": to})

    try:
        sent = send_gmail_raw(gmail, raw, thread_id)
    except Exception:
        with SessionLocal.begin() as db:
            run = db.get(Run, run_id)
            run.result = {**run.result, "gmail_send_status": "unknown"}
            log(db, run_id, "gmail_send_status_unknown", actor.username)
        raise HTTPException(502, "Gmail send outcome uncertain. Check the Gmail Sent folder before any retry") from None

    with SessionLocal.begin() as db:
        run = db.get(Run, run_id)
        run.result = {**run.result, "gmail_send_status": "sent",
                      "gmail_sent_message_id": sent["id"],
                      "gmail_sent_thread_id": sent.get("threadId")}
        log(db, run_id, "gmail_sent", actor.username, {"to": to, "gmail_message_id": sent["id"]})
    return {"status": "sent", "to": to, "gmail_message_id": sent["id"], "thread_id": sent.get("threadId")}
