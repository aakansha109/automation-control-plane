import os
from pathlib import Path
import tempfile

os.environ["APP_PASSWORD"] = "test-password"
os.environ["APP_SECRET"] = "test-secret-with-at-least-thirty-two-chars"
os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.gettempdir()) / 'automation-control-test.db'}"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import delete  # noqa: E402
from datetime import timedelta  # noqa: E402

from app.db import Approval, Audit, Run, User, IntegrationCredential, SessionLocal, utcnow  # noqa: E402
from app.main import app  # noqa: E402
from app.service import run_once  # noqa: E402


def reset_database():
    with SessionLocal.begin() as session:
        session.execute(delete(Audit))
        session.execute(delete(Approval))
        session.execute(delete(Run))
        session.execute(delete(User))
        session.execute(delete(IntegrationCredential))


def test_approval_gate_and_audit_survive_new_client(monkeypatch):
    monkeypatch.setattr("app.email_ai.ask", lambda provider, prompt: {"provider": "anthropic", "model": "mock-claude", "answer": "Thank you for highlighting this urgent request. Could you please share the specific review requirements and deadline so that we can respond appropriately?"})
    with TestClient(app) as client:
        reset_database()
        assert client.get("/api/runs").status_code == 401
        assert client.post("/api/login", json={"password": "wrong"}).status_code == 401
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        created = client.post("/api/runs", headers=headers, json={
            "kind": "email", "account_id": "mail-A", "data": {
                "from_address": "sender@example.com", "subject": "Urgent review", "body": "Please look today"
            }
        })
        assert created.status_code == 201
        run_id = created.json()["id"]
        assert created.json()["state"] == "queued"
        assert run_once()
        waiting = client.get(f"/api/runs/{run_id}", headers=headers).json()
        assert waiting["state"] == "pending_approval"
        assert waiting["result"]["priority"] == "high"
        assert waiting["result"].get("execution_status") is None
        assert [item["event"] for item in waiting["audit"]] == ["run_created", "job_claimed", "agent_completed", "approval_requested"]

    # A new API client still sees the persisted approval and can decide it.
    with TestClient(app) as client:
        decided = client.post(f"/api/runs/{run_id}/decision", headers=headers, json={
            "decision": "approved", "note": "Reviewed", "edited_draft": "Approved edited reply"
        })
        assert decided.status_code == 200
        assert client.post(f"/api/runs/{run_id}/decision", headers=headers, json={"decision": "approved"}).status_code == 409
        assert run_once()
        final = client.get(f"/api/runs/{run_id}", headers=headers).json()
        assert final["state"] == "completed"
        assert final["result"]["draft"] == "Approved edited reply"
        assert final["result"]["execution_status"] == "ready_for_manual_action"
        assert final["audit"][-1]["event"] == "manual_action_ready"


def test_cross_agent_review_can_be_rejected_without_action():
    with TestClient(app) as client:
        reset_database()
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        created = client.post("/api/runs", headers=headers, json={
            "kind": "candidate_outreach", "account_id": "recruiting-A", "data": {
                "candidate_name": "Alex", "role": "Engineer", "job_requirements": "Python FastAPI",
                "resume_text": "Alex uses Python for API work"
            }
        })
        assert created.status_code == 201
        run_id = created.json()["id"]
        assert run_once()
        waiting = client.get(f"/api/runs/{run_id}", headers=headers).json()
        assert waiting["result"]["score"] == 50
        assert waiting["result"]["handoffs"] == ["Recruitment agent", "Email agent"]
        assert "Python" not in waiting["result"]["missing_terms"]
        assert client.post(f"/api/runs/{run_id}/decision", headers=headers, json={"decision": "rejected"}).status_code == 200
        assert client.get(f"/api/runs/{run_id}", headers=headers).json()["state"] == "rejected"
        assert run_once() is False


def test_validation_and_account_filter():
    with TestClient(app) as client:
        reset_database()
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/runs", headers=headers, json={
            "kind": "email", "account_id": "a", "data": {"subject": "Missing fields"}
        }).status_code == 422
        for account in ("a", "b"):
            assert client.post("/api/runs", headers=headers, json={
                "kind": "linkedin", "account_id": account, "data": {"topic": "Learning"}
            }).status_code == 201
        filtered = client.get("/api/runs?account_id=a", headers=headers).json()
        assert len(filtered) == 1
        assert filtered[0]["account_id"] == "a"


def test_totp_login(monkeypatch):
    import base64
    from app import security

    secret = base64.b32encode(b"12345678901234567890").decode().rstrip("=")
    monkeypatch.setattr(security, "APP_TOTP_SECRET", secret)
    monkeypatch.setattr(security.time, "time", lambda: 59)
    with TestClient(app) as client:
        assert client.post("/api/login", json={"password": "test-password"}).status_code == 401
        assert client.post("/api/login", json={"password": "test-password", "code": "000000"}).status_code == 401
        assert client.post("/api/login", json={"password": "test-password", "code": "287082"}).status_code == 200


def test_expired_worker_lease_is_recovered(monkeypatch):
    monkeypatch.setattr('app.linkedin_ai.generate_linkedin', lambda data: {'agent': 'LinkedIn AI Agent V2', 'summary': 'Test draft', 'draft': 'Synthetic LinkedIn test draft for Engineering mentorship.', 'provider': 'anthropic', 'model': 'mock-model', 'generation_mode': 'ai', 'next_action': 'Review manually.'})
    with TestClient(app) as client:
        reset_database()
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        run_id = client.post("/api/runs", headers=headers, json={
            "kind": "linkedin", "account_id": "social-A", "data": {"topic": "Engineering mentorship"}
        }).json()["id"]
        with SessionLocal.begin() as session:
            run = session.get(Run, run_id)
            run.state = "running"
            run.lease_until = utcnow() - timedelta(minutes=1)
        assert run_once()
        recovered = client.get(f"/api/runs/{run_id}", headers=headers).json()
        assert recovered["state"] == "pending_approval"
        assert recovered["attempts"] == 1


def test_hr_login_permissions_and_revocation(monkeypatch):
    import base64
    import hashlib
    import hmac
    import struct
    from app import security
    monkeypatch.setattr(security.time, "time", lambda: 59)
    with TestClient(app) as client:
        reset_database()
        admin = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        admin_headers = {"Authorization": f"Bearer {admin}"}
        created = client.post("/api/users", headers=admin_headers, json={"username": "hr_user", "password": "strong-test-password", "permissions": ["workflows_view", "skillfelix_view"]})
        assert created.status_code == 201
        secret = base64.b32decode(created.json()["totp_secret"] + "=" * (-len(created.json()["totp_secret"]) % 8))
        digest = hmac.new(secret, struct.pack(">Q", 1), hashlib.sha1).digest()
        offset = digest[-1] & 15
        code = f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000:06d}"
        assert client.post("/api/login", json={"username": "hr_user", "password": "strong-test-password"}).status_code == 401
        hr = client.post("/api/login", json={"username": "hr_user", "password": "strong-test-password", "code": code}).json()["token"]
        hr_headers = {"Authorization": f"Bearer {hr}"}
        assert client.get("/api/me", headers=hr_headers).json()["role"] == "hr"
        assert client.post("/api/runs", headers=hr_headers, json={"kind": "linkedin", "account_id": "x", "data": {"topic": "x"}}).status_code == 403
        assert client.get("/api/users", headers=hr_headers).status_code == 403
        assert client.put("/api/users/hr_user", headers=admin_headers, json={"permissions": ["workflows_view"], "active": True}).status_code == 200
        assert client.get("/api/me", headers=hr_headers).status_code == 401


def test_skillfelix_synthetic_render_approval_and_media(monkeypatch, tmp_path):
    from app import video
    monkeypatch.setenv("MEDIA_ROOT", str(tmp_path))
    def fake_render(run_id):
        (tmp_path / f"{run_id}.mp4").write_bytes(b"synthetic mp4 test bytes")
        return {"sha256": "abc", "bytes": 24, "duration_seconds": 12, "format": "mp4", "status": "rendered"}
    monkeypatch.setattr(video, "render_pilot", fake_render)
    with TestClient(app) as client:
        reset_database()
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        data = {"source_text": "Setup time is before the clock edge; hold time is after the clock edge. Synthetic teaching sample only.", "rights": "synthetic_demo"}
        assert client.post("/api/runs", headers=headers, json={"kind": "skillfelix", "account_id": "skillfelix", "data": {**data, "rights": "external"}}).status_code == 422
        created = client.post("/api/runs", headers=headers, json={"kind": "skillfelix", "account_id": "skillfelix", "data": data})
        assert created.status_code == 201
        run_id = created.json()["id"]
        assert run_once()
        run = client.get(f"/api/runs/{run_id}", headers=headers).json()
        assert run["state"] == "pending_approval"
        assert run["result"]["video"]["status"] == "rendered"
        assert "synthetic" in run["result"]["summary"].lower()
        assert client.get(f"/api/skillfelix/runs/{run_id}/video").status_code == 401
        assert client.get(f"/api/skillfelix/runs/{run_id}/video", headers=headers).status_code == 200
        assert client.post(f"/api/runs/{run_id}/decision", headers=headers, json={"decision": "approved", "edited_draft": "changed"}).status_code == 409
        assert client.post(f"/api/runs/{run_id}/decision", headers=headers, json={"decision": "approved"}).status_code == 200
        assert run_once()
        assert client.get(f"/api/runs/{run_id}", headers=headers).json()["state"] == "completed"


def test_provider_key_is_verified_and_not_returned(monkeypatch):
    from app import integrations
    def fake_request(url, headers, payload=None):
        if payload is None:
            return {"data": []}
        return {"output": [{"content": [{"type": "output_text", "text": "verified response"}]}]}
    monkeypatch.setattr(integrations, "request_json", fake_request)
    with TestClient(app) as client:
        reset_database()
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/integrations/openai", headers=headers, json={"api_key": "test-key"}).status_code == 200
        listing = client.get("/api/integrations", headers=headers).json()
        assert listing[0]["connected"] is True
        assert "test-key" not in str(listing)
        with SessionLocal() as session:
            assert "test-key" not in session.get(IntegrationCredential, "openai").encrypted_key
        answer = client.post("/api/integrations/openai/ask", headers=headers, json={"prompt": "test"})
        assert answer.status_code == 200
        assert answer.json()["answer"] == "verified response"


def test_hr_actions_record_operator_and_cannot_cross_into_skillfelix(monkeypatch):
    monkeypatch.setattr("app.linkedin_ai.generate_linkedin", lambda data: {"agent": "LinkedIn AI Agent V2", "summary": "Synthetic test post", "draft": "Professional engineering recruitment announcement for testing.", "provider": "anthropic", "model": "mock-model", "generation_mode": "ai", "next_action": "Review manually."})
    from app.security import hash_password, issue_token
    with TestClient(app) as client:
        reset_database()
        with SessionLocal.begin() as session:
            session.add(User(username="hr_operator", password_hash=hash_password("test-only-password"), role="hr", permissions=["workflows_view", "workflows_create", "workflows_approve"], active=True, totp_secret="TEST", token_version=1))
        headers = {"Authorization": f"Bearer {issue_token('hr_operator', 1)}"}
        run_id = client.post("/api/runs", headers=headers, json={"kind": "linkedin", "account_id": "hr", "data": {"topic": "Training"}}).json()["id"]
        assert run_once()
        assert client.post(f"/api/runs/{run_id}/decision", headers=headers, json={"decision": "approved"}).status_code == 200
        run = client.get(f"/api/runs/{run_id}", headers=headers).json()
        assert run["audit"][0]["actor"] == "hr_operator"
        assert run["audit"][-1]["actor"] == "hr_operator"
        assert len(run["audit"][-1]["detail"]["packet_sha256"]) == 64
        assert client.get(f"/api/skillfelix/runs/{run_id}/video", headers=headers).status_code == 403
        assert client.get("/api/integrations", headers=headers).status_code == 403
        assert client.post("/api/users", headers=headers, json={"username": "other", "password": "test-only-password", "permissions": []}).status_code == 403


def test_default_hr_username_can_be_created():
    with TestClient(app) as client:
        reset_database()
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        created = client.post("/api/users", headers={"Authorization": f"Bearer {token}"}, json={"username": "hr", "password": "valid-test-password", "permissions": ["workflows_view"]})
        assert created.status_code == 201


def test_research_queue_is_authenticated_and_scoped(monkeypatch, tmp_path):
    import json
    from app.security import hash_password, issue_token
    monkeypatch.setenv("RESEARCH_QUEUE_DIR", str(tmp_path))
    with TestClient(app) as client:
        reset_database()
        assert client.post("/api/research", json={"query": "test"}).status_code == 401
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        created = client.post("/api/research", headers=headers, json={"query": "FastAPI FFmpeg"})
        assert created.status_code == 201
        job_id = created.json()["id"]
        assert client.get(f"/api/research/{job_id}", headers=headers).json()["state"] == "queued"
        assert client.get("/api/research/invalid-id", headers=headers).status_code == 404
        (tmp_path / f"{job_id}.result.json").write_text(json.dumps({"id": job_id, "state": "completed", "items": []}))
        assert client.get(f"/api/research/{job_id}", headers=headers).json()["state"] == "completed"
        with SessionLocal.begin() as session:
            session.add(User(username="other", password_hash=hash_password("test-only-password"), role="hr", permissions=["research_use"], active=True, totp_secret="TEST", token_version=1))
        other = {"Authorization": f"Bearer {issue_token('other', 1)}"}
        assert client.get(f"/api/research/{job_id}", headers=other).status_code == 404


def test_email_ai_failure_is_not_retried(monkeypatch):
    def fake_failure(data):
        raise RuntimeError("Synthetic Claude failure")

    monkeypatch.setattr(
        "app.email_ai.generate_email", fake_failure
    )

    with TestClient(app) as client:
        reset_database()

        token = client.post(
            "/api/login",
            json={"password": "test-password"}
        ).json()["token"]

        headers = {"Authorization": f"Bearer {token}"}

        created = client.post(
            "/api/runs",
            headers=headers,
            json={
                "kind": "email",
                "account_id": "email-failure-test",
                "data": {
                    "from_address": "test@example.com",
                    "subject": "Test request",
                    "body": "Please review this test email."
                }
            }
        )

        assert created.status_code == 201

        run_id = created.json()["id"]

        assert run_once()

        result = client.get(
            f"/api/runs/{run_id}",
            headers=headers
        ).json()

        assert result["state"] == "failed"
        assert result["attempts"] == 1
        assert run_once() is False
