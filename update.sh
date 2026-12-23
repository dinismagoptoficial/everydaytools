#!/usr/bin/env bash
# Update an existing installation. Safe to run from any directory through
# `sudo everyday-tools update`. Accounts, the data volume and .env are left alone.
set -euo pipefail
umask 077

install_dir="${INSTALL_DIR:-}"
if [[ -z "$install_dir" ]]; then
  if [[ -f /etc/everyday-tools/install-dir ]]; then
    install_dir="$(cat /etc/everyday-tools/install-dir)"
  else
    install_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
  fi
fi
cd -- "$install_dir"

if ! docker compose version >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  echo 'No Docker access. Run with sudo, or add your account to the docker group.' >&2
  exit 1
fi

bash backup.sh
docker image tag everyday-tools:local everyday-tools:previous 2>/dev/null || true
previous_commit=""
if [[ -d .git ]]; then
  previous_commit="$(git rev-parse HEAD)"
fi

rollback() {
  echo 'Health check failed. Restoring the previous version.' >&2
  if [[ -n "$previous_commit" ]]; then
    git reset --hard "$previous_commit"
  fi
  if docker image inspect everyday-tools:previous >/dev/null 2>&1; then
    docker image tag everyday-tools:previous everyday-tools:local
  fi
  docker compose up -d --no-build --wait --wait-timeout 180 || true
  echo 'The previous image is running again. The backup was kept.' >&2
  echo 'Check: docker compose logs --tail 50' >&2
  exit 1
}

if [[ -d .git ]] && git remote get-url origin >/dev/null 2>&1; then
  if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
    echo 'Local changes are present. Save them before updating. The backup was created.' >&2
    exit 1
  fi
  if ! git pull --ff-only; then
    echo 'Git could not fast-forward. The backup was created.' >&2
    echo 'If the remote history was rewritten and you have no local commits to keep:' >&2
    echo '  git fetch origin && git reset --hard origin/main' >&2
    echo 'Then run the update again.' >&2
    exit 1
  fi
else
  echo 'This installation has no Git remote. Rebuilding the files already in this folder.'
fi

if ! docker compose build --pull init; then
  rollback
fi
docker compose stop worker web
if ! docker compose up -d --no-build --wait --wait-timeout 180; then
  rollback
fi

port="$(sed -n 's/^PORT=//p' .env 2>/dev/null | head -n 1)"
port="${port:-80}"
bind="$(sed -n 's/^BIND_ADDRESS=//p' .env 2>/dev/null | head -n 1)"
probe_host='127.0.0.1'
if [[ -n "$bind" && "$bind" != '0.0.0.0' ]]; then probe_host="$bind"; fi
healthy=''
if command -v curl >/dev/null 2>&1; then
  for _ in $(seq 1 30); do
    if curl -fsS -m 3 "http://${probe_host}:${port}/api/health" >/dev/null 2>&1; then
      healthy=1
      break
    fi
    sleep 2
  done
  if [[ -z "$healthy" ]]; then
    rollback
  fi
fi

if [[ -f "$install_dir/scripts/setup-mdns.sh" ]]; then
  bash "$install_dir/scripts/setup-mdns.sh" || true
fi

echo 'Everyday Tools updated. Accounts and configuration were preserved.'
