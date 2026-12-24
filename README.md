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

Needs DSM 7.2 or later and Container Manager.

1. Download the project zip from GitHub and unpack it into `/volume1/docker/everyday-tools`. The folder should contain `compose.synology.yaml` and the `Dockerfile`. Git is not required.
2. Create `/volume1/docker/everyday-tools/data`. The folder can belong to your DSM user. The first start sets it up for the container. Do not set PUID or PGID.
3. In Container Manager, open Project, create a project, set the path to that folder, and paste `compose.synology.yaml`. Container Manager looks for `docker-compose.yml` unless you paste the file.
4. Open `http://NAS-IP:8080`. Use the NAS IP or the NAS hostname. `everyday-tools.local` is not published on Synology.

The app uses port 8080 so it stays clear of DSM. There is no published image yet, so the project builds from the folder.

On a NAS with about 2 GB of RAM, start it with the low-memory file:

```bash
sudo docker compose -f compose.synology.yaml -f compose.low-memory.yaml up -d --build
```

DSM kernels do not provide Landlock. Conversions still run, with the other isolation limits.

To update, replace the project files, keep the `data` folder, and build the project again.

Back up `/volume1/docker/everyday-tools/data`. Keep `database/everyday.sqlite3` and `database/secret.key` together.

QuickConnect only reaches DSM and Synology packages. It will not open this app.

To use it away from home, pick one of these:

1. DSM reverse proxy. Point your domain, or a Synology DDNS name, at the NAS and forward port 443. Add an HTTPS certificate in DSM. Then open Control Panel, Login Portal, Advanced, Reverse Proxy, and send that hostname to `http://127.0.0.1:8080`.
2. Tailscale. Install the Tailscale package on the NAS, sign in, and open the NAS Tailscale address on port 8080.
3. Cloudflare Tunnel. Point the tunnel at `http://127.0.0.1:8080`.

Leave the Everyday Tools login on.

## License

MIT. Created by [Dinis Mago](https://github.com/dinismagoptoficial).

The container also ships LibreDWG `dwg2dxf` as a separate GPL-3.0 program. See `THIRD_PARTY_NOTICES.md`.
