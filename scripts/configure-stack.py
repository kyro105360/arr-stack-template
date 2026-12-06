#!/usr/bin/env python3
"""Apply portable settings and link the services in this Compose project."""

from __future__ import annotations

import getpass
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state"
CONFIG = ROOT / "config"
COMPOSE_FILES = ["-f", "compose.yaml", "-f", "compose.nvidia.yaml"]
TIMEOUT = 12


class SetupError(RuntimeError):
    pass


def env_values() -> dict[str, str]:
    result: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.is_file():
        raise SetupError(".env is missing; run ./scripts/setup.sh first.")
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, raw = line.split("=", 1)
        raw = raw.strip()
        if len(raw) >= 2 and raw[0] == raw[-1] == "'":
            raw = raw[1:-1].replace("\\'", "'")
        elif len(raw) >= 2 and raw[0] == raw[-1] == '"':
            try:
                raw = json.loads(raw)
            except json.JSONDecodeError:
                raw = raw[1:-1]
        result[key.strip()] = raw
    return result


ENV = env_values()


def json_request(
    url: str,
    method: str = "GET",
    *,
    headers: dict[str, str] | None = None,
    body: Any = None,
    form: dict[str, Any] | None = None,
    timeout: int = TIMEOUT,
) -> Any:
    request_headers = {"Accept": "application/json", **(headers or {})}
    payload: bytes | None = None
    if form is not None:
        payload = urllib.parse.urlencode(form, doseq=True).encode()
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif body is not None:
        payload = json.dumps(body).encode()
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=payload, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read()
    except urllib.error.HTTPError as exc:
        raise SetupError(f"HTTP {exc.code} from {urllib.parse.urlsplit(url).path or '/'}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise SetupError(f"Could not reach {urllib.parse.urlsplit(url).hostname}: {reason}") from None
    if not data:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return data.decode("utf-8", "replace")


def request_with_cookie(url: str, method: str, opener: urllib.request.OpenerDirector,
                        body: Any = None, timeout: int = TIMEOUT) -> Any:
    payload = urllib.parse.urlencode({"json": json.dumps(body)}).encode() if body is not None else None
    headers = {"Accept": "application/json"}
    if payload is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=payload, headers=headers, method=method)
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read()
    except urllib.error.HTTPError as exc:
        raise SetupError(f"HTTP {exc.code} from {urllib.parse.urlsplit(url).path or '/'}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise SetupError(f"Could not reach {urllib.parse.urlsplit(url).hostname}: {reason}") from None
    if not data:
        return None
    try:
        return json.loads(data.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return data.decode("utf-8", "replace")


def wait_for(url: str, headers: dict[str, str] | None = None, attempts: int = 30) -> None:
    last: str | None = None
    for _ in range(attempts):
        try:
            json_request(url, headers=headers, timeout=3)
            return
        except SetupError as exc:
            last = str(exc)
            time.sleep(2)
    raise SetupError(f"Service did not become ready: {last or url}")


def read_api_key(service: str) -> str:
    path = STATE / service / "config.xml"
    if not path.is_file():
        path = STATE / service / "config" / "config.xml"
    if not path.is_file():
        raise SetupError(f"{service} config is missing; start the stack before configuring it.")
    try:
        key = ET.parse(path).getroot().findtext("ApiKey", "").strip()
    except ET.ParseError:
        key = ""
    if not key:
        raise SetupError(f"{service} has no local API key yet; start it once and retry.")
    return key


class ArrApi:
    def __init__(self, name: str, version: int, port: int):
        self.name = name
        self.base = f"http://127.0.0.1:{port}/api/v{version}"
        self.key = read_api_key(name)
        self.headers = {"X-Api-Key": self.key}

    def call(self, path: str, method: str = "GET", body: Any = None,
             timeout: int = TIMEOUT) -> Any:
        return json_request(self.base + path, method, headers=self.headers, body=body,
                            timeout=timeout)


def profile_payloads(service: str) -> list[dict[str, Any]]:
    return json.loads((CONFIG / "servarr" / f"{service}-quality-profiles.json").read_text())


def sync_quality_profiles(api: ArrApi, service: str) -> dict[str, int]:
    current = api.call("/qualityprofile")
    by_name = {p.get("name"): p for p in current if p.get("name")}
    ids: dict[str, int] = {}
    for template in profile_payloads(service):
        name = template["name"]
        payload = dict(template)
        existing = by_name.get(name)
        if existing:
            payload["id"] = existing["id"]
            api.call("/qualityprofile/" + str(existing["id"]), "PUT", payload)
            ids[name] = int(existing["id"])
        else:
            payload["id"] = 0
            created = api.call("/qualityprofile", "POST", payload)
            if not isinstance(created, dict) or not created.get("id"):
                raise SetupError(f"{api.name} did not return an id for profile {name!r}.")
            ids[name] = int(created["id"])
    return ids


def sync_media_management(api: ArrApi, service: str) -> None:
    current = api.call("/config/mediamanagement")
    seed = json.loads((CONFIG / "servarr" / f"{service}-media-management.json").read_text())
    if not isinstance(current, dict):
        raise SetupError(f"{api.name} media-management settings were not readable.")
    # Merge selected portable settings without replacing version-specific fields.
    payload = {**current, **seed, "id": current.get("id", 1)}
    api.call("/config/mediamanagement", "PUT", payload)


def sync_delay_profile(api: ArrApi, service: str) -> None:
    seed = json.loads((CONFIG / "servarr" / f"{service}-delay-profiles.json").read_text())
    current = api.call("/delayprofile")
    if not isinstance(current, list):
        return
    for index, template in enumerate(seed):
        if index < len(current):
            payload = {**template, "id": current[index]["id"]}
            api.call("/delayprofile/" + str(payload["id"]), "PUT", payload)
        else:
            payload = {**template, "id": 0}
            api.call("/delayprofile", "POST", payload)


def ensure_root(api: ArrApi, path: str) -> None:
    roots = api.call("/rootfolder")
    if any(str(item.get("path", "")).rstrip("/") == path.rstrip("/") for item in roots):
        return
    api.call("/rootfolder", "POST", {"path": path})


def schema_resource(api: ArrApi, schema_path: str, collection_path: str,
                    implementation: str, label: str, values: dict[str, Any],
                    *, extra: dict[str, Any] | None = None,
                    enabled: bool = True) -> None:
    schemas = api.call(schema_path)
    schema = next((x for x in schemas if x.get("implementation") == implementation), None)
    if schema is None:
        raise SetupError(f"{api.name} does not provide the {implementation} integration schema.")
    resource = dict(schema)
    resource.update({"name": label, "enable": enabled})
    fields = []
    for field in schema.get("fields", []):
        item = dict(field)
        if item.get("name") in values:
            item["value"] = values[item["name"]]
        fields.append(item)
    resource["fields"] = fields
    if extra:
        resource.update(extra)
    all_items = api.call(collection_path)
    existing = next((x for x in all_items if x.get("name") == label), None)
    if existing:
        resource["id"] = existing["id"]
        api.call(collection_path + "/" + str(existing["id"]), "PUT", resource)
    else:
        resource["id"] = 0
        api.call(collection_path, "POST", resource)


def configure_arr_services() -> tuple[ArrApi, ArrApi, ArrApi, dict[str, int], dict[str, int]]:
    sonarr = ArrApi("sonarr", 3, 8989)
    radarr = ArrApi("radarr", 3, 7878)
    prowlarr = ArrApi("prowlarr", 1, 9696)
    wait_for("http://127.0.0.1:8989/ping")
    wait_for("http://127.0.0.1:7878/ping")
    wait_for("http://127.0.0.1:9696/ping")
    vpn_enabled = bool(ENV.get("OPENVPN_USER") and ENV.get("OPENVPN_PASSWORD"))
    if vpn_enabled:
        configure_qbit_categories()
    else:
        print("VPN is not configured; skipped qBittorrent setup. Add both OpenVPN credentials to .env, rerun setup.sh, then rerun this configurator.")
    sonarr_profiles = sync_quality_profiles(sonarr, "sonarr")
    radarr_profiles = sync_quality_profiles(radarr, "radarr")
    sync_media_management(sonarr, "sonarr")
    sync_media_management(radarr, "radarr")
    sync_delay_profile(sonarr, "sonarr")
    sync_delay_profile(radarr, "radarr")
    ensure_root(sonarr, "/data/media/tv")
    ensure_root(radarr, "/data/media/movies")

    qb = {
        "host": "gluetun", "port": 8081,
        "apiKey": ENV.get("QBITTORRENT_API_KEY", ""),
        "username": ENV.get("QBITTORRENT_USERNAME", "admin"),
        "password": ENV.get("QBITTORRENT_PASSWORD", ""),
        "tvCategory": "tv", "sequentialOrder": True, "firstAndLast": True,
    }
    schema_resource(sonarr, "/downloadclient/schema", "/downloadclient", "QBittorrent",
                    "qBittorrent", qb, extra={"protocol": "torrent", "priority": 1},
                    enabled=vpn_enabled)
    qb.pop("tvCategory", None)
    qb["movieCategory"] = "movies"
    schema_resource(radarr, "/downloadclient/schema", "/downloadclient", "QBittorrent",
                    "qBittorrent", qb, extra={"protocol": "torrent", "priority": 1},
                    enabled=vpn_enabled)

    # Connect the *arrs to Prowlarr through their supported application API.
    app_schemas = prowlarr.call("/applications/schema")
    for app_name, implementation, base, key in (
        ("Sonarr", "Sonarr", "http://sonarr:8989", sonarr.key),
        ("Radarr", "Radarr", "http://radarr:7878", radarr.key),
    ):
        schema = next((x for x in app_schemas if x.get("implementation") == implementation), None)
        if schema is None:
            raise SetupError(f"Prowlarr does not provide the {implementation} application schema.")
        resource = dict(schema)
        resource.update({"name": f"{app_name}", "enable": True})
        resource["fields"] = [
            {**field, "value": {
                "prowlarrUrl": "http://prowlarr:9696", "baseUrl": base, "apiKey": key,
            }.get(field.get("name"), field.get("value"))}
            for field in schema.get("fields", [])
        ]
        items = prowlarr.call("/applications")
        existing = next((x for x in items if x.get("name") == app_name), None)
        if existing:
            resource["id"] = existing["id"]
            prowlarr.call("/applications/" + str(existing["id"]), "PUT", resource)
        else:
            resource["id"] = 0
            prowlarr.call("/applications", "POST", resource)

    # Preserve the source setup's FlareSolverr path for the protected public trackers.
    tags = prowlarr.call("/tag")
    flare_tag = next((item for item in tags if str(item.get("label", "")).lower() == "flare"), None)
    if flare_tag:
        flare_tag_id = int(flare_tag["id"])
    else:
        created_tag = prowlarr.call("/tag", "POST", {"label": "flare"})
        flare_tag_id = int(created_tag["id"])
    proxy_schemas = prowlarr.call("/indexerProxy/schema")
    proxy_schema = next((x for x in proxy_schemas if x.get("implementation") == "FlareSolverr"), None)
    if proxy_schema is None:
        raise SetupError("Prowlarr does not provide the FlareSolverr proxy schema.")
    proxy_resource = dict(proxy_schema)
    proxy_resource.update({"name": "FlareSolverr", "tags": [flare_tag_id],
                           "onHealthIssue": False, "includeHealthWarnings": False})
    proxy_resource["fields"] = [
        {**field, "value": {"host": "http://flaresolverr:8191", "requestTimeout": 60}
         .get(field.get("name"), field.get("value"))}
        for field in proxy_schema.get("fields", [])
    ]
    proxies = prowlarr.call("/indexerProxy")
    existing_proxy = next((x for x in proxies if x.get("name") == "FlareSolverr"), None)
    if existing_proxy:
        proxy_resource["id"] = existing_proxy["id"]
        prowlarr.call("/indexerProxy/" + str(existing_proxy["id"]), "PUT", proxy_resource,
                      timeout=90)
    else:
        proxy_resource["id"] = 0
        prowlarr.call("/indexerProxy", "POST", proxy_resource, timeout=90)

    # Add public defaults only when their definitions exist in this Prowlarr build.
    app_profiles = prowlarr.call("/appProfile")
    default_app_profile = next(
        (item for item in app_profiles if str(item.get("name", "")).lower() == "standard"),
        app_profiles[0] if app_profiles else None,
    )
    if default_app_profile is None or not default_app_profile.get("id"):
        raise SetupError("Prowlarr does not provide a usable application profile for indexers.")
    for definition in json.loads((CONFIG / "servarr" / "prowlarr-public-indexers.json").read_text()):
        schemas = prowlarr.call("/indexer/schema")
        schema = next((x for x in schemas if str(x.get("definitionName", "")).lower() == definition["definition"].lower()), None)
        if schema is None:
            print(f"Prowlarr indexer not available in this build; skipped {definition['name']}.")
            continue
        resource = dict(schema)
        resource.update({"name": definition["name"], "enable": definition["enabled"], "priority": 25})
        if not resource.get("appProfileId"):
            resource["appProfileId"] = int(default_app_profile["id"])
        resource["fields"] = [
            {**field, "value": definition["minimumSeeders"]
             if field.get("name") == "torrentBaseSettings.appMinimumSeeders"
             else field.get("value")}
            for field in schema.get("fields", [])
        ]
        resource["tags"] = [flare_tag_id] if definition.get("useFlareSolverr") else []
        items = prowlarr.call("/indexer")
        existing = next((x for x in items if x.get("name") == definition["name"]), None)
        if existing:
            resource["id"] = existing["id"]
            prowlarr.call("/indexer/" + str(existing["id"]), "PUT", resource, timeout=90)
        else:
            resource["id"] = 0
            prowlarr.call("/indexer", "POST", resource, timeout=90)
    return sonarr, radarr, prowlarr, sonarr_profiles, radarr_profiles


def qbit_cookie(username: str, password: str) -> urllib.request.OpenerDirector | None:
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    form = urllib.parse.urlencode({
        "username": username,
        "password": password,
    }).encode()
    request = urllib.request.Request(
        "http://127.0.0.1:8081/api/v2/auth/login", data=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"}, method="POST",
    )
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            result = response.read().decode("utf-8", "replace")
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
        return None
    if result != "Ok.":
        return None
    return opener


def bootstrap_qbit_login() -> urllib.request.OpenerDirector | None:
    username = ENV.get("QBITTORRENT_USERNAME", "admin")
    password = ENV.get("QBITTORRENT_PASSWORD", "")
    if not password:
        return None
    opener = qbit_cookie(username, password)
    if opener:
        return opener
    try:
        logs = subprocess.run(
            ["docker", "compose", *COMPOSE_FILES, "logs", "--no-color", "--tail", "500", "qbittorrent"],
            cwd=ROOT, capture_output=True, text=True, timeout=15,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(
        r"temporary password is provided for this session:\s*([^\s]+)", logs,
        re.IGNORECASE,
    )
    if not match:
        return None
    temporary_password = match.group(1).strip()
    opener = qbit_cookie("admin", temporary_password)
    if not opener:
        return None
    body = {"web_ui_username": username, "web_ui_password": password}
    try:
        request_with_cookie("http://127.0.0.1:8081/api/v2/app/setPreferences", "POST", opener, body)
    except SetupError:
        return None
    return qbit_cookie(username, password)


def configure_qbit_categories() -> None:
    opener = bootstrap_qbit_login()
    if opener is None:
        raise SetupError(
            "Could not configure qBittorrent automatically. Sign in with its temporary password "
            "from `docker compose -f compose.yaml -f compose.nvidia.yaml --profile vpn logs qbittorrent`, "
            "set the WebUI login to the values in .env, then rerun."
        )
    request_with_cookie(
        "http://127.0.0.1:8081/api/v2/app/setPreferences",
        "POST", opener, {"bypass_local_auth": True},
    )
    categories = json.loads((CONFIG / "servarr" / "qbittorrent-categories.json").read_text())
    for name, data in categories.items():
        encoded = urllib.parse.urlencode({"category": name, "savePath": data["savePath"]}).encode()
        req = urllib.request.Request("http://127.0.0.1:8081/api/v2/torrents/createCategory",
                                     data=encoded, headers={"Content-Type": "application/x-www-form-urlencoded"},
                                     method="POST")
        try:
            with opener.open(req, timeout=TIMEOUT):
                pass
        except (urllib.error.HTTPError, urllib.error.URLError, OSError):
            # qBittorrent returns an error when the category already exists.
            pass


def seerr_key() -> str:
    path = STATE / "jellyseerr" / "settings.json"
    if not path.is_file():
        return ""
    try:
        return str(json.loads(path.read_text()).get("main", {}).get("apiKey", ""))
    except (json.JSONDecodeError, OSError):
        return ""


def sync_seerr_servers(sonarr_profiles: dict[str, int], radarr_profiles: dict[str, int],
                       sonarr_key: str, radarr_key: str) -> None:
    key = seerr_key()
    if not key:
        print("Jellyseerr has not completed first-run setup; finish its Jellyfin connection, then rerun for Arr linking.")
        return
    headers = {"X-Api-Key": key}
    base = "http://127.0.0.1:5055/api/v1/settings"
    wait_for("http://127.0.0.1:5055/api/v1/settings/public")
    specs = (
        ("radarr", {
            "name": "movies", "hostname": "radarr", "port": 7878, "apiKey": radarr_key,
            "useSsl": False, "baseUrl": "", "activeProfileId": radarr_profiles.get("HD-1080p", 1),
            "activeProfileName": "HD-1080p", "activeDirectory": "/data/media/movies",
            "is4k": False, "minimumAvailability": "released", "isDefault": True,
            "syncEnabled": False, "preventSearch": False,
        }),
        ("sonarr", {
            "name": "tv", "hostname": "sonarr", "port": 8989, "apiKey": sonarr_key,
            "useSsl": False, "activeProfileId": sonarr_profiles.get("HD-1080p", 1),
            "activeProfileName": "HD-1080p", "activeDirectory": "/data/media/tv",
            "animeSeriesType": "anime", "activeAnimeProfileId": sonarr_profiles.get("Any", 1),
            "activeAnimeProfileName": "Any", "activeAnimeDirectory": "/data/media/tv",
            "is4k": False, "isDefault": True, "enableSeasonFolders": True,
            "syncEnabled": True, "preventSearch": False,
        }),
    )
    for kind, defaults in specs:
        path = f"{base}/{kind}"
        current = json_request(path, headers=headers)
        current = current if isinstance(current, list) else []
        existing = next((item for item in current if item.get("hostname") == defaults["hostname"]
                         and int(item.get("port", 0)) == defaults["port"]), None)
        payload = {**(existing or {}), **defaults}
        settings_id = existing.get("id") if existing else None
        payload.pop("id", None)
        if existing:
            json_request(path + "/" + str(settings_id), "PUT", headers=headers, body=payload)
        else:
            json_request(path, "POST", headers=headers, body=payload)


def authenticate_jellyfin() -> tuple[str, str]:
    wait_for("http://127.0.0.1:8096/health")
    print("Jellyfin admin credentials are used only for this setup session and are not saved by this script.")
    username = input("Jellyfin admin username: ").strip()
    password = getpass.getpass("Jellyfin admin password: ")
    auth_header = (
        'MediaBrowser Client="Arr Stack Template", Device="Setup", '
        'DeviceId="arr-stack-template-bootstrap", Version="1.0.0"'
    )
    result = json_request(
        "http://127.0.0.1:8096/Users/AuthenticateByName", "POST",
        headers={"Authorization": auth_header},
        body={"Username": username, "Pw": password},
    )
    token = result.get("AccessToken", "") if isinstance(result, dict) else ""
    user_id = result.get("User", {}).get("Id", "") if isinstance(result, dict) else ""
    if not token or not user_id:
        raise SetupError("Jellyfin did not return an authenticated admin session.")
    return token, user_id


def jellyfin_headers(token: str) -> dict[str, str]:
    return {"Authorization": f'MediaBrowser Token="{token}"'}


def jellyfin_api_key(token: str) -> str:
    headers = jellyfin_headers(token)
    try:
        keys = json_request("http://127.0.0.1:8096/Auth/Keys", headers=headers)
        if isinstance(keys, dict):
            keys = keys.get("Items", [])
        for item in keys if isinstance(keys, list) else []:
            if item.get("AppName") == "Arr Stack Template":
                value = item.get("AccessToken") or item.get("accessToken")
                if value:
                    return str(value)
        json_request("http://127.0.0.1:8096/Auth/Keys?app=Arr%20Stack%20Template", "POST", headers=headers)
        keys = json_request("http://127.0.0.1:8096/Auth/Keys", headers=headers)
        if isinstance(keys, dict):
            keys = keys.get("Items", [])
        for item in keys if isinstance(keys, list) else []:
            if item.get("AppName") == "Arr Stack Template":
                value = item.get("AccessToken") or item.get("accessToken")
                if value:
                    return str(value)
    except SetupError:
        pass
    # An authenticated user token is still a valid local Jellyfin API credential.
    return token


def xml_node(root: ET.Element, path: str) -> ET.Element:
    node = root
    for tag in path.split("/"):
        child = node.find(tag)
        if child is None:
            child = ET.SubElement(node, tag)
        node = child
    return node


def mutate_xml(path: Path, updates: dict[str, str], template: Path | None = None,
               list_updates: dict[str, list[str]] | None = None) -> None:
    if path.is_file():
        try:
            tree = ET.parse(path)
            root = tree.getroot()
        except ET.ParseError as exc:
            raise SetupError(f"Could not parse Jellyfin plugin config {path.name}: {exc}") from None
    elif template and template.is_file():
        tree = ET.parse(template)
        root = tree.getroot()
    else:
        root = ET.Element("PluginConfiguration")
        tree = ET.ElementTree(root)
    for tag, value in updates.items():
        node = xml_node(root, tag)
        node.text = value
    for tag, values in (list_updates or {}).items():
        node = xml_node(root, tag)
        node.clear()
        for value in values:
            ET.SubElement(node, "string").text = value
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix=path.name + ".", delete=False) as handle:
        temp_path = Path(handle.name)
        tree.write(handle, encoding="utf-8", xml_declaration=True)
    temp_path.chmod(0o600)
    temp_path.replace(path)


def plugin_configs(sonarr: ArrApi, radarr: ArrApi, jf_key: str,
                   libraries: list[dict[str, Any]]) -> None:
    seerr_api_key = seerr_key()
    config_dir = STATE / "jellyfin" / "config" / "plugins" / "configurations"
    config_dir.mkdir(parents=True, exist_ok=True)
    templates = CONFIG / "jellyfin" / "plugins"
    updates: dict[str, dict[str, str]] = {
        "Jellyfin.Plugin.AutoScan.xml": {},
        "Jellyfin.Plugin.CustomTabs.xml": {},
        "Jellyfin.Plugin.ImportedVersionPriority.xml": {},
        "Jellyfin.Plugin.MergeVersions.xml": {},
        "Jellyfin.Plugin.OpenSubtitles.xml": {
            "Username": ENV.get("OPENSUBTITLES_USERNAME", ""),
            "Password": ENV.get("OPENSUBTITLES_PASSWORD", ""),
        },
        "Jellyfin.Plugin.SeerrDiscover.xml": {
            "SeerrBaseUrl": "http://jellyseerr:5055",
            "SeerrPublicUrl": f"https://{ENV['SEERR_DOMAIN']}" if ENV.get("SEERR_DOMAIN") else "",
            "SeerrApiKey": seerr_api_key,
        },
        "Jellyfin.Plugin.SeerrStream.xml": {
            "RadarrUrl": "http://radarr:7878", "RadarrApiKey": radarr.key,
            "SonarrUrl": "http://sonarr:8989", "SonarrApiKey": sonarr.key,
            "JellyseerrUrl": "http://jellyseerr:5055", "JellyseerrApiKey": seerr_api_key,
        },
        "Jellyfin.Plugin.Tmdb.xml": {"TmdbApiKey": ENV.get("TMDB_API_KEY", "")},
        "Jellyfin.Plugin.TorrentStream.xml": {
            "QbitUrl": "http://gluetun:8081",
            "QbitUsername": ENV.get("QBITTORRENT_USERNAME", "admin"),
            "QbitPassword": ENV.get("QBITTORRENT_PASSWORD", ""),
            "QbitApiKey": ENV.get("QBITTORRENT_API_KEY", ""),
        },
        "Moonfin.Server.xml": {
            "SeerrUrl": "http://jellyseerr:5055",
            "SeerrWebhookSecret": ENV.get("MOONBASE_WEBHOOK_SECRET", ""),
            "MdblistApiKey": ENV.get("MDLIST_API_KEY", ""),
            "TmdbApiKey": ENV.get("TMDB_API_KEY", ""),
        },
        "subbuzz.xml": {
            "OpenSubUserName": ENV.get("OPENSUBTITLES_USERNAME", ""),
            "OpenSubPassword": ENV.get("OPENSUBTITLES_PASSWORD", ""),
            "OpenSubApiKey": ENV.get("OPENSUBTITLES_API_KEY", ""),
            "SubdlApiKey": ENV.get("SUBDL_API_KEY", ""),
            "SubSourceApiKey": ENV.get("SUBSOURCE_API_KEY", ""),
        },
    }
    for filename, values in updates.items():
        template = templates / filename
        destination = config_dir / filename
        list_updates = None
        if filename == "Moonfin.Server.xml":
            list_updates = {
                "DefaultUserSettings/MediaBarLibraryIds": [
                    str(item["ItemId"]) for item in libraries
                    if item.get("CollectionType") in {"movies", "tvshows"} and item.get("ItemId")
                ],
            }
        mutate_xml(destination, values, template, list_updates)


def add_plugin_repositories(token: str, sonarr: ArrApi, radarr: ArrApi, jf_key: str,
                            libraries: list[dict[str, Any]]) -> None:
    system_file = STATE / "jellyfin" / "config" / "config" / "system.xml"
    if not system_file.exists():
        raise SetupError("Jellyfin system.xml is missing; complete Jellyfin first-run setup, then rerun.")
    try:
        tree = ET.parse(system_file)
    except ET.ParseError:
        raise SetupError("Jellyfin system.xml could not be parsed; it was left unchanged.") from None
    root = tree.getroot()
    repository_node = root.find("PluginRepositories")
    if repository_node is None:
        repository_node = ET.SubElement(root, "PluginRepositories")
    current = {node.findtext("Name", ""): node for node in repository_node.findall("RepositoryInfo")}
    for item in json.loads((CONFIG / "jellyfin" / "plugins" / "repositories.json").read_text())["repositories"]:
        node = current.get(item["name"])
        if node is None:
            node = ET.SubElement(repository_node, "RepositoryInfo")
        for tag, value in (("Name", item["name"]), ("Url", item["url"]), ("Enabled", "true")):
            child = node.find(tag)
            if child is None:
                child = ET.SubElement(node, tag)
            child.text = value
    compose_stop("jellyfin")
    try:
        plugin_configs(sonarr, radarr, jf_key, libraries)
        with tempfile.NamedTemporaryFile("wb", dir=system_file.parent,
                                         prefix=system_file.name + ".", delete=False) as handle:
            temp_path = Path(handle.name)
            tree.write(handle, encoding="utf-8", xml_declaration=True)
        temp_path.chmod(0o600)
        temp_path.replace(system_file)
    finally:
        compose_start("jellyfin")
    wait_for("http://127.0.0.1:8096/Plugins", headers=jellyfin_headers(token), attempts=60)


def compose_stop(service: str) -> None:
    result = subprocess.run(["docker", "compose", *COMPOSE_FILES, "stop", service], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise SetupError(f"Could not stop this project's {service} service. Check Docker Compose status.")


def compose_start(service: str) -> None:
    result = subprocess.run(["docker", "compose", *COMPOSE_FILES, "up", "-d", service], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        raise SetupError(f"Could not start this project's {service} service. Check Docker Compose status.")


def install_plugins(token: str) -> None:
    headers = jellyfin_headers(token)
    base = "http://127.0.0.1:8096"
    plugins = json.loads((CONFIG / "jellyfin" / "plugins" / "repositories.json").read_text())
    repo_urls = {item["name"]: item["url"] for item in plugins["repositories"]}
    current = json_request(base + "/Plugins", headers=headers)
    current_ids = {
        str(item.get("Id", item.get("id", ""))).replace("-", "").lower()
        for item in current
    }
    for plugin in plugins["plugins"]:
        guid = plugin["guid"].replace("-", "").lower()
        if guid in current_ids:
            print(f"Plugin already installed: {plugin['name']}")
            continue
        repo = repo_urls[plugin["repository"]]
        query = urllib.parse.urlencode({"assemblyGuid": plugin["guid"], "repositoryUrl": repo})
        url = f"{base}/Packages/Installed/{urllib.parse.quote(plugin['name'], safe='')}?{query}"
        json_request(url, "POST", headers=headers, timeout=180)
        print(f"Installed plugin package: {plugin['name']}")
    compose_stop("jellyfin")
    compose_start("jellyfin")
    wait_for(base + "/Plugins", headers=headers, attempts=60)


def configure_bazarr(sonarr: ArrApi, radarr: ArrApi, jf_key: str,
                     libraries: list[dict[str, Any]]) -> None:
    config_file = STATE / "bazarr" / "config" / "config.yaml"
    if not config_file.is_file():
        raise SetupError("Bazarr config seed is missing; run ./scripts/setup.sh first.")
    try:
        import yaml
    except ImportError:
        raise SetupError("PyYAML is required to read Bazarr's YAML config; install it with `sudo apt install python3-yaml`.") from None
    try:
        cfg = yaml.safe_load(config_file.read_text())
    except (OSError, yaml.YAMLError):
        raise SetupError("Bazarr config is not readable YAML; no changes were made.") from None
    if not isinstance(cfg, dict):
        raise SetupError("Bazarr config does not contain a YAML mapping; no changes were made.")
    cfg.setdefault("sonarr", {}).update({"ip": "sonarr", "port": 8989, "ssl": False,
                                         "base_url": "", "apikey": sonarr.key})
    cfg.setdefault("radarr", {}).update({"ip": "radarr", "port": 7878, "ssl": False,
                                         "base_url": "", "apikey": radarr.key})
    cfg.setdefault("jellyfin", {}).update({"url": "http://jellyfin:8096", "apikey": jf_key,
                                           "update_movie_library": True, "update_series_library": True,
                                           "refresh_method": "immediate"})
    movie_ids = [str(x.get("ItemId", "")) for x in libraries if x.get("CollectionType") == "movies"]
    series_ids = [str(x.get("ItemId", "")) for x in libraries if x.get("CollectionType") == "tvshows"]
    bazarr_key = str(cfg.get("auth", {}).get("apikey", ""))
    if not bazarr_key:
        raise SetupError("Bazarr API key is missing from its local config.")
    wait_for("http://127.0.0.1:6767/api/system/ping")
    headers = {"X-API-KEY": bazarr_key}
    profile = json.loads((CONFIG / "bazarr" / "english-profile.json").read_text())
    existing_profiles = json_request("http://127.0.0.1:6767/api/system/languages/profiles",
                                     headers=headers)
    profiles = existing_profiles if isinstance(existing_profiles, list) else []
    english_existing = next((item for item in profiles if item.get("name") == "English"), None)
    if english_existing:
        profile["profileId"] = english_existing["profileId"]
        profiles = [item for item in profiles if item.get("profileId") != profile["profileId"]]
    else:
        used = {int(item.get("profileId", 0)) for item in profiles}
        profile["profileId"] = max(used or {0}) + 1
    profiles.append(profile)
    enabled_providers = ["opensubtitlescom"]
    if ENV.get("SUBDL_API_KEY"):
        enabled_providers.append("subdl")
    if ENV.get("SUBSOURCE_API_KEY"):
        enabled_providers.append("subsource")
    form: dict[str, Any] = {
        "settings-sonarr-ip": "sonarr", "settings-sonarr-port": "8989",
        "settings-sonarr-apikey": sonarr.key, "settings-sonarr-ssl": "false",
        "settings-radarr-ip": "radarr", "settings-radarr-port": "7878",
        "settings-radarr-apikey": radarr.key, "settings-radarr-ssl": "false",
        "settings-jellyfin-url": "http://jellyfin:8096", "settings-jellyfin-apikey": jf_key,
        "settings-jellyfin-movie_library_ids": movie_ids,
        "settings-jellyfin-series_library_ids": series_ids,
        "settings-general-enabled_providers": enabled_providers,
        "settings-general-language_equals": ["en"],
        "settings-general-single_language": "false",
        "settings-general-use_embedded_subs": "false",
        "settings-general-parse_embedded_audio_track": "false",
        "settings-general-movie_default_enabled": "true",
        "settings-general-serie_default_enabled": "true",
        "settings-general-movie_default_profile": str(profile["profileId"]),
        "settings-general-serie_default_profile": str(profile["profileId"]),
        "settings-opensubtitlescom-username": ENV.get("OPENSUBTITLES_USERNAME", ""),
        "settings-opensubtitlescom-password": ENV.get("OPENSUBTITLES_PASSWORD", ""),
        "settings-subdl-api_key": ENV.get("SUBDL_API_KEY", ""),
        "settings-subsource-apikey": ENV.get("SUBSOURCE_API_KEY", ""),
        "languages-enabled": ["en"],
        "languages-profiles": json.dumps(profiles, ensure_ascii=False),
    }
    response = json_request("http://127.0.0.1:6767/api/system/settings", "POST",
                            headers=headers, form=form)
    if isinstance(response, str) and response:
        raise SetupError("Bazarr rejected its settings; check the local Bazarr UI for the field it did not accept.")


def maintainerr_call(path: str, method: str = "GET", body: Any = None) -> Any:
    return json_request("http://127.0.0.1:6246" + path, method, body=body)


def maintainerr_rules(group: dict[str, Any]) -> list[dict[str, Any]]:
    rule_file = group.get("ruleFile")
    if not isinstance(rule_file, str) or Path(rule_file).name != rule_file:
        raise SetupError(f"Maintainerr rule group {group.get('name')!r} has an invalid rule template path.")
    template_path = CONFIG / "maintainerr" / rule_file
    if not template_path.is_file():
        raise SetupError(f"Maintainerr rule template is missing: {rule_file}")
    response = maintainerr_call("/api/rules/yaml/decode", "POST", {
        "yaml": template_path.read_text(), "mediaType": group["dataType"],
    })
    if not isinstance(response, dict) or response.get("code") != 1:
        raise SetupError(f"Maintainerr could not decode the portable {group['dataType']} rule template.")
    skipped = int(response.get("skipped", 0) or 0)
    if skipped:
        raise SetupError(
            f"Maintainerr skipped {skipped} rule(s) in {rule_file}; refusing to create an incomplete group."
        )
    try:
        decoded = json.loads(response["result"])
    except (KeyError, TypeError, json.JSONDecodeError):
        raise SetupError(f"Maintainerr returned an invalid decoded result for {rule_file}.") from None
    rules = decoded.get("rules") if isinstance(decoded, dict) else decoded
    if not isinstance(rules, list) or not rules:
        raise SetupError(f"Maintainerr decoded no rules from {rule_file}.")
    decoded_rules: list[dict[str, Any]] = []
    for rule in rules:
        first_value = rule.get("firstVal") if isinstance(rule, dict) else None
        if (
            not isinstance(rule, dict)
            or not isinstance(rule.get("section"), int)
            or not isinstance(rule.get("action"), int)
            or not isinstance(first_value, list)
            or len(first_value) != 2
            or not all(isinstance(value, int) for value in first_value)
        ):
            raise SetupError(f"Maintainerr returned an invalid rule in {rule_file}.")
        decoded_rules.append(rule)
    return decoded_rules


def configure_maintainerr(jf_key: str, sonarr: ArrApi, radarr: ArrApi,
                          seerr_api_key: str, libraries: list[dict[str, Any]]) -> None:
    wait_for("http://127.0.0.1:6246/api/health/live")
    payload = {
        "jellyfin_url": "http://jellyfin:8096", "jellyfin_api_key": jf_key,
        "jellyfin_user_id": "",
    }
    saved = None
    for attempt in range(6):
        saved = maintainerr_call("/api/settings/jellyfin", "POST", payload)
        if not isinstance(saved, dict) or saved.get("status") != "NOK":
            break
        if attempt < 5:
            time.sleep(5)
    if isinstance(saved, dict) and saved.get("status") == "NOK":
        raise SetupError("Maintainerr could not connect to Jellyfin after waiting for the server to finish starting.")
    for service, name, url, key in (
        ("radarr", "Radarr", "http://radarr:7878", radarr.key),
        ("sonarr", "Sonarr", "http://sonarr:8989", sonarr.key),
    ):
        current = maintainerr_call(f"/api/settings/{service}")
        if not isinstance(current, list):
            current = []
        match = next((item for item in current if item.get("url") == url), None)
        payload = {"serverName": name, "url": url, "apiKey": key}
        if match:
            maintainerr_call(f"/api/settings/{service}/{match['id']}", "PUT", payload)
        else:
            maintainerr_call(f"/api/settings/{service}", "POST", payload)
    if seerr_api_key:
        maintainerr_call("/api/settings/seerr", "POST", {
            "url": "http://jellyseerr:5055", "api_key": seerr_api_key,
        })
    existing = maintainerr_call("/api/rules")
    existing_names = {item.get("name") for item in existing} if isinstance(existing, list) else set()
    by_type = {str(item.get("CollectionType", "")).lower(): str(item.get("ItemId", ""))
               for item in libraries if item.get("ItemId")}
    for group in json.loads((CONFIG / "maintainerr" / "rules.json").read_text())["groups"]:
        if group["name"] in existing_names:
            continue
        library_id = by_type.get("movies" if group["dataType"] == "movie" else "tvshows")
        if not library_id:
            print(f"Maintainerr rule group awaits its Jellyfin {group['dataType']} library: {group['name']}.")
            continue
        payload = {key: value for key, value in group.items() if key != "ruleFile"}
        payload["rules"] = maintainerr_rules(group)
        payload["libraryId"] = library_id
        result = maintainerr_call("/api/rules", "POST", payload)
        if isinstance(result, dict) and result.get("code") == 0:
            raise SetupError(f"Maintainerr rejected the portable rule group {group['name']!r}.")


def jellyfin_libraries(token: str) -> list[dict[str, Any]]:
    result = json_request("http://127.0.0.1:8096/Library/VirtualFolders",
                          headers=jellyfin_headers(token))
    return result if isinstance(result, list) else []


def main() -> int:
    try:
        sonarr, radarr, _prowlarr, sonarr_profiles, radarr_profiles = configure_arr_services()
        sync_seerr_servers(sonarr_profiles, radarr_profiles, sonarr.key, radarr.key)
        token, _user_id = authenticate_jellyfin()
        jf_key = jellyfin_api_key(token)
        libraries = jellyfin_libraries(token)
        configure_bazarr(sonarr, radarr, jf_key, libraries)
        add_plugin_repositories(token, sonarr, radarr, jf_key, libraries)
        install_plugins(token)
        configure_maintainerr(jf_key, sonarr, radarr, seerr_key(), libraries)
        print("\nPortable settings and service links have been applied.")
        print("Plugins were installed from the registered catalogs; Jellyfin may need a moment to mark them Active.")
        print("Maintainerr's imported rule groups are inactive until reviewed and enabled in its UI.")
        print("Check Prowlarr for tracker availability and enter any private tracker credentials there.")
        return 0
    except (SetupError, OSError, ValueError, KeyError) as exc:
        print(f"Setup stopped: {exc}", file=sys.stderr)
        print("No remote/source stack was contacted; this script targets this Compose project only.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
