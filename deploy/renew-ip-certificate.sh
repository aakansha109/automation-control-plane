#!/bin/sh
set -eu

ip=YOUR_SERVER_IP
cert=/etc/letsencrypt/live/$ip/fullchain.pem
before=$(readlink -f "$cert")

podman run --rm \
  -v /etc/letsencrypt:/etc/letsencrypt \
  -v /var/lib/letsencrypt:/var/lib/letsencrypt \
  -v /var/log/letsencrypt:/var/log/letsencrypt \
  -v /opt/automation-control/certbot-webroot:/var/www/certbot \
  docker.io/certbot/certbot:latest renew --non-interactive --quiet

after=$(readlink -f "$cert")
if [ "$before" != "$after" ]; then
  podman exec automation-control_web_1 caddy reload --force --config /etc/caddy/Caddyfile
fi
