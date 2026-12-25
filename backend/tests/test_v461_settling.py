"""v4.6.1: what is left to pay stays right when documents are made from each other. An advance on a proforma counts on its invoice, a credit note comes
off its invoice, a quotation is open until its date, and money that comes in online lands on the document that counts."""
import hashlib
import hmac
import json
import os
import uuid
from datetime import date, timedelta

import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
API, STUB = f"{BASE_URL}/api", f"{BASE_URL}/stub"
TAG = uuid.uuid4().hex[:6]
SECRET, HOOK = f"rz-{TAG}", f"hook-{TAG}"


def day(n):
    return (date.today() + timedelta(days=n)).isoformat()


@pytest.fixture(scope="module")
def sa():
    r = requests.post(f"{API}/auth/login", json={"email": "admin@dotindot.in", "password": "Dotindot@2026"}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def book(sa):
    """Makes documents and clears them away."""
    class Book:
        made = []

        def new(self, kind, sent=True, total=10000, **kw):
            r = requests.post(f"{API}/billing/docs", headers=sa, json={"type": kind, "title": f"T461 {TAG}", "bill_to": {"name": "Asha", "company": f"T461 Co {TAG}", "country": "India", "state_code": "33"},
                                                                       "tax_mode": "none", "items": [{"description": "Work", "qty": 1, "unit_price": total}], **kw})
            assert r.status_code == 200, r.text
            self.made.append(r.json()["id"])
            if sent:
                self.set(r.json()["id"], "sent")
            return self.get(r.json()["id"])

        def get(self, did):
            r = requests.get(f"{API}/billing/docs/{did}", headers=sa)
            assert r.status_code == 200, r.text
            return r.json()

        def set(self, did, status, ok=True):
            r = requests.post(f"{API}/billing/docs/{did}/status", headers=sa, json={"status": status})
            assert (r.status_code == 200) is ok, r.text
            return r.json()

        def pay(self, did, amount, ok=True):
            r = requests.post(f"{API}/billing/docs/{did}/payments", headers=sa, json={"amount": amount, "method": "upi", "reference": f"T{TAG}"})
            assert (r.status_code == 200) is ok, r.text
            return r.json()

        def turn(self, did, to, ok=True):
            r = requests.post(f"{API}/billing/docs/{did}/convert", headers=sa, json={"to": to})
            assert (r.status_code == 200) is ok, r.text
            if ok:
                self.made.append(r.json()["id"])
            return r.json()

        def edit(self, d, **kw):
            body = {k: d.get(k) for k in ("type", "title", "bill_to", "currency", "tax_mode", "items", "date", "due_date", "valid_until")}
            r = requests.put(f"{API}/billing/docs/{d['id']}", headers=sa, json={**body, **kw})
            assert r.status_code == 200, r.text
            return r.json()
    b = Book()
    b.made = []
    yield b
    for did in reversed(b.made):
        requests.delete(f"{API}/records/billing_docs/{did}", headers=sa, params={"permanent": True})


@pytest.fixture(scope="module")
def client(sa):
    """What a client owes, apart from what other tests are doing at the same time."""
    cid = requests.post(f"{API}/clients", headers=sa, json={"name": f"T461 settle {TAG}", "industry": "other"}).json()["id"]
    yield cid
    requests.delete(f"{API}/records/clients/{cid}", headers=sa, params={"permanent": True})


def owes(sa, cid):
    r = requests.get(f"{API}/clients/{cid}", headers=sa).json()["revenue"]
    return r["billed"], r["paid"], r["outstanding"]


def test_an_advance_counts_on_the_invoice(sa, book, client):
    pi = book.new("proforma", client_id=client, currency="JPY", fx_rate=1)
    book.pay(pi["id"], 4000)
    inv = book.turn(pi["id"], "invoice")
    assert inv["status"] == "draft" and inv["paid"] == 4000 and inv["balance"] == 6000 and not inv["locked"]        # a draft can still be edited
    old = book.get(pi["id"])
    assert old["status"] == "converted" and old["payments"] == [] and any(f"moved to {inv['number']}" in h["event"] for h in old["history"])
    book.set(inv["id"], "sent")
    assert book.get(inv["id"])["status"] == "part_paid" and owes(sa, client) == (10000, 4000, 6000)
    assert requests.get(f"{API}/billing/summary", headers=sa).json()["by_currency"]["JPY"] == 6000
    # the proforma can't be paid any more, and its link shows the way
    assert "became " + inv["number"] in book.pay(pi["id"], 1000, ok=False)["detail"]
    token = pi["share_url_path"].split("/share/")[1]
    assert requests.get(f"{API}/share/billing/{token}/pay-options").json()["can_pay"] is False
    seen = requests.get(f"{API}/share/billing/{token}").json()["doc"]
    assert seen["became"]["number"] == inv["number"] and seen["became"]["path"].startswith("/share/")
    book.pay(inv["id"], 6000)
    assert book.get(inv["id"])["status"] == "paid" and owes(sa, client) == (10000, 10000, 0)


def test_deleting_the_invoice_opens_the_proforma_again(sa, book):
    pi = book.new("proforma")
    book.pay(pi["id"], 10000)
    assert book.get(pi["id"])["status"] == "paid"
    inv = book.turn(pi["id"], "invoice")
    assert requests.delete(f"{API}/records/billing_docs/{inv['id']}", headers=sa).status_code == 200
    back = book.get(pi["id"])
    assert back["status"] == "paid" and back["paid"] == 10000 and [p["amount"] for p in back["payments"]] == [10000]
    snap = next(x for x in requests.get(f"{API}/workspace/recycle-bin", headers=sa).json() if x["record_id"] == inv["id"])
    assert requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=sa).status_code == 200
    assert book.get(pi["id"])["status"] == "converted" and book.get(pi["id"])["payments"] == [] and book.get(inv["id"])["paid"] == 10000
    # a quotation whose invoice was cancelled can be invoiced again
    q = book.new("quotation")
    first = book.turn(q["id"], "invoice")
    assert "Already converted" in book.turn(q["id"], "invoice", ok=False)["detail"]
    book.set(first["id"], "cancelled")
    assert book.get(q["id"])["status"] == "sent" and book.turn(q["id"], "invoice")["status"] == "draft"


def test_a_credit_note_comes_off_the_invoice(sa, book, client):
    inv = book.new("invoice", due_date=day(-3), client_id=client)
    assert inv["status"] == "overdue" and owes(sa, client)[2] == 10000
    cn = book.turn(inv["id"], "credit_note")
    assert book.get(inv["id"])["balance"] == 10000                                   # a draft changes nothing
    book.edit(cn, items=[{"description": "Not delivered", "qty": 1, "unit_price": 2500}])
    book.set(cn["id"], "issued")
    now = book.get(inv["id"])
    assert now["credited"] == 2500 and now["balance"] == 7500 and now["status"] == "overdue" and now["locked"]
    assert owes(sa, client) == (7500, 0, 7500)
    assert "7,500.00" in book.pay(inv["id"], 8000, ok=False)["detail"]
    # no more can be credited than the invoice was for
    more = book.turn(inv["id"], "credit_note")
    assert "7,500.00 of it can still be credited" in book.set(more["id"], "issued", ok=False)["detail"]
    book.edit(more, items=[{"description": "The rest", "qty": 1, "unit_price": 7500}])
    book.set(more["id"], "issued")
    done = book.get(inv["id"])
    assert done["status"] == "credited" and done["balance"] == 0 and owes(sa, client) == (0, 0, 0)
    assert not any(x["id"] == inv["id"] for x in requests.get(f"{API}/reminders/today", headers=sa).json()["items"])       # nobody is reminded of it
    # withdrawn, deleted, restored
    book.set(more["id"], "cancelled")
    assert book.get(inv["id"])["status"] == "overdue" and book.get(inv["id"])["balance"] == 7500
    assert requests.delete(f"{API}/records/billing_docs/{cn['id']}", headers=sa).status_code == 200
    assert book.get(inv["id"])["balance"] == 10000
    snap = next(x for x in requests.get(f"{API}/workspace/recycle-bin", headers=sa).json() if x["record_id"] == cn["id"])
    assert requests.post(f"{API}/workspace/recycle-bin/{snap['id']}/restore", headers=sa).status_code == 200
    assert book.get(inv["id"])["balance"] == 7500
    pdf = requests.get(f"{API}/billing/docs/{inv['id']}/pdf", headers=sa)
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_a_paid_bill_that_is_credited_later_isnt_overdue(sa, book, client):
    """The client paid everything and gets something back: nobody owes us anything, however old the bill is."""
    inv = book.new("invoice", due_date=day(-9), client_id=client)
    book.pay(inv["id"], 10000)
    cn = book.turn(inv["id"], "credit_note")
    book.edit(cn, items=[{"description": "Not delivered", "qty": 1, "unit_price": 2500}])
    book.set(cn["id"], "issued")
    now = book.get(inv["id"])
    assert now["status"] == "paid" and now["balance"] == -2500 and now["days_overdue"] == 0 and owes(sa, client) == (7500, 10000, 0)
    book.new("invoice", due_date=day(5), client_id=client, total=4000)     # what we give back isn't taken off another bill by itself
    mail = f"back.{TAG}@example.com"
    assert requests.post(f"{API}/clients/{client}/portal-users", headers=sa, json={"name": "Asha", "email": mail, "password": "Client@2026"}).status_code == 200
    h = {"Authorization": f"Bearer {requests.post(f'{API}/portal/login', json={'email': mail, 'password': 'Client@2026'}).json()['access_token']}"}
    assert requests.get(f"{API}/portal/billing", headers=h).json()["outstanding"] == {"INR": 4000}


def test_a_quotation_is_open_until_its_date(sa, book):
    q = book.new("quotation", valid_until=day(5))
    token = q["share_url_path"].split("/share/")[1]
    book.edit(q, valid_until=day(-1), date=day(-20))
    # nobody has opened the Billing list, and still the client can't accept an offer that has lapsed
    r = requests.post(f"{API}/share/billing/{token}/accept", json={"name": "Asha Rao", "agree": True, "method": "typed", "signature": ""})
    assert r.status_code == 400, r.text
    assert requests.get(f"{API}/share/billing/{token}").json()["doc"]["status"] == "expired"
    assert "expired" in book.turn(q["id"], "invoice", ok=False)["detail"]
    assert "valid until" in book.set(q["id"], "sent", ok=False)["detail"]                   # say why, instead of sending something that is over
    book.edit(book.get(q["id"]), valid_until=day(9))
    assert book.get(q["id"])["status"] == "sent"


def test_filters_know_what_is_overdue_today(sa, book):
    """The status was only written down when somebody opened the whole list, so a filter could miss it."""
    inv = book.new("invoice", sent=False, due_date=day(-1))
    requests.post(f"{API}/billing/docs/{inv['id']}/status", headers=sa, json={"status": "sent"})
    ids = lambda status: {d["id"] for d in requests.get(f"{API}/billing/docs", headers=sa, params={"status": status}).json()}   # noqa: E731
    assert inv["id"] in ids("overdue") and inv["id"] not in ids("sent")
    book.edit(book.get(inv["id"]), due_date=day(4))
    assert inv["id"] in ids("sent") and inv["id"] not in ids("overdue")


def test_online_money_lands_where_it_counts(sa, book):
    on = {"enabled": True, "key_id": f"rzp_test_{TAG}abc123", "key_secret": SECRET, "webhook_secret": HOOK, "upi_on_share": True}
    if requests.put(f"{API}/payments/settings", headers=sa, json=on).status_code != 200 or requests.get(f"{STUB}/_inbox", params={"kind": "razorpay"}).status_code != 200:
        pytest.skip("no payment stand-in on this server")

    def paid(did, link, ref, rupees):
        raw = json.dumps({"event": "payment_link.paid", "payload": {"payment_link": {"entity": {"id": link, "status": "paid", "notes": {"doc_id": did}}},
                                                                    "payment": {"entity": {"id": ref, "amount": rupees * 100, "method": "upi"}}}}).encode()
        r = requests.post(f"{API}/payments/razorpay/webhook", data=raw, headers={"x-razorpay-signature": hmac.new(HOOK.encode(), raw, hashlib.sha256).hexdigest(), "content-type": "application/json"})
        assert r.status_code == 200, r.text
    try:
        pi = book.new("proforma")
        link = requests.post(f"{API}/billing/docs/{pi['id']}/payment-link", headers=sa).json()["id"]
        inv = book.turn(pi["id"], "invoice")
        assert requests.get(f"{STUB}/razorpay/v1/payment_links/{link}").json()["status"] == "cancelled"        # the old link can't be paid any more
        assert "became" in requests.post(f"{API}/billing/docs/{pi['id']}/payment-link", headers=sa).json()["detail"]
        paid(pi["id"], link, f"pay_{TAG}1", 10000)                                                             # it was paid that very moment
        assert book.get(pi["id"])["payments"] == [] and book.get(inv["id"])["paid"] == 10000
        paid(pi["id"], link, f"pay_{TAG}1", 10000)                                                             # told twice, counted once
        assert book.get(inv["id"])["paid"] == 10000

        # recorded by hand while a link was open: the link is closed, and if it was paid all the same, somebody is told
        two = book.new("invoice")
        link = requests.post(f"{API}/billing/docs/{two['id']}/payment-link", headers=sa).json()["id"]
        book.pay(two["id"], 10000)
        assert requests.get(f"{STUB}/razorpay/v1/payment_links/{link}").json()["status"] == "cancelled"
        for _ in range(2):
            paid(two["id"], link, f"pay_{TAG}2", 10000)
        d = book.get(two["id"])
        assert d["paid"] == 10000 and d["balance"] == 0 and sum("more than was due" in h["event"] for h in d["history"]) == 1
        assert sum(i["title"] == f"Paid more than was due: {two['number']}" for i in requests.get(f"{API}/notifications", headers=sa).json()["items"]) == 1
    finally:
        requests.put(f"{API}/payments/settings", headers=sa, json={"enabled": False, "key_id": "", "key_secret": "", "webhook_secret": "", "upi_on_share": True})
        requests.delete(f"{STUB}/_inbox", params={"kind": "razorpay"})          # other tests count what the stand-in got
