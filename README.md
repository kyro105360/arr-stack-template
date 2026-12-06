# Jellyfin + *arr stack for WSL

## Requirements

- Windows with WSL 2, Ubuntu 24.04, and an NVIDIA GPU. Windows 11 22H2+ is recommended for mirrored WSL networking; NAT mode is covered as a fallback below.
- Keep this checkout and media on WSL's Linux filesystem, not under `/mnt/c`.

## Install WSL and Docker Engine

In **Windows PowerShell**, install WSL 2 and Ubuntu (skip the install command if already installed):

```powershell
wsl --install -d Ubuntu-24.04
wsl --update
```

Open Ubuntu and finish its first-run user setup. Install Git, clone this repo, and install Docker Engine, its CLI, and Compose inside Ubuntu. This does not use Docker Desktop:

```bash
sudo apt update && sudo apt install -y git python3-yaml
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

Moonfin early playback during an active torrent requires qBittorrent and the TorrentStream, SeerrStream, and AutoScan plugins. Add PIA credentials to start qBittorrent behind Gluetun; `configure-stack.sh` installs and links the plugins. See the [plugin requirements and setup](https://github.com/kyro105360/jellyfin-plugin-torrentstream#moonfin-early-playback). Playback becomes available only after Jellyfin indexes the file and enough startup data is verified.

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

## Public connection setup

This publishes Jellyfin and Jellyseerr through Caddy. The route is internet → DuckDNS → ISP gateway/router → Windows PC → WSL → Caddy. Only TCP 80 and 443 should be exposed; keep all service and admin ports local.

### 1. Confirm your ISP allows inbound access

You need a public IPv4 address and inbound TCP ports 80 and 443. Compare the WAN IPv4 shown by your router with the public IPv4 shown by a web search for “what is my IP.” If they differ, there may be CGNAT or another router upstream. If you have an ISP gateway and a separate router, bridge the gateway or forward the ports through both devices. If the ISP uses CGNAT or blocks these ports, ask for a public IPv4 address and ports 80/443 to be allowed, or use a tunnel service.

### 2. Configure DuckDNS

At [DuckDNS](https://www.duckdns.org/), register two subdomains and copy your token. If `.env` does not exist yet, create it with `cp .env.example .env`. Set these values in `.env` before `./scripts/setup.sh`:

```dotenv
JELLYFIN_DOMAIN=my-stack.duckdns.org
SEERR_DOMAIN=my-stack-seerr.duckdns.org
DUCKDNS_SUBDOMAINS=my-stack,my-stack-seerr
DUCKDNS_TOKEN=your-duckdns-token
```

If the stack is already running, rerun `./scripts/setup.sh` to start Caddy and DuckDNS, then rerun `./scripts/configure-stack.sh` to apply the public Seerr URL.

### 3. Use mirrored WSL networking

On Windows 11 22H2 or later, mirrored networking gives WSL the Windows network interfaces and avoids routing to a separate, changing WSL IP. In PowerShell, open `%UserProfile%\.wslconfig`:

```powershell
notepad.exe "$env:USERPROFILE\.wslconfig"
```

Add these settings under `[wsl2]`. If that section already exists, add only the `networkingMode` and `firewall` lines to it:

```ini
[wsl2]
networkingMode=mirrored
firewall=true
```

Then apply the setting:

```powershell
wsl --update
wsl --shutdown
```

Open Ubuntu again. In this mode, the router forwards to the Windows PC's LAN IP; there is no separate WSL IP to keep updated. Microsoft documents [mirrored networking](https://learn.microsoft.com/windows/wsl/networking) and [WSL configuration](https://learn.microsoft.com/windows/wsl/wsl-config).

For Windows versions without mirrored networking, use NAT mode: the router still targets the Windows PC's LAN IP, and Windows `portproxy` forwards ports 80/443 to WSL's current private IP. Run this in **Administrator PowerShell** after starting WSL, replacing the distro name if needed (`wsl.exe --list --quiet`):

```powershell
$wslDistro = 'Ubuntu-24.04'
$wslIp = ((wsl.exe -d $wslDistro hostname -I) -split '\s+' | Where-Object { $_ } | Select-Object -First 1)
if (-not $wslIp) { throw 'Could not read the WSL IP. Start the Ubuntu distro and retry.' }
Set-Service iphlpsvc -StartupType Automatic
Start-Service iphlpsvc
foreach ($port in 80, 443) {
  netsh interface portproxy delete v4tov4 listenport=$port listenaddress=0.0.0.0 2>$null | Out-Null
  netsh interface portproxy add v4tov4 listenport=$port listenaddress=0.0.0.0 connectport=$port connectaddress=$wslIp
}
```

WSL's NAT IP can change after a restart, so rerun the block each time WSL restarts. Mirrored mode avoids this maintenance.

### 4. Allow the web ports through Windows firewalls

In **Administrator PowerShell**, allow the Caddy ports through Windows Firewall and, where available, WSL's Hyper-V firewall:

```powershell
$windowsRule = Get-NetFirewallRule -DisplayName 'Arr Stack WSL Web (Windows)' -ErrorAction SilentlyContinue
if ($windowsRule) { $windowsRule | Remove-NetFirewallRule }
New-NetFirewallRule -DisplayName 'Arr Stack WSL Web (Windows)' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 80,443 -Profile Any

if (Get-Command New-NetFirewallHyperVRule -ErrorAction SilentlyContinue) {
  $hyperVRule = Get-NetFirewallHyperVRule -Name 'ArrStackWeb' -ErrorAction SilentlyContinue
  if ($hyperVRule) { Remove-NetFirewallHyperVRule -Name 'ArrStackWeb' }
  New-NetFirewallHyperVRule -Name 'ArrStackWeb' -DisplayName 'Arr Stack Web (WSL)' -Direction Inbound -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Protocol TCP -LocalPorts 80,443
}
```

The Hyper-V rule is for Windows 11 22H2+ with the WSL Hyper-V firewall. Ensure no other Windows service is already using TCP 80 or 443.

### 5. Forward ports on the router

Give the Windows PC a DHCP reservation so its LAN IP stays stable. In the router's port-forwarding, virtual-server, or NAT page, forward **TCP 80 → Windows-LAN-IP:80** and **TCP 443 → Windows-LAN-IP:443**. With an ISP gateway plus a separate router, forward these ports through both devices or put the gateway in bridge mode. DuckDNS updates DNS; it does not configure the router.

### 6. Start and verify

WSL stops when it has no running Linux processes, even if Docker is enabled as a systemd service. To start the distro at Windows sign-in and keep it running, create this task in PowerShell, replacing the distro name if needed (`wsl.exe --list --quiet`):

```powershell
$wslDistro = 'Ubuntu-24.04'
$windowsUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$wslArgs = "-d `"$wslDistro`" --exec /usr/bin/sleep infinity"
$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\wsl.exe" -Argument $wslArgs
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $windowsUser
$principal = New-ScheduledTaskPrincipal -UserId $windowsUser -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'Arr Stack WSL' -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force
```

The task keeps WSL running while you are signed in. Keep the PC awake and connected to the internet.

Check DNS with `Resolve-DnsName my-stack.duckdns.org`, then test `https://my-stack.duckdns.org` and `https://my-stack-seerr.duckdns.org` from a phone using cellular data. Caddy obtains HTTPS certificates automatically; first setup can take a few minutes. If it fails, inspect `docker compose -f compose.yaml -f compose.nvidia.yaml --profile proxy logs caddy duckdns`, verify the router forwards to the Windows LAN IP, and check the ISP/public-IP requirements above. A router without NAT loopback may not let you test the public name from inside your home network.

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

The configurator writes subtitle credentials to Jellyfin, SubBuzz, and Bazarr; Bazarr enables SubDL and SubSource only when their API keys are set. Bazarr downloads English external subtitles only. DuckDNS credentials are covered in [Public connection setup](#public-connection-setup).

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
