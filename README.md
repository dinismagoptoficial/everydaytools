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

Plain Docker, from a checkout:

```bash
cp .env.example .env
docker compose up -d --build --wait
```

## Install with an AI assistant

Give the assistant this prompt:

```
Install Everyday Tools from https://github.com/dinismagoptoficial/everydaytools on this machine. Read AGENTS.md in that repository and follow it. Ask me before any sudo or destructive step. Do not delete Docker volumes or data. When it is running, check /api/health and tell me the URL.
```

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

Copy this repository onto the NAS and create `/volume1/docker/everyday-tools/data`. From the repository folder:

```bash
docker compose -f compose.synology.yaml up -d --build
```

Or in Container Manager open Project, create a project from that folder, and use `compose.synology.yaml`. The file builds the image from the repository. There is no published GHCR image yet. The app listens on port 8080 so it does not clash with DSM. Open `http://NAS-IP:8080`. DSM already handles local names, so use the NAS IP or the NAS hostname.

To update, refresh the repository files and run the same command again. The data folder stays put.

## License

MIT. Created by [Dinis Mago](https://github.com/dinismagoptoficial).

The container also ships LibreDWG `dwg2dxf` as a separate GPL-3.0 program. See `THIRD_PARTY_NOTICES.md`.
