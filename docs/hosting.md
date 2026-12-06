# Public hosting with DuckDNS

This publishes Jellyfin and Jellyseerr through Caddy. The other service ports remain local.

1. At [DuckDNS](https://www.duckdns.org/), register two names, for example `my-stack` and `my-stack-seerr`, and copy your token.
2. Set these values in `.env`:

   ```dotenv
   JELLYFIN_DOMAIN=my-stack.duckdns.org
   SEERR_DOMAIN=my-stack-seerr.duckdns.org
   DUCKDNS_SUBDOMAINS=my-stack,my-stack-seerr
   DUCKDNS_TOKEN=your-duckdns-token
   ```

3. Run `./scripts/setup.sh`. It starts DuckDNS and Caddy with the rest of the stack.
4. In **Administrator PowerShell**, forward Windows ports 80 and 443 to WSL. Run this after WSL starts, and again whenever the WSL address changes:

   ```powershell
   Set-Service iphlpsvc -StartupType Automatic
   Start-Service iphlpsvc
   $wslIp = ((wsl.exe -d Ubuntu-24.04 hostname -I) -split '\s+')[0]
   netsh interface portproxy delete v4tov4 listenport=80 listenaddress=0.0.0.0
   netsh interface portproxy delete v4tov4 listenport=443 listenaddress=0.0.0.0
   netsh interface portproxy add v4tov4 listenport=80 listenaddress=0.0.0.0 connectport=80 connectaddress=$wslIp
   netsh interface portproxy add v4tov4 listenport=443 listenaddress=0.0.0.0 connectport=443 connectaddress=$wslIp
   Get-NetFirewallRule -DisplayName 'Arr Stack WSL Web' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
   New-NetFirewallRule -DisplayName 'Arr Stack WSL Web' -Direction Inbound -Protocol TCP -LocalPort 80,443 -Action Allow
   ```

   Replace `Ubuntu-24.04` if your distro has a different name (`wsl.exe --list --quiet`).
5. Give the Windows PC a DHCP reservation in your router. Forward **TCP 80 and 443** from the internet to that PC's reserved LAN address on the same ports.

DuckDNS updates the public DNS records; it does not configure your router. Do not forward the Arr, qBittorrent, or other admin ports. If your ISP uses CGNAT or blocks inbound ports, ask for a public IPv4 address or use a tunnel service.
