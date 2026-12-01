"""Provision the requested HR operator and verify every draft lane over public HTTPS."""

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import struct
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

settings = dict(line.split("=", 1) for line in Path("/opt/automation-control/.env").read_text().splitlines() if "=" in line)
base = f"https://{settings['PUBLIC_HOST']}"
report = {"started_at": datetime.now(timezone.utc).isoformat(), "checks": [], "result": "failed", "runs": []}


def code(value):
    secret = base64.b32decode(value + "=" * (-len(value) % 8))
    digest = hmac.new(secret, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000:06d}"


def call(path, method="GET", payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request(base + path, data=json.dumps(payload).encode() if payload is not None else None, headers=headers, method=method), timeout=30) as response:
            return response.status, json.load(response)
    except HTTPError as exc:
        return exc.code, json.load(exc)


def check(name, passed):
    if not passed:
        raise AssertionError(name)
    report["checks"].append({"name": name, "result": "passed"})


def wait_for(run_id, expected, token):
    for _ in range(60):
        run = call(f"/api/runs/{run_id}", token=token)[1]
        if run.get("state") in expected:
            return run
        time.sleep(1)
    return run


try:
    status, login = call("/api/login", "POST", {"username": "admin", "password": settings["APP_PASSWORD"], "code": code(settings["APP_TOTP_SECRET"])})
    check("admin_mfa_login", status == 200)
    admin = login["token"]
    check("invalid_token_rejected", call("/api/me", token="invalid")[0] == 401)
    hr_path = Path("/etc/automation-control/hr-first-login.json")
    existing = call("/api/users", token=admin)[1]
    if not any(user["username"] == "hr" for user in existing):
        password = secrets.token_urlsafe(20)
        status, hr = call("/api/users", "POST", {"username": "hr", "password": password, "permissions": ["workflows_view", "workflows_create", "skillfelix_view", "skillfelix_create"]}, admin)
        check("hr_provisioned", status == 201)
        hr_path.write_text(json.dumps({"username": "hr", "password": password, "totp_secret": hr["totp_secret"]}, indent=2))
        hr_path.chmod(0o600)
    credentials = json.loads(hr_path.read_text())
    status, hr_login = call("/api/login", "POST", {**{key: credentials[key] for key in ("username", "password")}, "code": code(credentials["totp_secret"])})
    check("hr_mfa_login", status == 200)
    hr_token = hr_login["token"]
    check("hr_user_management_denied", call("/api/users", token=hr_token)[0] == 403)
    check("hr_integrations_denied", call("/api/integrations", token=hr_token)[0] == 403)
    payloads = {
        "email": {"from_address": "synthetic@example.test", "subject": "Today: synthetic verification", "body": "This is a synthetic test message."},
        "linkedin": {"topic": "Synthetic engineering training validation"},
        "recruitment": {"job_requirements": "Python FastAPI", "resume_text": "Synthetic candidate uses Python."},
        "candidate_outreach": {"candidate_name": "Synthetic Candidate", "role": "Test engineer", "job_requirements": "Python FastAPI", "resume_text": "Synthetic candidate uses Python."},
    }
    for kind, data in payloads.items():
        status, run = call("/api/runs", "POST", {"kind": kind, "account_id": "acceptance-synthetic", "data": data}, hr_token)
        check(f"{kind}_created", status == 201)
        run = wait_for(run["id"], {"pending_approval", "failed"}, hr_token)
        check(f"{kind}_worker", run["state"] == "pending_approval")
        check(f"{kind}_actor", run["audit"][0]["actor"] == "hr")
        check(f"{kind}_hr_approval_denied", call(f"/api/runs/{run['id']}/decision", "POST", {"decision": "approved"}, hr_token)[0] == 403)
        decision = "rejected" if kind == "email" else "approved"
        status, _ = call(f"/api/runs/{run['id']}/decision", "POST", {"decision": decision, "note": "Synthetic acceptance verification"}, admin)
        check(f"{kind}_admin_decision", status == 200)
        final = wait_for(run["id"], {"completed", "rejected", "failed"}, admin)
        check(f"{kind}_final_state", final["state"] == ("rejected" if decision == "rejected" else "completed"))
        report["runs"].append({"kind": kind, "id": run["id"], "state": final["state"]})
    status, repos = call("/api/integrations/repos", token=admin)
    check("repository_status_endpoint", status == 200 and len(repos) == 2)
    report["repository_checks"] = repos
    report["result"] = "passed"
except Exception as exc:
    report["error"] = str(exc)[:400]
finally:
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    path = Path("/var/log/automation-control/acceptance-latest.json")
    path.write_text(json.dumps(report, indent=2))
    path.chmod(0o600)
    print(json.dumps({"result": report["result"], "checks": len(report["checks"]), "report": str(path)}))
    if report["result"] != "passed":
        raise SystemExit(1)
