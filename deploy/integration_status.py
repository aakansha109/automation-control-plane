"""Write a safe host CLI readiness snapshot for the read-only dashboard mount."""

import json
from pathlib import Path
import re
import subprocess
from datetime import datetime, timezone


def run(args, user=None):
    if user:
        args = ["runuser", "-u", user, "--", *args]
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15)
        return result.returncode, (result.stdout + result.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 127, ""


def version(args, user=None):
    code, output = run(args, user)
    if code:
        return None
    match = re.search(r"\d+(?:\.\d+){1,3}", output)
    return match.group(0) if match else "installed"


codex_version = version(["codex", "--version"])
claude_version = version(["claude", "--version"])
reach_version = version(["/home/appuser/.local/bin/agent-reach", "version"], "appuser")
rea_version = version(["/home/appuser/.local/bin/rea", "--version"], "appuser")
codex_code, codex_output = run(["codex", "login", "status"], "appuser") if codex_version else (127, "")
claude_code, claude_output = run(["claude", "auth", "status"], "appuser") if claude_version else (127, "")
try:
    claude_connected = claude_code == 0 and json.loads(claude_output).get("loggedIn") is True
except (ValueError, AttributeError):
    claude_connected = False
data = {
    "checked_at": datetime.now(timezone.utc).isoformat(),
    "codex": {"version": codex_version, "account_connected": codex_code == 0 and "not logged" not in codex_output.lower()},
    "claude": {"version": claude_version, "account_connected": claude_connected},
    "agent_reach": {"version": reach_version},
    "rea": {"version": rea_version},
}
path = Path("/opt/automation-control/runtime-status/status.json")
path.parent.mkdir(exist_ok=True)
temp = path.with_suffix(".partial")
temp.write_text(json.dumps(data))
temp.chmod(0o644)
temp.replace(path)
print(json.dumps({"updated": str(path), "connected": {name: item.get("account_connected", False) for name, item in data.items() if isinstance(item, dict)}}))
