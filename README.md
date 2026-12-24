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

1. Download the project zip from GitHub and unpack it into `/volume1/docker/everyday-tools`. The folder should contain `compose.synology.yaml` and the `Dockerfile`.
2. Create the folder `/volume1/docker/everyday-tools/data`.
3. In Container Manager, open Project, create a project, set the path to `/volume1/docker/everyday-tools`, and use `compose.synology.yaml`.
4. Open `http://NAS-IP:8080`. Use the NAS IP or the NAS hostname.

The app uses port 8080 so it stays out of the way of DSM. Git is not required.

To update, replace the project files, keep the `data` folder, and rebuild the project in Container Manager.

QuickConnect only reaches DSM and Synology packages. It will not open this app.

To use it away from home, pick one of these:

1. DSM reverse proxy. Point your domain, or a Synology DDNS name, at the NAS and forward port 443. Add an HTTPS certificate in DSM. Then open Control Panel, Login Portal, Advanced, Reverse Proxy, and send that hostname to `http://127.0.0.1:8080`.
2. Tailscale. Install the Tailscale package on the NAS, sign in, and open the NAS Tailscale address on port 8080.
3. Cloudflare Tunnel. Point the tunnel at `http://127.0.0.1:8080`.

Leave the Everyday Tools login on.

## License

MIT. Created by [Dinis Mago](https://github.com/dinismagoptoficial).

The container also ships LibreDWG `dwg2dxf` as a separate GPL-3.0 program. See `THIRD_PARTY_NOTICES.md`.
