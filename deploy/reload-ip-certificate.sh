#!/bin/sh
set -eu
cd /opt/automation-control
/usr/bin/docker compose -f compose.yaml -f compose.ip.yaml exec -T web caddy reload --config /etc/caddy/Caddyfile
