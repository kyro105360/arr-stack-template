#!/usr/bin/with-contenv bash
set -Eeuo pipefail

config="/config/qBittorrent/qBittorrent.conf"
if [[ ! -f "$config" ]]; then
  echo "qBittorrent config was not initialized before the local-auth setting hook." >&2
  exit 1
fi

if grep -Fq 'WebUI\LocalHostAuth=' "$config"; then
  sed -i 's/^WebUI\\LocalHostAuth=.*/WebUI\\LocalHostAuth=false/' "$config"
else
  if ! grep -q '^\[Preferences\]$' "$config"; then
    printf '\n[Preferences]\n' >> "$config"
  fi
  sed -i '/^\[Preferences\]$/a WebUI\\LocalHostAuth=false' "$config"
fi
