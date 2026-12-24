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

DSM 7.2 or later, with Container Manager. Copy this repository onto the NAS, for example under `/volume1/docker/everyday-tools/src`. Create the data folder `/volume1/docker/everyday-tools/data`. The folder can belong to your DSM user. The first start rewrites it for the container user 10001. Do not set PUID or PGID. This image does not read those variables.

From the repository folder, over SSH:

```bash
sudo docker compose -f compose.synology.yaml up -d --build
```

Or in Container Manager: Project, Create, set the path to the repository folder, and paste `compose.synology.yaml`. Container Manager looks for `docker-compose.yml` by default, so paste the file or copy it to that name. The project builds the image from the repository. There is no published GHCR image yet. After the first `v*` tag, the release workflow will publish `linux/amd64` and `linux/arm64`.

The app listens on port 8080. That avoids DSM ports 5000, 5001, 80 and 443. Open `http://NAS-IP:8080`. Use the NAS IP or the DSM hostname. `everyday-tools.local` is not published on Synology.

The default stack wants about 4 GB of RAM. On a 2 GB model, add the low-memory file:

```bash
sudo docker compose -f compose.synology.yaml -f compose.low-memory.yaml up -d --build
```

DSM kernels are older than Linux 5.13, so they do not provide Landlock. The site can start, but conversions fail until the kernel has Landlock. Check with `uname -r`.

To update, refresh the repository files and build the project again in Container Manager, or run the same Compose command. Leave the data folder in place.

Back up `/volume1/docker/everyday-tools/data`. Keep `database/everyday.sqlite3` and `database/secret.key` together.

## License

MIT. Created by [Dinis Mago](https://github.com/dinismagoptoficial).

The container also ships LibreDWG `dwg2dxf` as a separate GPL-3.0 program. See `THIRD_PARTY_NOTICES.md`.
