#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
  echo "Docker Engine/Desktop and the Docker Compose plugin are required." >&2
  echo "On Windows, enable WSL integration for the distribution running this checkout." >&2
  exit 1
fi

python3 scripts/setup-secrets.py

JELLYFIN_DOMAIN="$(sed -n 's/^JELLYFIN_DOMAIN=//p' .env | tail -n1)"
SEERR_DOMAIN="$(sed -n 's/^SEERR_DOMAIN=//p' .env | tail -n1)"
if [[ -n "$JELLYFIN_DOMAIN" || -n "$SEERR_DOMAIN" ]]; then
  if [[ -z "$JELLYFIN_DOMAIN" || -z "$SEERR_DOMAIN" ]]; then
    echo "Set both JELLYFIN_DOMAIN and SEERR_DOMAIN, or leave both blank." >&2
    exit 2
  fi
  docker compose --profile proxy pull
  docker compose --profile proxy up -d
else
  docker compose pull
  docker compose up -d
fi

echo
echo "Services started. Finish the Jellyfin and Jellyseerr first-run steps in README.md."
echo "Then run: ./scripts/configure-stack.sh"
