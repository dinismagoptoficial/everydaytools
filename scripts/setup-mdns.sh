#!/usr/bin/env bash
set -euo pipefail

if ! command -v systemctl >/dev/null 2>&1 || ! systemctl is-system-running >/dev/null 2>&1; then
  exit 0
fi

pkg="${EVERYDAY_PKG:-}"
if [[ -z "$pkg" ]]; then
  if command -v apt-get >/dev/null 2>&1; then pkg=apt
  elif command -v dnf >/dev/null 2>&1; then pkg=dnf
  elif command -v yum >/dev/null 2>&1; then pkg=yum
  elif command -v zypper >/dev/null 2>&1; then pkg=zypper
  elif command -v pacman >/dev/null 2>&1; then pkg=pacman
  elif command -v apk >/dev/null 2>&1; then pkg=apk
  fi
fi

if ! command -v avahi-publish-address >/dev/null 2>&1 || ! systemctl cat avahi-daemon.service >/dev/null 2>&1; then
  case "$pkg" in
    apt) apt-get install -y avahi-daemon avahi-utils libnss-mdns ;;
    dnf|yum) "$pkg" install -y avahi avahi-tools nss-mdns ;;
    zypper) zypper --non-interactive install -y avahi ;;
    pacman) pacman -Sy --noconfirm avahi nss-mdns ;;
    apk) apk add --no-cache avahi avahi-tools ;;
    *) exit 0 ;;
  esac
fi

cat > /usr/local/bin/everyday-tools-mdns <<'MDNS'
#!/usr/bin/env bash
set -uo pipefail
current_address() {
  ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([^ ]*\).*/\1/p' | head -n 1
}
address="$(current_address)"
[[ -n "$address" ]] || exit 1
name=everyday-tools.local
avahi-publish-address -R "$name" "$address" &
publisher=$!
sleep 1
if ! kill -0 "$publisher" 2>/dev/null; then
  name=everyday-tools-2.local
  avahi-publish-address -R "$name" "$address" &
  publisher=$!
fi
trap 'kill "$publisher" 2>/dev/null || true' EXIT TERM INT
while kill -0 "$publisher" 2>/dev/null; do
  sleep 30
  [[ "$(current_address)" == "$address" ]] || break
done
MDNS
chmod 0755 /usr/local/bin/everyday-tools-mdns

cat > /etc/systemd/system/everyday-tools-mdns.service <<'UNIT'
[Unit]
Description=Everyday Tools local network name
After=network-online.target avahi-daemon.service
Wants=network-online.target
Requires=avahi-daemon.service

[Service]
Type=simple
ExecStart=/usr/local/bin/everyday-tools-mdns
Restart=always
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
UNIT

systemctl enable --now avahi-daemon
systemctl daemon-reload
systemctl enable everyday-tools-mdns
systemctl restart everyday-tools-mdns
