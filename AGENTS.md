# Everyday Tools

Self-hosted tools for PDFs, Office files, images, video and audio. Files stay on the machine and are deleted after an hour. There is no default password. The first visit creates the administrator account.

This file is for coding and operations assistants. Human install notes are in [README.md](README.md). Code changes follow [CONTRIBUTING.md](CONTRIBUTING.md).

## Install

Pick one path. Do not mix them on the same machine.

### Linux server

Needs amd64 or arm64, and apt, dnf, yum, zypper, pacman or apk. About 4 GB of RAM. Docker is installed if it is missing. Landlock is used when the kernel has it. On an older kernel the installer continues and conversions use the other isolation limits.

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

From a checkout: `sudo bash install.sh`. Optional: `INSTALL_DIR`, `EVERYDAY_TOOLS_REPOSITORY`, `EVERYDAY_TOOLS_BRANCH`.

The installer copies the project to `/opt/everyday-tools`, writes `.env`, starts Compose, and installs `/usr/local/bin/everyday-tools`. Re-running it updates an existing install and keeps accounts, `.env` and the data volume.

Default URL: `http://everyday-tools.local` or `http://SERVER-IP`. If `PORT` in `.env` is not 80, add that port.

### Synology

Needs DSM 7.2 or later, Container Manager, and the repository on the NAS. There is no published image on GHCR yet. `compose.synology.yaml` builds from the checkout. The release workflow is set up to publish `linux/amd64` and `linux/arm64` after the first `v*` tag.

1. Copy this repository onto the NAS.
2. Create `/volume1/docker/everyday-tools/data`. The folder may belong to a DSM user. Init chowns it to 10001. Do not set PUID or PGID.
3. From the repository folder: `sudo docker compose -f compose.synology.yaml up -d --build`
4. Or in Container Manager: Project, Create, path = the repository folder, paste `compose.synology.yaml`. The UI looks for `docker-compose.yml` unless you paste the file.

The app listens on port 8080. Open `http://NAS-IP:8080`. Do not use DSM ports 5000, 5001, 80 or 443. `everyday-tools.local` is not published here.

Default limits need about 4 GB of RAM. On a 2 GB NAS add `-f compose.low-memory.yaml`.

DSM kernels do not provide Landlock. The site starts and conversions use the other isolation limits. Check `uname -r` if you want to confirm.

To update, refresh the repository and build again. Leave the data folder in place. Back up that folder, including `database/secret.key`.

### Plain Docker Compose

Needs Docker Engine and the Compose plugin. Landlock is used when the kernel has it.

```bash
cp .env.example .env
docker compose up -d --build --wait
```

This uses `compose.yaml`, builds `everyday-tools:local`, and stores data in the volume `everyday-tools_everyday-data`. Low-memory hosts can add `-f compose.low-memory.yaml`. Details: [docs/operations.md](docs/operations.md).

## Check the install

```bash
curl -fsS http://127.0.0.1/api/health
```

Use the real host and port. A good reply looks like `{"status":"ok","worker":true,"version":"0.1.0"}`. `worker` is false if the worker has not checked in for 20 seconds.

On a Linux install, `everyday-tools status` or `docker compose ps` from `/opt/everyday-tools` should show `web` and `worker` healthy. Then open the URL and create the administrator account.

## Update, backup, restore

Linux install, from anywhere:

```bash
sudo everyday-tools update
sudo everyday-tools backup
```

`update` runs `backup.sh` first, keeps the data volume, `secret.key` and accounts, and rolls back if `/api/health` fails. Backups go to `/opt/everyday-tools/backups`. They include the database, `secret.key` when that file exists, `compose.yaml` and `.env`. They do not include documents or jobs.

Automatic updates are off. `sudo everyday-tools auto-update on` needs systemd.

Restore: stop `web` and `worker`, copy `database.sqlite3` from the archive to `/data/database/everyday.sqlite3` and `secret.key` to `/data/database/secret.key`, then start the services. The first start sets those files back to the container user. Keep `secret.key` with the backup. Without it, encrypted SMTP and IMAP passwords cannot be read. If `EVERYDAY_SECRET_KEY` is set in `.env`, that value is the key instead.

On Synology, back up `/volume1/docker/everyday-tools/data`. The live database is `database/everyday.sqlite3` and the key is `database/secret.key` under that folder.

## Data

| What | Where |
| --- | --- |
| Linux project files | `/opt/everyday-tools` |
| Linux accounts and settings | Docker volume `everyday-tools_everyday-data`, mounted at `/data` |
| Linux backups | `/opt/everyday-tools/backups` |
| Synology data | `/volume1/docker/everyday-tools/data` |
| Database | `/data/database/everyday.sqlite3` |
| Secret key | `/data/database/secret.key` |

Never run `docker compose down -v`, `docker volume rm`, or delete those directories.

## If something fails

```bash
cd /opt/everyday-tools
docker compose ps -a
docker compose logs --tail 100 worker web
```

On Synology, run those from the repository folder with `-f compose.synology.yaml`.

- Port already taken: set `PORT` in `.env` and recreate the containers. Synology is already on 8080.
- `.local` does not resolve: use the IP. mDNS needs Avahi and UDP 5353. If ufw is active: `sudo ufw allow 5353/udp`. Check `systemctl status everyday-tools-mdns`.
- Health check fails: read the logs. If Landlock is missing, `/api/health` reports `"landlock": false` and conversions still run with the other isolation limits.
- Docker permission errors: use sudo, or add the user to the `docker` group and sign in again.
- First start is slow: the image includes LibreOffice, FFmpeg, OCR and CAD tools.

HTTPS, proxy headers and mail are in [docs/operations.md](docs/operations.md) and [docs/security.md](docs/security.md).

## Rules on someone else's machine

- Ask the owner before sudo, package installs, firewall changes, or anything destructive.
- Do not delete volumes, backups, `.env`, the database or `secret.key`.
- Back up before an update.
- Do not publish the app on the internet without the owner's say-so. Public access needs HTTPS on a reverse proxy, `COOKIE_SECURE=true`, and a tight `TRUSTED_PROXY_IPS`. Never set `TRUSTED_PROXY_IPS=*`.
- Do not paste passwords, `.env`, `secret.key`, session cookies or backup archives into chat.
- Do not invent flags, paths or image names. If a command is not in this repo, do not run it.

## Changing the code

Follow [CONTRIBUTING.md](CONTRIBUTING.md). Short version:

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/ruff check app tests scripts
.venv/bin/python -m pytest -q
cd web && npm ci && npm run build
```

Browser tests need the disposable stack in [docs/testing.md](docs/testing.md). Keep interface text in English and Portuguese. Do not commit `.env`, databases, backups or uploaded files. Security reports go through [SECURITY.md](SECURITY.md).
