#!/bin/bash
# Ask for a Cloudflare tunnel token (not echoed), store it in /opt/garbagego/.env,
# then (re)start the tunnel-named service. Run with sudo.
set -euo pipefail
cd /opt/garbagego
read -rsp "Cloudflare tunnel token: " TOKEN; echo
TOKEN=$(printf '%s' "$TOKEN" | xargs)   # trim
TOKEN=${TOKEN##* }                      # pasted the whole "cloudflared ... <token>" line: keep the last word
[ -n "$TOKEN" ] || { echo "empty token, nothing changed"; exit 1; }
sed -i '/^TUNNEL_TOKEN=/d' .env
printf 'TUNNEL_TOKEN=%s\n' "$TOKEN" >> .env
docker compose --profile tunnel-named up -d --no-deps --force-recreate tunnel-named
sleep 10
docker compose --profile tunnel-named logs tunnel-named --tail 30 2>&1 \
  | grep -E 'Registered tunnel connection|ERR|not valid|Unauthorized' | sed -E 's/^[^|]*\| //' || echo "no connection line yet: sudo docker compose --profile tunnel-named logs tunnel-named"
