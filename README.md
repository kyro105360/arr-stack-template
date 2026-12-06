# Jellyfin + *arr stack for WSL

## Requirements

- WSL 2 with Docker Desktop WSL integration or Docker Engine and Compose installed in the WSL distribution.
- Keep this checkout and media on WSL's Linux filesystem. Do not use `/mnt/c` or other Windows-mounted paths; setup rejects them.

Clone the repository in WSL:

```bash
mkdir -p ~/docker
cd ~/docker
git clone https://github.com/kyro105360/arr-stack-template.git
cd arr-stack-template
```

## Install

Run as your normal WSL user, without `sudo`:

```bash
./scripts/setup.sh
```

Setup creates `.env`, asks for VPN credentials, generates local passwords and API keys, prepares folders, and starts the containers.

Complete the initial setup:

1. Open Jellyfin at `http://localhost:8096`. Create the admin user and Movies and Shows libraries at `/data/media/movies` and `/data/media/tv`.
2. Open Jellyseerr at `http://localhost:5055` and connect Jellyfin.
3. Run `./scripts/configure-stack.sh`. It links the services, installs the configured Jellyfin plugins, and applies the stack settings. Enter the Jellyfin admin login when prompted; it is not saved.

Moonfin Web is served by the official Moonbase plugin installed by the configurator.

Maintainerr's imported groups start disabled. Review them before enabling. If you use Tdarr, add its libraries and processing flows in the Tdarr UI. Finish any EpiSeerr service-specific settings in its UI.

If qBittorrent setup cannot find its temporary password, get it with `docker compose logs qbittorrent`, sign in at `http://localhost:8081`, set the WebUI credentials to the values in `.env`, then rerun the configurator.

Service pages are bound to localhost by default:

| Service | Address |
| --- | --- |
| Jellyfin / Jellyseerr | `http://localhost:8096` / `http://localhost:5055` |
| qBittorrent | `http://localhost:8081` |
| Sonarr / Radarr | `http://localhost:8989` / `http://localhost:7878` |
| Prowlarr / Bazarr | `http://localhost:9696` / `http://localhost:6767` |
| Maintainerr / EpiSeerr | `http://localhost:6246` / `http://localhost:5002` |
| Tdarr | `http://localhost:8265` |

Keep these ports local unless you intentionally configure network access. Maintainerr has no login. For Caddy, set both `JELLYFIN_DOMAIN` and `SEERR_DOMAIN` in `.env`, then run `docker compose --profile proxy up -d`.

## External credentials

External credentials are blank in the template. Add the ones you use to `.env`; rerun `./scripts/configure-stack.sh` to apply supported settings.

- **VPN:** Set provider, protocol, region, username, and password. Setup prompts for username and password.
- **Metadata:** Add TMDB and optional MDBList API keys.
- **Subtitles:** Add OpenSubtitles credentials/API key and optional SubDL or SubSource keys. Bazarr is set to download English external subtitles only.
- **Private indexers:** Add your own credentials in Prowlarr.
- **Reverse proxy:** Set `JELLYFIN_DOMAIN` and `SEERR_DOMAIN` to your hostnames.

Internal API keys and service passwords are generated locally and linked automatically. Set each Jellyfin user's subtitle preference to English in their Playback settings.

## WSL permissions

Setup uses your WSL UID/GID, creates new media folders with mode `2775`, stores `.env` with mode `0600`, and checks that folders are writable. It refuses to run as root or use Windows-mounted paths. If setup reports a permissions error, fix ownership and rerun it as your normal WSL user.

If you manually move or restore folders, set `MEDIA_ROOT` to the `DATA_LOCATION` from `.env`, then run from the repository directory:

```bash
MEDIA_ROOT="/your/wsl/media/path"
sudo chown -R "$(id -u):$(id -g)" state "$MEDIA_ROOT"
chmod 600 .env
find "$MEDIA_ROOT" -type d -exec chmod 2775 {} +
find "$MEDIA_ROOT" -type f -exec chmod 0664 {} +
```

Do not use `chmod 777`. Keep downloads and media under the same `DATA_LOCATION` so imports can use hardlinks.

## Optional NVIDIA support

If NVIDIA Container Toolkit is configured in WSL, start with:

```bash
docker compose -f compose.yaml -f compose.nvidia.yaml up -d
```

This makes the GPU visible to Jellyfin; it does not enable video transcoding.

## Updates and backups

Images use dynamic tags. Update containers with `docker compose pull` followed by `docker compose up -d`. Update Jellyfin plugins from Dashboard → Plugins → Catalog.

Back up `state/` and `.env` privately. Never commit them. Back up `data/` separately if you want to preserve media.
