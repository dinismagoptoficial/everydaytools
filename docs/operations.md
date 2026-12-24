# Operations

## Install and update

Install:

```bash
curl -fsSL https://raw.githubusercontent.com/dinismagoptoficial/everydaytools/main/install.sh | sudo bash
```

Update from anywhere:

```bash
sudo everyday-tools update
```

The installer puts the project in `/opt/everyday-tools`, keeps `.env` and the Docker volume, and installs `/usr/local/bin/everyday-tools`. Re-running the install command updates an existing install.

The update writes a backup under `backups/`, including `secret.key` when that file exists. It does not copy documents or temporary jobs.

## HTTPS

On a LAN, HTTP is enough. For a public name, terminate HTTPS on a reverse proxy and set `PORT`, `BIND_ADDRESS`, `COOKIE_SECURE`, `TRUSTED_PROXY_IPS` and `PUBLIC_URL` in `.env`. Details for Nginx Proxy Manager are the same as before: point the proxy at the host port, and never set `TRUSTED_PROXY_IPS=*`.

On Synology, QuickConnect will not open this app. Use the DSM reverse proxy, Tailscale, or Cloudflare Tunnel, as described in the README. Leave the login on.

## Limits

Defaults live in `.env` until setup finishes. After that, retention, quotas and concurrency are changed in Administration. Container CPU and memory stay in `.env`.

The low-memory profile:

```bash
docker compose -f compose.yaml -f compose.low-memory.yaml up -d --build --wait
```

## Mail

SMTP is optional. Configure it during setup or later in Administration. Files are never attached to email.

IMAP intake stays off. An administrator can enable it with `PUT /api/admin/imap`. Only allowlisted senders whose address matches an account are accepted. The reply does not attach the result.

## Backup and restore

```bash
sudo everyday-tools backup
```

Restore accounts and settings from the archive. Stop `web` and `worker`, copy `database.sqlite3` to `/data/database/everyday.sqlite3` and `secret.key` to `/data/database/secret.key`, then start the services again. The first start sets those files back to the container user. Keep `secret.key` with the backup. Documents are not in the backup.

On Synology the data is in `/volume1/docker/everyday-tools/data`. Build with `docker compose -f compose.synology.yaml up -d --build`. There is no published GHCR image yet. DSM kernels do not provide Landlock. Conversions still run, with the other isolation limits. See the README.

## Health

`docker compose ps` should show `web` and `worker` healthy. `/api/health` reports whether the worker has checked in recently.

If an update fails its health check, the previous image is started again. The backup stays in `backups/`.
