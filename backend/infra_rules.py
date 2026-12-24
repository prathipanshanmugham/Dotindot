"""v4.6 The rules for Domains & hosting: what makes a good security score, and what is worth an alert. Pure functions —
they look at one item (as stored) and the settings, and never touch the database or the network."""
import re
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from infra_checks import CHAIN, dmarc_state, os_end, php_end, spf_state, today_ist

KINDS = {"domain": "Domain", "hosting": "Hosting", "server": "Server", "other": "Service"}
LEVELS = {"info": 0, "warning": 1, "critical": 2}
DEFAULTS: Dict[str, Any] = {"renew_days": [30, 14, 7, 3, 1], "disk_warn": 80, "disk_bad": 90, "hot": 90, "silent_minutes": 15, "quiet": True, "quiet_from": 21,
                            "quiet_to": 8, "email": True}
MAIN_SERVICES = ("nginx", "apache2", "httpd", "mysql", "mysqld", "mariadb", "postgresql", "mongod", "docker", "redis", "redis-server")
DATA_PORTS = {3306: "MySQL", 5432: "PostgreSQL", 27017: "MongoDB", 6379: "Redis", 9200: "Elasticsearch", 11211: "Memcached", 5984: "CouchDB", 2375: "Docker"}
STOPPED = {"stopped": "stopped", "suspended": "suspended by the provider", "error": "in an error state", "destroyed": "deleted at the provider", "off": "switched off",
           "archive": "archived"}
BAD_DOMAIN = {"expired": "has expired", "suspended": "is suspended", "pending_delete": "is about to be deleted", "deleted": "has been deleted", "failed": "has a problem at the registrar",
              "redemption_period": "has expired and is in its last recovery period", "redemption period": "has expired and is in its last recovery period",
              "pending delete": "is about to be deleted", "client hold": "is on hold at the registrar", "server hold": "is on hold at the registry"}


def _dt(v: Optional[str]) -> Optional[datetime]:
    if not v:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _day(v: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def days_to(v: Optional[str], now: datetime) -> Optional[int]:
    d = _day(v)
    return (d - today_ist(now)).days if d else None


def money(v: Any, cur: str = "INR") -> str:
    n = float(v or 0)
    if cur != "INR":
        return f"{cur} {n:,.2f}".replace(".00", "")
    s = str(int(round(n)))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{head + ',' if head else ''}{tail}"


def when(d: Optional[date]) -> str:
    return f"{d.day} {d.strftime('%b %Y')}" if d else ""


def many(n: int, one: str, more: str = "") -> str:
    return f"{n} {one if n == 1 else more or one + 's'}"


def cert_left(cert: dict, now: datetime) -> Optional[float]:
    e = _dt((cert or {}).get("expires_at"))
    return (e - now).total_seconds() / 86400 if e else None


def cert_limit(cert: dict) -> float:
    """Days left at which a certificate should already have been replaced: a quarter of its life, at most three weeks.
    (Let's Encrypt goes from 90 to 64 days in February 2027 and to 45 in 2028, so a fixed number of days won't do.)"""
    a, b = _dt((cert or {}).get("from")), _dt((cert or {}).get("expires_at"))
    life = (b - a).total_seconds() / 86400 if a and b else 90
    return min(21.0, max(1.0, life * 0.25))


def usage(i: dict) -> dict:
    return i.get("usage") or {}


def backup_age_hours(i: dict, now: datetime) -> Optional[float]:
    last = _dt((i.get("backup") or {}).get("last_ok_at"))
    return (now - last).total_seconds() / 3600 if last else None


def every_words(hours: float) -> str:
    return {24: "every day", 168: "every week", 720: "every month"}.get(int(hours), f"every {int(hours)} hours" if hours < 48 else f"every {round(hours / 24)} days")


def data_ports(i: dict) -> List[str]:
    return [f"{DATA_PORTS[p]} ({p})" for p in ((i.get("report") or {}).get("ports") or []) if p in DATA_PORTS]


def firewall_on(i: dict) -> Optional[bool]:
    r = i.get("report") or {}
    prov = (i.get("provider_info") or {}).get("firewall")
    if r.get("firewall") or prov:
        return True
    return False if (r or prov is False) else None


def down_services(i: dict) -> List[dict]:
    """Services that should run and don't, without the ones somebody said not to watch."""
    muted = set(i.get("muted") or [])
    return [s for s in ((i.get("report") or {}).get("services") or []) if not s.get("ok") and s["name"] not in muted]


def crashed(down: List[dict]) -> bool:
    """Something that matters fell over. An app that was stopped (not crashed) was probably stopped by a person."""
    return any((x.get("kind") != "systemd" and x.get("note") not in ("stopped", "exited", "created")) or (x.get("kind") == "systemd" and re.split(r"[@.]", x["name"])[0] in MAIN_SERVICES) for x in down)


def ago_words(hours: float) -> str:
    return "less than an hour ago" if hours < 1 else f"{many(int(hours), 'hour')} ago" if hours < 48 else f"{many(int(hours / 24), 'day')} ago"


def os_support(i: dict) -> Optional[str]:
    r = i.get("report") or {}
    return os_end(r.get("os_id", ""), r.get("os_version", ""), i.get("os") or "")


# ───────────────────────── the security score ─────────────────────────
def checks(i: dict, now: datetime, s: Optional[dict] = None) -> List[Dict[str, Any]]:
    """Every check that applies to this item: {key, group, title, state, why, fix, weight}.
    state: pass | warn | fail count towards the score; `idea` is a good extra that doesn't; `wait` means not checked yet."""
    s = {**DEFAULTS, **(s or {})}
    out: List[Dict[str, Any]] = []

    def add(key, group, title, state, why="", fix="", weight=1.0):
        out.append({"key": key, "group": group, "title": title, "state": state, "why": why, "fix": fix, "weight": weight})

    kind = i["kind"]
    # renewal and who holds the keys
    left = days_to(i.get("renews_on"), now)
    if i.get("renews_on"):
        g = "Renewal & access"
        if left < 0:
            add("renewal", g, "Renewed in time", "fail", f"It was due on {when(_day(i['renews_on']))}", "Renew it at the provider, then tap Renewed.", 3)
        elif left <= 14 and not i.get("auto_renew"):
            add("renewal", g, "Renewed in time", "warn", f"Due in {many(left, 'day')} and auto-renew is off", "Renew it now, or switch auto-renew on at the provider.", 3)
        else:
            add("renewal", g, "Renewed in time", "pass", f"Next renewal {when(_day(i['renews_on']))}", "", 3)
        if i.get("auto_renew") is False and left >= 0:
            add("auto_renew", g, "Auto-renew", "warn", "Off, so someone has to remember", "Switch auto-renew on at the provider and keep a working card there.", 1)
        elif i.get("auto_renew"):
            add("auto_renew", g, "Auto-renew", "pass", "On", "", 1)
    elif i.get("rolling"):
        add("renewal", "Renewal & access", "Renewed in time", "pass", "Billed as you go, month by month", "", 3)
    elif kind != "domain" or not i.get("subdomain"):
        add("renewal", "Renewal & access", "Renewed in time", "wait", "No renewal date yet", "Add the renewal date so you get reminders.", 3)
    login = i.get("login")
    if not (kind == "domain" and i.get("subdomain")):
        g = "Renewal & access"
        if not login:
            add("login", g, "Login kept safe", "warn", "The provider's login isn't linked", "Edit this item and choose its login from the Password Manager.", 2)
        elif not login.get("twofa"):
            add("login", g, "Login kept safe", "warn", "Two-step login is off for this account", "Switch two-step login on at the provider, then mark it in the Password Manager.", 2)
        else:
            add("login", g, "Login kept safe", "pass", "In the Password Manager, with two-step login", "", 2)
        conf = i.get("confirmed") or {}
        seen = lambda k, n: bool(conf.get(k)) and (now - _dt(conf[k]["at"])).days <= n                       # noqa: E731
        add("access", g, "Access checked this half-year", "pass" if seen("access", 183) else "warn", f"Checked by {conf['access']['by']} on {when(_day(conf['access']['at']))}" if conf.get("access") else "Nobody has checked who can open it",
            "" if seen("access", 183) else "Look at who can open the provider account, remove people who left, then mark it checked.", 1)
        if i.get("auto_renew"):
            add("payment", g, "Card on file works", "pass" if seen("payment", 365) else "idea", f"Checked by {conf['payment']['by']} on {when(_day(conf['payment']['at']))}" if conf.get("payment") else "Auto-renew only works if the card there does", "", 1)
        if kind == "domain":
            add("contact", g, "Owner's email and phone are right", "pass" if seen("contact", 365) else "idea", f"Checked by {conf['contact']['by']} on {when(_day(conf['contact']['at']))}" if conf.get("contact") else "The registrar writes to this address before a domain expires", "", 1)
        add("owner", g, "Someone looks after it", "pass" if i.get("responsible_id") else "warn", i.get("responsible_name") or "Nobody is named",
            "" if i.get("responsible_id") else "Choose who is responsible, so alerts reach the right person.", 1)

    if kind == "domain":
        reg, dns = i.get("registry") or {}, i.get("dns") or {}
        if not i.get("subdomain"):
            g = "Domain & email"
            locked = reg.get("locked") if (i.get("provider_info") or {}).get("locked") is None else i["provider_info"]["locked"]
            if locked is not None:
                add("lock", g, "Transfer lock", "pass" if locked else "warn", "On: nobody can move the domain away" if locked else "Off: the domain could be moved to someone else's account",
                    "" if locked else "Switch the domain (transfer) lock on at the registrar.", 2)
            else:
                add("lock", g, "Transfer lock", "wait", "Not known yet", "", 2)
            priv = (i.get("provider_info") or {}).get("privacy")
            if priv is not None:
                add("privacy", g, "Owner details hidden", "pass" if priv else "warn", "WHOIS privacy is on" if priv else "The owner's name and phone may be public",
                    "" if priv else "Switch WHOIS privacy on at the registrar.", 1)
            if dns and not dns.get("error"):
                if dns.get("mx"):
                    st, why = spf_state(dns.get("spf") or [])
                    add("spf", g, "SPF (who may send mail)", st, why, "" if st == "pass" else "Add or fix the SPF record in DNS. Your mail provider shows the exact text.", 2)
                    st, why = dmarc_state(dns.get("dmarc") or "")
                    add("dmarc", g, "DMARC (stops fake mail)", st, why, "" if st == "pass" else "Add a TXT record named _dmarc. Start with v=DMARC1; p=none, then move to p=quarantine.", 2)
                sec = reg.get("dnssec") if reg.get("dnssec") is not None else dns.get("ds")
                add("dnssec", g, "DNSSEC", "pass" if sec else "idea", "On: DNS answers are signed" if sec else "Off. A good extra where the registrar offers it", "", 0.5)
        site, deep = i.get("site") or {}, i.get("deep") or {}
        if site.get("watch"):
            g = "Website"
            if site.get("checked_at"):
                up = site.get("state") != "down"
                add("up", g, "Website opens", "pass" if up else "fail", f"Answered in {site.get('ms')} ms" if up and site.get("ms") else site.get("error") or "", "" if up else "Check the web server and the app behind it.", 3)
                if str(site.get("url", "")).startswith("https:"):
                    left_c = cert_left(site.get("cert"), now)
                    if site.get("cert_ok") is False:
                        add("ssl", g, "SSL certificate", "fail", site.get("cert_error") or "Browsers don't trust it", "Install or renew the certificate on the server (certbot renew, or SSL in the hosting panel).", 4)
                    elif left_c is not None:
                        late = left_c <= cert_limit(site.get("cert"))
                        add("ssl", g, "SSL certificate", "warn" if late else "pass", f"{many(int(left_c), 'day')} left{', and it should have renewed itself by now' if late else ''}",
                            "Check the automatic renewal on the server (certbot renew --dry-run)." if late else "", 4)
                    if site.get("tls"):
                        old = site["tls"] in ("TLSv1", "TLSv1.1", "SSLv3")
                        add("tls", g, "Modern encryption", "fail" if old else "pass", site["tls"].replace("TLSv", "TLS "), "Switch TLS 1.0 and 1.1 off on the web server." if old else "", 1)
                else:
                    add("ssl", g, "SSL certificate", "fail", "The site is watched on plain http", "Install a certificate and use https.", 4)
            up30 = site.get("uptime_30")
            if up30 is not None and (site.get("checks_30") or 0) >= 200:
                add("uptime", g, "Uptime, last 30 days", "pass" if up30 >= 99.5 else "warn" if up30 >= 98 else "fail", f"{up30:.2f}%", "" if up30 >= 99.5 else "Look at the down times below and the server's load.", 2)
            if deep.get("at") and deep.get("headers"):
                h = deep["headers"]
                if deep.get("https_redirect") is not None:
                    ok = deep["https_redirect"]
                    add("redirect", g, "http goes to https", "pass" if ok else "fail", "Visitors always land on the secure address" if ok else "The site also opens without encryption",
                        "" if ok else "Redirect port 80 to https in nginx or the hosting panel.", 2)
                add("hsts", g, "Always secure (HSTS)", "pass" if h.get("hsts") else "warn", "On" if h.get("hsts") else "Browsers aren't told to use https only",
                    "" if h.get("hsts") else "Add the header Strict-Transport-Security: max-age=31536000", 1)
                add("frame", g, "Can't be framed by others", "pass" if h.get("frame") else "warn", "On" if h.get("frame") else "Another site could show this one inside its page",
                    "" if h.get("frame") else "Add the header X-Frame-Options: SAMEORIGIN", 1)
                add("nosniff", g, "File types respected", "pass" if h.get("nosniff") else "warn", "On" if h.get("nosniff") else "Browsers may guess file types",
                    "" if h.get("nosniff") else "Add the header X-Content-Type-Options: nosniff", 1)
                add("csp", g, "Content security policy", "pass" if h.get("csp") else "idea", "On" if h.get("csp") else "Off. A good extra against injected scripts", "", 0.5)
                add("leaks", g, "Versions hidden", "warn" if deep.get("leaks") else "pass", f"The server tells everyone it runs {deep['leaks']}" if deep.get("leaks") else "The server doesn't show version numbers",
                    "Hide versions: server_tokens off in nginx, expose_php = Off in PHP." if deep.get("leaks") else "", 1)
                add("exposed", g, "No private files open", "fail" if deep.get("exposed") else "pass",
                    f"Anyone can open {' and '.join(deep['exposed'])}" if deep.get("exposed") else "Source code and settings files aren't reachable",
                    "Block it on the web server now, then change every password and key in it." if deep.get("exposed") else "", 5)
            elif not deep.get("at"):
                add("redirect", g, "Website protections", "wait", "Checked once a day", "", 1)
        return out

    if kind == "other":
        return out

    # hosting plans and servers: backups, malware, support, space
    b = i.get("backup") or {}
    g = "Backups"
    if b.get("every_hours"):
        age = backup_age_hours(i, now)
        if b.get("last_status") == "failed":
            add("backup", g, "Backups run", "fail", b.get("last_note") or "The last backup failed", "Open the provider's backup page, or run the backup by hand and read the error.", 4)
        elif age is None:
            add("backup", g, "Backups run", "warn", "No backup seen yet", "Connect the provider, use the backup address, or log one by hand.", 4)
        else:
            late = age > b["every_hours"] * 1.5
            add("backup", g, "Backups run", "fail" if age > b["every_hours"] * 3 else "warn" if late else "pass", f"Last one {ago_words(age)}",
                "Find out why the last backups didn't run." if late else "", 4)
        t = days_to((b.get("restore_test") or {}).get("on"), now)
        add("restore", g, "Restore tried out", "warn" if t is None or t < -180 else "pass", "Never tried" if t is None else "Last tried today" if not t else f"Last tried {many(-t, 'day')} ago",
            "Restore a backup to a test place twice a year. An untested backup may not work." if t is None or t < -180 else "", 1)
    else:
        add("backup", g, "Backups run", "warn", "No backups are planned for this", "Say how often it's backed up, so a missed one raises an alert.", 4)

    mal = (i.get("provider_info") or {}).get("malware")
    if mal is not None:
        n = int(mal.get("open") or 0)
        add("malware", "Protection", "Malware scan", "fail" if n else "pass", f"{many(n, 'infected file')} not cleaned" if n else "Nothing found", "Clean the files from the provider's malware page and update the site's plugins." if n else "", 5)
    u = usage(i)
    if u.get("disk") is not None:
        d = u["disk"]
        add("disk", "Health", "Free space", "fail" if d >= s["disk_bad"] else "warn" if d >= s["disk_warn"] else "pass", f"Disk {round(d)}% full", "Delete old logs and backups, or get a bigger plan." if d >= s["disk_warn"] else "", 2)

    if kind == "hosting":
        php = i.get("php")
        if php:
            end = php_end(php)
            gone = bool(end and _day(end) < today_ist(now))
            add("php", "Protection", "PHP still supported", "fail" if gone else "pass", f"PHP {php}{' stopped getting fixes on ' + when(_day(end)) if gone else ''}", "Move the sites to a newer PHP version in the hosting panel." if gone else "", 3)
        return out

    r, g = i.get("report") or {}, "Protection"
    if i.get("agent_on") or i.get("state"):
        dead = i.get("silent") or i.get("state") in STOPPED
        add("alive", "Health", "Server is running", "fail" if dead else "pass", "Not reporting" if i.get("silent") else STOPPED.get(i.get("state"), "Running"), "Check it in the provider's panel." if dead else "", 3)
    else:
        add("alive", "Health", "Server is running", "wait", "Install the agent or connect the provider to see this", "", 3)
    end = os_support(i)
    if end:
        gone = _day(end) < today_ist(now)
        soon = (_day(end) - today_ist(now)).days <= 90
        add("os", g, "System still supported", "fail" if gone else "warn" if soon else "pass", f"{'Fixes stopped' if gone else 'Gets fixes until'} {when(_day(end))}",
            "Plan the move to a newer version." if gone or soon else "", 4)
    fw = firewall_on(i)
    if fw is not None:
        add("firewall", g, "Firewall", "pass" if fw else "fail", "On" if fw else "Off: every port is open to the internet", "" if fw else "Switch the firewall on in the provider's panel, and allow only SSH, 80 and 443.", 3)
    if r:
        if r.get("ssh_password") is not None:
            pw = r["ssh_password"]
            add("ssh_password", g, "SSH with keys only", "warn" if pw else "pass", "Anyone can try passwords on SSH" if pw else "Passwords are off", "Set up an SSH key, then PasswordAuthentication no in sshd_config." if pw else "", 3)
        if r.get("ssh_root"):
            bad = r["ssh_root"] == "yes" and r.get("ssh_password")
            add("ssh_root", g, "Root can't log in with a password", "fail" if bad else "pass", "Root login with a password is on" if bad else "Off", "Set PermitRootLogin prohibit-password in sshd_config." if bad else "", 2)
        if r.get("ban") is not None:
            add("ban", g, "Blocks password guessing", "pass" if r["ban"] or not r.get("ssh_password") else "warn", "fail2ban is on" if r["ban"] else "Not needed: passwords are off" if not r.get("ssh_password") else "Nothing blocks repeated guesses",
                "" if r["ban"] or not r.get("ssh_password") else "Install fail2ban.", 1)
        if r.get("auto_updates") is not None:
            add("auto_updates", g, "Security updates by themselves", "pass" if r["auto_updates"] else "warn", "On" if r["auto_updates"] else "Off", "" if r["auto_updates"] else "Install unattended-upgrades (Ubuntu, Debian) or dnf-automatic.", 2)
        n = r.get("updates_security")
        if n is not None:
            add("updates", g, "Security updates installed", "pass" if not n else "fail" if n >= 20 else "warn", "All in" if not n else f"{many(n, 'security update')} waiting", "" if not n else "Run apt update && apt upgrade at a quiet hour.", 2)
        if r.get("reboot") is not None:
            add("reboot", g, "No restart waiting", "warn" if r["reboot"] else "pass", "A restart is needed to finish updates" if r["reboot"] else "None", "Restart the server at a quiet hour." if r["reboot"] else "", 1)
        dp = data_ports(i)
        if dp:
            add("ports", g, "Databases not open to the internet", "warn" if fw else "fail", f"{', '.join(dp)} listen{'s' if len(dp) == 1 else ''} on every address{'; the firewall should block it' if fw else ''}",
                "Bind it to 127.0.0.1, or block the port in the firewall.", 4)
        elif r.get("ports") is not None:
            add("ports", g, "Databases not open to the internet", "pass", "None are", "", 4)
        ds = down_services(i)
        if r.get("services"):
            add("services", "Health", "Services running", ("fail" if crashed(ds) else "warn") if ds else "pass", ", ".join(x["name"] for x in ds[:4]) + " not running" if ds else "All running" if len(r["services"]) > 1 else "Running", "Look at the service's log on the server." if ds else "", 2)
    if u.get("ram") is not None and u["ram"] >= s["hot"]:
        add("ram", "Health", "Memory to spare", "warn", f"Memory {round(u['ram'])}% used", "Find what uses it, or get a bigger plan.", 1)
    return out


GRADES = ((90, "A"), (75, "B"), (60, "C"), (0, "D"))


def score(rows: List[dict]) -> Dict[str, Any]:
    """0–100 from the checks that were made: a pass counts in full, a warning for half."""
    counted = [c for c in rows if c["state"] in ("pass", "warn", "fail")]
    total = sum(c["weight"] for c in counted)
    blind = any(c["key"] == "alive" and c["state"] == "wait" for c in rows)          # a server nobody has looked inside
    if total < 3 or blind:
        return {"value": None, "grade": None, "fail": 0, "warn": 0}
    got = sum(c["weight"] * {"pass": 1, "warn": 0.5, "fail": 0}[c["state"]] for c in counted)
    v = round(100 * got / total)
    if any(c["key"] in ("exposed", "malware") and c["state"] == "fail" for c in counted):
        v = min(v, 40)                                # one open door outweighs many closed ones
    return {"value": v, "grade": next(g for lim, g in GRADES if v >= lim), "fail": sum(c["state"] == "fail" for c in counted), "warn": sum(c["state"] == "warn" for c in counted)}


# ───────────────────────── alerts ─────────────────────────
def conditions(i: dict, now: datetime, s: Optional[dict] = None) -> List[Dict[str, Any]]:
    """What is wrong with this item right now: {key, level, stage, title, detail}. A change of stage alerts again."""
    s = {**DEFAULTS, **(s or {})}
    out: List[Dict[str, Any]] = []
    if i.get("status") != "active":
        return out
    name, kind = i["name"], i["kind"]

    def add(key, level, title, detail="", stage=""):
        out.append({"key": key, "level": level, "stage": str(stage or level), "title": title[:140], "detail": detail[:300]})

    # renewals
    left = days_to(i.get("renews_on"), now)
    if left is not None:
        d = _day(i["renews_on"])
        cost = money(i["cost"], i.get("currency") or "INR") if i.get("cost") else ""
        pays = " The client pays for this one, so remind them." if i.get("paid_by") == "client" else ""
        if left < 0:
            late = -left
            if not (i.get("auto_renew") and late <= 2):       # an automatic renewal gets two days to show up
                word = "expired" if kind == "domain" else "was due for renewal"
                add("renewal", "critical", f"{name} {word} {many(late, 'day')} ago",
                    ("Auto-renew was on, so the payment probably failed. " if i.get("auto_renew") else "") + f"Renew it now{f' ({cost})' if cost else ''}, then tap Renewed.{pays}",
                    f"late-{max(x for x in (0, 1, 3, 7, 14, 30) if late >= x)}")
        else:
            steps = [x for x in s["renew_days"] if left <= x]
            if steps:
                step = min(steps)
                day_word = "today" if left == 0 else "tomorrow" if left == 1 else f"in {left} days"
                if i.get("auto_renew"):
                    if step <= 7:
                        charge = _day(i.get("bills_on"))
                        add("renewal", "info", f"{name} renews itself {day_word}", f"{cost + ' will be charged' if cost else 'The account will be charged'}{f' on {when(charge)}' if charge and charge >= today_ist(now) else ''}. "
                            f"Check that the card there still works.{pays}", f"auto-{step}")
                else:
                    level = "critical" if left <= (7 if kind == "domain" else 3) else "warning" if left <= 14 else "info"
                    add("renewal", level, f"{name} {'expires' if kind == 'domain' else 'is due for renewal'} {day_word}", f"{when(d)}{' · ' + cost if cost else ''}. {'Auto-renew is off.' if i.get('auto_renew') is False else 'Check whether it renews by itself.'}{pays}", f"due-{step}")

    info = i.get("provider_info") or {}
    if info.get("missing"):
        add("missing", "warning", f"{name} is no longer in the {i.get('provider_name') or 'provider'} account", "It may have been moved, cancelled or deleted there. Update or remove it here.")
    if kind == "domain":
        st = str(info.get("status") or "").lower()
        holds = [x for x in (i.get("registry") or {}).get("status") or [] if x in BAD_DOMAIN]
        bad = BAD_DOMAIN.get(st) or (BAD_DOMAIN[holds[0]] if holds else "")
        if bad and not any(a["key"] == "renewal" and a["level"] == "critical" for a in out):
            add("domain_state", "critical", f"{name} {bad}", "Open the registrar's account and follow what it asks for.")
        if (i.get("registry") or {}).get("found") is False and not i.get("subdomain"):
            add("domain_state", "critical", f"{name} isn't registered any more", "The registry has no such domain. Someone else could register it.")
        ver = _day(info.get("verify_by"))
        if ver:
            add("verify", "critical", f"Confirm the owner's details for {name}", f"The registry suspends the domain if they aren't confirmed by {when(ver)}. Look for its email, or open the registrar's account.")
        site = i.get("site") or {}
        if site.get("watch") and site.get("checked_at"):
            if site.get("state") == "down":
                add("down", "critical", f"{name} is down", f"{site.get('error') or 'The site does not answer'}.")
            elif str(site.get("url", "")).startswith("https:"):
                lc = cert_left(site.get("cert"), now)
                if site.get("cert_ok") is False and site.get("cert_error") == CHAIN:
                    add("ssl", "warning", f"Some visitors get a security warning on {name}", f"{CHAIN}. Install the full chain (fullchain.pem), not only the certificate.", "chain")
                elif site.get("cert_ok") is False:
                    add("ssl", "critical", f"Browsers warn visitors about {name}", f"{site.get('cert_error') or 'The SSL certificate is not trusted'}. Install or renew it on the server.", "bad")
                elif lc is not None and lc <= cert_limit(site.get("cert")):
                    step = min([x for x in (21, 14, 7, 3, 1) if lc <= x] or [21])
                    add("ssl", "critical" if lc <= 3 else "warning", f"The SSL certificate of {name} ends in {many(max(0, int(lc)), 'day')}", "It should have renewed itself by now. Check the automatic renewal on the server.", f"left-{step}")
        if (i.get("deep") or {}).get("exposed"):
            add("exposed", "critical", f"Private files are open on {name}", f"Anyone can open {' and '.join(i['deep']['exposed'])}. Block it now, then change every password and key in it.")
        return out
    if kind == "other":
        return out

    b = i.get("backup") or {}
    if b.get("every_hours"):
        age = backup_age_hours(i, now)
        if b.get("last_status") == "failed":
            add("backup", "critical", f"The backup of {name} failed", b.get("last_note") or "Run it again and read the error.", "failed")
        elif age is None:
            since = _dt(b.get("since") or i.get("created_at"))
            if since and (now - since).total_seconds() / 3600 > max(48, b["every_hours"] * 1.5):
                add("backup", "warning", f"No backup of {name} seen yet", f"It should run {every_words(b['every_hours'])}. Connect the provider, use the backup address, or log one by hand.", "never")
        elif age > b["every_hours"] * 1.5:
            add("backup", "critical" if age > b["every_hours"] * 3 else "warning", f"The backup of {name} is late", f"The last one was {ago_words(age)}. It should run {every_words(b['every_hours'])}.")
    if int((info.get("malware") or {}).get("open") or 0):
        add("malware", "critical", f"Malware found on {name}", f"{many(int(info['malware']['open']), 'infected file')} not cleaned. Open the provider's malware page.")
    for n in (info.get("notices") or [])[:1]:
        add("notice", "critical", f"{i.get('provider_name') or 'The provider'} is limiting {name}", str(n)[:200])
    u = usage(i)
    if u.get("disk") is not None and u["disk"] >= s["disk_warn"]:
        eta = u.get("disk_full_days")
        pace = f"At this pace it is full in about {many(int(eta), 'day')}. " if eta else ""
        add("disk", "critical" if u["disk"] >= s["disk_bad"] else "warning", f"The disk {u['disk_name'] + ' ' if u.get('disk_name') else ''}of {name} is {round(u['disk'])}% full", f"{pace}Delete old logs and backups, or get a bigger plan.")
    if kind == "hosting":
        end = php_end(i.get("php") or "")
        if end and _day(end) < today_ist(now):
            add("php", "warning", f"{name} runs PHP {i['php']}, which gets no more fixes", f"Support ended on {when(_day(end))}. Move the sites to a newer version.")
        return out

    if i.get("silent"):
        seen = _dt(i.get("seen_at"))
        ago = int((now - seen).total_seconds() / 60) if seen else 0
        last = f"Last heard from {many(ago, 'minute') if ago < 120 else many(ago // 60, 'hour')} ago" if ago else "Nothing heard yet"
        add("silent", "critical", f"{name} stopped reporting", f"{last}. The server may be down or cut off.")
    elif i.get("state") in STOPPED:
        add("state", "critical", f"{name} is {STOPPED[i['state']]}", "Open the provider's panel to start it or see why.")
    hot = i.get("hot") or {}
    for k, word in (("cpu", "Processor"), ("ram", "Memory")):
        if (hot.get(k) or 0) >= 3 and u.get(k) is not None:
            add(k, "warning", f"{word} of {name} is at {round(u[k])}%", "It has been this high for a while. Find what uses it, or get a bigger plan.")
    ds = down_services(i)
    if ds and not i.get("silent"):
        add("services", "critical" if crashed(ds) else "warning", f"{', '.join(x['name'] for x in ds[:3])} not running on {name}", "Look at the service's log on the server, then start it again. If it's meant to be off, tell dotindot not to watch it.", "|".join(sorted(x["name"] for x in ds))[:120])
    if data_ports(i) and firewall_on(i) is False:
        add("ports", "critical", f"A database on {name} is open to the internet", f"{', '.join(data_ports(i))}. Bind it to 127.0.0.1 or switch the firewall on.")
    r = i.get("report") or {}
    since = _day(r.get("updates_since"))
    if r.get("updates_security") and since and (today_ist(now) - since).days >= 7:
        add("updates", "warning", f"{many(r['updates_security'], 'security update')} waiting on {name}", "They have been waiting for more than a week. Install them at a quiet hour.", "week")
    end = os_support(i)
    if end:
        lo = (_day(end) - today_ist(now)).days
        if lo <= 60:
            add("os", "warning", f"The system on {name} {'gets no more fixes' if lo < 0 else 'stops getting fixes soon'}", f"{i.get('os') or r.get('os') or 'Its version'}: support {'ended' if lo < 0 else 'ends'} on {when(_day(end))}. Plan the move to a newer version.", "past" if lo < 0 else "soon")
    return out


def item_state(i: dict, open_alerts: List[dict]) -> str:
    """One word for lists: critical | warning | info | ok | paused."""
    if i.get("status") != "active":
        return "paused"
    lv = max((LEVELS[a["level"]] for a in open_alerts if a.get("status") == "open"), default=-1)
    return {2: "critical", 1: "warning", 0: "info"}.get(lv, "ok")
