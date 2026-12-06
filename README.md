# Jellyfin + *arr stack for WSL

This repository recreates the reusable service and plugin setup from a working Jellyfin/*arr stack. It keeps the non-secret settings and automates internal wiring while leaving account credentials, API keys, public hostnames, and machine-specific paths to the person installing it.

It uses the official Moonbase plugin and the Moonfin web app that Moonbase serves. No Moonfin client build or Moonbase fork is included in this repository.

## What is included

- Jellyfin, Gluetun, qBittorrent, Sonarr, Radarr, Bazarr, Prowlarr, FlareSolverr, Jellyseerr, Maintainerr, EpiSeerr, Caddy, DeUnhealth, and Tdarr.
- Shared `/data` paths for downloads and media, with Sonarr/Radarr quality profiles and size limits copied as portable settings.
- The existing public Prowlarr indexer set and a minimum-seeder preference of five. Private tracker accounts are not included.
- Jellyfin plugin catalog entries and settings templates for AutoScan, Custom Tabs, Imported Version Priority, Intro Skipper, Merge Versions, Moonbase, Open Subtitles, Seerr Discover, SeerrStream, TorrentStream, and SubBuzz.
- English external subtitle defaults. Provider/API credentials are blank and are entered by the installer.
- Automatic generation of local credentials and automatic linking of Prowlarr, Sonarr, Radarr, qBittorrent, Bazarr, Jellyseerr, Maintainerr, and the Jellyfin plugins that need internal connections.
- Optional Caddy reverse proxy and optional NVIDIA device support.
- Portable EpiSeerr and Tdarr settings, plus the two Maintainerr “leaving soon” rule definitions from the source setup.

The repository does not contain live app databases, media, users, watch history, request history, source-server IDs, VPN credentials, API keys, private tracker credentials, or custom Moonfin/Moonbase binaries.

## WSL prerequisites

Use WSL 2 with Docker Desktop's WSL integration or Docker Engine plus the Compose plugin inside the same WSL distribution. Do not keep this checkout or media on `/mnt/c` or another Windows-mounted drive. WSL's Linux filesystem supports the ownership, permissions, and hardlinks the *arr import flow expects; Windows-mounted filesystems can make `chmod`, `chown`, and hardlinks behave differently.

Install the repository inside your WSL home directory, for example:

```bash
mkdir -p ~/docker
cd ~/docker
git clone https://github.com/kyro105360/arr-stack-template.git
cd arr-stack-template
```

For an existing checkout, run `pwd -P` and `df -T .`. The filesystem type should be a Linux filesystem such as `ext4`, not `9p`, `drvfs`, or `cifs`.

## Install

Run the setup wizard:

```bash
./scripts/setup.sh
```

Run it as your normal WSL user, without `sudo`. It creates a private `.env`, generates local service credentials, applies that user's UID/GID, creates the shared media/download folders, fixes permissions on new folders, pulls the images, and starts the stack. It prompts for the VPN username/password. External provider credentials may be added in `.env` later; blank optional keys do not prevent startup.

The setup script does not run against the source stack. It only operates on the Compose project in this checkout.

### First-run app setup

Some applications require a human-created admin account before they expose their settings API. Complete these one-time screens:

1. Jellyfin: open `http://localhost:8096`, complete its first-run wizard, create the admin user, and add the Movies and Shows libraries using `/data/media/movies` and `/data/media/tv`.
2. Jellyseerr: open `http://localhost:5055` and connect the Jellyfin server. The rest of the Arr and plugin links are added by the configurator.
3. qBittorrent's generated login and categories are set by the configurator. If its automatic bootstrap cannot find the temporary password, sign in at `http://localhost:8081` using the password shown by `docker compose logs qbittorrent`, set WebUI credentials to the values in `.env`, then rerun.
4. Keep the default host ports local-only. To reach Jellyfin from other devices, either configure the optional Caddy proxy or change only the Jellyfin port binding in `compose.yaml` to publish it on your LAN. Maintainerr has no built-in login, so its UI and API are bound to localhost by default.

The local app pages are:

| Service | Address |
| --- | --- |
| Jellyfin | `http://localhost:8096` |
| Jellyseerr | `http://localhost:5055` |
| qBittorrent | `http://localhost:8081` |
| Sonarr / Radarr | `http://localhost:8989` / `http://localhost:7878` |
| Prowlarr / Bazarr | `http://localhost:9696` / `http://localhost:6767` |
| Maintainerr / EpiSeerr | `http://localhost:6246` / `http://localhost:5002` |
| Tdarr | `http://localhost:8265` |

Now run:

```bash
./scripts/configure-stack.sh
```

It asks for the Jellyfin admin login without saving it, registers the plugin catalogs, installs the listed plugins through Jellyfin's package manager, applies the sanitized plugin settings, configures Sonarr/Radarr quality profiles and media roots, bootstraps qBittorrent's WebUI and categories, adds qBittorrent download clients, links Sonarr/Radarr to Prowlarr, adds public indexers with a five-seeder minimum, applies Bazarr's English-only external subtitle settings, links Jellyseerr and Maintainerr to the local services, and creates the portable Maintainerr rules in an inactive state. It reads API keys from this new local installation; it never copies keys from another server.

The configurator can be run again. It updates the managed values and preserves existing application databases and unrelated preferences. Existing Maintainerr groups with the same names are left alone. The imported groups start inactive because their rules can eventually trigger media removal; review them in Maintainerr and enable them only after confirming the selected libraries and behavior.

Open Jellyfin Dashboard → Plugins to confirm the plugins show Active. Moonfin Web is then served at `/Moonfin/Web/` by the official Moonbase plugin.

## External credentials

The template contains no external provider credentials. Add the credentials you personally use to `.env` and rerun `./scripts/configure-stack.sh` to apply the settings it manages:

- Gluetun: VPN service provider, protocol, username/password, and region.
- Jellyfin/Moonbase metadata: TMDB and optional MDBList API keys.
- Subtitles: OpenSubtitles username/password/API key and optional SubDL/SubSource keys. Bazarr searches only OpenSubtitles.com unless you choose other providers yourself; it uses the English-only profile and embedded subtitle use is disabled. SubBuzz keeps the source setup's provider toggles but has no account tokens/passwords filled in.
- Private indexers: add your own account/passkey details in Prowlarr; they are not present in the template.
- Reverse proxy: set `JELLYFIN_DOMAIN` and `SEERR_DOMAIN` to hostnames whose DNS points to your server, then start with `docker compose --profile proxy up -d`.

The setup wizard generates local qBittorrent, Bazarr, Tdarr, and Moonbase secrets. Sonarr, Radarr, and Prowlarr create local API keys on first start; the configurator reads and links them locally. Jellyfin's admin credential is entered only into the setup process and is not written to `.env`.

## Included settings and remaining first-run work

The portable Arr profiles retain the source setup's quality groups, upgrade behavior, and size limits, including the Sonarr 1080p and Radarr 1080p/4K MiB-per-minute values. Sonarr/Radarr root paths, qBittorrent categories, delay settings, media-management settings, and the public Prowlarr indexers are included.

Plugin binaries are not bundled. Jellyfin downloads each compatible version from the registered project catalogs, including the official Moonbase plugin. Moonfin Web is served by official Moonbase at `/Moonfin/Web/`; this repo includes no Moonfin fork or custom build. Plugin settings are seeded from the portable XML templates.

The setup also seeds EpiSeerr's non-secret rule settings and Tdarr's server/node settings. Their databases are deliberately fresh. Complete their service-specific connection screens and, in Tdarr, add your libraries and select any processing flows after first start. Those live databases contain machine-specific IDs and credentials and are not portable. Personal downloader requests, media-specific rule histories, users, watch history, and private tracker logins are likewise not included.

Maintainerr's two reusable rule groups are installed against the new Jellyfin Movies/Shows libraries, with groups inactive pending review. User library IDs are discovered on that installation for both Maintainerr and Moonbase, rather than copied from the source server.

Jellyfin's subtitle preference is per user. Set each Jellyfin user to prefer English subtitles in their Playback settings; Bazarr's automatic downloads already use only English. Add any external service API credentials you want in `.env` before running the configurator.

## WSL file and folder permissions

The setup script uses `id -u` and `id -g` for the containers that support custom users, creates new files as the WSL user, and sets new shared data directories to group-writable mode `2775`. Seerr's official image normally runs as UID 1000; this Compose file runs it as your selected WSL UID/GID so its config remains writable without a separate ownership fix. It stores `.env` and seeded files containing generated credentials as mode `0600`. Setup refuses to run as root or initialize when the repository or `DATA_LOCATION` is on a Windows-mounted filesystem because those permissions and hardlinks are unreliable there.

If you manually move or restore folders later, from the repository root set `MEDIA_ROOT` to the `DATA_LOCATION` value from `.env`, then run:

```bash
MEDIA_ROOT="/your/wsl/media/path"
sudo chown -R "$(id -u):$(id -g)" state "$MEDIA_ROOT"
chmod 600 .env
find "$MEDIA_ROOT" -type d -exec chmod 2775 {} +
find "$MEDIA_ROOT" -type f -exec chmod 0664 {} +
```

Do not use `chmod 777`. Keep downloads and final media under the same `DATA_LOCATION` mount so completed downloads can be imported or hardlinked without crossing filesystems. Setup rejects paths under `/mnt/<drive>`; move the media path into WSL's Linux filesystem before starting the stack.

## Optional GPU support

The base Compose file runs without GPU access. If WSL2 has NVIDIA Container Toolkit/GPU support configured and you want Jellyfin to see the GPU, use:

```bash
docker compose -f compose.yaml -f compose.nvidia.yaml up -d
```

GPU visibility alone does not turn on video transcoding. Keep Jellyfin's per-user video-transcoding permission disabled if you want direct-play/remux-only playback.

## Updating

Application image tags remain dynamic, as in the source stack. Update containers with:

```bash
docker compose pull
docker compose up -d
```

Jellyfin plugin packages come from their configured official/GitHub plugin catalogs. Use Jellyfin Dashboard → Plugins → Catalog to update plugins, then restart Jellyfin. The config templates in this repo let a fresh installation recreate the non-secret settings; do not replace an existing `state/` folder with template files.

## Backups and safety

Back up `state/` and `.env` privately. Never commit either. Back up `data/` separately if you want to preserve media. To start fresh, stop the stack and move or remove only this repository's `state/` directory; it contains all application databases and credentials generated on that installation.
