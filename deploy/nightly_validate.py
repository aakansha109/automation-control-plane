"""Repeat safe synthetic end-to-end checks against the live HTTPS service."""

import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
from pathlib import Path
import struct
import time
from urllib.request import Request, urlopen


settings = dict(line.split("=", 1) for line in Path("/opt/automation-control/.env").read_text().splitlines() if "=" in line)
base = f"https://{settings['PUBLIC_HOST']}"
report = {"started_at": datetime.now(timezone.utc).isoformat(), "checks": [], "result": "failed"}


def call(path, method="GET", payload=None, token=None, binary=False):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=30) as response:
        return response.status, response.read() if binary else json.load(response)


def check(name, condition):
    if not condition:
        raise AssertionError(name)
    report["checks"].append({"name": name, "result": "passed"})


def totp():
    secret = base64.b32decode(settings["APP_TOTP_SECRET"] + "=" * (-len(settings["APP_TOTP_SECRET"]) % 8))
    digest = hmac.new(secret, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000:06d}"


try:
    check("https_database_health", call("/api/health")[1] == {"status": "ok"})
    with urlopen(base + "/", timeout=20) as response:
        check("react_frontend", response.status == 200 and b"<div id=\"root\"" in response.read())
    token = call("/api/login", "POST", {"username": "admin", "password": settings["APP_PASSWORD"], "code": totp()})[1]["token"]
    check("admin_login", call("/api/me", token=token)[1]["role"] == "admin")
    check("team_management", call("/api/users", token=token)[0] == 200)
    check("integration_status", call("/api/integrations", token=token)[0] == 200)
    check("host_tool_status", call("/api/integrations/host", token=token)[0] == 200)
    source = "Setup time is before the clock edge; hold time is after the clock edge. Synthetic teaching sample only."
    run = call("/api/runs", "POST", {"kind": "skillfelix", "account_id": "overnight-validation", "data": {"source_text": source, "rights": "synthetic_demo"}}, token)[1]
    report["run_id"] = run["id"]
    for _ in range(90):
        time.sleep(2)
        run = call(f"/api/runs/{run['id']}", token=token)[1]
        if run["state"] in {"pending_approval", "failed"}:
            break
    check("skillfelix_worker", run["state"] == "pending_approval")
    check("content_packet", bool(run["result"]["article"] and run["result"]["social_copy"] and run["result"]["seo"]))
    _, video = call(f"/api/skillfelix/runs/{run['id']}/video", token=token, binary=True)
    check("video_mp4", video[4:8] == b"ftyp" and hashlib.sha256(video).hexdigest() == run["result"]["video"]["sha256"])
    call(f"/api/runs/{run['id']}/decision", "POST", {"decision": "approved", "note": "Automated synthetic validation only"}, token)
    for _ in range(30):
        time.sleep(1)
        run = call(f"/api/runs/{run['id']}", token=token)[1]
        if run["state"] == "completed":
            break
    check("approval_audit", run["state"] == "completed" and run["audit"][-1]["event"] == "manual_action_ready")
    job = call("/api/research", "POST", {"query": "FastAPI FFmpeg content automation"}, token)[1]
    for _ in range(35):
        time.sleep(2)
        job = call(f"/api/research/{job['id']}", token=token)[1]
        if job["state"] != "queued":
            break
    check("agent_reach_public_research", job["state"] == "completed")
    report["result"] = "passed"
except Exception as exc:
    report["error"] = str(exc)[:400]
finally:
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    directory = Path("/var/log/automation-control")
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / f"validation-{datetime.now(timezone.utc):%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(report, indent=2))
    path.chmod(0o600)
    public_path = Path("/opt/automation-control/runtime-status/validation.json")
    public_path.parent.mkdir(exist_ok=True)
    temp = public_path.with_suffix(".partial")
    temp.write_text(json.dumps(report, indent=2))
    temp.chmod(0o644)
    temp.replace(public_path)
    print(json.dumps({"result": report["result"], "checks": len(report["checks"]), "report": str(path)}))
    if report["result"] != "passed":
        raise SystemExit(1)
