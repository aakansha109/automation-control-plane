#!/bin/bash
set -eu
[ "$(id -u)" -eq 0 ] || { echo 'Run this installer as root'; exit 1; }
install -d -o appuser -g appuser /home/appuser/.local /home/appuser/.local/share /home/appuser/.local/bin
if [ ! -x /opt/automation-tools/bin/uv ]; then
    python3 -m pip install --prefix /opt/automation-tools uv
fi
if [ ! -x /opt/automation-tools/node-v22.23.4/bin/node ]; then
    task_tmp=$(mktemp -d /tmp/automation-node.XXXXXX)
    curl -fsSL --max-time 120 https://nodejs.org/dist/v22.23.4/node-v22.23.4-linux-x64.tar.xz -o "$task_tmp/node.tar.xz"
    curl -fsSL --max-time 60 https://nodejs.org/dist/v22.23.4/SHASUMS256.txt -o "$task_tmp/SHASUMS256.txt"
    python3 - "$task_tmp" <<'PY'
from pathlib import Path
import hashlib,sys
root=Path(sys.argv[1])
expected=next(line.split()[0] for line in (root/'SHASUMS256.txt').read_text().splitlines() if line.endswith('node-v22.23.4-linux-x64.tar.xz'))
assert hashlib.sha256((root/'node.tar.xz').read_bytes()).hexdigest()==expected, 'Node checksum mismatch'
PY
    mkdir -p /opt/automation-tools/node-v22.23.4
    tar -xJf "$task_tmp/node.tar.xz" --strip-components=1 -C /opt/automation-tools/node-v22.23.4
fi
runuser -u appuser -- /opt/automation-tools/bin/uv tool install --python 3.12 https://github.com/Panniantong/Agent-Reach/releases/latest/download/agent-reach.zip
runuser -u appuser -- /home/appuser/.local/bin/agent-reach version
runuser -u appuser -- env PATH="/opt/automation-tools/node-v22.23.4/bin:$PATH" npm install --prefix /home/appuser/.local/share/rea rea-agents@latest
rea_wrapper=$(mktemp /home/appuser/.local/bin/rea.XXXXXX)
cat > "$rea_wrapper" <<'EOF'
#!/bin/sh
exec /opt/automation-tools/node-v22.23.4/bin/node /home/appuser/.local/share/rea/node_modules/rea-agents/scripts/rea.mjs "$@"
EOF
chmod 755 "$rea_wrapper"
chown appuser:appuser "$rea_wrapper"
mv -T "$rea_wrapper" /home/appuser/.local/bin/rea
runuser -u appuser -- /home/appuser/.local/bin/rea --version
