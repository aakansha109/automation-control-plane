#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m compileall -q backend/app backend/tests
python3 - <<'PY2'
from pathlib import Path
main=Path('backend/app/main.py').read_text()
ui=Path('frontend/src/App.tsx').read_text()
for key in ('linkedin_lab_networking.router','linkedin_lab_publisher.router','linkedin_notification_digest.router','linkedin_selected_profiles.router','linkedin_content_studio.router','linkedin_engagement_monitor.router','gmail_demo_router'):
    assert key in main, key
for key in ('LinkedInNetworking','LinkedInPublisher','LinkedInDigest','LinkedInAssistant','LinkedInContentStudio','GmailDemo','SkillFelixStudio'):
    assert key in ui, key
print('Source registration validation passed')
PY2
printf 'Source checks completed. Full E2E tests require a separately configured environment.\n'
