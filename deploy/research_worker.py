"""Execute bounded public GitHub searches. Never accepts a shell command or URL."""
import json
from pathlib import Path
import subprocess
from datetime import datetime, timezone
from uuid import UUID

root = Path("/opt/automation-control/research-queue")
root.mkdir(mode=0o700, exist_ok=True)
processed = 0
for path in sorted(root.glob("*.request.json")):
    if processed >= 5:
        break
    result_path = path.with_name(path.name.replace(".request.json", ".result.json"))
    if result_path.exists() or path.is_symlink():
        continue
    try:
        request = json.loads(path.read_text())
        job_id = str(UUID(request["id"]))
        if path.name != f"{job_id}.request.json" or not isinstance(request["query"], str) or not 1 <= len(request["query"].strip()) <= 300:
            continue
        processed += 1
        response = subprocess.run(["runuser", "-u", "appuser", "--", "/home/appuser/.local/bin/agent-reach", "github", "search", request["query"], "--limit", "5", "--timeout", "20"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        data = json.loads(response.stdout)
        result = {"id": job_id, "query": request["query"], "state": "completed" if response.returncode == 0 and data.get("ok") else "failed", "items": [{"title": item.get("title", ""), "url": item.get("url", ""), "text": item.get("text", "")[:1000]} for item in data.get("items", [])[:5]], "backend": data.get("backend"), "error": (data.get("error") or {}).get("message"), "finished_at": datetime.now(timezone.utc).isoformat()}
    except Exception:
        result = {"id": path.name.removesuffix(".request.json"), "state": "failed", "items": [], "error": "Research execution failed"}
    temp = result_path.with_suffix(".partial")
    temp.write_text(json.dumps(result))
    temp.chmod(0o600)
    temp.replace(result_path)
