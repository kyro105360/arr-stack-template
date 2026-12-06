#!/usr/bin/env python3
"""Prepare a private .env and WSL-native bind-mount directories."""

from __future__ import annotations

import getpass
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
STATE_DIRS = (
    "jellyfin/config", "jellyfin/cache", "gluetun", "qbittorrent", "sonarr",
    "radarr", "bazarr/config", "prowlarr", "jellyseerr", "maintainerr",
    "episeerr/config", "episeerr/data", "episeerr/logs", "caddy/data",
    "caddy/config", "tdarr/server", "tdarr/config", "tdarr/logs", "tdarr/cache",
)


def fs_type(path: Path) -> str:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        result = subprocess.run(
            ["findmnt", "-n", "-o", "FSTYPE", "-T", str(probe)],
            check=True, capture_output=True, text=True,
        )
        return result.stdout.strip().lower()
    except (FileNotFoundError, subprocess.CalledProcessError):
        result = subprocess.run(
            ["df", "-T", "-P", str(probe)], capture_output=True, text=True,
        )
        lines = result.stdout.splitlines()
        return lines[-1].split()[1].lower() if len(lines) > 1 else "unknown"


def read_env() -> tuple[list[str], dict[str, str]]:
    lines = ENV_FILE.read_text().splitlines()
    values: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = parse_value(value)
    return lines, values


def parse_value(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("\\'", "'")
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value[1:-1]
    return value


def env_value(key: str, value: str) -> str:
    if key in {"OPENVPN_USER", "OPENVPN_PASSWORD", "QBITTORRENT_PASSWORD"}:
        if "\n" in value or "\r" in value:
            raise ValueError(f"{key} cannot contain a newline")
        return "'" + value.replace("'", "\\'") + "'"
    return value


def write_env(lines: list[str], updates: dict[str, str]) -> None:
    output: list[str] = []
    written: set[str] = set()
    for line in lines:
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key = line.split("=", 1)[0].strip()
            if key in updates:
                output.append(f"{key}={env_value(key, updates[key])}")
                written.add(key)
                continue
        output.append(line)
    for key, value in updates.items():
        if key not in written:
            output.append(f"{key}={env_value(key, value)}")
    ENV_FILE.write_text("\n".join(output) + "\n")
    ENV_FILE.chmod(0o600)


def ask_optional_secret(label: str, current: str) -> str:
    if current:
        return current
    return getpass.getpass(f"{label} (press Enter to configure later): ").strip()


def create_dir(path: Path, mode: int = 0o2775) -> bool:
    missing: list[Path] = []
    probe = path
    while not probe.exists() and probe != probe.parent:
        missing.append(probe)
        probe = probe.parent
    for directory in reversed(missing):
        try:
            directory.mkdir(mode=mode)
            directory.chmod(mode)
        except FileExistsError:
            pass
    return bool(missing)


def main() -> int:
    if os.geteuid() == 0:
        print(
            "Run setup as your normal WSL user, not with sudo. If a folder is not writable, "
            "fix that folder's ownership instead of running the stack as root.",
            file=sys.stderr,
        )
        return 2
    if not ENV_FILE.exists():
        shutil.copyfile(ENV_EXAMPLE, ENV_FILE)
        ENV_FILE.chmod(0o600)

    project_fs = fs_type(ROOT)
    if project_fs in {"9p", "drvfs", "cifs", "smb3", "ntfs", "fuseblk"} or str(ROOT).startswith("/mnt/"):
        print(
            f"This checkout is on {project_fs} ({ROOT}). Move it under your WSL home "
            "directory (for example ~/docker/arr-stack-template) before setup. "
            "Windows-mounted filesystems do not reliably support Linux permissions or hardlinks.",
            file=sys.stderr,
        )
        return 2

    lines, values = read_env()
    updates: dict[str, str] = {
        "PUID": str(os.getuid()),
        "PGID": str(os.getgid()),
    }
    vpn_user = values.get("OPENVPN_USER", "")
    vpn_password = values.get("OPENVPN_PASSWORD", "")
    if not vpn_user and not vpn_password:
        vpn_user = getpass.getpass("VPN OpenVPN username (press Enter to configure later): ").strip()
        if vpn_user:
            vpn_password = ask_optional_secret("VPN OpenVPN password", "")
    else:
        vpn_user = ask_optional_secret("VPN OpenVPN username", vpn_user)
        vpn_password = ask_optional_secret("VPN OpenVPN password", vpn_password)
    updates["OPENVPN_USER"] = vpn_user
    updates["OPENVPN_PASSWORD"] = vpn_password

    updates["QBITTORRENT_USERNAME"] = values.get("QBITTORRENT_USERNAME", "admin") or "admin"
    updates["QBITTORRENT_PASSWORD"] = (
        values.get("QBITTORRENT_PASSWORD", "") or secrets.token_urlsafe(24)
    )

    for name, fallback in (
        ("GLUETUN_CONFIG_LOCATION", "./state/gluetun"),
        ("EPISEERR_LOG_LOCATION", "./state/episeerr/logs"),
    ):
        raw_location = values.get(name, fallback) or fallback
        location = Path(raw_location).expanduser()
        if not location.is_absolute():
            location = ROOT / location
        location = Path(os.path.abspath(location)).resolve()
        if raw_location.startswith("~"):
            updates[name] = str(location)
        location_fs = fs_type(location)
        if location_fs in {"9p", "drvfs", "cifs", "smb3", "ntfs", "fuseblk"} or str(location).startswith("/mnt/"):
            print(f"{name} is on a Windows-mounted filesystem ({location}). Choose a WSL Linux path.", file=sys.stderr)
            return 2
        create_dir(location)
        if not os.access(location, os.W_OK):
            print(f"{name} is not writable by the current WSL user: {location}", file=sys.stderr)
            return 2

    for name in (
        "QBITTORRENT_API_KEY", "TDARR_API_KEY", "TDARR_AUTH_SECRET",
        "BAZARR_API_KEY", "MOONBASE_WEBHOOK_SECRET",
    ):
        if not values.get(name):
            updates[name] = secrets.token_urlsafe(36)

    # Resolve a relative media root against the checkout, matching Compose's behavior.
    raw_data_location = values.get("DATA_LOCATION", "./data") or "./data"
    data_location = Path(raw_data_location).expanduser()
    if not data_location.is_absolute():
        data_location = ROOT / data_location
    data_location = Path(os.path.abspath(data_location)).resolve()
    if raw_data_location.startswith("~"):
        updates["DATA_LOCATION"] = str(data_location)
    if data_location == Path("/"):
        print("DATA_LOCATION cannot be the filesystem root; choose a dedicated media folder.", file=sys.stderr)
        return 2
    data_fs = fs_type(data_location)
    if data_fs in {"9p", "drvfs", "cifs", "smb3", "ntfs", "fuseblk"} or str(data_location).startswith("/mnt/"):
        print(
            f"DATA_LOCATION is on {data_fs} ({data_location}). Choose a Linux-filesystem path "
            "inside WSL before setup; the Arr hardlink/import workflow needs it.",
            file=sys.stderr,
        )
        return 2
    create_dir(data_location)
    if not os.access(data_location, os.W_OK):
        print(
            f"DATA_LOCATION is not writable by the current WSL user: {data_location}. "
            'Fix ownership with: sudo chown -R "$(id -u):$(id -g)" "/path/to/media".',
            file=sys.stderr,
        )
        return 2

    # Only create and chmod the template's own new directories, never recursively alter
    # an existing media collection or an imported state tree.
    for relative in STATE_DIRS:
        create_dir(ROOT / "state" / relative)
        if not os.access(ROOT / "state" / relative, os.W_OK):
            print(
                f"State folder is not writable by the current WSL user: {ROOT / 'state' / relative}. "
                "Fix ownership with sudo chown -R $(id -u):$(id -g) state.",
                file=sys.stderr,
            )
            return 2
    for relative in (
        "downloads/incomplete", "downloads/movies", "downloads/tv",
        "media/movies", "media/tv",
    ):
        create_dir(data_location / relative)
        if not os.access(data_location / relative, os.W_OK):
            print(
                f"Media folder is not writable by the current WSL user: {data_location / relative}. "
                'Fix ownership with: sudo chown -R "$(id -u):$(id -g)" "/path/to/media".',
                file=sys.stderr,
            )
            return 2
    create_dir(ROOT / "state")

    write_env(lines, updates)
    # The seed is JSON-formatted YAML (JSON is valid YAML); this keeps setup
    # dependency-free while safely quoting arbitrary provider credentials.
    with ENV_FILE.open() as handle:
        final_values = {}
        for line in handle:
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                final_values[k.strip()] = parse_value(v)
    bazarr_seed = ROOT / "config" / "bazarr" / "config.yaml"
    bazarr_config = json.loads(bazarr_seed.read_text())
    bazarr_config.setdefault("auth", {})["apikey"] = final_values["BAZARR_API_KEY"]
    bazarr_config.setdefault("opensubtitlescom", {}).update({
        "username": final_values.get("OPENSUBTITLES_USERNAME", ""),
        "password": final_values.get("OPENSUBTITLES_PASSWORD", ""),
    })
    bazarr_config.setdefault("subdl", {})["api_key"] = final_values.get("SUBDL_API_KEY", "")
    bazarr_config.setdefault("subsource", {})["apikey"] = final_values.get("SUBSOURCE_API_KEY", "")
    bazarr_state = ROOT / "state" / "bazarr" / "config" / "config.yaml"
    if not bazarr_state.exists():
        bazarr_config.setdefault("general", {})["flask_secret_key"] = secrets.token_urlsafe(36)
        bazarr_config.setdefault("plex", {})["encryption_key"] = secrets.token_urlsafe(36)
        bazarr_state.write_text(json.dumps(bazarr_config, indent=2, ensure_ascii=False) + "\n")
        bazarr_state.chmod(0o600)

    # Seed app config only for a new installation. Re-running setup never
    # overwrites an installer's existing app data or preferences.
    seeds = (
        (ROOT / "config" / "episeerr" / "config.json", ROOT / "state" / "episeerr" / "config" / "config.json"),
        (ROOT / "config" / "episeerr" / "global_settings.json", ROOT / "state" / "episeerr" / "config" / "global_settings.json"),
        (ROOT / "config" / "tdarr" / "Tdarr_Server_Config.json", ROOT / "state" / "tdarr" / "config" / "Tdarr_Server_Config.json"),
        (ROOT / "config" / "tdarr" / "Tdarr_Node_Config.json", ROOT / "state" / "tdarr" / "config" / "Tdarr_Node_Config.json"),
    )
    for source, destination in seeds:
        if not source.is_file():
            continue
        if destination.exists():
            continue
        seeded = json.loads(source.read_text())
        if source.name == "config.json" and "episeerr" in source.parts:
            # Remove media IDs from any per-series EpiSeerr state so this
            # portable config never targets the source install's library.
            for rule in seeded.get("rules", {}).values():
                rule["series"] = {}
        if source.name == "global_settings.json":
            seeded["discord_webhook_url"] = ""
            seeded["episeerr_url"] = "http://episeerr:5002"
        if source.name == "Tdarr_Server_Config.json":
            seeded["authSecretKey"] = final_values["TDARR_AUTH_SECRET"]
            seeded["seededApiKey"] = final_values["TDARR_API_KEY"]
        if source.name == "Tdarr_Node_Config.json":
            seeded["serverURL"] = "http://tdarr:8266"
            seeded["apiKey"] = final_values["TDARR_API_KEY"]
        destination.write_text(json.dumps(seeded, indent=2, ensure_ascii=False) + "\n")
        destination.chmod(0o600)

    print(f"Prepared {ENV_FILE} with mode 0600; credentials were not printed.")
    print(f"Prepared folders on {data_fs}; newly created folders use mode 2775 and existing permissions were kept.")
    print("When VPN is enabled, the configurator sets qBittorrent's WebUI credentials from its first-run log.")
    print("qBittorrent's incomplete-folder setting is left disabled; if enabled later, use /data/downloads/incomplete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
