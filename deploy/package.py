"""Create a deployable source archive without caches, local data, or secrets."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


root = Path(__file__).resolve().parents[1]
destination = root / "deploy" / "automation-control.zip"
excluded_dirs = {".git", ".venv", "node_modules", "dist", "__pycache__", ".pytest_cache", "artifacts"}
excluded_files = {".env", "known_hosts", "automation-control.zip", "remote_cleanup.py", "status.json", "validation.json"}

with ZipFile(destination, "w", ZIP_DEFLATED) as archive:
    for path in root.rglob("*"):
        if not path.is_file() or any(part in excluded_dirs for part in path.parts):
            continue
        if path.name in excluded_files or path.suffix in {".db", ".pyc", ".tsbuildinfo"} or ".db-" in path.name:
            continue
        if "research-queue" in path.parts and path.suffix == ".json":
            continue
        archive.write(path, path.relative_to(root))

print(destination)
