"""What bills that make themselves share (maintenance plans, stages of a project): who the bill is for, which tax, and sending it to the client.

A bill is marked sent only when it really went out, by email or WhatsApp. If it can't go (no address, sending isn't set up) it stays a draft and
the answer says why, in words the team can act on.
"""
import logging
from datetime import datetime, timezone
from typing import Iterable, Optional

from clock import ist_today
from database import db

logger = logging.getLogger(__name__)

# Bills made by the app itself: allowed everywhere, and the activity log names what made them.
def robot(name: str) -> dict:
    return {"id": None, "name": name, "role": "system", "email": ""}


def rs(v) -> str:
    """₹1,25,000 (paise only when there are any)."""
    from routes_billing import _money
    s = "₹" + _money(v, "INR")
    return s[:-3] if s.endswith(".00") else s


def _state_code(name: str) -> str:
    from routes_billing import STATES
    n = (name or "").strip().lower()
    return next((code for code, label in STATES.items() if label.lower() == n), "")


def party_for(c: dict):
    """The "Bill to" of a client: what was on their last bill, filled up from their record."""
    from routes_billing import PartyIn
    c = c or {}
    saved = c.get("billing") or {}
    contacts = [x for x in c.get("contacts") or [] if isinstance(x, dict)]
    main = next((x for x in contacts if (x.get("name") or "").strip()), contacts[0] if contacts else {})
    reach = lambda k: main.get(k) or next((x.get(k) for x in contacts if x.get(k)), "")          # noqa: E731 — the main contact's, else anyone's
    country = saved.get("country") or ("India" if (c.get("region") or "India") in ("", "India") else c.get("region"))
    return PartyIn(name=saved.get("name") or main.get("name") or "", company=saved.get("company") or c.get("name") or "",
                   email=saved.get("email") or reach("email") or "", phone=saved.get("phone") or reach("phone") or "",
                   address=saved.get("address") or "", city=saved.get("city") or c.get("city") or "",
                   state_code=saved.get("state_code") or (saved.get("gstin") or "")[:2] or _state_code(c.get("state")),
                   country=country, gstin=saved.get("gstin") or "", tax_id=saved.get("tax_id") or "")


def tax_mode_for(co: dict, party) -> str:
    """The tax on a bill nobody types in. Only a business with a GSTIN may charge GST, so without ours there is none."""
    if (party.country or "India") != "India":
        return "zero_rated" if co.get("lut") and co.get("gstin") else "none"
    if not co.get("gstin"):
        return "none"
    return "gst_inter" if party.state_code and co.get("state_code") and party.state_code != co["state_code"] else "gst_intra"


async def send_bill(did: str, by: str, channels: Iterable[str] = ("email", "whatsapp")) -> dict:
    """Send an invoice or proforma to the client with its "View & pay" link. → {"sent", "to", "why", "results", "status"}"""
    from messaging import get_settings as msg_settings, send_email, send_whatsapp_template
    from routes_billing import build_doc_pdf, company_profile
    from routes_reminders import _client_contacts, reminder_message
    now = datetime.now(timezone.utc).isoformat()
    d = await db.billing_docs.find_one({"id": did}, {"_id": 0})
    draft = d["status"] == "draft"
    if draft:                                                     # the link in the message only opens once it isn't a draft
        await db.billing_docs.update_one({"id": did, "status": "draft"}, {"$set": {"status": "sent", "sent_at": d.get("sent_at") or now, "updated_at": now}})
    d = {**d, "bill_to": await _client_contacts(d)}
    m = await reminder_message(d, "new")
    ms = await msg_settings()
    results = []
    if "email" in channels:
        try:
            att = [(f"{d['number'].replace('/', '-')}.pdf", build_doc_pdf(d, await company_profile()), "application/pdf")]
        except Exception:  # noqa: BLE001 — the link still opens the bill
            logger.exception("No PDF for %s", d["number"])
            att = None
        results.append(await send_email(m["email"], m["subject"], m["title"], m["html"], m["text"], kind="invoice", ref_id=did, attachments=att, by=by, settings=ms))
    if "whatsapp" in channels:
        t = ms["whatsapp"]["templates"]
        results.append(await send_whatsapp_template(m["phone"], t.get("new_invoice") or t.get("invoice_reminder") or "", m["wa_params"], kind="invoice", ref_id=did, by=by, settings=ms))
    sent = [r for r in results if r["status"] == "sent"]
    if sent:
        # today's reminder would only say the same again
        await db.billing_docs.update_one({"id": did}, {
            "$set": {"last_reminder_on": ist_today().isoformat()},
            "$push": {"history": {"$each": [{"at": now, "by": by, "event": f"sent by {'WhatsApp' if r['channel'] == 'whatsapp' else 'email'} to {r['to']}"} for r in sent]}}})
    elif draft:
        await db.billing_docs.update_one({"id": did, "status": "sent", "payments.0": {"$exists": False}}, {"$set": {"status": "draft", "sent_at": d.get("sent_at")}})
    d = await db.billing_docs.find_one({"id": did}, {"_id": 0, "status": 1})
    return {"sent": bool(sent), "to": [r["to"] for r in sent], "why": "" if sent else _why(m, ms, results, channels), "results": results, "status": d["status"], "wa_text": m["wa_text"], "phone": m["phone"]}


def _why(m: dict, ms: dict, results: list, channels) -> str:
    """The one thing to do first so that the next one can go out."""
    failed = next((r for r in results if r["status"] == "failed"), None)
    if failed:
        return failed.get("error") or "The message didn't go out"
    if not m["email"] and not m["phone"]:
        return "This client has no email address or phone number yet"
    mail_ready = ms["email"]["enabled"] and ms["email"]["host"] and ms["email"]["from_email"]
    if "email" in channels and mail_ready and not m["email"]:
        return "This client has no email address yet"
    return next((r.get("error") for r in results if r.get("error")), "") or "Sending isn't set up (Settings → Messages & payments)"
