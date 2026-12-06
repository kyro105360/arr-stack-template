#!/usr/bin/env bash
set -Eeuo pipefail

if [[ "$(id -u)" -eq 0 ]]; then
  echo "Run this script as your normal WSL user, without sudo." >&2
  exit 2
fi
if ! grep -qiE 'microsoft-standard-WSL2|WSL2' /proc/sys/kernel/osrelease; then
  echo "This installer is for Ubuntu running in WSL 2." >&2
  exit 2
fi
. /etc/os-release
if [[ "${ID:-}" != ubuntu ]]; then
  echo "Use Ubuntu 24.04 in WSL for this installer. See https://docs.docker.com/engine/install/ for other distributions." >&2
  exit 2
fi

# Keep existing WSL configuration while enabling systemd for Docker Engine.
sudo python3 - <<'PY'
from pathlib import Path
import re

path = Path("/etc/wsl.conf")
lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
start = next((i for i, line in enumerate(lines) if line.strip().lower() == "[boot]"), None)
if start is None:
    if lines and lines[-1].strip():
        lines.append("")
    lines.extend(("[boot]", "systemd=true"))
else:
    end = next((i for i in range(start + 1, len(lines)) if re.fullmatch(r"\s*\[[^]]+\]\s*", lines[i])), len(lines))
    setting = next((i for i in range(start + 1, end) if re.match(r"\s*systemd\s*=", lines[i], re.I)), None)
    if setting is None:
        lines.insert(end, "systemd=true")
    else:
        lines[setting] = re.sub(r"^\s*systemd\s*=.*$", "systemd=true", lines[setting], flags=re.I)
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY

sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo tee /etc/apt/keyrings/docker.asc >/dev/null
sudo chmod a+r /etc/apt/keyrings/docker.asc

. /etc/os-release
suite="${UBUNTU_CODENAME:-$VERSION_CODENAME}"
architecture="$(dpkg --print-architecture)"
printf 'Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: %s\nComponents: stable\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/docker.asc\n' \
  "$suite" "$architecture" | sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null

sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$(id -un)"

if [[ "$(ps -p 1 -o comm= | tr -d ' ')" == systemd ]]; then
  sudo systemctl enable --now docker
  echo "Docker Engine is running. Close and reopen WSL so docker-group membership takes effect."
else
  echo "Systemd is enabled in /etc/wsl.conf. In Windows PowerShell run: wsl --shutdown"
  echo "Reopen Ubuntu, then run: sudo systemctl enable --now docker"
  echo "Close and reopen WSL once more so docker-group membership takes effect."
fi
