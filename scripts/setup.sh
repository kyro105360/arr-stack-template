#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"

COMPOSE=(docker compose -f compose.yaml -f compose.nvidia.yaml)
if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Docker Engine and the Docker Compose plugin are required in this WSL distribution." >&2
  echo "Install them with ./scripts/install-wsl-docker.sh, then reopen WSL." >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "The Docker daemon is not available. Start it with: sudo systemctl enable --now docker" >&2
  exit 1
fi

python3 scripts/setup-secrets.py

read_env_value() {
  python3 - "$1" <<'PY'
import json
import sys
from pathlib import Path

key = sys.argv[1]
value = ""
for line in Path(".env").read_text().splitlines():
    if line.strip() and not line.lstrip().startswith("#") and "=" in line:
        current, raw = line.split("=", 1)
        if current.strip() == key:
            value = raw.strip()
if len(value) >= 2 and value[0] == value[-1] == "'":
    value = value[1:-1].replace("\\'", "'")
elif len(value) >= 2 and value[0] == value[-1] == '"':
    try:
        value = json.loads(value)
    except json.JSONDecodeError:
        value = value[1:-1]
print(value)
PY
}

OPENVPN_USER="$(read_env_value OPENVPN_USER)"
OPENVPN_PASSWORD="$(read_env_value OPENVPN_PASSWORD)"
PROFILE_ARGS=()
if [[ -n "$OPENVPN_USER" && -n "$OPENVPN_PASSWORD" ]]; then
  PROFILE_ARGS+=(--profile vpn)
elif [[ -n "$OPENVPN_USER" || -n "$OPENVPN_PASSWORD" ]]; then
  echo "VPN credentials are incomplete; Gluetun and qBittorrent will stay off until both are set in .env."
else
  echo "VPN credentials are blank; Gluetun and qBittorrent will stay off. You can add credentials later in .env."
fi

JELLYFIN_DOMAIN="$(sed -n 's/^JELLYFIN_DOMAIN=//p' .env | tail -n1)"
SEERR_DOMAIN="$(sed -n 's/^SEERR_DOMAIN=//p' .env | tail -n1)"
DUCKDNS_SUBDOMAINS="$(sed -n 's/^DUCKDNS_SUBDOMAINS=//p' .env | tail -n1)"
DUCKDNS_TOKEN="$(sed -n 's/^DUCKDNS_TOKEN=//p' .env | tail -n1)"
if [[ -n "$JELLYFIN_DOMAIN" || -n "$SEERR_DOMAIN" || -n "$DUCKDNS_SUBDOMAINS" || -n "$DUCKDNS_TOKEN" ]]; then
  if [[ -z "$JELLYFIN_DOMAIN" || -z "$SEERR_DOMAIN" || -z "$DUCKDNS_SUBDOMAINS" || -z "$DUCKDNS_TOKEN" ]]; then
    echo "Set both domains, DUCKDNS_SUBDOMAINS, and DUCKDNS_TOKEN, or leave all four blank." >&2
    exit 2
  fi
  PROFILE_ARGS+=(--profile proxy)
fi

"${COMPOSE[@]}" "${PROFILE_ARGS[@]}" pull
"${COMPOSE[@]}" "${PROFILE_ARGS[@]}" up -d

echo
echo "Services started. Finish the Jellyfin and Jellyseerr first-run steps in README.md."
echo "Then run: ./scripts/configure-stack.sh"
