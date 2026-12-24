# Everyday Tools

Self-hosted tools for PDFs, Office files, images, video and audio. Files stay on your machine and are deleted after an hour.

[Português](README.pt.md)

![CI](https://github.com/dinismagoptoficial/everydaytools/actions/workflows/ci.yml/badge.svg)

## Install

On a Linux server with apt, dnf, yum, zypper, pacman or apk:

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

The installer adds Docker if it is missing, starts the app, and prints the URL. Open `http://everyday-tools.local` or the server IP and create the administrator account. There is no default password.

If `.local` does not resolve on your network, use the IP address.

## Update

```bash
sudo everyday-tools update
```

That backs up first, keeps the data volume, `secret.key` and accounts, and rolls back if the health check fails.

Automatic updates are off. To turn them on: `sudo everyday-tools auto-update on`.

## Data

The app lives in `/opt/everyday-tools`. Accounts and settings are in the Docker volume `everyday-tools_everyday-data`. Backups go to `/opt/everyday-tools/backups`.

```bash
sudo everyday-tools backup
```

## Synology

Create the folder `/volume1/docker/everyday-tools/data`. In Container Manager open Project, create a project, and paste `compose.synology.yaml`. The app listens on port 8080 so it does not clash with DSM. Open `http://NAS-IP:8080`. DSM already handles local names, so use the NAS IP or the NAS hostname.

To update, change the image tag in the project or pull `ghcr.io/dinismagoptoficial/everydaytools:latest` and recreate the containers. The data folder stays put.

QuickConnect does not publish this app. Synology lists the services QuickConnect can reach, and third-party apps are not on that list. A QuickConnect address will not open port 8080, and it will not follow a custom reverse proxy rule for this container.

To open it from outside the house network, use one of these:

1. DSM reverse proxy. Point your own domain, or a Synology DDNS name, at the NAS and forward port 443. Add an HTTPS certificate in DSM. In Control Panel, Login Portal, Advanced, Reverse Proxy, send that hostname to `http://127.0.0.1:8080`.
2. Tailscale. Install the Tailscale package on the NAS, sign in, and open the NAS Tailscale address on port 8080 from a device that is on the same Tailscale network.
3. Cloudflare Tunnel. Run a tunnel that sends your hostname to `http://127.0.0.1:8080`.

Keep the Everyday Tools login turned on. Do not put the app on the internet without an account.

## License

MIT. Created by [Dinis Mago](https://github.com/dinismagoptoficial).

The container also ships LibreDWG `dwg2dxf` as a separate GPL-3.0 program. See `THIRD_PARTY_NOTICES.md`.
