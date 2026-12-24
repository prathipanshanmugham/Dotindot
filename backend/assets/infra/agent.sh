#!/usr/bin/env bash
# dotindot server agent 1.0
#
# Every 5 minutes it reads how this server is doing (load, memory, disk, updates, firewall, services, backups) and sends
# the numbers to dotindot Ops over https. It opens no port, and it ignores whatever comes back, so nobody can use it to
# run anything here.
#
#   Look at what it sends:   sudo dotindot-agent --show
#   Send now:                sudo dotindot-agent --now
#   Remove it completely:    sudo dotindot-agent --uninstall
set -u
export LC_ALL=C PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:${PATH:-}"
VERSION="1.0"
DIR=/etc/dotindot-agent
STATE=/var/lib/dotindot-agent
MODE="${1:-}"

if [ "$MODE" = "--uninstall" ]; then
  [ "$(id -u)" = 0 ] || { echo "Run this with sudo."; exit 1; }
  if [ -d /run/systemd/system ]; then systemctl disable --now dotindot-agent.timer >/dev/null 2>&1; fi
  rm -f /etc/systemd/system/dotindot-agent.service /etc/systemd/system/dotindot-agent.timer /etc/cron.d/dotindot-agent
  if [ -d /run/systemd/system ]; then systemctl daemon-reload >/dev/null 2>&1; fi
  rm -rf "$DIR" "$STATE" /usr/local/bin/dotindot-agent
  echo "The dotindot agent is removed from this server."
  exit 0
fi

have() { command -v "$1" >/dev/null 2>&1; }
esc() { printf '%s' "${1:-}" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g' | cut -c1-160; }
n() { case "${1:-}" in ''|*[!0-9.-]*) printf 'null' ;; *) printf '%s' "$1" ;; esac; }
b() { case "${1:-}" in 1) printf 'true' ;; 0) printf 'false' ;; *) printf 'null' ;; esac; }
is_active() { have systemctl && systemctl is-active --quiet "$1" 2>/dev/null; }
is_enabled() { have systemctl && systemctl is-enabled --quiet "$1" 2>/dev/null; }

mkdir -p "$STATE" 2>/dev/null
if [ -z "$MODE" ] && have flock; then exec 9>"$STATE/lock"; flock -n 9 || exit 0; fi

# Slow answers (updates, login attempts) are kept for a while: cached NAME MINUTES COMMAND
cached() {
  local f="$STATE/$1" keep="$2"; shift 2
  if [ -z "$(find "$f" -mmin "-$keep" 2>/dev/null)" ]; then "$@" > "$f.new" 2>/dev/null; mv -f "$f.new" "$f" 2>/dev/null; fi
  cat "$f" 2>/dev/null
}

# system
OS=""; OS_ID=""; OS_VERSION=""
if [ -r /etc/os-release ]; then OS=$(. /etc/os-release; printf '%s' "${PRETTY_NAME:-}"); OS_ID=$(. /etc/os-release; printf '%s' "${ID:-}"); OS_VERSION=$(. /etc/os-release; printf '%s' "${VERSION_ID:-}"); fi
UPTIME=$(cut -d. -f1 /proc/uptime)
LOAD=$(awk '{print $1","$2","$3}' /proc/loadavg)
cpu_line() { awk '/^cpu /{t=0; for(i=2;i<=9;i++) t+=$i; print t, $5+$6; exit}' /proc/stat; }
A=$(cpu_line); sleep 2; B=$(cpu_line)
CPU=$(awk -v a="$A" -v b="$B" 'BEGIN{split(a,x," "); split(b,y," "); t=y[1]-x[1]; i=y[2]-x[2]; if (t>0) printf "%.1f", 100*(t-i)/t; else print "0"}')
mem() { awk -v k="$1:" '$1==k{printf "%d", $2/1024; exit}' /proc/meminfo; }
RAM=$(mem MemTotal); RAM_USED=$(( RAM - $(mem MemAvailable) )); SWAP=$(mem SwapTotal); SWAP_USED=$(( SWAP - $(mem SwapFree) ))
# the main disk, and any other real one people can write to (images mounted read-only are always "full")
READONLY=$(awk '{split($4,o,","); if (o[1]=="ro") printf "%s ", $2}' /proc/mounts)
DISKS=$( { df -P -B1048576 / | awk 'NR==2{print $6, $2, $3}'; df -P -B1048576 2>/dev/null | awk -v ro=" $READONLY" 'NR>1 && $1 ~ /^\/dev\// && $1 !~ /loop/ && $6 != "/" && $6 !~ /^\/(boot|snap|etc)/ && !index(ro, " " $6 " ") {print $6, $2, $3}'; } | head -8 |
  awk '{gsub(/["\\]/,"",$1); printf "%s{\"m\":\"%s\",\"t\":%d,\"u\":%d}", (NR>1?",":""), $1, $2, $3}')
INODES=$(df -Pi / 2>/dev/null | awk 'NR==2{gsub("%","",$5); print $5}')
NET=$(awk -F'[: ]+' 'NR>2{i=($1==""?2:1); d=$i; if (d!="lo" && d !~ /^(veth|docker|br-|virbr|tun|tap)/) {rx+=$(i+1); tx+=$(i+9)}} END{printf "{\"rx\":%.0f,\"tx\":%.0f}", rx, tx}' /proc/net/dev)

# updates and restarts
updates() {
  if [ -x /usr/lib/update-notifier/apt-check ]; then /usr/lib/update-notifier/apt-check 2>&1 | tr ';' ' '
  elif have apt-get; then timeout 90 apt-get -s -o Debug::NoLocking=1 dist-upgrade 2>/dev/null | awk '/^Inst /{a++; if (tolower($0) ~ /security/) s++} END{print a+0, s+0}'
  elif have dnf; then echo "$(timeout 90 dnf -q list --upgrades 2>/dev/null | grep -c '\.') $(timeout 90 dnf -q updateinfo list --security 2>/dev/null | grep -c .)"
  fi
}
read -r UP_ALL UP_SEC <<< "$(cached updates 360 updates)"
REBOOT=0; [ -f /var/run/reboot-required ] && REBOOT=1
if have needs-restarting; then needs-restarting -r >/dev/null 2>&1 || REBOOT=1; fi

# how people get in
SSH_PASSWORD=""; SSH_ROOT=""
if have sshd; then
  T=$(sshd -T 2>/dev/null)
  if [ -n "$T" ]; then
    case "$(printf '%s\n' "$T" | awk '$1=="passwordauthentication"{print $2; exit}')" in yes) SSH_PASSWORD=1 ;; no) SSH_PASSWORD=0 ;; esac
    SSH_ROOT=$(printf '%s\n' "$T" | awk '$1=="permitrootlogin"{print $2; exit}')
  fi
fi
FIREWALL=0
if have ufw && ufw status 2>/dev/null | grep -qi '^status: active'; then FIREWALL=1
elif have firewall-cmd && [ "$(firewall-cmd --state 2>/dev/null)" = "running" ]; then FIREWALL=1
elif have nft && nft list ruleset 2>/dev/null | grep -Eq 'hook input.*policy drop'; then FIREWALL=1
elif have iptables && iptables -S INPUT 2>/dev/null | grep -Eq '^-P INPUT DROP|-j (DROP|REJECT)'; then FIREWALL=1
fi
BAN=0; { is_active fail2ban || is_active crowdsec; } && BAN=1
AUTO=0
if is_enabled unattended-upgrades && grep -Eqs 'Unattended-Upgrade[^0-9]*"[1-9]' /etc/apt/apt.conf.d/*; then AUTO=1; fi
if is_enabled dnf-automatic.timer || is_enabled dnf-automatic-install.timer; then AUTO=1; fi
failed_logins() { have journalctl && timeout 30 journalctl -q --no-pager --since "24 hours ago" -u ssh -u sshd 2>/dev/null | grep -Ec 'Failed password|Invalid user'; }
FAILED=$(cached logins 60 failed_logins)
PORTS=""
if have ss; then PORTS=$(ss -H -tln 2>/dev/null | awk '{print $4}' | grep -Ev '^(127\.|\[::1\]|\[::ffff:127\.)' | sed 's/.*://' | grep -E '^[0-9]+$' | sort -nu | head -60 | paste -sd, -); fi

# services: systemd units that should be on, Docker containers that restart by themselves, pm2 apps
SERVICES=""
service() { SERVICES="$SERVICES${SERVICES:+,}{\"name\":\"$(esc "$1")\",\"kind\":\"$2\",\"ok\":$(b "$3"),\"note\":\"$(esc "${4:-}")\"}"; }
if [ -d /run/systemd/system ]; then
  KNOWN="nginx apache2 httpd caddy lsws mysql mysqld mariadb postgresql mongod redis-server redis docker cron crond"
  for s in $KNOWN; do if is_enabled "$s"; then is_active "$s" && service "$s" systemd 1 || service "$s" systemd 0; fi; done
  for s in $(systemctl --failed --plain --no-legend 2>/dev/null | awk '{print $1}' | grep '\.service$' | sed 's/\.service$//' | head -8); do
    case " $KNOWN " in *" $s "*) ;; *) service "$s" systemd 0 failed ;; esac
  done
fi
if have docker && IDS=$(timeout 15 docker ps -aq 2>/dev/null | head -40) && [ -n "$IDS" ]; then
  while IFS='|' read -r name policy status health; do
    ok=0; [ "$status" = running ] && [ "$health" != unhealthy ] && ok=1
    if [ "$ok" = 1 ] || { [ -n "$policy" ] && [ "$policy" != no ]; }; then service "${name#/}" docker "$ok" "${health:-$status}"; fi
  done <<< "$(timeout 20 docker inspect -f '{{.Name}}|{{.HostConfig.RestartPolicy.Name}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}' $IDS 2>/dev/null)"
fi
# Only a pm2 that is already running is asked; asking when there is none would start one.
while read -r pid owner home; do
  [ -n "${pid:-}" ] || continue
  node=$(readlink -f "/proc/$pid/exe" 2>/dev/null); [ -x "$node" ] || continue
  pm2=$(dirname "$node")/pm2; [ -e "$pm2" ] || pm2=$(command -v pm2 || true); [ -n "$pm2" ] || continue
  as=(env); [ "$owner" != "$(id -un)" ] && have runuser && as=(runuser -u "$owner" -- env)
  while IFS='|' read -r name status; do
    [ -n "$name" ] || continue
    ok=0; [ "$status" = online ] && ok=1
    service "$name" pm2 "$ok" "$status"
  done <<< "$(timeout 20 "${as[@]}" PM2_HOME="$home" PATH="$PATH:$(dirname "$node")" "$pm2" jlist 2>/dev/null |
    "$node" -e 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>{try{const i=s.lastIndexOf("\n[")+1||s.indexOf("[");JSON.parse(s.slice(i)).slice(0,30).forEach(p=>console.log(String(p.name).replace(/[|\n]/g," ")+"|"+((p.pm2_env||{}).status||"")))}catch(e){}})' 2>/dev/null)"
done <<< "$(ps -eo pid=,user:32=,args= 2>/dev/null | sed -nE 's/^ *([0-9]+) +([^ ]+) +PM2 v[^(]*\(([^)]+)\).*/\1 \2 \3/p' | head -5)"

# the newest file in the backup folder, if one was given
BACKUP=null
if [ -s "$DIR/backups" ]; then
  F=$(find "$(cat "$DIR/backups")" -maxdepth 4 -type f -size +0 -printf '%T@ %s\n' 2>/dev/null | sort -n | tail -1)
  if [ -n "$F" ]; then BACKUP=$(printf '%s' "$F" | awk '{printf "{\"at\":%d,\"size_mb\":%.1f}", $1, $2/1048576}'); fi
fi

# which sites this server answers for
SITES=$( { have nginx && nginx -T 2>/dev/null | grep -v '^[[:space:]]*#' | grep -oE '(^|[[:space:]{;])server_name[[:space:]]+[^;]+;' | sed -E 's/.*server_name[[:space:]]+//; s/;$//' | tr ' \t' '\n\n'
  for a in apache2ctl apachectl httpd; do if have "$a"; then "$a" -S 2>/dev/null | sed -nE 's/.*(namevhost|alias) ([^ ]+).*/\2/p'; break; fi; done; } |
  tr 'A-Z' 'a-z' | grep -E '^[a-z0-9.-]+\.[a-z]{2,}$' | sort -u | head -80 | awk '{printf "%s\"%s\"", (NR>1?",":""), $1}')

JSON="{\"v\":\"$VERSION\",\"host\":\"$(esc "$(hostname 2>/dev/null || cat /proc/sys/kernel/hostname)")\",\"os\":\"$(esc "$OS")\",\"os_id\":\"$(esc "$OS_ID")\",\"os_version\":\"$(esc "$OS_VERSION")\",\"kernel\":\"$(esc "$(uname -r)")\",\
\"uptime\":$(n "$UPTIME"),\"cpus\":$(n "$(nproc 2>/dev/null)"),\"cpu\":$(n "$CPU"),\"load\":[$LOAD],\"ram_mb\":$(n "$RAM"),\"ram_used_mb\":$(n "$RAM_USED"),\"swap_mb\":$(n "$SWAP"),\"swap_used_mb\":$(n "$SWAP_USED"),\
\"disks\":[$DISKS],\"inodes\":$(n "$INODES"),\"net\":$NET,\"updates\":$(n "${UP_ALL:-}"),\"updates_security\":$(n "${UP_SEC:-}"),\"reboot\":$(b "$REBOOT"),\
\"ssh_password\":$(b "$SSH_PASSWORD"),\"ssh_root\":\"$(esc "$SSH_ROOT")\",\"firewall\":$(b "$FIREWALL"),\"ban\":$(b "$BAN"),\"auto_updates\":$(b "$AUTO"),\"failed_logins\":$(n "$FAILED"),\
\"ports\":[$PORTS],\"services\":[$SERVICES],\"backup\":$BACKUP,\"sites\":[$SITES]}"

if [ "$MODE" = "--show" ]; then printf '%s\n' "$JSON"; exit 0; fi
if [ ! -s "$DIR/address" ] || [ ! -s "$DIR/headers" ]; then echo "The agent isn't set up. Get the install command from dotindot → Domains & hosting." >&2; exit 1; fi
if printf '%s' "$JSON" | curl -fsS -m 25 --retry 2 -H @"$DIR/headers" -H "Content-Type: application/json" --data-binary @- -o /dev/null "$(cat "$DIR/address")/api/infra/agent/report"; then
  [ "$MODE" = "--now" ] && echo "Sent."; exit 0
fi
echo "Couldn't send to $(cat "$DIR/address")." >&2; exit 1
