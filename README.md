# Jellyfin + *arr stack for WSL

## Requirements

- Windows with WSL 2, Ubuntu 24.04, and an NVIDIA GPU.
- Keep this checkout and media on WSL's Linux filesystem, not under `/mnt/c`.

## Install WSL and Docker Engine

In **Windows PowerShell**, install WSL 2 and Ubuntu (skip the install command if already installed):

```powershell
wsl --install -d Ubuntu-24.04
wsl --update
```

Open Ubuntu and finish its first-run user setup. Install Git, clone this repo, and install Docker Engine, its CLI, and Compose inside Ubuntu. This does not use Docker Desktop:

```bash
sudo apt update && sudo apt install -y git
mkdir -p ~/docker && cd ~/docker
git clone https://github.com/kyro105360/arr-stack-template.git
cd arr-stack-template
./scripts/install-wsl-docker.sh
```

The installer enables systemd in WSL. If prompted, run `wsl --shutdown` in PowerShell, reopen Ubuntu, and rerun the installer. Then run `wsl --shutdown` once more and reopen Ubuntu so Docker group membership takes effect. Verify with `docker run hello-world` and `docker compose version`. The `docker` group grants root-level control of the system. See [Docker's Engine guide](https://docs.docker.com/engine/install/ubuntu/) and [Microsoft's WSL systemd instructions](https://learn.microsoft.com/windows/wsl/systemd).

## Enable NVIDIA GPU support

Install the latest NVIDIA Windows driver for WSL using [NVIDIA's WSL guide](https://docs.nvidia.com/cuda/wsl-user-guide/). Then in PowerShell run:

```powershell
wsl --update
wsl --shutdown
```

Reopen Ubuntu and run:

```bash
./scripts/install-wsl-nvidia.sh
```

Do not install a Linux NVIDIA display driver inside WSL. The Docker setup always includes the NVIDIA Compose configuration. This makes the GPU available to Jellyfin; hardware transcoding remains disabled until enabled in Jellyfin.

## Start the stack

Run as your normal WSL user, without `sudo`:

```bash
./scripts/setup.sh
```

Setup creates `.env`, generates local passwords and API keys, prepares folders, and starts the containers. VPN credentials are optional; press Enter at any VPN prompt to start without Gluetun and qBittorrent.

Complete the initial setup:

1. Open Jellyfin at `http://localhost:8096`. Create the admin user and Movies and Shows libraries at `/data/media/movies` and `/data/media/tv`.
2. Open Jellyseerr at `http://localhost:5055` and connect Jellyfin.
3. Run `./scripts/configure-stack.sh`. It links the services, installs the configured Jellyfin plugins, applies the stack settings, and sets Moonbase's global Media Bar libraries from the Movies and Shows libraries you created. Enter the Jellyfin admin login when prompted; it is not saved.

Moonfin Web is served by the official Moonbase plugin installed by the configurator. Maintainerr's imported groups start disabled; review them before enabling. If you use Tdarr, add its libraries and processing flows in Tdarr. Finish any EpiSeerr service-specific settings in its UI.

With VPN enabled, if qBittorrent setup cannot find its temporary password, get it with `docker compose -f compose.yaml -f compose.nvidia.yaml --profile vpn logs qbittorrent`, sign in at `http://localhost:8081`, set the WebUI credentials to the values in `.env`, then rerun the configurator.

## VPN port forwarding

VPN is optional. To enable it later, add both OpenVPN credentials to `.env` and rerun `./scripts/setup.sh`, then rerun `./scripts/configure-stack.sh`. Until then, Gluetun and qBittorrent stay off, and the qBittorrent download client stays disabled in Sonarr and Radarr while the rest of the stack runs.

The default is PIA/OpenVPN, pinned to `CA Toronto` and `Server-12613-7a` as in the source setup. Enter your PIA OpenVPN username and password in `.env`. Gluetun requests the forwarded port and updates qBittorrent's listening port automatically, including after VPN reconnects. This VPN port does not need a router rule. See [Gluetun's PIA setup notes](https://github.com/qdm12/gluetun-wiki/blob/main/setup/providers/private-internet-access.md) for supported settings.

## Service pages

Service pages are bound to localhost by default:

| Service | Address |
| --- | --- |
| Jellyfin / Jellyseerr | `http://localhost:8096` / `http://localhost:5055` |
| qBittorrent | `http://localhost:8081` |
| Sonarr / Radarr | `http://localhost:8989` / `http://localhost:7878` |
| Prowlarr / Bazarr | `http://localhost:9696` / `http://localhost:6767` |
| Maintainerr / EpiSeerr | `http://localhost:6246` / `http://localhost:5002` |
| Tdarr | `http://localhost:8265` |

For public Jellyfin and Jellyseerr access through DuckDNS and Caddy, follow [Public hosting with DuckDNS](docs/hosting.md). Do not expose the other service ports.

## External API keys

After `./scripts/setup.sh`, open `.env` from the repository folder with `nano .env` and enter the provider credentials listed below. Save the file, then run `./scripts/configure-stack.sh`. The setup does not create provider accounts or keys.

| `.env` variable | Where to get it | Used for |
| --- | --- | --- |
| `TMDB_API_KEY` | Sign in to [TMDb](https://www.themoviedb.org/), then open Account Settings → API | Jellyfin TMDb plugin and Moonbase metadata features |
| `MDLIST_API_KEY` | Sign in to [MDBList](https://mdblist.com/), then open Preferences → API | Moonbase MDBList features |
| `OPENSUBTITLES_USERNAME`, `OPENSUBTITLES_PASSWORD` | Your [OpenSubtitles.com](https://www.opensubtitles.com/) account login | OpenSubtitles in Jellyfin, SubBuzz, and Bazarr |
| `OPENSUBTITLES_API_KEY` | Sign in and register an app at [OpenSubtitles Consumers](https://www.opensubtitles.com/en/consumers) | OpenSubtitles provider in SubBuzz |
| `SUBDL_API_KEY` | Create a [SubDL](https://subdl.com/) account, then open your panel → API | SubDL provider in SubBuzz and Bazarr |
| `SUBSOURCE_API_KEY` | Sign in to [SubSource](https://subsource.net/), then open your account dashboard → API | SubSource provider in SubBuzz and Bazarr |

Configure the listed subtitle providers as part of setup. SubDL and SubSource are strongly recommended; using both provides broader source coverage. Bazarr is configured to download English external subtitles only. DuckDNS credentials are covered in the [hosting guide](docs/hosting.md).

Internal API keys and service passwords are generated locally and linked automatically. Set each Jellyfin user's subtitle preference to English in Playback settings.

## WSL permissions

Setup uses your WSL UID/GID, creates new media folders with mode `2775`, stores `.env` with mode `0600`, and checks that folders are writable. It refuses to run as root or use Windows-mounted paths.

If you manually move or restore folders, set `MEDIA_ROOT` to the `DATA_LOCATION` from `.env`, then run from the repository directory:

```bash
MEDIA_ROOT="/your/wsl/media/path"
sudo chown -R "$(id -u):$(id -g)" state "$MEDIA_ROOT"
chmod 600 .env
find "$MEDIA_ROOT" -type d -exec chmod 2775 {} +
find "$MEDIA_ROOT" -type f -exec chmod 0664 {} +
```

Do not use `chmod 777`. Keep downloads and media under the same `DATA_LOCATION` so imports can use hardlinks.

## Updates and backups

Update with `docker compose -f compose.yaml -f compose.nvidia.yaml pull` followed by `docker compose -f compose.yaml -f compose.nvidia.yaml up -d`. Add `--profile vpn` if VPN credentials are set and `--profile proxy` if using DuckDNS hosting. Update Jellyfin plugins from Dashboard → Plugins → Catalog.

Back up `state/` and `.env` privately. Never commit them. Back up `data/` separately if you want to preserve media.
