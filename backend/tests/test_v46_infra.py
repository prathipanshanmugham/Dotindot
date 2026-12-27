"""v4.6 — Domains & hosting: checks, renewals, alerts, provider accounts, the server agent, backups, webhooks, AI access."""
import asyncio
import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "x")
os.environ.setdefault("JWT_SECRET", "x")
if "CRED_ENCRYPTION_KEY" not in os.environ:
    from cryptography.fernet import Fernet
    os.environ["CRED_ENCRYPTION_KEY"] = Fernet.generate_key().decode()

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API, STUB = f"{BASE_URL}/api", f"{BASE_URL}/stub"
PW, TAG = "Dotindot@2026", uuid.uuid4().hex[:6]
IST = timezone(timedelta(hours=5, minutes=30))
day = lambda n: (datetime.now(IST).date() + timedelta(days=n)).isoformat()                 # noqa: E731
ago = lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).isoformat()               # noqa: E731


def _login(email):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": PW}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}", "Content-Type": "application/json"}


def stub(**state):
    assert requests.post(f"{STUB}/_infra", json=state).status_code == 200


def poke(coll, q, **sets):
    return requests.post(f"{STUB}/_db/{coll}", json={"q": q, "set": sets}).json()


def get(h, iid):
    r = requests.get(f"{API}/infra/items/{iid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def add(h, wait=True, **body):
    r = requests.post(f"{API}/infra/items", headers=h, json=body)
    assert r.status_code == 200, r.text
    i = r.json()
    for _ in range(60):
        if not wait or i["kind"] != "domain" or i.get("checked_at"):
            break
        time.sleep(0.25)
        i = get(h, i["id"])
    return i


def recheck(h, iid):
    r = requests.post(f"{API}/infra/items/{iid}/check", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def keys(i):
    return {a["key"]: a for a in i["alerts"]}


def watch(sa):
    r = requests.post(f"{API}/infra/run", headers=sa, params={"job": "watch"}, timeout=120)
    assert r.status_code == 200, r.text
    return r.json()


def bell(h):
    return requests.get(f"{API}/notifications", headers=h).json()["items"]


def act(h, aid, **body):
    return requests.post(f"{API}/infra/alerts/{aid}", headers=h, json=body)


@pytest.fixture(scope="module")
def sa():
    return _login("admin@dotindot.in")


@pytest.fixture(scope="module")
def team(sa):
    made = []

    def mk(key, role):
        email = f"t46.{key}.{TAG}@example.com"
        r = requests.post(f"{API}/users", headers=sa, json={"name": f"T46 {key.title()} {TAG}", "email": email, "password": PW, "role": role})
        assert r.status_code == 200, r.text
        made.append(r.json()["id"])
        return {"id": r.json()["id"], "email": email, "name": r.json()["name"], "h": _login(email)}

    t = {"pm": mk("pm", "pm"), "fin": mk("fin", "finance"), "emp": mk("emp", "employee")}
    yield t
    for uid in made:
        requests.delete(f"{API}/users/{uid}", headers=sa)


@pytest.fixture(scope="module", autouse=True)
def tidy(sa):
    """Alerts at any hour during the tests; everything this file added goes again at the end."""
    requests.put(f"{API}/infra/settings", headers=sa, json={"quiet": False})
    yield
    for i in requests.get(f"{API}/infra/items", headers=sa, params={"status": "all"}).json()["items"]:
        requests.delete(f"{API}/records/infra_items/{i['id']}", headers=sa)
    for a in requests.get(f"{API}/infra/connections", headers=sa).json()["accounts"]:
        requests.delete(f"{API}/infra/accounts/{a['id']}", headers=sa)
    requests.put(f"{API}/infra/settings", headers=sa, json={"quiet": True})


# ───────────────────────── domains and websites ─────────────────────────
def test_adding_a_domain_looks_everything_up(sa):
    name = f"t46-shop-{TAG}.co.in"
    stub(rdap={name: {"days": 200}})
    i = add(sa, kind="domain", name=f"https://www.{name.upper()}/contact?x=1")
    assert i["name"] == name and i["subdomain"] is False and i["site"]["url"] == f"https://{name}/" and i["site"]["state"] == "up" and i["site"]["cert_ok"] is True
    assert i["provider_name"] == "GoDaddy" and i["renews_on"] == day(200) and i["registry"]["locked"] is True and i["registered_on"]
    assert i["dns"]["mx"] == ["smtp.google.com"] and i["deep"]["https_redirect"] is True and i["deep"]["exposed"] == []
    assert i["score"]["value"] and i["alerts"] == [] and i["signals"]["renewal"]["days"] == 200
    dmarc = next(c for c in i["checks"] if c["key"] == "dmarc")
    assert dmarc["state"] == "fail" and "p=none" in dmarc["fix"]
    dup = requests.post(f"{API}/infra/items", headers=sa, json={"kind": "domain", "name": name})
    assert dup.status_code == 409 and "already in the list" in dup.json()["detail"]
    for bad, why in (("", "Type the domain"), ("192.168.0.1", "not an IP"), ("localhost", "doesn't look like"), ("a_b.in", "doesn't look like")):
        r = requests.post(f"{API}/infra/items", headers=sa, json={"kind": "domain", "name": bad})
        assert r.status_code == 400 and why in r.json()["detail"], (bad, r.text)
    r = requests.put(f"{API}/infra/items/{i['id']}", headers=sa, json={"site_url": "https://user:pw@evil.test/"})
    assert r.status_code == 400 and "logins" in r.json()["detail"]


def test_a_subdomain_is_a_website_without_a_renewal(sa):
    i = add(sa, kind="domain", name=f"app.t46-{TAG}.in")
    assert i["subdomain"] is True and i["renews_on"] is None and not i.get("registry") and "renewal" not in i["signals"]
    assert not {c["key"] for c in i["checks"]} & {"renewal", "lock", "login"} and i["site"]["state"] == "up"


def test_down_needs_two_misses_then_tells_people_and_says_when_its_back(sa, team):
    name = f"t46-down-{TAG}.in"
    i = add(sa, kind="domain", name=name, responsible_id=team["pm"]["id"])
    stub(sites={name: {"status": 502}})
    one = recheck(sa, i["id"])
    assert one["site"]["fails"] == 1 and one["site"]["state"] == "up" and "down" not in keys(one)                 # once isn't down yet
    watch(sa)
    two = get(sa, i["id"])
    a = keys(two)["down"]
    assert two["site"]["state"] == "down" and a["level"] == "critical" and "502" in a["detail"] and two["signals"]["online"]["state"] == "bad"
    for h in (team["pm"]["h"], sa):
        assert any(x["title"] == f"{name} is down" and x["link"] == f"/infra/{i['id']}" for x in bell(h))
    urgent = [bool(x.get("urgent")) for x in bell(sa)]
    assert urgent[0] and urgent == sorted(urgent, reverse=True)                                                    # the serious ones are on top
    n = len([x for x in bell(sa) if x["title"] == f"{name} is down"])
    watch(sa)
    assert len([x for x in bell(sa) if x["title"] == f"{name} is down"]) == n == 1                                 # told once, not every five minutes
    stub(sites={name: None})
    watch(sa)
    back = get(sa, i["id"])
    assert back["site"]["state"] == "up" and "down" not in keys(back) and any(x["title"] == f"{name} is back up" for x in bell(sa))
    assert not any(x["title"] == f"{name} is down" for x in bell(sa))                                             # the bell keeps the latest news only
    assert any("back up" in x["text"] for x in back["log"])
    h = requests.get(f"{API}/infra/items/{i['id']}/history", headers=sa).json()
    assert len(h["days"]) == 90 and h["days"][-1]["uptime"] < 100 and h["days"][-1]["down_min"] > 0 and h["points"]
    assert requests.get(f"{API}/infra/items/{i['id']}/history", headers=sa, params={"span": "30d"}).json()["points"][-1]["ms"] is not None


def test_our_own_lost_connection_is_not_their_outage(sa):
    name = f"t46-blame-{TAG}.in"
    i = add(sa, kind="domain", name=name)
    stub(sites={name: {"drop": True}})
    requests.post(f"{STUB}/_offline", json={"on": True})
    try:
        watch(sa)
        assert get(sa, i["id"])["site"]["state"] == "up"
    finally:
        requests.post(f"{STUB}/_offline", json={"on": False})
    watch(sa)
    assert get(sa, i["id"])["site"]["state"] == "down"
    stub(sites={name: None})


def test_ssl_private_files_and_a_missing_word(sa):
    a, b, c, d = (f"t46-{x}-{TAG}.in" for x in ("expired", "ends", "wrong", "open"))
    stub(sites={a: {"cert": "expired"}, b: {"cert_days": 10}, c: {"cert": "wrong"}, d: {"git": True, "env": True, "bare": True, "headers": {"Server": "nginx/1.18.0", "X-Powered-By": "PHP/7.4.3"}}})
    ia, ib, ic, i_d = (add(sa, kind="domain", name=x) for x in (a, b, c, d))
    assert keys(ia)["ssl"]["level"] == "critical" and "expired" in keys(ia)["ssl"]["detail"] and ia["site"]["state"] == "up"      # it opens, with a warning
    assert keys(ib)["ssl"]["level"] == "warning" and "10 days" in keys(ib)["ssl"]["title"].replace("9 days", "10 days")
    assert "different name" in keys(ic)["ssl"]["detail"]
    ex = keys(i_d)["exposed"]
    assert ex["level"] == "critical" and "/.git/HEAD" in ex["detail"] and "/.env" in ex["detail"] and i_d["score"]["value"] <= 40
    leaks = next(x for x in i_d["checks"] if x["key"] == "leaks")
    assert leaks["state"] == "warn" and "nginx/1.18.0" in leaks["why"] and next(x for x in i_d["checks"] if x["key"] == "hsts")["state"] == "warn"
    assert "DB_PASSWORD" not in json.dumps(i_d)                                                                    # we look, we don't keep
    requests.put(f"{API}/infra/items/{ib['id']}", headers=sa, json={"keyword": "Book a table"})
    recheck(sa, ib["id"])
    assert "Book a table" in recheck(sa, ib["id"])["site"]["error"]


def test_moved_nameservers_wait_for_a_person(sa):
    name = f"t46-ns-{TAG}.in"
    i = add(sa, kind="domain", name=name)
    stub(dns={name: {"ns": ["ns1.attacker.test."], "mx": ["10 mail.attacker.test."]}}, rdap={name: {"status": ["active"]}})
    i = recheck(sa, i["id"])
    k = keys(i)
    assert k["ns_changed"]["level"] == "critical" and "ns01.domaincontrol.com" in k["ns_changed"]["detail"] and "ns1.attacker.test" in k["ns_changed"]["detail"]
    assert k["mx_changed"]["level"] == "warning" and k["lock_off"]["level"] == "critical"
    watch(sa)
    assert set(keys(get(sa, i["id"]))) >= {"ns_changed", "mx_changed", "lock_off"}                                # stays until someone says it's fine
    for x in ("ns_changed", "mx_changed", "lock_off"):
        assert act(sa, k[x]["id"], action="done").status_code == 200
    assert not set(keys(recheck(sa, i["id"]))) & {"ns_changed", "mx_changed", "lock_off"}


def test_no_false_alarms_from_silent_services(sa):
    """A registry without details, DNS that doesn't answer and a forgotten chain file aren't the disasters they look like."""
    a, b, c = (f"t46-{x}-{TAG}.in" for x in ("quiet", "gone", "chain"))
    stub(rdap={a: {"missing": True}})
    i = add(sa, kind="domain", name=a)
    assert "domain_state" not in keys(i) and i["registry"]["error"]                                                # it works in DNS, so it is registered
    stub(dns={a: {"servfail": True}})
    i = recheck(sa, i["id"])
    assert i["dns"]["mx"] == ["smtp.google.com"] and not set(keys(i)) & {"ns_changed", "mx_changed", "domain_state"}   # no answer isn't "nowhere"
    stub(rdap={b: {"missing": True}}, dns={b: {"ns": [], "a": [], "mx": []}})
    i = add(sa, kind="domain", name=b)
    assert keys(i)["domain_state"]["level"] == "critical" and "isn't registered" in keys(i)["domain_state"]["title"]
    stub(sites={c: {"cert": "chain"}})
    i = add(sa, kind="domain", name=c)
    assert keys(i)["ssl"]["level"] == "warning" and "fullchain" in keys(i)["ssl"]["detail"] and i["site"]["state"] == "up"


def test_private_files_are_looked_for_once_a_week(sa):
    import infra_core as core
    now = datetime.now(timezone.utc)
    assert core.files_due(None, False, now) and core.files_due({"files_at": ago(days=7)}, False, now) and core.files_due({"files_at": ago(days=1), "exposed": ["/.env"]}, False, now)
    assert not core.files_due({"files_at": ago(days=1), "exposed": []}, False, now) and core.files_due({"files_at": ago(days=1)}, True, now)
    name = f"t46-weekly-{TAG}.in"
    i = add(sa, kind="domain", name=name)
    stub(sites={name: {"env": True}})
    requests.post(f"{API}/infra/run", headers=sa, params={"job": "daily"}, timeout=120)
    i = get(sa, i["id"])
    assert "exposed" not in keys(i) and i["deep"]["files_at"] < i["deep"]["at"]                                    # looked at the site, not for the files
    assert "exposed" in keys(recheck(sa, i["id"]))                                                                 # a person asking always does
    stub(sites={name: None})
    requests.post(f"{API}/infra/run", headers=sa, params={"job": "daily"}, timeout=120)
    assert "exposed" not in keys(get(sa, i["id"]))                                                                 # open files are looked at again every day


# ───────────────────────── renewals ─────────────────────────
def test_renewal_reminders_renewed_and_the_ledger(sa, team):
    name = f"t46-renew-{TAG}.in"
    stub(rdap={name: {"days": 5}})
    i = add(sa, kind="domain", name=name, auto_renew=False, cost=1618)
    a = keys(i)["renewal"]
    assert a["level"] == "critical" and a["title"] == f"{name} expires in 5 days" and "₹1,618" in a["detail"] and "Auto-renew is off" in a["detail"]
    assert requests.post(f"{API}/infra/items/{i['id']}/renewed", headers=sa, json={"renews_on": day(2)}).status_code == 400
    r = requests.post(f"{API}/infra/items/{i['id']}/renewed", headers=sa, json={"cost": 1799, "ledger": True, "note": "paid by card"})
    assert r.status_code == 200, r.text
    i = r.json()
    assert i["days_left"] >= 365 and i["cost"] == 1799 and "renewal" not in keys(i) and i["renewals"][-1]["note"] == "paid by card"
    assert not any(name in b["title"] for b in bell(sa))                                                            # renewed: the reminder leaves the bell
    tx = [t for t in requests.get(f"{API}/finance/transactions", headers=sa, params={"search": name}).json().get("transactions", []) if name in t.get("description", "")] or \
        poke("transactions", {"description": {"$regex": name}})
    assert tx and tx[0]["amount"] == 1799 and tx[0]["type"] == "expense" and tx[0]["source"] == "infra"
    denied = requests.post(f"{API}/infra/items/{i['id']}/renewed", headers=team["pm"]["h"], json={"ledger": True})
    assert denied.status_code == 403 and "Finance" in denied.json()["detail"]
    auto = add(sa, kind="hosting", name=f"T46 Hosting {TAG}", renews_on=day(4), auto_renew=True, cost=10000, provider_name="Hostinger")
    a = keys(auto)["renewal"]
    assert a["level"] == "info" and "renews itself in 4 days" in a["title"] and "card" in a["detail"]
    late = requests.put(f"{API}/infra/items/{auto['id']}", headers=sa, json={"renews_on": day(-5)}).json()
    assert keys(late)["renewal"]["level"] == "critical" and "payment probably failed" in keys(late)["renewal"]["detail"]


def test_the_registry_shows_a_renewal_by_itself(sa):
    name = f"t46-auto-{TAG}.in"
    stub(rdap={name: {"days": 9}})
    i = add(sa, kind="domain", name=name)
    assert "renewal" in keys(i)
    stub(rdap={name: {"days": 374}})
    i = recheck(sa, i["id"])
    assert i["renews_on"] == day(374) and "renewal" not in keys(i) and i["renewals"][-1]["by"] == "the registry" and any(x["kind"] == "renewed" for x in i["log"])
    stub(rdap={name: {"down": True}})
    i = recheck(sa, i["id"])
    assert i["renews_on"] == day(374) and i["registry"]["error"]                                                   # a silent registry changes nothing


def test_a_linked_finance_subscription_follows(sa):
    sub = requests.post(f"{API}/finance/subscriptions", headers=sa, json={"name": f"T46 VPS {TAG}", "vendor": "Hostinger", "cost": 20000, "billing_cycle": "yearly", "next_renewal_date": day(10), "category": "Hosting", "status": "active"}).json()
    s = [x for x in requests.get(f"{API}/infra/suggestions", headers=sa).json()["suggestions"] if x["key"] == f"sub:{sub['id']}"]
    assert s and s[0]["kind"] == "server" and s[0]["cycle_months"] == 12 and s[0]["renews_on"] == day(10)
    assert any(x["title"] == sub["name"] for x in bell(sa))
    r = requests.post(f"{API}/infra/suggestions", headers=sa, json={"keys": [f"sub:{sub['id']}"]}).json()
    assert r["added"] == 1
    assert not any(x["title"] == sub["name"] and x["kind"] == "subscription" for x in bell(sa))                    # one reminder, not two
    i = get(sa, r["ids"][0])
    requests.post(f"{API}/infra/items/{i['id']}/renewed", headers=sa, json={})
    now = next(x for x in requests.get(f"{API}/finance/subscriptions", headers=sa).json()["subscriptions"] if x["id"] == sub["id"])
    assert now["next_renewal_date"] == get(sa, i["id"])["renews_on"] > day(300)
    requests.delete(f"{API}/finance/subscriptions/{sub['id']}", headers=sa)


# ───────────────────────── servers, the agent and backups ─────────────────────────
REPORT = {"v": "1.0", "host": "web-1", "os": "Ubuntu 24.04.3 LTS", "os_id": "ubuntu", "os_version": "24.04", "kernel": "6.8", "uptime": 864000, "cpus": 2, "cpu": 12.5, "load": [0.2, 0.1, 0.1],
          "ram_mb": 8000, "ram_used_mb": 3000, "swap_mb": 0, "swap_used_mb": 0, "disks": [{"m": "/", "t": 100000, "u": 40000}], "inodes": 5, "net": {"rx": 1, "tx": 1}, "updates": 3, "updates_security": 0,
          "reboot": False, "ssh_password": False, "ssh_root": "prohibit-password", "firewall": True, "ban": True, "auto_updates": True, "failed_logins": 9, "ports": [22, 80, 443],
          "services": [{"name": "nginx", "kind": "systemd", "ok": True}, {"name": "dotindot-api", "kind": "pm2", "ok": True}], "backup": None, "sites": [f"t46-ns-{TAG}.in", f"new-{TAG}.in", "bad name", "<b>x</b>.in"]}


@pytest.fixture(scope="module")
def server(sa):
    i = add(sa, kind="server", name=f"T46 server {TAG}", provider_name="Hostinger", renews_on=day(200), auto_renew=True, cost=20000, backup_hours=24)
    r = requests.post(f"{API}/infra/items/{i['id']}/agent", headers=sa, json={"backups": "/var/backups"})
    assert r.status_code == 200, r.text
    cmd = r.json()["command"]
    code = cmd.split(" --backups")[0].split(" ")[-1]
    assert cmd.startswith("curl -fsSL ") and cmd.endswith("--backups /var/backups") and "srv_" not in cmd           # no lasting key in the shell history
    key = requests.post(f"{API}/infra/agent/enrol", json={"code": code})
    assert key.status_code == 200 and key.text.startswith("srv_")
    assert requests.post(f"{API}/infra/agent/enrol", json={"code": code}).status_code == 403                       # works once
    return {"id": i["id"], "key": key.text}


def send(server, **change):
    return requests.post(f"{API}/infra/agent/report", headers={"Authorization": f"Bearer {server['key']}"}, json={**REPORT, **change})


def test_the_agent_reports_and_only_with_its_own_key(sa, server):
    assert requests.post(f"{API}/infra/agent/report", json=REPORT).status_code == 401
    assert requests.post(f"{API}/infra/agent/report", headers={"Authorization": "Bearer srv_nope"}, json=REPORT).status_code == 401
    assert requests.get(f"{API}/infra/items", headers={"Authorization": f"Bearer {server['key']}"}).status_code == 401    # the key opens nothing else
    r = send(server)
    assert r.status_code == 200 and r.text == "ok"
    i = get(sa, server["id"])
    assert i["agent_on"] and i["usage"]["cpu"] == 12.5 and i["usage"]["ram"] == 37.5 and i["usage"]["disk"] == 40.0 and i["os"].startswith("Ubuntu 24.04") and i["signals"]["online"]["text"] == "running"
    assert i["report"]["sites"] == sorted([f"new-{TAG}.in", f"t46-ns-{TAG}.in"]) and f"new-{TAG}.in" in i["sites_untracked"]
    assert server["key"] not in json.dumps(i) and i["agent"]["hint"] == server["key"][-4:]
    assert next(c for c in i["checks"] if c["key"] == "firewall")["state"] == "pass" and i["os_ends"] == "2029-04-30"
    assert any(s["name"] == f"t46-ns-{TAG}.in" for s in i["sites_here"])                                          # it says it serves a site we track
    big = requests.post(f"{API}/infra/agent/report", headers={"Authorization": f"Bearer {server['key']}"}, data="x" * 70000)
    assert big.status_code == 413
    scripts = [requests.get(f"{API}/infra/agent/{x}.sh").text for x in ("install", "agent")]
    assert all(x.startswith("#!/usr/bin/env bash") for x in scripts)


def test_disk_services_ports_and_silence(sa, server):
    send(server, disks=[{"m": "/", "t": 100000, "u": 93000}], services=[{"name": "nginx", "kind": "systemd", "ok": False}], firewall=False, ports=[22, 3306], updates_security=4)
    k = keys(get(sa, server["id"]))
    assert k["disk"]["level"] == "critical" and "93%" in k["disk"]["title"] and k["services"]["level"] == "critical" and "nginx" in k["services"]["title"]
    assert k["ports"]["level"] == "critical" and "MySQL (3306)" in k["ports"]["detail"] and "updates" not in k
    r = requests.post(f"{API}/infra/items/{server['id']}/service", headers=sa, json={"service": "nginx"}).json()
    assert "services" not in keys(r) and next(c for c in r["checks"] if c["key"] == "services")["state"] == "pass"     # it's meant to be off
    requests.post(f"{API}/infra/items/{server['id']}/service", headers=sa, json={"service": "nginx", "watch": True})
    send(server, disks=[{"m": "/", "t": 100000, "u": 20000}, {"m": "/opt/tool", "t": 300, "u": 299}, {"m": "/data", "t": 50000, "u": 42000}],
         services=[{"name": "old-app", "kind": "pm2", "ok": False, "note": "stopped"}])
    k = keys(get(sa, server["id"]))
    assert "The disk /data of" in k["disk"]["title"] and k["disk"]["level"] == "warning" and k["services"]["level"] == "warning"     # tiny disks don't count; stopped isn't crashed
    for _ in range(3):
        send(server, cpu=97, firewall=False)
    k = keys(get(sa, server["id"]))
    assert "cpu" in k and "disk" not in k and "services" not in k and "ports" not in k
    send(server)
    assert "cpu" not in keys(get(sa, server["id"]))
    poke("infra_items", {"id": server["id"]}, seen_at=ago(minutes=40))
    watch(sa)
    i = get(sa, server["id"])
    assert i["silent"] and keys(i)["silent"]["level"] == "critical" and "40 minutes" in keys(i)["silent"]["detail"]
    send(server)
    i = get(sa, server["id"])
    assert not i["silent"] and "silent" not in keys(i) and any("reporting again" in x["title"] for x in bell(sa))


def test_backups_by_address_by_folder_and_by_hand(sa, server):
    b = requests.post(f"{API}/infra/items/{server['id']}/beat", headers=sa).json()
    assert b["ok_line"].startswith("curl -fsS") and requests.get(b["url"], params={"size_mb": 512}).text == "ok"
    i = get(sa, server["id"])
    assert i["backup"]["last_status"] == "ok" and i["backup"]["size_mb"] == 512 and i["signals"]["backup"]["state"] == "ok"
    requests.get(b["url"], params={"status": "fail", "note": "disk full"})
    i = get(sa, server["id"])
    assert keys(i)["backup"]["level"] == "critical" and "disk full" in keys(i)["backup"]["detail"]
    send(server, backup={"at": int(time.time()) - 60, "size_mb": 3})
    assert "backup" in keys(get(sa, server["id"]))                                                                 # a file from before it failed proves nothing
    send(server, backup={"at": int(time.time()) + 1, "size_mb": 20.5})
    i = get(sa, server["id"])
    assert "backup" not in keys(i) and i["backup"]["size_mb"] == 20.5
    poke("infra_items", {"id": server["id"]}, **{"backup.last_ok_at": ago(hours=80)})
    watch(sa)
    assert keys(get(sa, server["id"]))["backup"]["level"] == "critical"
    r = requests.post(f"{API}/infra/items/{server['id']}/backup", headers=sa, json={"ok": True, "size_mb": 100, "note": "copied to Drive"})
    assert "backup" not in keys(r.json())
    r = requests.post(f"{API}/infra/items/{server['id']}/restore-test", headers=sa, json={"on": day(0), "note": "opened fine"}).json()
    assert next(c for c in r["checks"] if c["key"] == "restore")["state"] == "pass"
    new = requests.post(f"{API}/infra/items/{server['id']}/beat", headers=sa).json()
    assert requests.get(b["url"]).status_code == 404 and requests.get(new["url"]).status_code == 200               # a new address stops the old one


def test_disconnecting_the_agent(sa, server):
    r = requests.delete(f"{API}/infra/items/{server['id']}/agent", headers=sa)
    assert r.status_code == 200 and not r.json()["agent_on"] and r.json()["agent"] is None
    assert send(server).status_code == 401


# ───────────────────────── provider accounts ─────────────────────────
def connect(sa, **body):
    r = requests.post(f"{API}/infra/accounts", headers=sa, json=body)
    if r.status_code != 200:
        return r
    for _ in range(80):
        time.sleep(0.25)
        a = next(x for x in requests.get(f"{API}/infra/connections", headers=sa).json()["accounts"] if x["id"] == r.json()["id"])
        if not a["syncing"]:
            return a
    raise AssertionError("still syncing")


def test_hostinger_brings_everything_and_only_reads(sa):
    dom = f"t46-{TAG}.cloud"
    stub(providers={"hostinger": None})
    stub(providers={"hostinger": {"domain": dom, "site": dom, "hostname": f"srv-{TAG}.hstgr.cloud", "ip": f"203.0.113.{int(TAG[:2], 16) % 250 + 1}"}})
    bad = connect(sa, provider="hostinger", token="wrong-token-1234567")
    assert bad.status_code == 400 and "doesn't accept this token" in bad.json()["detail"]
    a = connect(sa, provider="hostinger", name="Our Hostinger", token="good-token-abcdefgh-9876")
    assert a["error"] == "" and a["hint"] == "9876" and a["last_result"]["added"] == 4, a
    assert "good-token" not in requests.get(f"{API}/infra/connections", headers=sa).text
    rows = {x["kind"]: x for x in requests.get(f"{API}/infra/items", headers=sa).json()["items"] if x["account_id"] == a["id"]}
    d, v, w, o = rows["domain"], rows["server"], rows["hosting"], rows["other"]
    assert d["name"] == dom and d["cost"] == 2536.44 and d["auto_renew"] and d["renews_on"] == day(306) and d["bills_on"] == day(279)
    assert v["cost"] == 13788 and v["usage"]["disk"] == 31.0 and v["usage"]["ram"] > 30 and v["state"] == "running" and v["signals"]["backup"]["state"] == "ok"
    assert w["name"] == "Business Web Hosting" and w["cost"] == 10000 and not w["auto_renew"] and w["renews_on"] == day(25) and o["name"] == "Starter Business Email" and o["cycle_months"] == 24
    full = get(sa, w["id"])
    assert "php" in {c["key"] for c in full["checks"]} and next(c for c in full["checks"] if c["key"] == "php")["state"] == "fail"      # PHP 8.1 ended in 2025
    assert "greenleaf-cafe.in" in full["sites_untracked"]
    hist = requests.get(f"{API}/infra/items/{v['id']}/history", headers=sa).json()
    assert len(hist["points"]) >= 40 and hist["points"][-1]["cpu"] is not None
    assert {m for p, m, _ in requests.get(f"{STUB}/_calls").json() if p == "hostinger"} == {"GET"}

    # a person's name and owner survive the next sync; dates stay the provider's
    requests.put(f"{API}/infra/items/{v['id']}", headers=sa, json={"name": "n8n server", "renews_on": day(1), "cost": 14000, "notes": "runs automations"})
    stub(providers={"hostinger": {"vps_days": 342 + 365, "malware": 2, "locked": False}})
    r = requests.post(f"{API}/infra/accounts/{a['id']}/sync", headers=sa).json()
    assert r["last_result"] == {"added": 0, "updated": 4, "skipped": 0}, r
    v2 = get(sa, v["id"])
    assert v2["name"] == "n8n server" and v2["cost"] == 14000 and v2["notes"] == "runs automations" and v2["renews_on"] == day(342 + 365) and v2["renewals"][-1]["by"] == "Hostinger"
    assert keys(v2)["malware"]["level"] == "critical" and v2["score"]["value"] <= 40 and "lock_off" in keys(get(sa, d["id"]))
    stub(providers={"hostinger": {"vps_state": "stopped", "malware": 0}})
    requests.post(f"{API}/infra/accounts/{a['id']}/sync", headers=sa)
    assert keys(get(sa, v["id"]))["state"]["title"] == "n8n server is stopped"
    stub(providers={"hostinger": {"vps_state": "running", "no_vps": True}})
    requests.post(f"{API}/infra/accounts/{a['id']}/sync", headers=sa)
    assert "missing" in keys(get(sa, v["id"]))
    stub(providers={"hostinger": {"broken": True}})
    r = requests.post(f"{API}/infra/accounts/{a['id']}/sync", headers=sa).json()
    assert "error (500)" in r["message"] and any(x["title"] == "Our Hostinger can't sync" for x in bell(sa))
    stub(providers={"hostinger": {"broken": False, "no_vps": False}})
    requests.post(f"{API}/infra/accounts/{a['id']}/sync", headers=sa)
    assert not any(x["title"] == "Our Hostinger can't sync" for x in bell(sa)) and "missing" not in keys(get(sa, v["id"]))
    r = requests.delete(f"{API}/infra/accounts/{a['id']}", headers=sa).json()
    assert "stay in the list" in r["message"] and get(sa, v["id"])["account_id"] is None
    assert poke("infra_accounts", {"id": a["id"]}) == []


def test_godaddy_cloudflare_and_digitalocean(sa):
    stub(providers={"godaddy": None})
    stub(providers={"godaddy": {"items": [{"domain": f"gd1-{TAG}.in", "status": "ACTIVE", "expiresAt": ago(days=-12), "autoRenew": False, "privacy": True, "transferLock": True, "nameServers": ["NS1.X.COM"]},
                                          {"domain": f"gone-{TAG}.in", "status": "CANCELLED", "expiresAt": ago(days=1)},
                                          {"domain": f"gd2-{TAG}.in", "status": "ACTIVE", "expiresAt": ago(days=-100), "autoRenew": True, "privacy": True, "transferLock": False}]}})
    a = connect(sa, provider="godaddy", token="good_pat_1234567890abcd")
    assert a["last_result"]["added"] == 2 and a["name"] == "GoDaddy"                                               # both pages, without the cancelled one
    rows = {x["name"]: x for x in requests.get(f"{API}/infra/items", headers=sa, params={"kind": "domain"}).json()["items"]}
    assert rows[f"gd1-{TAG}.in"]["renews_on"] == day(12) and rows[f"gd1-{TAG}.in"]["level"] == "warning" and rows[f"gd2-{TAG}.in"]["auto_renew"] is True
    assert next(c for c in get(sa, rows[f"gd2-{TAG}.in"]["id"])["checks"] if c["key"] == "lock")["state"] == "warn"
    mine = add(sa, kind="domain", name="kongutextiles.in")
    c = connect(sa, provider="cloudflare", token="good_cf_token_1234567890")
    assert c["last_result"] == {"added": 1, "updated": 1, "skipped": 0}
    av = get(sa, mine["id"])
    assert av["account_id"] is None and av["provider_name"] == "GoDaddy" and av["provider_info"]["dns_host"] == "Cloudflare"      # DNS there doesn't make it theirs
    d = connect(sa, provider="digitalocean", token="good_do_token_1234567890")
    box = next(x for x in requests.get(f"{API}/infra/items", headers=sa, params={"kind": "server"}).json()["items"] if x["account_id"] == d["id"])
    assert box["name"] == "staging-box" and box["ip"] == "139.59.1.2" and box["currency"] == "USD" and box["yearly"] > 10000 and box["signals"]["renewal"]["text"] == "monthly"
    assert "os" in keys(get(sa, box["id"]))                                                                        # Ubuntu 20.04 gets no more fixes


# ───────────────────────── alerts and webhooks ─────────────────────────
def test_take_snooze_and_done(sa, team):
    i = add(sa, kind="hosting", name=f"T46 Plan {TAG}", renews_on=day(2), auto_renew=False, cost=5000, responsible_id=team["pm"]["id"])
    a = keys(i)["renewal"]
    pm = team["pm"]["h"]
    assert act(team["fin"]["h"], a["id"], action="take").status_code == 403                                        # finance looks, doesn't touch
    r = act(pm, a["id"], action="take")
    assert r.status_code == 200 and r.json()["alert"]["ack_by_name"] == team["pm"]["name"]
    still = act(pm, a["id"], action="done")
    assert still.status_code == 400 and "still happening" in still.json()["detail"]
    assert not any(i["name"] in b["title"] for b in bell(sa))                                                       # somebody has it: out of everyone's bell
    act(pm, a["id"], action="snooze", days=3)
    o = requests.get(f"{API}/infra/overview", headers=sa).json()
    x = next(x for x in o["alerts"] if x["id"] == a["id"])
    assert x["snoozed"] and next(b for b in o["board"] if b["id"] == i["id"])["alerts"] == 0
    poke("infra_alerts", {"id": a["id"]}, snoozed_until=ago(minutes=1))
    watch(sa)
    assert any(i["name"] in b["title"] for b in bell(sa)) and not next(x for x in requests.get(f"{API}/infra/alerts", headers=sa).json()["alerts"] if x["id"] == a["id"])["snoozed"]
    requests.put(f"{API}/infra/items/{i['id']}", headers=sa, json={"status": "paused"})
    assert keys(get(sa, i["id"])) == {} and any(x["id"] == a["id"] for x in requests.get(f"{API}/infra/alerts", headers=sa, params={"state": "resolved"}).json()["alerts"])


def test_webhooks_are_signed_filtered_and_never_private(sa, team):
    for url in ("http://example.com/x", "https://10.0.0.5/x", "https://localhost/x", "ftp://a.in"):
        r = requests.post(f"{API}/infra/hooks", headers=sa, json={"name": "x", "url": url})
        assert r.status_code == (200 if url.startswith("https://localhost") else 400) or r.status_code == 400, url
    made = requests.post(f"{API}/infra/hooks", headers=sa, json={"name": "n8n", "url": f"{STUB}/hook/all-{TAG}", "events": "all"}).json()
    crit = requests.post(f"{API}/infra/hooks", headers=sa, json={"name": "critical", "url": f"{STUB}/hook/crit-{TAG}", "events": "critical"}).json()
    fail = requests.post(f"{API}/infra/hooks", headers=sa, json={"name": "broken", "url": f"{STUB}/hook/broken-{TAG}"}).json()
    assert made["secret"].startswith("whk_") and made["secret"] not in requests.get(f"{API}/infra/connections", headers=sa).text
    requests.delete(f"{STUB}/_inbox", params={"kind": "hook"})
    assert requests.post(f"{API}/infra/hooks/{made['id']}/test", headers=sa).json()["ok"] is True
    r = requests.post(f"{API}/infra/hooks/{fail['id']}/test", headers=sa).json()
    assert r["ok"] is False and "500" in r["error"]
    i = add(sa, kind="other", name=f"T46 Email {TAG}", renews_on=day(20), auto_renew=False)
    requests.put(f"{API}/infra/items/{i['id']}", headers=sa, json={"renews_on": day(1)})
    time.sleep(1.5)
    got = [x for x in requests.get(f"{STUB}/_inbox", params={"kind": "hook"}).json()]
    mine = [x for x in got if x["name"] == f"all-{TAG}"]
    sent = [json.loads(x["body"]) for x in mine]
    assert [p["event"] for p in sent][:1] == ["alert.test"] and {"alert.opened", "alert.changed"} <= {p["event"] for p in sent if p["item"] and p["item"]["id"] == i["id"]}
    assert all(json.loads(x["body"])["alert"]["level"] == "critical" for x in got if x["name"] == f"crit-{TAG}")
    assert len([x for x in got if x["name"] == f"broken-{TAG}"]) >= 3                                               # tried again
    x = mine[0]
    want = hmac.new(made["secret"].encode(), f"{x['headers']['x-dotindot-timestamp']}.".encode() + x["body"].encode(), hashlib.sha256).hexdigest()
    assert x["headers"]["x-dotindot-signature"] == f"sha256={want}"
    for hk in (made, crit, fail):
        assert requests.delete(f"{API}/infra/hooks/{hk['id']}", headers=sa).status_code == 200


# ───────────────────────── who can do what ─────────────────────────
def test_roles_and_locations(sa, team):
    assert requests.get(f"{API}/infra/overview", headers=team["emp"]["h"]).status_code == 403
    fin, pm = team["fin"]["h"], team["pm"]["h"]
    assert requests.get(f"{API}/infra/overview", headers=fin).status_code == 200
    assert requests.post(f"{API}/infra/items", headers=fin, json={"kind": "other", "name": "x y"}).status_code == 403
    bs = requests.get(f"{API}/locations/branches", headers=sa).json()
    bs = [x["id"] for x in (bs.get("branches", bs) if isinstance(bs, dict) else bs)]
    clients = requests.get(f"{API}/clients", headers=sa).json()
    a = next(c["branch_id"] for c in clients if c.get("branch_id") in bs)
    b = next(x for x in bs if x != a)
    here = add(sa, kind="other", name=f"T46 here {TAG}", branch_id=a)
    there = add(sa, kind="other", name=f"T46 there {TAG}", branch_id=b)
    company = add(sa, kind="other", name=f"T46 company {TAG}")
    cl = next(c for c in clients if c.get("branch_id") == a)
    theirs = add(sa, kind="other", name=f"T46 client {TAG}", client_id=cl["id"])
    requests.put(f"{API}/access/users/{team['pm']['id']}/branches", headers=sa, json={"assignments": [{"branch_id": a, "branch_role": "manager"}]})
    pm = _login(team["pm"]["email"])
    seen = {x["id"] for x in requests.get(f"{API}/infra/items", headers=pm).json()["items"]}
    assert {here["id"], theirs["id"]} <= seen and not seen & {there["id"], company["id"]}
    for x in (there, company):
        assert requests.get(f"{API}/infra/items/{x['id']}", headers=pm).status_code == 404
        assert requests.put(f"{API}/infra/items/{x['id']}", headers=pm, json={"notes": "x"}).status_code == 404
    assert requests.post(f"{API}/infra/accounts", headers=pm, json={"provider": "hostinger", "token": "good-token-1234567"}).status_code == 403
    assert requests.put(f"{API}/infra/settings", headers=pm, json={"disk_warn": 70}).status_code == 403
    assert requests.get(f"{API}/infra/connections", headers=pm).json()["accounts"] == []
    made = add(pm, kind="other", name=f"T46 by pm {TAG}")
    assert made["branch_id"] == a                                                                                  # lands in their location, not company-wide
    assert requests.post(f"{API}/infra/items", headers=pm, json={"kind": "other", "name": "nope", "branch_id": b}).status_code == 403
    assert requests.delete(f"{API}/records/infra_items/{made['id']}", headers=pm).status_code == 403               # deleting is its own permission
    o = requests.get(f"{API}/infra/overview", headers=sa, params={"branch": a}).json()
    assert {here["id"], theirs["id"]} <= {x["id"] for x in o["board"]} and there["id"] not in {x["id"] for x in o["board"]}
    requests.put(f"{API}/access/users/{team['pm']['id']}/branches", headers=sa, json={"assignments": []})
    team["pm"]["h"] = _login(team["pm"]["email"])


def test_delete_goes_to_the_recycle_bin_and_the_report_exports(sa):
    i = add(sa, kind="other", name=f"T46 bin {TAG}", renews_on=day(3), auto_renew=False, cost=1200)
    assert requests.delete(f"{API}/records/infra_items/{i['id']}", headers=sa).status_code == 200
    assert requests.get(f"{API}/infra/items/{i['id']}", headers=sa).status_code == 404 and not any(i["name"] in b["title"] for b in bell(sa))
    assert not any(a["item_id"] == i["id"] for a in requests.get(f"{API}/infra/alerts", headers=sa).json()["alerts"])
    r = requests.get(f"{API}/reports/template/hosting", headers=sa)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["title"] == "Domains, Hosting & Servers" and d["sections"][0]["rows"] and {c["title"] for c in d["charts"]} >= {"Renewals in the next 12 months"}
    for fmt in ("pdf", "xlsx"):
        x = requests.get(f"{API}/reports/template/hosting/export", headers=sa, params={"format": fmt})
        assert x.status_code == 200 and len(x.content) > 3000
    link = requests.post(f"{API}/calendar/feed", headers=sa).json()["url"]
    name = f"t46-shop-{TAG}.co.in"
    assert f"{name} expires" in requests.get(link.replace("https://", "http://")).text.replace("\r\n ", "")


def test_form_options_follow_what_a_person_may_see(sa, team):
    o = requests.get(f"{API}/infra/options", headers=sa).json()
    assert {"people", "clients", "hosts", "logins", "subscriptions"} <= set(o) and o["logins"] is not None and o["subscriptions"] is not None and "Hostinger" in o["providers"]
    assert all(set(x) == {"id", "name"} for k in ("people", "clients", "logins") for x in o[k])                      # names only, nothing else about them
    assert requests.get(f"{API}/infra/options", headers=team["fin"]["h"]).status_code == 403                       # only people who can fill the forms
    pm = requests.get(f"{API}/infra/options", headers=team["pm"]["h"]).json()
    assert pm["subscriptions"] is None


def test_an_unconnected_server_has_no_score_and_check_now_asks_the_provider(sa):
    i = add(sa, kind="server", name=f"T46 dark {TAG}", backup_hours=24)
    assert i["score"]["value"] is None and next(c for c in i["checks"] if c["key"] == "alive")["state"] == "wait"
    stub(providers={"digitalocean": {}})
    a = connect(sa, provider="digitalocean", token="good_do_token_9999999999", name="DO again")
    box = next(x for x in requests.get(f"{API}/infra/items", headers=sa, params={"kind": "server"}).json()["items"] if x["name"] == "staging-box")
    before = next(x for x in requests.get(f"{API}/infra/connections", headers=sa).json()["accounts"] if x["id"] == box["account_id"])["last_ok_at"]
    r = requests.post(f"{API}/infra/items/{box['id']}/check", headers=sa)
    after = next(x for x in requests.get(f"{API}/infra/connections", headers=sa).json()["accounts"] if x["id"] == box["account_id"])["last_ok_at"]
    assert r.status_code == 200 and after > before and a["error"] == ""


def test_the_app_page_loads_no_outside_scripts():
    page = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "frontend", "public", "index.html"), encoding="utf-8").read()
    assert "<script" not in page                                                                                   # no trackers: these screens hold clients' data


# ───────────────────────── AI agents ─────────────────────────
def test_an_ai_agent_kept_to_hosting(sa):
    was = requests.get(f"{API}/ai-connections", headers=sa).json()
    requests.put(f"{API}/ai-connections/settings", headers=sa, json={"enabled": True})
    assert requests.post(f"{API}/ai-connections", headers=sa, json={"name": "x bot", "areas": ["nope"]}).status_code == 400
    c = requests.post(f"{API}/ai-connections", headers=sa, json={"name": f"T46 hosting bot {TAG}", "access": "write", "areas": ["infra"]}).json()
    try:
        assert c["connection"]["area_names"] == ["Domains & hosting"]
        h = {"Authorization": f"Bearer {c['key']}", "Content-Type": "application/json"}

        def rpc(method, **params):
            return requests.post(f"{API}/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).json()["result"]

        def tool(tool_name, **args):
            r = rpc("tools/call", name=tool_name, arguments=args)
            return r["isError"], json.loads(r["content"][0]["text"])

        assert "hosting_status" in [t["name"] for t in rpc("tools/list")["tools"]]
        assert tool("whoami")[1]["only_these_areas"] == ["Domains & hosting"] and [a["area"] for a in tool("app_map")[1]["areas"]] in (["infra"], ["infra", "me"])
        err, s = tool("hosting_status")
        assert not err and s["tracked"]["domain"] >= 3 and "attention" in s and s["servers"]
        err, one = tool("hosting_status", name=f"t46-open-{TAG}.in")
        assert not err and one["item"]["name"] == f"t46-open-{TAG}.in" and any("private files" in x["title"].lower() for x in one["to_fix"]) and "/infra/" in one["open_in_dotindot"]
        assert tool("hosting_status", name="no-such-thing")[0]
        assert requests.get(f"{API}/infra/items", headers=h).status_code == 200
        for m, p in (("GET", "/clients"), ("GET", "/finance/subscriptions"), ("GET", "/notifications"), ("GET", "/infra/connections"), ("POST", "/infra/accounts"), ("PUT", "/infra/settings"),
                     ("POST", "/infra/hooks"), ("POST", f"/infra/items/{one['item']['id']}/agent"), ("POST", f"/infra/items/{one['item']['id']}/beat")):
            r = requests.request(m, f"{API}{p}", headers=h, json={})
            assert r.status_code == 403, (m, p, r.status_code)
        err, r = tool("call_api", method="GET", path="/api/clients")
        assert err and "may only use Domains & hosting" in r["error"]
        aid = next(a["id"] for a in one["alerts"])
        err, r = tool("call_api", method="POST", path=f"/api/infra/alerts/{aid}", body={"action": "take"})
        assert not err and r["data"]["alert"]["ack_by_name"].endswith("(AI)")
        assert requests.delete(f"{API}/records/infra_items/{one['item']['id']}", headers=h).status_code == 403
        assert any(x["id"] == c["connection"]["id"] and x["only_here"] for x in requests.get(f"{API}/infra/connections", headers=sa).json()["agents"]["connections"])
    finally:
        requests.delete(f"{API}/ai-connections/{c['connection']['id']}", headers=sa)
        requests.put(f"{API}/ai-connections/settings", headers=sa, json={"enabled": was["enabled"]})


# ───────────────────────── the rules, on their own ─────────────────────────
def test_checks_never_reach_private_addresses(monkeypatch):
    import infra_checks as c
    monkeypatch.setattr(c, "RIG", False)
    assert [c.is_public(x) for x in ("8.8.8.8", "127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "100.64.0.1", "0.0.0.0", "224.0.0.1")] == [True] + [False] * 9

    async def run():
        loop = asyncio.get_running_loop()

        async def fake(host, port, **k):
            return [(2, 1, 6, "", (ip, port)) for ip in {"mixed.in": ("10.0.0.9", "93.184.216.34"), "inside.in": ("169.254.169.254",)}[host]]
        monkeypatch.setattr(loop, "getaddrinfo", fake)
        assert await c.resolve("mixed.in", 443) == ("93.184.216.34", 443)
        with pytest.raises(c.Blocked):
            await c.resolve("inside.in", 443)
        with pytest.raises(c.Blocked):
            await c.resolve("mixed.in", 22)
        res = await c.probe("https://inside.in/")
        assert res["ok"] is False and res["error"] == "The name points to a private address"
        assert await c.public_url("https://inside.in/hook") is False and await c.public_url("http://mixed.in/hook") is False
    asyncio.run(run())


def test_certificate_limits_follow_the_certificates_life():
    import infra_rules as r
    life = lambda n: {"from": "2027-01-01T00:00:00+00:00", "expires_at": (datetime(2027, 1, 1, tzinfo=timezone.utc) + timedelta(days=n)).isoformat()}     # noqa: E731
    assert [round(r.cert_limit(life(n)), 1) for n in (398, 90, 64, 45, 6)] == [21.0, 21.0, 16.0, 11.2, 1.5]


def test_whois_quiet_hours_and_support_dates():
    import infra_checks as c
    import infra_core as core
    w = c.parse_whois("Domain Name: X.CO.ZA\nRegistrar: Domains.co.za Pty\nRegistry Expiry Date: 2027-03-04T10:00:00Z\nName Server: NS1.X.COM\nDomain Status: clientTransferProhibited https://icann.org/epp#x\n")
    assert w["expires_at"].startswith("2027-03-04") and w["locked"] and w["ns"] == ["ns1.x.com"]
    assert c.parse_whois("No match for domain")["found"] is False
    s = {"quiet": True, "quiet_from": 21, "quiet_to": 8}
    at = lambda hh: datetime(2026, 12, 24, hh, 0, tzinfo=IST)                                                       # noqa: E731
    assert [core.quiet_now(s, at(x)) for x in (7, 8, 20, 21, 23)] == [True, False, False, True, True] and not core.quiet_now({**s, "quiet": False}, at(23))
    assert c.os_end("", "", "Ubuntu 24.04 with n8n") == "2029-04-30" and c.os_end("debian", "12.7") == "2028-06-30" and c.php_end("8.1.27") == "2025-12-31"
    assert [c.registrar_name(x) for x in ("GoDaddy.com, LLC", "HOSTINGER operations, UAB", "Acme Names Pvt. Ltd.")] == ["GoDaddy", "Hostinger", "Acme Names"]
