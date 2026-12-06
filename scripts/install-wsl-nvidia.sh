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
  echo "Use Ubuntu 24.04 in WSL for this installer." >&2
  exit 2
fi
if ! docker info >/dev/null 2>&1; then
  echo "Start Docker Engine first with: sudo systemctl enable --now docker" >&2
  exit 2
fi
if ! command -v nvidia-smi >/dev/null 2>&1 && [[ ! -x /usr/lib/wsl/lib/nvidia-smi ]]; then
  echo "WSL cannot see an NVIDIA driver. Install the Windows NVIDIA driver, update WSL, and restart WSL first." >&2
  exit 2
fi

# The display driver belongs on Windows; WSL supplies its driver interface.
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg2
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor --yes -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null
sudo apt-get update
sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "NVIDIA Container Toolkit is configured for Docker Engine. Do not install a Linux NVIDIA display driver in WSL."
