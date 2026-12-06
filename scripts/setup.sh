#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT"

COMPOSE=(docker compose -f compose.yaml -f compose.nvidia.yaml)
if ! command -v docker >/dev/null 2>&1 || ! "${COMPOSE[@]}" version >/dev/null 2>&1; then
  echo "Docker Engine and the Docker Compose plugin are required in this WSL distribution." >&2
  echo "Install them with ./scripts/install-wsl-docker.sh, then reopen WSL." >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "The Docker daemon is not available. Start it with: sudo systemctl enable --now docker" >&2
  exit 1
fi

python3 scripts/setup-secrets.py

JELLYFIN_DOMAIN="$(sed -n 's/^JELLYFIN_DOMAIN=//p' .env | tail -n1)"
SEERR_DOMAIN="$(sed -n 's/^SEERR_DOMAIN=//p' .env | tail -n1)"
DUCKDNS_SUBDOMAINS="$(sed -n 's/^DUCKDNS_SUBDOMAINS=//p' .env | tail -n1)"
DUCKDNS_TOKEN="$(sed -n 's/^DUCKDNS_TOKEN=//p' .env | tail -n1)"
if [[ -n "$JELLYFIN_DOMAIN" || -n "$SEERR_DOMAIN" || -n "$DUCKDNS_SUBDOMAINS" || -n "$DUCKDNS_TOKEN" ]]; then
  if [[ -z "$JELLYFIN_DOMAIN" || -z "$SEERR_DOMAIN" || -z "$DUCKDNS_SUBDOMAINS" || -z "$DUCKDNS_TOKEN" ]]; then
    echo "Set both domains, DUCKDNS_SUBDOMAINS, and DUCKDNS_TOKEN, or leave all four blank." >&2
    exit 2
  fi
  "${COMPOSE[@]}" --profile proxy pull
  "${COMPOSE[@]}" --profile proxy up -d
else
  "${COMPOSE[@]}" pull
  "${COMPOSE[@]}" up -d
fi

echo
echo "Services started. Finish the Jellyfin and Jellyseerr first-run steps in README.md."
echo "Then run: ./scripts/configure-stack.sh"
