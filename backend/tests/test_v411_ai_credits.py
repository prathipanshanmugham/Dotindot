"""v4.11 Finance → API Credits: what is left on every LLM account, and what each client used."""
import asyncio
import time
from datetime import date, datetime, timedelta, timezone

import pytest
import requests

from own_server import MONGO, OwnServer

import llm_accounts as llm
import llm_usage as usage
from routes_api_credits import suggest

UTC = datetime.now(timezone.utc).date()
FX = 92.4


def day(ago: int) -> str:
    return (UTC - timedelta(days=ago)).isoformat()


# ====================================================================== the arithmetic
def test_one_name_for_a_model():
    for text in ("anthropic/claude-sonnet-5.6", "claude-sonnet-5-6-20261101", "models/claude-sonnet-5-6", "claude-sonnet-5-6", "anthropic/claude-sonnet-5.6:beta", "Claude-Sonnet-5.6-latest"):
        assert usage.norm(text) == "claude-sonnet-5-6", text
    assert usage.norm("openai/gpt-6-astra-2026-09-30") == "gpt-6-astra"
    assert usage.norm(None) == ""


def test_tokens_of_every_provider():
    t = usage.tokens_of("anthropic", {"usage": {"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 50, "output_tokens": 20}})
    assert (t["inp"], t["read"], t["write"], t["out"], t["cost"]) == (100, 900, 50, 20, None)
    t = usage.tokens_of("openai", {"usage": {"prompt_tokens": 1000, "completion_tokens": 30, "prompt_tokens_details": {"cached_tokens": 600}}})
    assert (t["inp"], t["read"], t["out"]) == (400, 600, 30)                       # the cached ones are part of the prompt's
    t = usage.tokens_of("google", {"usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 200, "candidatesTokenCount": 40, "thoughtsTokenCount": 60}})
    assert (t["inp"], t["read"], t["out"]) == (800, 200, 100)
    t = usage.tokens_of("openrouter", {"usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0012}})
    assert t["cost"] == 0.0012
    assert usage.tokens_of("custom", {"usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0012}})["cost"] is None
    for odd in ({}, {"usage": None}, {"usage": []}, {"usage": {"prompt_tokens": "x", "completion_tokens": True}}):
        t = usage.tokens_of("openai", odd)
        assert not any(t[k] for k in ("inp", "out", "read", "write"))


def test_prices_own_first_then_the_list():
    book = {"own": {"m-1": {"in": 1, "out": 2, "read": 0.5, "write": 1}}, "list": {"m-1": {"in": 9, "out": 9, "read": 9, "write": 9}, "m-2": {"in": 3, "out": 4, "read": 3, "write": 3}}}
    assert usage.price_of(book, "m-1")["from"] == "own" and usage.price_of(book, "vendor/m-2")["from"] == "list"
    assert usage.price_of(book, "claude-sonnet-5.6")["from"] == "built-in" and usage.price_of(book, "never-heard-of") is None
    assert usage.cost_of({"inp": 1_000_000, "out": 500_000, "read": 0, "write": 0}, usage.price_of(book, "m-1")) == pytest.approx(2.0)


def row(cost, tokens=100, **more):
    return {"cost": cost, "inp": tokens, "out": 0, "read": 0, "write": 0, **more}


def test_sharing_out_the_apps_own_key():
    a, b = row(1.0), row(3.0)

    def shares(*args):
        got, rest = llm.split(*args)
        return [round(x, 4) for _, x in got], round(rest, 4)
    assert shares(4.0, True, [a, b]) == ([1.0, 3.0], 0.0)
    assert shares(2.0, False, [a, b]) == ([1.0, 3.0], 0.0)                         # the provider's count is late: ours stands
    assert shares(2.0, True, [a, b]) == ([0.5, 1.5], 0.0)                          # the day is over: theirs counts
    assert shares(4.8, False, [a, b]) == ([1.2, 3.6], 0.0)                         # tax, rounding, another price list
    assert shares(10.0, True, [a, b]) == ([1.0, 3.0], 6.0)                         # the key works somewhere else, too
    assert shares(6.0, True, [row(0, 100, unpriced=1), row(0, 200, unpriced=1)]) == ([2.0, 4.0], 0.0)      # no price: by tokens
    assert shares(5.0, True, []) == ([], 5.0)


def test_rupees_and_paise_in_a_download():
    from export_engine import paise
    assert [paise(v) for v in (None, 0, 0.314, 58, 185000.4, 99.999, -3.5)] == ["", "₹0.00", "₹0.31", "₹58.00", "₹1,85,000.40", "₹100.00", "-₹3.50"]


def test_which_client_a_key_is_named_after():
    clients = [{"id": "1", "name": "Kaveri Controls"}, {"id": "2", "name": "Banyan Fashion Company"}, {"id": "3", "name": "Nilgiri Traders"}, {"id": "4", "name": "Nilgiri Estates"}, {"id": "5", "name": "RK Group"}]

    def of(name, group=""):
        return (suggest({"name": name, "group": group}, clients) or {}).get("client_id")
    assert of("kaveri-prod") == "1" and of("Key 1", "Banyan chatbot") == "2" and of("KaveriChat") == "1"
    assert of("nilgiri") is None and of("Nilgiri estates bot") == "4"
    assert of("company website") is None and of("default") is None and of("") is None and of("traders") is None


# ====================================================================== the app
pytestmark_server = pytest.mark.skipif(not MONGO, reason="needs TEST_MONGO_URL")
B = "/finance/api-credits"


@pytest.fixture(scope="module")
def srv():
    if not MONGO:
        pytest.skip("needs TEST_MONGO_URL")
    s = OwnServer("v411").start()
    s.person("fin", "finance")
    s.person("emp", "employee")
    s.db.clients.insert_many([{"id": i, "name": n, "company": n, "status": "active", "branch_id": "b-erode", "created_at": day(90)} for i, n in
                              (("c-kav", "Kaveri Controls"), ("c-ban", "Banyan Fashion Company"), ("c-kon", "Kongu Solar"), ("c-tmp", "Short Lived"))])
    s.boss = s.login("boss")
    yield s
    s.stop()


def call(s, method, path, h=None, ok=True, **kw):
    r = requests.request(method, s.api + path, headers=h or s.boss, timeout=90, **kw)
    if ok:
        assert r.status_code == 200, (method, path, r.status_code, r.text)
        return r.json()
    return r


def llms(s, **state):
    assert requests.post(f"{s.stub}/_llm", json=state, timeout=10).ok


def asked(s):
    return requests.get(f"{s.stub}/_llm", timeout=10).json()["asked"]


def account(s, aid):
    return next(a for a in call(s, "GET", f"{B}/accounts") if a["id"] == aid)


def read(s, aid):
    """Wait until the first reading is done."""
    for _ in range(200):
        a = account(s, aid)
        if not a["reading"] and (a["read_at"] or a["read_error"]):
            return a
        time.sleep(0.1)
    raise AssertionError("still reading")


def used(s, month=None):
    d = call(s, "GET", f"{B}/clients", params={"month": month} if month else {})
    return {**{c["client_id"]: c["inr"] for c in d["clients"]}, "own": d["own"]["inr"], "none": d["none"]["inr"], "total": d["total_inr"]}


def this_month(rows):
    m = day(0)[:7]
    return [r for r in rows if r["day"].startswith(m)]


OPENAI_COSTS = [
    *[{"day": day(n), "project": "p-1", "key": "k-kav", "item": "gpt-6-astra, input_tokens", "usd": 0.5} for n in range(0, 40)],
    *[{"day": day(n), "project": "p-1", "key": "k-kav", "item": "gpt-6-astra, output_tokens", "usd": 0.25} for n in range(0, 40)],
    *[{"day": day(n), "project": "p-2", "key": "k-ban", "item": "gpt-6-astra, input_tokens", "usd": 0.1} for n in range(0, 10)],
    {"day": day(1), "project": "p-2", "key": "k-old", "item": "gpt-6-astra, input_tokens", "usd": 0.07},
    {"day": day(1), "project": "p-1", "key": None, "item": "web search tool calls", "usd": 0.03},
]


@pytest.fixture(scope="module")
def openai(srv):
    llms(srv, openai={"projects": [{"id": "p-1", "name": "Client bots", "status": "active"}, {"id": "p-2", "name": "Banyan", "status": "active"}, {"id": "p-3", "name": "Quiet", "status": "archived"}],
                      "keys": {"p-1": [{"id": "k-kav", "name": "kaveri-prod", "redacted_value": "sk-proj-********SEN1"}], "p-2": [{"id": "k-ban", "name": "key 1", "redacted_value": "sk-proj-********UMB1"}]},
                      "costs": OPENAI_COSTS, "page": 9})
    r = call(srv, "POST", f"{B}/connect", json={"provider": "openai", "key": "  sk-admin-reader000000000001\n", "balance": 25})
    assert r["reading"] and r["connected"] and r["name"] == "OpenAI"
    return read(srv, r["id"])


def test_a_wrong_key_is_explained(srv):
    def why(provider, key):
        r = call(srv, "POST", f"{B}/connect", ok=False, json={"provider": provider, "key": key})
        assert r.status_code == 400, r.text
        assert not key.strip() or key.strip() not in r.text                       # the provider repeats it; we don't
        return r.json()["detail"]
    assert "admin key" in why("openai", "sk-proj-abcdefghijklmnop")               # an ordinary key: say which one is needed
    assert "doesn't accept" in why("openai", "sk-admin-wrongwrongwrong")
    assert "sk-ant-admin" in why("anthropic", "sk-ant-api03-abcdefghijkl")
    assert "management key" in why("openrouter", "sk-or-v1-ordinary00000000")
    assert "look like a key" in why("openai", "hello") and "look like a key" in why("openai", "")
    assert "can't be connected" in why("google", "AIzaSyabcdefghijklmnop")
    assert srv.db.api_accounts.count_documents({}) == 0 and srv.db.api_account_keys.count_documents({}) == 0


def test_openai_comes_in_day_by_day_and_key_by_key(srv, openai):
    assert openai["read_error"] == "" and openai["by_key"] and not openai["tells_balance"]
    month = sum(r["usd"] for r in this_month(OPENAI_COSTS))
    assert openai["used_mtd"] == pytest.approx(month) and openai["used_mtd_inr"] == pytest.approx(month * openai["fx_rate"], abs=0.02)
    first = (date.fromisoformat(day(0)).replace(day=1) - timedelta(days=1)).replace(day=1).isoformat()                # from the first of last month
    assert srv.db.api_reports.count_documents({"account_id": openai["id"], "day": {"$lt": first}}) == 0
    assert openai["used_last_month"] == pytest.approx(sum(r["usd"] for r in OPENAI_COSTS if first <= r["day"] < day(0)[:7]))
    d = call(srv, "GET", f"{B}/sources")
    keys = {k["name"]: k for k in d["rows"]}
    assert set(keys) == {"kaveri-prod", "key 1", "A deleted key", "Without a key"} and d["waiting"] == 4 and not d["lost"]
    assert keys["kaveri-prod"]["hint"] == "SEN1" and keys["key 1"]["group"] == "Banyan" and keys["A deleted key"]["gone"]
    assert keys["kaveri-prod"]["suggest"]["client_id"] == "c-kav" and keys["key 1"]["suggest"]["client_id"] == "c-ban"
    q = [a for a in asked(srv) if a["path"] == "openai/organization/costs"]
    assert ["group_by", "api_key_id"] in q[-1]["query"] and any(["page", "9"] in a["query"] for a in q)               # and page by page


def test_the_key_never_leaves_the_server(srv, openai):
    secret = "reader000000000001"
    for path in ("/accounts", f"/accounts/{openai['id']}", "/meta", "/sources", "/overview", "/clients", "/txns"):
        text = call(srv, "GET", B + path, ok=False).text
        assert secret not in text and "key_enc" not in text and "key_id" not in text, path
    assert openai["key_hint"] == "…0001"
    kept = srv.db.api_account_keys.find_one({"account_id": openai["id"]})
    assert secret not in str(kept) and llm.decrypt_secret(kept["key_enc"]) == "sk-admin-" + secret
    assert not list(srv.db.activity_logs.find({"details": {"$regex": secret}}))
    r = call(srv, "POST", f"{B}/connect", ok=False, json={"provider": "openai", "key": "sk-admin-reader000000000001"})
    assert r.status_code == 409 and "OpenAI" in r.json()["detail"]


def test_keys_are_given_to_clients_and_everything_adds_up(srv, openai):
    keys = {k["name"]: k for k in call(srv, "GET", f"{B}/sources")["rows"]}
    before = used(srv)
    assert before["none"] == pytest.approx(before["total"]) and before["total"] > 0
    call(srv, "PUT", f"{B}/sources/{keys['kaveri-prod']['id']}", json={"whose": "client", "client_id": "c-kav"})
    call(srv, "PUT", f"{B}/sources/{keys['key 1']['id']}", json={"whose": "client", "client_id": "c-ban"})
    call(srv, "PUT", f"{B}/sources/{keys['Without a key']['id']}", json={"whose": "own"})
    now = used(srv)
    fx = openai["fx_rate"]
    of = {k: sum(r["usd"] for r in this_month(OPENAI_COSTS) if r["key"] == k) * fx for k in ("k-kav", "k-ban", "k-old", None)}
    assert now["c-kav"] == pytest.approx(of["k-kav"], abs=0.02) and now["c-ban"] == pytest.approx(of["k-ban"], abs=0.02)
    assert now["own"] == pytest.approx(of[None], abs=0.02) and now["none"] == pytest.approx(of["k-old"], abs=0.02)
    assert now["total"] == pytest.approx(before["total"], abs=0.03) and now["total"] == pytest.approx(account(srv, openai["id"])["used_mtd_inr"], abs=0.03)
    last = (UTC.replace(day=1) - timedelta(days=1)).isoformat()[:7]
    assert used(srv, last)["c-kav"] == pytest.approx(sum(r["usd"] for r in OPENAI_COSTS if r["key"] == "k-kav" and r["day"].startswith(last)) * fx, abs=0.02)      # last month, too
    d = call(srv, "GET", f"{B}/clients/c-kav")
    assert d["name"] == "Kaveri Controls" and sum(x["inr"] for x in d["days"]) == pytest.approx(d["inr"], abs=0.5) and d["accounts"][0]["models"][0]["model"] == "gpt-6-astra"
    assert d["uses"][0]["what"] == "Client bots / kaveri-prod" and len(d["by_month"]) == 6 and d["by_month"][-1]["inr"] == d["inr"]
    # a wrong choice is changed, and nothing is left behind
    call(srv, "PUT", f"{B}/sources/{keys['key 1']['id']}", json={"whose": "client", "client_id": "c-kon"})
    again = used(srv)
    assert again.get("c-ban", 0) == 0 and again["c-kon"] == now["c-ban"] and again["total"] == pytest.approx(now["total"], abs=0.02)
    call(srv, "PUT", f"{B}/sources/{keys['key 1']['id']}", json={"whose": "client", "client_id": "c-ban"})
    for bad in ({"whose": "client"}, {"whose": "client", "client_id": "nobody"}, {"whose": "everyone"}, {}):
        assert call(srv, "PUT", f"{B}/sources/{keys['key 1']['id']}", ok=False, json=bad).status_code == 400, bad
    assert used(srv) == now


def test_the_balance_somebody_typed_goes_down_with_use(srv, openai):
    a = account(srv, openai["id"])
    assert a["balance"] == 25 and a["balance_from"] == "checked"                   # what was used before is in the 25 already
    llms(srv, openai={"costs": OPENAI_COSTS + [{"day": day(0), "project": "p-1", "key": "k-kav", "item": "gpt-6-astra, input_tokens", "usd": 1.4}]})
    a = call(srv, "POST", f"{B}/accounts/{a['id']}/sync")
    assert a["balance"] == pytest.approx(23.6) and a["balance_inr"] == pytest.approx(23.6 * a["fx_rate"], abs=0.02)
    call(srv, "POST", f"{B}/txns", json={"account_id": a["id"], "kind": "topup", "amount": 10})
    assert account(srv, a["id"])["balance"] == pytest.approx(33.6)
    call(srv, "POST", f"{B}/txns", json={"account_id": a["id"], "kind": "topup", "amount": 7, "date": day(20)})       # written down late: it was in the 25
    assert account(srv, a["id"])["balance"] == pytest.approx(33.6)
    assert call(srv, "POST", f"{B}/accounts/{a['id']}/balance", json={"amount": 31.25})["balance"] == 31.25
    assert call(srv, "POST", f"{B}/accounts/{a['id']}/balance", ok=False, json={"amount": -1}).status_code == 422
    one = call(srv, "GET", f"{B}/accounts/{a['id']}")
    assert len(one["series"]) == 30 and one["series"][-1]["balance"] == 31.25 and one["series"][0]["balance"] is None
    assert max(x["usage"] for x in one["series"][-2:]) > 0                         # the provider's day is UTC: until 5:30 in the morning here its use stands on yesterday
    assert {t["kind"] for t in one["typed"]} == {"topup", "balance"} and all(t["entered_by_name"] == "Boss" for t in one["typed"])
    typed, itself = (call(srv, "GET", f"{B}/txns", params={"account_id": a["id"], "by": by, "limit": 2000}) for by in ("people", "itself"))
    assert len(typed) == 4 and itself and all(t["auto"] and t["source"] == "report" for t in itself) and not any(t["auto"] for t in typed)
    llms(srv, openai={"costs": OPENAI_COSTS})
    call(srv, "POST", f"{B}/accounts/{a['id']}/sync")


def test_a_day_keeps_its_rupee_rate(srv, openai):
    llms(srv, rates={"INR": 100.0, "EUR": 0.86, "GBP": 0.74, "CNY": 7.05})
    before = used(srv)
    assert "100.0" in srv.run("import llm_accounts as l\nprint(await l.refresh_prices())")
    a = call(srv, "POST", f"{B}/accounts/{openai['id']}/sync")
    assert a["fx_rate"] == 100.0 and used(srv) == before                           # from tomorrow on
    llms(srv, rates={"INR": FX, "EUR": 0.86, "GBP": 0.74, "CNY": 7.05})
    srv.run("import llm_accounts as l\nawait l.refresh_prices()")
    # a rate somebody types counts for every line, until it is taken away again
    call(srv, "PUT", f"{B}/accounts/{openai['id']}", json={"fx_rate": 110})
    assert used(srv)["total"] == pytest.approx(before["total"] * 110 / openai["fx_rate"], rel=1e-3)
    srv.run("import llm_accounts as l\nawait l.refresh_prices()")
    assert account(srv, openai["id"])["fx_rate"] == 110
    call(srv, "PUT", f"{B}/accounts/{openai['id']}", json={"fx_rate": openai["fx_rate"]})
    call(srv, "PUT", f"{B}/accounts/{openai['id']}", json={"fx_rate": None})
    a = account(srv, openai["id"])
    assert a["fx_auto"] and a["fx_rate"] == FX


CLAUDE_COSTS = [*[{"day": day(n), "key": "apikey_1", "workspace": "ws-1", "model": "claude-sonnet-5-6", "usd": 0.4} for n in range(0, 35)],
                *[{"day": day(n), "key": "apikey_2", "workspace": None, "model": "claude-haiku-4-5-20251001", "usd": 0.02} for n in range(1, 5)]]


def test_claude_with_the_new_report_without_today_and_with_the_older_one(srv):
    llms(srv, anthropic={"costs": CLAUDE_COSTS, "workspaces": [{"id": "ws-1", "name": "Kongu Solar"}],
                         "keys": [{"id": "apikey_1", "name": "bot", "partial_key_hint": "sk-ant-api03-R2D...igAA", "status": "active", "scope": {"workspace_id": "ws-1"}},
                                  {"id": "apikey_2", "name": "scripts", "partial_key_hint": "sk-ant-api03-AbC...zzAA", "status": "archived"}]})
    a = read(srv, call(srv, "POST", f"{B}/connect", json={"provider": "anthropic", "key": "sk-ant-admin01-reader0000000001"})["id"])
    whole = sum(r["usd"] for r in this_month(CLAUDE_COSTS))
    assert a["name"] == "Claude" and a["read_error"] == "" and a["used_mtd"] == pytest.approx(whole) and a["balance"] is None and not a["low_balance"]
    keys = {k["name"]: k for k in call(srv, "GET", f"{B}/sources", params={"account_id": a["id"]})["rows"]}
    assert keys["bot"]["hint"] == "igAA" and keys["bot"]["group"] == "Kongu Solar" and keys["bot"]["suggest"]["client_id"] == "c-kon" and keys["scripts"]["gone"]
    assert all(x["beta"] for x in asked(srv) if "analytics/cost" in x["path"])
    # a report that doesn't take a day that isn't over
    llms(srv, anthropic={"today": False})
    assert call(srv, "POST", f"{B}/accounts/{a['id']}/sync")["used_mtd"] == pytest.approx(whole - (0.4 if day(0)[8:] != "01" else 0), abs=0.41)
    assert account(srv, a["id"])["read_error"] == ""
    # an organisation without the new report: workspaces instead of keys, and nothing twice
    llms(srv, anthropic={"today": True, "beta": False})
    srv.db.api_accounts.update_one({"id": a["id"]}, {"$unset": {"sync.ok_at": ""}})                                    # from the start again
    a = call(srv, "POST", f"{B}/accounts/{a['id']}/sync")
    assert a["used_mtd"] == pytest.approx(whole)
    rows = {k["name"]: k for k in call(srv, "GET", f"{B}/sources", params={"account_id": a["id"]})["rows"] if k["inr"]}
    assert set(rows) == {"Without a key"}
    llms(srv, anthropic={"beta": True})


def test_openrouter_says_what_is_left(srv):
    llms(srv, openrouter={"credits": 50, "used": 12.5, "keys": [
        {"hash": "h1", "name": "banyan bot", "label": "sk-or-v1-au7...890", "usage": 9, "usage_daily": 0.3, "usage_monthly": 5, "disabled": False},
        {"hash": "h2", "name": "never used", "label": "sk-or-v1-zz7...111", "usage": 0, "usage_daily": 0, "usage_monthly": 0, "disabled": False}],
        "activity": [{"date": f"{day(n)} 00:00:00", "hash": "h1", "model": "openai/gpt-6-astra", "usage": 0.2, "prompt_tokens": 1000, "completion_tokens": 100, "requests": 4} for n in range(1, 6)]
        + [{"date": f"{day(2)} 00:00:00", "hash": "gone", "model": "x/y", "usage": 0.5, "prompt_tokens": 1, "completion_tokens": 1, "requests": 1}]})
    a = read(srv, call(srv, "POST", f"{B}/connect", json={"provider": "openrouter", "key": "sk-or-v1-manager0000000000000001", "name": "Router"})["id"])
    assert a["balance"] == 37.5 and a["balance_from"] == "live" and a["tells_balance"] and a["name"] == "Router"
    lines = list(srv.db.api_credit_txns.find({"account_id": a["id"]}))
    assert sum(x["amount"] for x in lines) == pytest.approx(5 * 0.2 + 0.3 + 0.5) and not any(k["name"] == "never used" and k["inr"] for k in call(srv, "GET", f"{B}/sources")["rows"])
    assert any(k["name"] == "Other keys" for k in call(srv, "GET", f"{B}/sources", params={"account_id": a["id"]})["rows"])
    assert call(srv, "POST", f"{B}/accounts/{a['id']}/balance", ok=False, json={"amount": 5}).status_code == 400       # it says so itself
    # just after midnight yesterday isn't ready there: what we had stays
    y = srv.db.api_reports.find_one({"account_id": a["id"], "day": day(1)})
    llms(srv, openrouter={"used": 13, "activity": [x for x in requests.get(f"{srv.stub}/_llm").json()["openrouter"]["activity"] if not x["date"].startswith(day(1))]})
    b = call(srv, "POST", f"{B}/accounts/{a['id']}/sync")
    assert b["balance"] == 37 and srv.db.api_reports.find_one({"account_id": a["id"], "day": day(1)})["amount"] == y["amount"]
    assert call(srv, "GET", f"{B}/accounts/{a['id']}")["series"][-1]["balance"] == 37


def test_deepseek_and_elevenlabs_use_is_what_is_gone(srv):
    llms(srv, deepseek={"balance": "20.00"})
    a = read(srv, call(srv, "POST", f"{B}/connect", json={"provider": "deepseek", "key": "sk-deepseek000000000001"})["id"])
    assert a["balance"] == 20 and a["used_mtd"] == 0
    llms(srv, deepseek={"balance": "18.50"})
    a = call(srv, "POST", f"{B}/accounts/{a['id']}/sync")
    assert a["balance"] == 18.5 and a["used_mtd"] == pytest.approx(1.5)
    llms(srv, deepseek={"balance": "68.50"})                                       # a top-up isn't use
    a = call(srv, "POST", f"{B}/accounts/{a['id']}/sync")
    assert a["balance"] == 68.5 and a["used_mtd"] == pytest.approx(1.5)
    llms(srv, deepseek={"balance": "68.00"})
    call(srv, "PUT", f"{B}/accounts/{a['id']}/key", json={"key": "sk-deepseek000000000001"})
    for _ in range(50):
        a = account(srv, a["id"])
        if a["used_mtd"] == pytest.approx(2.0):
            break
        time.sleep(0.1)
    assert a["used_mtd"] == pytest.approx(2.0) and a["balance"] == 68               # what went before the new key counts, too
    one = call(srv, "GET", f"{B}/sources", params={"account_id": a["id"]})["rows"]
    assert len(one) == 1 and one[0]["name"] == "Everything on this account" and not one[0]["app"]
    # credits that come new every month
    renew = int(datetime.combine(UTC + timedelta(days=3), datetime.min.time(), timezone.utc).timestamp())
    llms(srv, elevenlabs={"used": 20000, "limit": 100000, "resets": renew})
    e = read(srv, call(srv, "POST", f"{B}/connect", json={"provider": "elevenlabs", "key": "sk_elevenlabs00000000001", "plan_price": 2000})["id"])
    assert e["balance"] == 80000 and e["currency"] == "credits" and e["plan_credits"] == 100000 and e["fx_rate"] == pytest.approx(0.02) and e["balance_inr"] == 1600
    llms(srv, elevenlabs={"used": 45000})
    e = call(srv, "POST", f"{B}/accounts/{e['id']}/sync")
    assert e["used_mtd"] == 25000 and e["used_mtd_inr"] == pytest.approx(500) and e["renews_on"] == (UTC + timedelta(days=3)).isoformat()
    assert not e["low_balance"]                                                    # they last longer than the month
    llms(srv, elevenlabs={"used": 1000})                                           # the new month
    e = call(srv, "POST", f"{B}/accounts/{e['id']}/sync")
    assert e["balance"] == 99000 and e["used_mtd"] == 25000
    assert call(srv, "PUT", f"{B}/accounts/{e['id']}/plan", json={"price": 4000})["used_mtd_inr"] == pytest.approx(1000)
    assert call(srv, "PUT", f"{B}/accounts/{a['id']}/plan", ok=False, json={"price": 4000}).status_code == 400
    bad = call(srv, "POST", f"{B}/connect", ok=False, json={"provider": "elevenlabs", "key": "xi_wrong_key_wrong"})
    assert bad.status_code == 400 and "permission to read the user" in bad.json()["detail"]


# ---------------------------------------------------------------------- the app's own AI
def app_works_with(s, provider, hint, base, model):
    s.db.settings.update_one({"id": "ai"}, {"$set": {"id": "ai", "default_provider": provider, f"providers.{provider}": {
        "key_enc": llm_encrypt("sk-" + "x" * 20 + hint), "key_hint": "…" + hint, "model": model, "base_url": base}}}, upsert=True)


def llm_encrypt(text):
    from auth import encrypt_secret
    return encrypt_secret(text)


def note(s, provider, model, tokens, purpose, client, key, ago=0, base=""):
    """An answer the app got `ago` days before today."""
    answer = {"usage": {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}} if provider != "google" else {"usageMetadata": {"promptTokenCount": tokens[0], "candidatesTokenCount": tokens[1]}}
    s.run(f"import llm_usage as u\nu.utc_day = lambda: {day(ago)!r}\nawait u.note({provider!r}, {model!r}, {answer!r}, ({purpose!r}, {client!r}), {key!r}, {base!r})")


def test_the_apps_key_is_shared_out_to_its_clients(srv, openai):
    base = used(srv)
    was = account(srv, openai["id"])["used_mtd"]
    # the app's own key turns up at OpenAI as one key; a million tokens in and 100,000 out cost 1.25 + 1.00 dollars
    llms(srv, openai={"keys": {"p-1": [{"id": "k-kav", "name": "kaveri-prod", "redacted_value": "sk-proj-********SEN1"}, {"id": "k-app", "name": "ops app", "redacted_value": "sk-proj-********OPS9"}],
                               "p-2": [{"id": "k-ban", "name": "key 1", "redacted_value": "sk-proj-********UMB1"}]}})
    app_works_with(srv, "openai", "OPS9", f"{srv.stub}/ai", "gpt-6-astra")
    call(srv, "POST", f"{B}/accounts/{openai['id']}/sync")
    note(srv, "openai", "gpt-6-astra", (1_000_000, 100_000), "client_login", "c-kon", "OPS9")
    note(srv, "openai", "gpt-6-astra", (1_000_000, 100_000), "whatsapp", "c-ban", "OPS9")
    note(srv, "openai", "gpt-6-astra", (1_000_000, 100_000), "website", None, "OPS9")
    now, fx = used(srv), account(srv, openai["id"])["fx_rate"]
    key = next(k for k in call(srv, "GET", f"{B}/sources")["rows"] if k["name"] == "ops app")
    assert key["app"] and key["whose"] == "own" and key["given"]                   # nobody has to give it to anyone
    line = srv.db.api_credit_txns.find_one({"account_id": openai["id"], "client_id": "c-kon", "purpose": "client_login"})
    assert line["amount"] == pytest.approx(2.25) and line["source"] == "app"
    for who in ("c-kon", "c-ban", "own"):
        assert now[who] - base.get(who, 0) == pytest.approx(2.25 * line["fx"], abs=0.02), who
    assert account(srv, openai["id"])["used_mtd"] == pytest.approx(was + 6.75)
    # hours later OpenAI reports the same key: nothing is counted twice, and its figure counts
    costs = OPENAI_COSTS + [{"day": day(0), "project": "p-1", "key": "k-app", "item": "gpt-6-astra, input_tokens", "usd": 7.2}]
    llms(srv, openai={"costs": costs})
    a = call(srv, "POST", f"{B}/accounts/{openai['id']}/sync")
    assert a["used_mtd"] == pytest.approx(was + 7.2)
    assert used(srv)["c-kon"] - base.get("c-kon", 0) == pytest.approx(2.4 * line["fx"], abs=0.02)
    # and what the key did elsewhere is ours, not a client's
    costs[-1] = {**costs[-1], "usd": 20}
    llms(srv, openai={"costs": costs})
    a = call(srv, "POST", f"{B}/accounts/{openai['id']}/sync")
    now = used(srv)
    assert a["used_mtd"] == pytest.approx(was + 20) and now["c-kon"] - base.get("c-kon", 0) == pytest.approx(2.25 * line["fx"], abs=0.02)
    assert now["own"] - base["own"] == pytest.approx((20 - 4.5) * line["fx"], abs=0.05) and now["total"] == pytest.approx(a["used_mtd_inr"] + sum(x["used_mtd_inr"] for x in call(srv, "GET", f"{B}/accounts") if x["id"] != a["id"]), abs=0.1)
    d = call(srv, "GET", f"{B}/clients/c-kon")
    assert any(u["what"] == "Assistant in the client login" and u["by_app"] for u in d["uses"])
    assert fx == FX


def test_a_key_the_app_uses_from_another_account(srv, openai):
    """The app works with a key that isn't in the connected account: that is said, and one tap puts it right."""
    was = account(srv, openai["id"])["used_mtd"]
    note(srv, "openai", "gpt-6-astra", (2_000_000, 0), "client_login", "c-kon", "ELSE", ago=2)
    assert account(srv, openai["id"])["used_mtd"] == pytest.approx(was) and account(srv, openai["id"])["lost"]         # it may be in there already: not counted twice
    assert call(srv, "GET", f"{B}/sources")["lost"] == [{"id": openai["id"], "name": "OpenAI", "ends_in": ["OPS9"]}]
    call(srv, "POST", f"{B}/accounts/{openai['id']}/not-ours")
    rows = [a for a in call(srv, "GET", f"{B}/accounts") if a["provider"] == "openai"]
    other = next(a for a in rows if a["id"] != openai["id"])
    assert len(rows) == 2 and not other["connected"] and not account(srv, openai["id"])["lost"]
    # everything the app did is counted there now, by its own count, and the connected account still has all it reported
    assert srv.db.api_credit_txns.find_one({"account_id": other["id"], "client_id": "c-kon", "date": day(2)})["amount"] == pytest.approx(2.5)
    assert account(srv, openai["id"])["used_mtd"] == pytest.approx(was)
    # back: a key is marked as the app's
    srv.db.api_accounts.update_one({"id": openai["id"]}, {"$set": {"not_ours": False}})
    call(srv, "POST", f"{B}/accounts/{openai['id']}/sync")
    srv.db.api_accounts.delete_one({"id": other["id"]})
    srv.db.api_credit_txns.delete_many({"account_id": other["id"]})
    srv.db.ai_usage_days.delete_many({"key": "ELSE"})


def test_gemini_is_counted_by_the_app_alone(srv):
    note(srv, "google", "gemini-3.5-flash", (1_000_000, 100_000), "translation", "c-kav", "GEM1")
    note(srv, "google", "gemini-9-unknown", (1_000_000, 100_000), "receipts", None, "GEM1")
    a = next(a for a in call(srv, "GET", f"{B}/accounts") if a["provider"] == "google")
    assert a["name"] == "Google Gemini" and a["used_mtd"] == pytest.approx(0.55) and a["balance"] is None and not a["can_connect"]
    d = call(srv, "GET", f"{B}/clients")
    assert d["unpriced"] == ["gemini-9-unknown"]
    p = {m["model"]: m for m in call(srv, "GET", f"{B}/prices")["models"]}
    assert p["gemini-9-unknown"]["input"] is None and p["gemini-9-unknown"]["waiting"] == 1 and p["gemini-3-5-flash"]["from"] == "list"
    call(srv, "PUT", f"{B}/prices", json={"model": "Gemini 9 Unknown", "input": 1, "output": 10})
    assert account(srv, a["id"])["used_mtd"] == pytest.approx(2.55) and call(srv, "GET", f"{B}/clients")["unpriced"] == []
    call(srv, "PUT", f"{B}/prices", json={"model": "gemini-3.5-flash", "input": 0.6, "output": 5})                    # a better price counts from the 1st of the month
    assert account(srv, a["id"])["used_mtd"] == pytest.approx(3.1)
    call(srv, "DELETE", f"{B}/prices/gemini-3.5-flash")
    assert account(srv, a["id"])["used_mtd"] == pytest.approx(2.55)
    assert call(srv, "DELETE", f"{B}/prices/gemini-3.5-flash", ok=False).status_code == 404
    assert call(srv, "PUT", f"{B}/prices", ok=False, json={"model": "$where", "input": 1, "output": 1}).status_code == 400
    # the balance from AI Studio, and what is used after it
    assert call(srv, "POST", f"{B}/accounts/{a['id']}/balance", json={"amount": 10})["balance"] == 10
    note(srv, "google", "gemini-3.5-flash", (1_000_000, 100_000), "client_login", "c-kav", "GEM1")
    assert account(srv, a["id"])["balance"] == pytest.approx(9.45)


def test_an_answer_is_counted_where_it_is_given(srv):
    """The whole way: a visitor asks Dot on the website, the AI answers with its tokens, and the cost is ours."""
    app_works_with(srv, "custom", "CUS7", f"{srv.stub}/ai", "deepseek/deepseek-v4")
    srv.tell(script=[{"match": "what do you do", "reply": "We build websites.", "usage": {"prompt_tokens": 1200, "completion_tokens": 80}}])
    r = requests.post(f"{srv.api}/chat", json={"session_id": "v411-visitor-1", "message": "what do you do"}, timeout=60)
    assert r.status_code == 200, r.text
    got = srv.db.ai_usage_days.find_one({"provider": "custom"})
    assert got and got["purpose"] == "website" and got["client_id"] is None and got["inp"] >= 1200 and got["key"] == "CUS7" and got["calls"] >= 1
    a = next(a for a in call(srv, "GET", f"{B}/accounts") if a["name"] == "127.0.0.1")
    assert a["provider"] == "other"
    srv.db.settings.update_one({"id": "ai"}, {"$set": {"default_provider": ""}, "$unset": {"providers.custom": ""}})


# ---------------------------------------------------------------------- limits, alerts, people
def test_a_client_near_its_limit_is_said_once(srv):
    spent = used(srv)["c-kav"]
    call(srv, "PUT", f"{B}/clients/c-kav/limit", json={"monthly_limit": round(spent / 0.9, 2)})
    c = next(c for c in call(srv, "GET", f"{B}/clients")["clients"] if c["client_id"] == "c-kav")
    assert c["limit_state"] == "near" and c["limit_pct"] == 90
    bell = call(srv, "GET", "/notifications")["items"]
    assert any(n["kind"] == "api_credit" and "Kaveri Controls is close to its AI limit" == n["title"] and n["link"].endswith("client=c-kav") for n in bell)
    srv.run("import routes_api_credits as r\nawait r.tell()")
    assert srv.run("import routes_api_credits as r\nprint(await r.tell())") == "0"
    call(srv, "PUT", f"{B}/clients/c-kav/limit", json={"monthly_limit": round(spent / 2, 2)})
    assert int(srv.run("import routes_api_credits as r\nprint(await r.tell())")) >= 1                                 # over it is something else than near it
    call(srv, "PUT", f"{B}/clients/c-kav/limit", json={"monthly_limit": 0})
    assert not any("AI limit" in n["title"] for n in call(srv, "GET", "/notifications")["items"])
    assert call(srv, "PUT", f"{B}/clients/nobody/limit", ok=False, json={"monthly_limit": 5}).status_code == 404


def test_low_credit_and_a_connection_that_stopped(srv, openai):
    call(srv, "POST", f"{B}/accounts/{openai['id']}/balance", json={"amount": 2})
    a = account(srv, openai["id"])
    assert a["low_balance"] and a["runway_days"] < 7
    title = [n["title"] for n in call(srv, "GET", "/notifications")["items"] if n["kind"] == "api_credit"]
    assert "Low API credit: OpenAI" in title
    call(srv, "POST", f"{B}/accounts/{openai['id']}/balance", json={"amount": 500})
    assert not account(srv, openai["id"])["low_balance"]
    llms(srv, fail={"openai/": [401, {"error": {"message": "Incorrect API key provided: sk-admin-reader000000000001"}}]})
    r = call(srv, "POST", f"{B}/accounts/{openai['id']}/sync", ok=False)
    assert r.status_code == 502 and "doesn't accept this key" in r.json()["detail"] and "reader0" not in r.text
    a = account(srv, openai["id"])
    assert a["read_error"] and a["used_mtd"] > 0                                   # what was read stays
    assert not any("can't be read" in n["title"] for n in call(srv, "GET", "/notifications")["items"])               # not after one hiccup
    srv.db.api_accounts.update_one({"id": openai["id"]}, {"$set": {"sync.ok_at": (datetime.now(timezone.utc) - timedelta(hours=13)).isoformat()}})
    assert any("OpenAI can't be read any more" == n["title"] for n in call(srv, "GET", "/notifications")["items"])
    llms(srv, fail={"openai/": [500, {"error": {"message": "The server had an error"}}]})
    assert "error (500" in call(srv, "POST", f"{B}/accounts/{openai['id']}/sync", ok=False).json()["detail"]
    llms(srv, fail={})
    assert call(srv, "POST", f"{B}/accounts/{openai['id']}/sync")["read_error"] == ""


def test_the_hourly_job_reads_what_is_due(srv, openai):
    old = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    srv.db.api_accounts.update_many({"connected": True}, {"$set": {"sync.ok_at": datetime.now(timezone.utc).isoformat()}})
    srv.db.api_accounts.update_one({"id": openai["id"]}, {"$set": {"sync.ok_at": old}})
    assert srv.run("import llm_accounts as l\nprint(await l.hourly())") == "{'read': 1, 'failed': 0}"
    assert srv.db.api_accounts.find_one({"id": openai["id"]})["sync"]["ok_at"] > old
    assert srv.run("import llm_accounts as l\nprint(await l.hourly())") == "{'read': 0, 'failed': 0}"


def test_prices_that_could_not_be_read_are_tried_again(srv):
    def doc():
        return srv.db.settings.find_one({"id": "ai_prices"})
    job, ago = "import llm_accounts as l\nawait l.today_s_prices()", lambda h: (datetime.now(timezone.utc) - timedelta(hours=h)).isoformat()
    assert doc()["list"]["claude-sonnet-5-6"]["out"] == 10 and doc()["fx"]["AED"] == round(FX / 3.6725, 2)       # there since the app started
    srv.db.settings.update_one({"id": "ai_prices"}, {"$set": {"at": ago(30), "fx_at": ago(30), "tried_at": ago(30)}})
    llms(srv, fail={"openrouter/models": [500, {}], "rates/": [500, {}]})
    srv.run(job)
    d = doc()
    assert d["error"] and d["list"] and d["fx"]["USD"] == FX and d["tried_at"] > ago(1)                          # yesterday's are good enough
    llms(srv, fail={})
    srv.run(job)
    assert doc()["at"] < ago(20)                                                   # not every minute
    srv.db.settings.update_one({"id": "ai_prices"}, {"$set": {"tried_at": ago(1)}})
    srv.run(job)
    assert doc()["at"] > ago(1) and doc()["error"] == ""


def test_who_may_what(srv, openai):
    fin, emp = srv.login("fin"), srv.login("emp")
    for path in ("/accounts", "/clients", "/clients/c-kav", "/sources", "/prices", "/overview", "/meta"):
        assert call(srv, "GET", B + path, h=emp, ok=False).status_code == 403, path
        assert call(srv, "GET", B + path, h=fin, ok=False).status_code == 200, path
    assert not call(srv, "GET", f"{B}/meta", h=fin)["can_connect"] and call(srv, "GET", f"{B}/meta")["can_connect"]
    r = call(srv, "POST", f"{B}/connect", h=fin, ok=False, json={"provider": "deepseek", "key": "sk-whatever0000000"})
    assert r.status_code == 403 and "AI settings" in r.json()["detail"]
    assert call(srv, "DELETE", f"{B}/accounts/{openai['id']}/key", h=fin, ok=False).status_code == 403
    # an AI that is connected can read all of it, but not touch the keys
    call(srv, "PUT", "/ai-connections/settings", json={"enabled": True})
    made = call(srv, "POST", "/ai-connections", json={"name": "T411", "access": "full"})
    ai = {"Authorization": f"Bearer {made['key']}", "Content-Type": "application/json"}
    assert call(srv, "GET", f"{B}/clients", h=ai)["total_inr"] > 0 and call(srv, "GET", f"{B}/accounts", h=ai)
    assert not call(srv, "GET", f"{B}/meta", h=ai)["can_connect"]
    for method, path, body in (("POST", "/connect", {"provider": "openai", "key": "sk-admin-reader000000000001"}), ("PUT", f"/accounts/{openai['id']}/key", {"key": "sk-admin-reader000000000001"}), ("DELETE", f"/accounts/{openai['id']}/key", None)):
        r = call(srv, method, B + path, h=ai, ok=False, json=body)
        assert r.status_code == 403 and "for people" in r.text, path
    assert call(srv, "PUT", f"{B}/clients/c-ban/limit", h=ai, json={"monthly_limit": 5000})["monthly_limit"] == 5000   # the rest is open to it
    call(srv, "PUT", f"{B}/clients/c-ban/limit", json={"monthly_limit": 0})


def test_reports_exports_and_odd_months(srv):
    d = call(srv, "GET", f"{B}/clients")
    assert d["months"][0] == datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%Y-%m") and len(d["months"]) >= 2
    for bad in ("2026-13", "december", "2026-1"):
        assert call(srv, "GET", f"{B}/clients", ok=False, params={"month": bad}).status_code == 400, bad
    assert used(srv, "2024-02")["total"] == 0
    assert call(srv, "GET", f"{B}/clients/nobody", ok=False).status_code == 404
    for who in ("own", "none"):
        x = call(srv, "GET", f"{B}/clients/{who}")
        assert x["inr"] == pytest.approx(d[who]["inr"], abs=0.05), who
    for dataset in ("ai-clients", "api-credits"):
        for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            r = requests.get(f"{srv.api}/exports/{dataset}", headers=srv.boss, params={"format": fmt, "month": d["month"]} if dataset == "ai-clients" else {"format": fmt}, timeout=60)
            assert r.status_code == 200 and r.content.startswith(magic), (dataset, fmt)
    start = d["month"] + "-01"
    r = call(srv, "GET", "/reports/template/ai-costs", params={"date_from": start, "date_to": day(-1)})
    who = {x["client"]: x["usage"] for s in r["sections"] if s["title"] == "By client" for x in s["rows"]}
    assert who["Our own use"] == pytest.approx(d["own"]["inr"], abs=1) and who["Kaveri Controls"] == pytest.approx(next(c["inr"] for c in d["clients"] if c["client_id"] == "c-kav"), abs=1)
    r = call(srv, "GET", "/reports/template/client-profitability", params={"date_from": start, "date_to": day(-1)})
    assert str(who["Kaveri Controls"]) in str(r["sections"])                     # and it is taken off what the client brings in


def test_an_account_and_a_client_that_go(srv):
    note(srv, "google", "gemini-3.5-flash", (1_000_000, 0), "whatsapp", "c-tmp", "GEM1")
    was = used(srv)
    assert was["c-tmp"] > 0
    call(srv, "PUT", f"{B}/clients/c-tmp/limit", json={"monthly_limit": 100})
    call(srv, "DELETE", "/records/clients/c-tmp")
    now = used(srv)
    assert "c-tmp" not in now and now["total"] == pytest.approx(was["total"], abs=0.02) and now["none"] == pytest.approx(was["none"] + was["c-tmp"], abs=0.02)
    assert srv.db.ai_client_limits.count_documents({"client_id": "c-tmp"}) == 0
    a = next(a for a in call(srv, "GET", f"{B}/accounts") if a["name"] == "Router")
    call(srv, "DELETE", f"/records/api_accounts/{a['id']}")
    assert all(x.get("id") for coll in ("api_account_keys", "api_balance_days", "ai_client_limits") for x in srv.db[coll].find())            # the recycle bin goes by id
    for coll in ("api_account_keys", "api_sources", "api_reports", "api_balance_days", "api_credit_txns"):
        assert srv.db[coll].count_documents({"account_id": a["id"]}) == 0, coll


def test_disconnecting_keeps_what_was_read(srv, openai):
    a = account(srv, openai["id"])
    call(srv, "DELETE", f"{B}/accounts/{a['id']}/key")
    b = account(srv, a["id"])
    assert not b["connected"] and b["used_mtd"] == a["used_mtd"] and b["balance"] == a["balance"] and srv.db.api_account_keys.count_documents({"account_id": a["id"]}) == 0
    assert call(srv, "POST", f"{B}/accounts/{a['id']}/sync", ok=False).status_code == 400
    e = next(x for x in call(srv, "GET", f"{B}/accounts") if x["provider"] == "deepseek")
    call(srv, "DELETE", f"{B}/accounts/{e['id']}/key")
    assert account(srv, e["id"])["balance"] == e["balance"] and account(srv, e["id"])["balance_from"] == "checked"     # from here on by hand
    # and the same account takes a key again
    r = call(srv, "POST", f"{B}/connect", json={"provider": "openai", "key": "sk-admin-reader000000000001", "account_id": a["id"]})
    assert r["id"] == a["id"] and read(srv, a["id"])["used_mtd"] == pytest.approx(a["used_mtd"])
    # disconnected while the provider was still answering: nothing is written any more, and it isn't "being read" for ever
    lines = srv.db.api_reports.count_documents({"account_id": a["id"]})
    said = srv.run(f"""import llm_accounts as l
real = l.READ['openai']
async def slow(*args):
    rep = await real(*args)
    await l.db.api_account_keys.delete_one({{'account_id': {a['id']!r}}})
    rep.rows.clear()
    return rep
l.READ['openai'] = slow
print(await l.sync({a['id']!r}))""")
    assert "isn't connected any more" in said and srv.db.api_reports.count_documents({"account_id": a["id"]}) == lines and not account(srv, a["id"])["reading"]


def test_two_answers_in_the_same_moment(srv):
    srv.run("import llm_usage as u\nx = {'usage': {'prompt_tokens': 10, 'completion_tokens': 1}}\nawait asyncio.gather(*(u.note('openai', 'race-model', x, ('test', None), 'RACE') for _ in range(40)))")
    rows = list(srv.db.ai_usage_days.find({"model": "race-model"}))
    assert len(rows) == 1 and rows[0]["calls"] == 40 and rows[0]["inp"] == 400
    srv.db.ai_usage_days.delete_many({"model": "race-model"})


def test_counting_never_gets_in_the_way():
    async def go():
        class Broken:
            def __getattr__(self, name):
                raise RuntimeError("the database is gone")
        real, usage.db = usage.db, Broken()
        try:
            await usage.note("openai", "m", {"usage": {"prompt_tokens": 5, "completion_tokens": 5}}, ("test", None))
            await usage.note("openai", "m", "not an answer", None)
        finally:
            usage.db = real
    asyncio.run(go())
