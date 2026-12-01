"""Exercise the public HTTPS API without printing deployment credentials."""

import base64
import hashlib
import hmac
import json
from pathlib import Path
import struct
import time
from urllib.request import Request, urlopen


settings = dict(line.split("=", 1) for line in Path("/opt/automation-control/.env").read_text().splitlines() if "=" in line)
base = f"https://{settings['PUBLIC_HOST']}"
secret = base64.b32decode(settings["APP_TOTP_SECRET"] + "=" * (-len(settings["APP_TOTP_SECRET"]) % 8))
counter = int(time.time()) // 30
digest = hmac.new(secret, struct.pack(">Q", counter), hashlib.sha1).digest()
offset = digest[-1] & 15
code = f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000:06d}"


def call(path, method="GET", payload=None, token=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=10) as response:
        return response.status, json.load(response)


assert call("/api/health")[1] == {"status": "ok"}
status, login = call("/api/login", "POST", {"password": settings["APP_PASSWORD"], "code": code})
assert status == 200
token = login["token"]
status, run = call("/api/runs", "POST", {
    "kind": "linkedin", "account_id": "deployment-smoke", "data": {"topic": "Deployment verification"}
}, token)
assert status == 201 and run["state"] == "queued"
run_id = run["id"]
for _ in range(30):
    time.sleep(1)
    _, run = call(f"/api/runs/{run_id}", token=token)
    if run["state"] == "pending_approval":
        break
assert run["state"] == "pending_approval", run["state"]
assert run["result"]["agent"] == "LinkedIn agent"
status, _ = call(f"/api/runs/{run_id}/decision", "POST", {
    "decision": "approved", "note": "Deployment smoke test", "edited_draft": "Verified draft"
}, token)
assert status == 200
for _ in range(30):
    time.sleep(1)
    _, run = call(f"/api/runs/{run_id}", token=token)
    if run["state"] == "completed":
        break
assert run["state"] == "completed", run["state"]
assert run["result"]["draft"] == "Verified draft"
assert run["result"]["execution_status"] == "ready_for_manual_action"
assert run["audit"][-1]["event"] == "manual_action_ready"
print(f"HTTPS login, worker, approval and audit passed; run {run_id}")
