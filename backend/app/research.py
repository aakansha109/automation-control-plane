import json
import os
from pathlib import Path
from uuid import UUID, uuid4


def queue_root() -> Path:
    root = Path(os.getenv("RESEARCH_QUEUE_DIR", "/research-queue"))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def submit(query: str, actor: str) -> dict:
    root = queue_root()
    pending = sum(not path.with_name(path.name.replace('.request.json', '.result.json')).exists() for path in root.glob('*.request.json'))
    if pending >= 10:
        raise ValueError("Research queue is full. Wait for current jobs to finish.")
    job = {"id": str(uuid4()), "query": query.strip(), "actor": actor, "state": "queued"}
    path = root / f"{job['id']}.request.json"
    temp = root / f"{job['id']}.partial"
    with temp.open("x") as stream:
        json.dump(job, stream)
    temp.chmod(0o600)
    temp.replace(path)
    return {"id": job["id"], "query": job["query"], "state": job["state"]}


def read(job_id: str, actor: str, admin: bool) -> dict | None:
    try:
        if str(UUID(job_id)) != job_id:
            return None
    except ValueError:
        return None
    root = queue_root()
    path = root / f"{job_id}.request.json"
    if not path.is_file():
        return None
    job = json.loads(path.read_text())
    if job["actor"] != actor and not admin:
        return None
    result = root / f"{job_id}.result.json"
    if result.is_file():
        return json.loads(result.read_text())
    return {"id": job_id, "query": job["query"], "state": "queued"}
