"""Tests run against the lab's test database with synthetic profiles only."""
import os
import tempfile
from pathlib import Path

os.environ.setdefault("APP_PASSWORD", "test-password")
os.environ.setdefault("APP_SECRET", "test-secret-with-at-least-thirty-two-chars")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{Path(tempfile.gettempdir()) / 'automation-control-test.db'}")

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db import SessionLocal
from app.main import app
from app.security import Principal, current_user, issue_token
from app.linkedin_lab_networking import SavedRules, ReviewItem, NetworkingEvent


def reset():
    with SessionLocal.begin() as session:
        session.execute(delete(NetworkingEvent))
        session.execute(delete(ReviewItem))
        session.execute(delete(SavedRules))


def headers():
    return {"Authorization": f"Bearer {issue_token()}"}


def sample_rules():
    return {
        "enabled": True,
        "job_titles": ["Physical Design Engineer", "STA Engineer"],
        "industries": ["Semiconductors"],
        "locations": ["Noida", "Bengaluru"],
        "skills": ["Innovus", "STA", "PrimeTime"],
        "experience_min": 3,
        "experience_max": 12,
        "min_score": 60,
        "propose_outgoing": True,
        "propose_incoming": True,
    }


def test_admin_rules_persist_matching_and_review():
    with TestClient(app) as client:
        reset()
        assert client.get("/api/linkedin-lab/networking/rules").status_code == 401
        default = client.get("/api/linkedin-lab/networking/rules", headers=headers()).json()
        assert default["version"] == 0
        assert client.post("/api/linkedin-lab/networking/match", headers=headers()).status_code == 409
        saved = client.put("/api/linkedin-lab/networking/rules", headers=headers(), json={"expected_version": 0, "rules": sample_rules()})
        assert saved.status_code == 200, saved.text
        assert saved.json()["version"] == 1
        run = client.post("/api/linkedin-lab/networking/match", headers=headers())
        assert run.status_code == 200, run.text
        assert run.json()["new_proposals"] > 0
        assert run.json()["source"] == "synthetic"
        repeat = client.post("/api/linkedin-lab/networking/match", headers=headers())
        assert repeat.json()["new_proposals"] == 0
        first = client.get("/api/linkedin-lab/networking/queue", headers=headers()).json()["items"][0]
        assert first["status"] == "pending_review"
        approved = client.post(f"/api/linkedin-lab/networking/queue/{first['id']}/decision", headers=headers(), json={"decision": "approve"})
        assert approved.status_code == 200
        assert approved.json()["status"] == "approved_for_manual_action"
        assert client.post(f"/api/linkedin-lab/networking/queue/{first['id']}/decision", headers=headers(), json={"decision": "approve"}).status_code == 409
        assert client.get("/api/linkedin-lab/networking/activity", headers=headers()).json()["events"]


def test_rule_edits_supersede_earlier_proposals_and_reject_age():
    with TestClient(app) as client:
        reset()
        rules = sample_rules()
        assert client.put("/api/linkedin-lab/networking/rules", headers=headers(), json={"expected_version": 0, "rules": {**rules, "age_min": 25}}).status_code == 422
        assert client.put("/api/linkedin-lab/networking/rules", headers=headers(), json={"expected_version": 0, "rules": rules}).status_code == 200
        assert client.post("/api/linkedin-lab/networking/match", headers=headers()).status_code == 200
        first = client.get("/api/linkedin-lab/networking/queue", headers=headers()).json()["items"][0]
        assert client.put("/api/linkedin-lab/networking/rules", headers=headers(), json={"expected_version": 0, "rules": rules}).status_code == 409
        update = client.put("/api/linkedin-lab/networking/rules", headers=headers(), json={"expected_version": 1, "rules": {**rules, "locations": ["Pune"]}})
        assert update.status_code == 200
        assert update.json()["version"] == 2
        old = client.get("/api/linkedin-lab/networking/queue", headers=headers()).json()["items"]
        assert any(item["id"] == first["id"] and item["status"] == "superseded" for item in old)
        assert client.post(f"/api/linkedin-lab/networking/queue/{first['id']}/decision", headers=headers(), json={"decision": "approve"}).status_code == 409


def test_paused_rules_and_role_restrictions():
    with TestClient(app) as client:
        reset()
        app.dependency_overrides[current_user] = lambda: Principal("hr", "hr", frozenset())
        try:
            assert client.get("/api/linkedin-lab/networking/rules").status_code == 403
            assert client.post("/api/linkedin-lab/networking/match").status_code == 403
        finally:
            app.dependency_overrides.clear()
        rules = sample_rules()
        rules["enabled"] = False
        assert client.put("/api/linkedin-lab/networking/rules", headers=headers(), json={"expected_version": 0, "rules": rules}).status_code == 200
        assert client.post("/api/linkedin-lab/networking/match", headers=headers()).status_code == 409
        capabilities = client.get("/api/linkedin-lab/networking/capabilities", headers=headers()).json()
        assert not capabilities["sends_invitations"] and not capabilities["reads_live_linkedin"]
