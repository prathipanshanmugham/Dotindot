"""What is left to pay on an invoice or proforma, the status that follows from it, and what happens when documents are made from each other:
an advance paid on a proforma counts on the invoice made from it, and an issued credit note takes its amount off its invoice."""
from datetime import datetime, timezone
from typing import Optional

from clock import ist_today
from database import db


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def r2(x) -> float:
    return float(round(float(x or 0) + 1e-9, 2))


def received(d: dict) -> float:
    return r2(sum(p["amount"] for p in d.get("payments") or []))


def left_to_pay(d: dict) -> float:
    return r2(d["total"] - received(d) - (d.get("credited") or 0))


def status_of(d: dict) -> str:
    """The status that follows from the payments, credit notes and dates. What people set by hand (draft, accepted, cancelled…) stays."""
    kind, now, today = d["type"], d.get("status") or "draft", ist_today().isoformat()
    if kind == "quotation" and now in ("sent", "expired") and d.get("valid_until"):
        return "expired" if d["valid_until"] < today else "sent"
    if kind == "proforma" and now == "sent" and d["total"] > 0 and left_to_pay(d) <= 0.005:
        return "paid"
    if kind != "invoice" or now in ("draft", "cancelled"):
        return now
    if left_to_pay(d) <= 0.005:
        return "credited" if not d.get("payments") and d.get("credited") else "paid"
    if received(d) > 0:
        return "part_paid"
    return "overdue" if d.get("due_date") and d["due_date"] < today else "sent"


async def keep_status(d: dict) -> dict:
    """Give a document the status that follows, and write it down unless somebody changed it meanwhile."""
    s = status_of(d)
    if s != d.get("status"):
        await db.billing_docs.update_one({"id": d["id"], "status": d.get("status")}, {"$set": {"status": s}})
        d["status"] = s
    return d


async def refresh_statuses():
    """A date that passes (or is moved) changes the status by itself: invoices become overdue, quotations expire. Written down before lists and totals
    are read, and just after midnight, so everything that goes by the status is right."""
    today = ist_today().isoformat()
    for kind, field, over in (("invoice", "due_date", "overdue"), ("quotation", "valid_until", "expired")):
        mine = {"type": kind, "payments.0": {"$exists": False}, "total": {"$gt": 0}}
        await db.billing_docs.update_many({**mine, "status": "sent", field: {"$gt": "", "$lt": today}}, {"$set": {"status": over}})
        await db.billing_docs.update_many({**mine, "status": over, field: {"$gte": today}}, {"$set": {"status": "sent"}})


async def settle(did: str) -> dict:
    """The document as it stands after a payment came or went."""
    d = await db.billing_docs.find_one({"id": did}, {"_id": 0})
    if d["type"] == "proforma" and d["status"] == "paid" and left_to_pay(d) > 0.005:
        d["status"] = "sent"
        await db.billing_docs.update_one({"id": did}, {"$set": {"status": "sent"}})
    return await keep_status(d)


# ───────────────────────────── credit notes ─────────────────────────────
async def credited_on(invoice_id: str, but: str = "") -> float:
    """What the issued credit notes of this invoice add up to (but: leave this one out)."""
    notes = await db.billing_docs.find({"source_id": invoice_id, "type": "credit_note", "status": "issued", "id": {"$ne": but}}, {"_id": 0, "total": 1}).to_list(500)
    return r2(sum(n["total"] for n in notes))


async def credit(invoice_id: Optional[str]) -> None:
    """Take an invoice's issued credit notes off what is left to pay on it."""
    d = await db.billing_docs.find_one({"id": invoice_id, "type": "invoice"}, {"_id": 0}) if invoice_id else None
    if not d:
        return
    off = await credited_on(invoice_id)
    if off != r2(d.get("credited")):
        await db.billing_docs.update_one({"id": invoice_id}, {"$set": {"credited": off}})
        d["credited"] = off
        from routes_payments import close_link
        await close_link(d)
    if d["status"] == "credited" and left_to_pay(d) > 0.005:     # the credit note was withdrawn
        d["status"] = "sent"
        await db.billing_docs.update_one({"id": invoice_id}, {"$set": {"status": "sent"}})
    await keep_status(d)


async def settle_credits() -> None:
    """At start-up: credit notes from before they counted on their invoice."""
    for invoice_id in await db.billing_docs.distinct("source_id", {"type": "credit_note", "status": "issued"}):
        await credit(invoice_id)


# ───────────────────────────── one document made from another ─────────────────────────────
async def became(d: dict) -> Optional[dict]:
    """The proforma or invoice that a converted document became, and that is still there."""
    if d.get("status") != "converted":
        return None
    return await db.billing_docs.find_one({"source_id": d["id"], "type": {"$in": ["proforma", "invoice"]}, "status": {"$ne": "cancelled"}}, {"_id": 0}, sort=[("created_at", -1)])


async def carries(d: dict) -> dict:
    """Where a payment for this document belongs now: the invoice its proforma became, else itself."""
    for _ in range(4):
        d2 = await became(d)
        if not d2:
            break
        d = d2
    return d


async def let_go(d: dict, how: str) -> None:
    """A document was deleted or cancelled. A credit note no longer counts; what a proforma or invoice was made from is open again, with its payments."""
    if d["type"] == "credit_note":
        return await credit(d.get("source_id"))
    src = await db.billing_docs.find_one({"id": d.get("source_id"), "status": "converted"}, {"_id": 0}) if d.get("source_id") and d["type"] in ("proforma", "invoice") else None
    if not src or await became(src):
        return
    back = [{k: v for k, v in p.items() if k != "from_doc"} for p in d.get("payments") or [] if p.get("from_doc") == src["id"]]
    await db.billing_docs.update_one({"id": src["id"]}, {
        "$set": {"status": "accepted" if src.get("accepted_at") else "sent", "updated_at": _now()},
        "$push": {"payments": {"$each": back}, "history": {"at": _now(), "by": "dotindot", "event": f"open again: {d['number']} was {how}"}}})
    await settle(src["id"])


async def put_back(d: dict) -> None:
    """A deleted document was restored: the other way round."""
    if d["type"] == "credit_note":
        return await credit(d.get("source_id"))
    if not d.get("source_id") or d["type"] not in ("proforma", "invoice") or d["status"] == "cancelled":
        return
    mine = [p["id"] for p in d.get("payments") or []]
    await db.billing_docs.update_one({"id": d["source_id"], "type": {"$in": ["quotation", "proforma"]}, "status": {"$ne": "cancelled"}}, {
        "$set": {"status": "converted", "updated_at": _now()}, "$pull": {"payments": {"id": {"$in": mine}}},
        "$push": {"history": {"at": _now(), "by": "dotindot", "event": f"converted to {d['number']} (restored)"}}})
