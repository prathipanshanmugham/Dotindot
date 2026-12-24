#!/usr/bin/env bash
# Installs the dotindot server agent (it reads this server's health and sends it to dotindot Ops; see agent.sh).
#   sudo bash install.sh https://your-dotindot-address ONE-TIME-CODE [--backups /folder/with/backups]
# The code works once, for one hour. It is exchanged for this server's own key, kept in /etc/dotindot-agent (root only).
set -eu
say() { printf '%s\n' "$*"; }
[ "$(id -u)" = 0 ] || { say "Run this with sudo."; exit 1; }
URL="${1:-}"; URL="${URL%/}"; CODE="${2:-}"; BACKUPS=""
[ "${3:-}" = "--backups" ] && BACKUPS="${4:-}"
case "$URL" in https://*|http://127.0.0.1*|http://localhost*) ;; *) say "The address must start with https://"; exit 1 ;; esac
case "$CODE" in ''|*[!A-Za-z0-9_-]*) say "The code is missing. Copy the whole command from dotindot."; exit 1 ;; esac
command -v curl >/dev/null || { say "Install curl first."; exit 1; }
if [ -n "$BACKUPS" ] && [ ! -d "$BACKUPS" ]; then say "The folder $BACKUPS isn't on this server."; exit 1; fi

KEY=$(curl -fsS -m 20 -X POST -H "Content-Type: application/json" --data "{\"code\":\"$CODE\"}" "$URL/api/infra/agent/enrol") ||
  { say "dotindot didn't accept this code. It works once, for an hour: make a new one and copy the command again."; exit 1; }
case "$KEY" in srv_*) ;; *) say "The answer from $URL wasn't what we expected. Nothing was installed."; exit 1 ;; esac

umask 077
mkdir -p /etc/dotindot-agent /var/lib/dotindot-agent
printf '%s' "$URL" > /etc/dotindot-agent/address
printf 'Authorization: Bearer %s\n' "$KEY" > /etc/dotindot-agent/headers
if [ -n "$BACKUPS" ]; then printf '%s' "$BACKUPS" > /etc/dotindot-agent/backups; fi
curl -fsS -m 20 "$URL/api/infra/agent/agent.sh" -o /usr/local/bin/dotindot-agent.new
head -1 /usr/local/bin/dotindot-agent.new | grep -q '^#!/usr/bin/env bash' || { rm -f /usr/local/bin/dotindot-agent.new; say "The agent didn't download properly. Try again."; exit 1; }
mv -f /usr/local/bin/dotindot-agent.new /usr/local/bin/dotindot-agent
chmod 755 /usr/local/bin/dotindot-agent

if [ -d /run/systemd/system ]; then
  cat > /etc/systemd/system/dotindot-agent.service <<'UNIT'
[Unit]
Description=dotindot server agent (sends this server's health)
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/dotindot-agent
StateDirectory=dotindot-agent
ProtectSystem=full
PrivateTmp=yes
NoNewPrivileges=yes
Nice=10
UNIT
  cat > /etc/systemd/system/dotindot-agent.timer <<'UNIT'
[Unit]
Description=Run the dotindot server agent every 5 minutes
[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
RandomizedDelaySec=20
[Install]
WantedBy=timers.target
UNIT
  chmod 644 /etc/systemd/system/dotindot-agent.service /etc/systemd/system/dotindot-agent.timer
  systemctl daemon-reload
  systemctl enable --now dotindot-agent.timer >/dev/null 2>&1
elif [ -d /etc/cron.d ]; then
  printf '%s\n' '*/5 * * * * root /usr/local/bin/dotindot-agent >/dev/null 2>&1' > /etc/cron.d/dotindot-agent
  chmod 644 /etc/cron.d/dotindot-agent
else
  say "This server has neither systemd nor cron, so the agent can't run by itself."; exit 1
fi
/usr/local/bin/dotindot-agent --now >/dev/null && say "Done. This server now shows its health in dotindot → Domains & hosting." || say "Installed, but the first report didn't get through. It tries again every 5 minutes."
