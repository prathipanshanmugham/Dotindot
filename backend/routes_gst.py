"""v4.1 GST returns — GSTR-1 and GSTR-3B figures straight from Billing (permission `finance.gst`).

Finance → GST returns: pick a month (or a quarter for QRMP filers) and download
  • an Excel workbook laid out like the GST offline tool's sheets (b2b, b2cl, b2cs, exp, cdnr, cdnur, hsn (B2B / B2C),
    docs) plus a GSTR-3B summary and a list of checks, for your CA or for the offline tool;
  • a GSTR-1 JSON (gstin, fp, b2b, b2cl, b2cs, exp, cdnr, cdnur, hsn{hsn_b2b, hsn_b2c}, doc_issue) to upload on the
    portal through "Prepare offline". Have your CA look at it before filing.

Rules used: invoices to a GSTIN → B2B; inter-state to unregistered above ₹1,00,000 → B2CL (from 1 Aug 2024); other
unregistered → B2CS by place of supply and rate; zero-rated under LUT → EXP (WOPAY) or SEZ without payment.
Credit notes → CDNR / CDNUR, or reduce B2CS. Invoices with "No tax" aren't in the JSON (Table 8 is filled on the
portal). Input credit in 3B comes from expenses that have the vendor's GSTIN and the GST amount — match it with
GSTR-2B before filing.
"""
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from io import BytesIO
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from auth import get_current_user, log_activity
from database import db
from permissions import has_permission

router = APIRouter()

B2CL_LIMIT = 100000
GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


def _need(user):
    if not has_permission(user, "finance.gst"):
        raise HTTPException(status_code=403, detail="You need GST returns access")


def _r2(x) -> float:
    return round(float(x or 0) + 1e-9, 2)


def period_bounds(month: Optional[str], quarter: Optional[str]) -> (str, str, str, str):
    """(start, end, fp MMYYYY, label). Quarters follow the financial year: Q1 = Apr–Jun … Q4 = Jan–Mar."""
    if quarter:
        m = re.fullmatch(r"(\d{4})-Q([1-4])", quarter)
        if not m:
            raise HTTPException(status_code=400, detail="Quarter looks like 2026-Q3 (FY starting April 2026)")
        fy, q = int(m.group(1)), int(m.group(2))
        sm = 4 + (q - 1) * 3
        y = fy if sm <= 12 else fy + 1
        sm = sm if sm <= 12 else sm - 12
        start = date(y, sm, 1)
        em = sm + 2
        end = (date(y + (em > 12), (em - 1) % 12 + 1, 1).replace(day=28) + timedelta(days=4))
        end = end - timedelta(days=end.day)
        return start.isoformat(), end.isoformat(), f"{end.month:02d}{end.year}", f"Q{q} FY {fy}-{str(fy + 1)[2:]}"
    if not month or not re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(status_code=400, detail="Pick a month (YYYY-MM)")
    y, mo = int(month[:4]), int(month[5:])
    if not 1 <= mo <= 12:
        raise HTTPException(status_code=400, detail="Pick a month (YYYY-MM)")
    start = date(y, mo, 1)
    end = (start.replace(day=28) + timedelta(days=4))
    end = end - timedelta(days=end.day)
    return start.isoformat(), end.isoformat(), f"{mo:02d}{y}", start.strftime("%B %Y")


def _dmy(iso: str) -> str:
    return f"{iso[8:10]}-{iso[5:7]}-{iso[:4]}"


def _sac(it: dict) -> str:
    return re.sub(r"\D", "", str(it.get("sac") or ""))


def _rate_rows(d: dict, sign: float = 1) -> dict:
    """rate → taxable, igst, cgst, sgst in INR for one document."""
    fx = float(d.get("fx_rate") or 1) if d.get("currency") != "INR" else 1.0
    out = defaultdict(lambda: {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0})
    for it in d.get("items") or []:
        rt = float(it.get("tax_rate") or 0)
        r = out[rt]
        r["txval"] += sign * float(it.get("taxable") or it.get("net") or 0) * fx
        t = sign * float(it.get("tax") or 0) * fx
        if d.get("tax_mode") == "gst_intra":
            r["camt"] += t / 2
            r["samt"] += t / 2
        elif d.get("tax_mode") == "gst_inter":
            r["iamt"] += t
    return {k: {kk: _r2(vv) for kk, vv in v.items()} for k, v in out.items()}


async def build(start: str, end: str, fp: str) -> dict:
    from routes_billing import company_profile, STATES
    co = await company_profile()
    gstin = (co.get("gstin") or "").strip().upper()
    home = gstin[:2] if gstin else (co.get("state_code") or "")
    docs = await db.billing_docs.find({"type": {"$in": ["invoice", "credit_note"]}, "date": {"$gte": start, "$lte": end}, "status": {"$ne": "draft"}},
                                      {"_id": 0}).sort("number", 1).to_list(20000)
    checks, b2b, b2cl, exp, cdnr, cdnur = [], defaultdict(list), defaultdict(list), [], defaultdict(list), []
    b2cs = defaultdict(lambda: {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0})
    hsn = {"b2b": defaultdict(lambda: {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0, "qty": 0.0, "desc": ""}),
           "b2c": defaultdict(lambda: {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0, "qty": 0.0, "desc": ""})}
    nil_docs, series = [], defaultdict(lambda: {"nums": [], "cancel": 0})
    t31a = {"txval": 0.0, "iamt": 0.0, "camt": 0.0, "samt": 0.0}
    t31b = {"txval": 0.0}
    t31c = {"txval": 0.0}
    t32 = defaultdict(lambda: {"txval": 0.0, "iamt": 0.0})
    if not gstin:
        checks.append("Add the company GSTIN in Settings → Company & billing — it goes on the return")

    for d in docs:
        kind = "inv" if d["type"] == "invoice" else "cn"
        prefix = re.sub(r"\d+$", "", d["number"])
        series[(kind, prefix)]["nums"].append(d["number"])
        if d["status"] == "cancelled":
            series[(kind, prefix)]["cancel"] += 1
            continue
        bt = d.get("bill_to") or {}
        ctin = re.sub(r"\s", "", (bt.get("gstin") or "").upper())
        registered = bool(GSTIN_RE.match(ctin))
        if bt.get("gstin") and not registered:
            checks.append(f"{d['number']}: the client's GSTIN '{bt.get('gstin')}' isn't valid — treated as unregistered")
        pos = (d.get("place_of_supply") or bt.get("state_code") or home or "")[:2]
        fx = float(d.get("fx_rate") or 1) if d.get("currency") != "INR" else 1.0
        val = _r2(float(d["total"]) * fx)
        mode = d.get("tax_mode")
        if mode == "none":
            nil_docs.append(d["number"])
            t31c["txval"] += float(d.get("taxable") or 0) * fx * (1 if kind == "inv" else -1)
            continue
        sign = 1 if kind == "inv" else -1
        rates = _rate_rows(d, sign)
        for it in d.get("items") or []:
            sac = _sac(it)
            if not sac:
                checks.append(f"{d['number']}: a line has no SAC / HSN code — add it so it's in the HSN summary")
                continue
            rt = float(it.get("tax_rate") or 0)
            h = hsn["b2b" if registered else "b2c"][(sac, rt)]
            h["txval"] += sign * float(it.get("taxable") or it.get("net") or 0) * fx
            t = sign * float(it.get("tax") or 0) * fx
            if mode == "gst_intra":
                h["camt"] += t / 2
                h["samt"] += t / 2
            elif mode == "gst_inter":
                h["iamt"] += t
            if not sac.startswith("99"):
                h["qty"] += sign * float(it.get("qty") or 0)
            h["desc"] = h["desc"] or (it.get("description") or "")[:30]
        if mode == "zero_rated":
            t31b["txval"] += sum(r["txval"] for r in rates.values())
            itms = [{"rt": 0, "txval": _r2(sum(r["txval"] for r in rates.values())), "iamt": 0, "csamt": 0}]
            if registered and (bt.get("country") or "India") == "India":   # SEZ unit, under LUT
                if kind == "inv":
                    b2b[ctin].append({"inum": d["number"], "idt": _dmy(d["date"]), "val": val, "pos": pos or ctin[:2], "rchrg": "N", "inv_typ": "SEWOP",
                                      "itms": [{"num": 1, "itm_det": {"rt": 0, "txval": itms[0]["txval"], "iamt": 0, "csamt": 0}}], "_name": bt.get("company") or bt.get("name") or ""})
                else:
                    cdnr[ctin].append({"nt_num": d["number"], "nt_dt": _dmy(d["date"]), "ntty": "C", "pos": pos or ctin[:2], "rchrg": "N", "inv_typ": "SEWOP",
                                       "val": abs(val), "itms": [{"num": 1, "itm_det": {"rt": 0, "txval": abs(itms[0]["txval"]), "iamt": 0, "csamt": 0}}],
                                       "_name": bt.get("company") or bt.get("name") or ""})
            elif kind == "inv":
                exp.append({"inum": d["number"], "idt": _dmy(d["date"]), "val": val, "itms": itms, "_country": bt.get("country") or ""})
            else:
                cdnur.append({"typ": "EXPWOP", "ntty": "C", "nt_num": d["number"], "nt_dt": _dmy(d["date"]), "val": abs(val),
                              "itms": [{"num": 1, "itm_det": {"rt": 0, "txval": abs(itms[0]["txval"]), "iamt": 0, "csamt": 0}}]})
            continue
        # taxable supplies
        for r in rates.values():
            for k in t31a:
                t31a[k] += r[k]
        itms = [{"num": i + 1, "itm_det": {"rt": rt, "txval": abs(r["txval"]), "iamt": abs(r["iamt"]), "camt": abs(r["camt"]), "samt": abs(r["samt"]), "csamt": 0}}
                for i, (rt, r) in enumerate(sorted(rates.items()))]
        for it in itms:   # the portal wants only the tax heads that apply
            if mode == "gst_intra":
                it["itm_det"].pop("iamt")
            else:
                it["itm_det"].pop("camt")
                it["itm_det"].pop("samt")
        if registered:
            if kind == "inv":
                b2b[ctin].append({"inum": d["number"], "idt": _dmy(d["date"]), "val": val, "pos": pos, "rchrg": "N", "inv_typ": "R", "itms": itms,
                                  "_name": bt.get("company") or bt.get("name") or ""})
            else:
                cdnr[ctin].append({"nt_num": d["number"], "nt_dt": _dmy(d["date"]), "ntty": "C", "pos": pos, "rchrg": "N", "inv_typ": "R", "val": abs(val),
                                   "itms": itms, "_name": bt.get("company") or bt.get("name") or ""})
            continue
        inter = mode == "gst_inter"
        if inter:
            t32[pos]["txval"] += sum(r["txval"] for r in rates.values())
            t32[pos]["iamt"] += sum(r["iamt"] for r in rates.values())
        if inter and abs(val) > B2CL_LIMIT:
            if kind == "inv":
                b2cl[pos].append({"inum": d["number"], "idt": _dmy(d["date"]), "val": val, "itms": itms})
            else:
                cdnur.append({"typ": "B2CL", "ntty": "C", "nt_num": d["number"], "nt_dt": _dmy(d["date"]), "val": abs(val), "pos": pos, "itms": itms})
            continue
        for rt, r in rates.items():   # B2C small (credit notes reduce it)
            row = b2cs[("INTER" if inter else "INTRA", pos, rt)]
            for k in row:
                row[k] += r[k]

    # ---- the JSON (portal format)
    j = {"gstin": gstin, "fp": fp}
    if b2b:
        j["b2b"] = [{"ctin": c, "inv": [{k: v for k, v in i.items() if not k.startswith("_")} for i in invs]} for c, invs in sorted(b2b.items())]
    if b2cl:
        j["b2cl"] = [{"pos": p, "inv": invs} for p, invs in sorted(b2cl.items())]
    rows = []
    for (sply, pos, rt), r in sorted(b2cs.items()):
        if abs(r["txval"]) < 0.005:
            continue
        row = {"sply_ty": sply, "pos": pos, "typ": "OE", "rt": rt, "txval": _r2(r["txval"]), "csamt": 0}
        if sply == "INTER":
            row["iamt"] = _r2(r["iamt"])
        else:
            row["camt"], row["samt"] = _r2(r["camt"]), _r2(r["samt"])
        rows.append(row)
    if rows:
        j["b2cs"] = rows
    if exp:
        j["exp"] = [{"exp_typ": "WOPAY", "inv": [{k: v for k, v in e.items() if not k.startswith("_")} for e in exp]}]
    if cdnr:
        j["cdnr"] = [{"ctin": c, "nt": [{k: v for k, v in n.items() if not k.startswith("_")} for n in nts]} for c, nts in sorted(cdnr.items())]
    if cdnur:
        j["cdnur"] = cdnur

    def hsn_list(part):
        out = []
        for i, ((sac, rt), h) in enumerate(sorted(hsn[part].items()), 1):
            e = {"num": i, "hsn_sc": sac, "desc": h["desc"], "uqc": "NA" if sac.startswith("99") else "OTH", "qty": 0 if sac.startswith("99") else _r2(h["qty"]),
                 "rt": rt, "txval": _r2(h["txval"]), "iamt": _r2(h["iamt"]), "camt": _r2(h["camt"]), "samt": _r2(h["samt"]), "csamt": 0}
            out.append(e)
        return out
    j["hsn"] = {"hsn_b2b": hsn_list("b2b"), "hsn_b2c": hsn_list("b2c")}
    det = []
    for docnum, kind in ((1, "inv"), (5, "cn")):
        lst = []
        for (k, prefix), s in sorted(series.items()):
            if k != kind or not s["nums"]:
                continue
            nums = sorted(s["nums"])
            lst.append({"num": len(lst) + 1, "from": nums[0], "to": nums[-1], "totnum": len(nums), "cancel": s["cancel"], "net_issue": len(nums) - s["cancel"]})
        if lst:
            det.append({"doc_num": docnum, "docs": lst})
    j["doc_issue"] = {"doc_det": det}

    # ---- GSTR-3B: input credit from expenses with a vendor GSTIN
    itc = {"iamt": 0.0, "camt": 0.0, "samt": 0.0, "bills": 0}
    async for e in db.expenses.find({"date": {"$gte": start, "$lte": end}, "status": {"$in": ["approved", "paid"]}, "gst_amount": {"$gt": 0}}, {"_id": 0}):
        g = (e.get("vendor_gstin") or "").upper()
        if not GSTIN_RE.match(g):
            continue
        itc["bills"] += 1
        if home and g[:2] == home:
            itc["camt"] += e["gst_amount"] / 2
            itc["samt"] += e["gst_amount"] / 2
        else:
            itc["iamt"] += e["gst_amount"]
    gstr3b = {"3.1(a) Outward taxable supplies": {k: _r2(v) for k, v in t31a.items()}, "3.1(b) Zero-rated supplies": {"txval": _r2(t31b["txval"])},
              "3.1(c) Nil rated / exempt (No tax invoices)": {"txval": _r2(t31c["txval"])},
              "3.2 Inter-state supplies to unregistered persons": [{"pos": p, "state": STATES.get(p, ""), "txval": _r2(v["txval"]), "iamt": _r2(v["iamt"])} for p, v in sorted(t32.items()) if abs(v["txval"]) >= 0.005],
              "4(A)(5) All other ITC (from expenses — check GSTR-2B)": {"iamt": _r2(itc["iamt"]), "camt": _r2(itc["camt"]), "samt": _r2(itc["samt"]), "bills": itc["bills"]}}
    if nil_docs:
        checks.append(f"{len(nil_docs)} invoice(s) had no GST ({', '.join(nil_docs[:5])}{'…' if len(nil_docs) > 5 else ''}) — add them under Table 8 (nil / exempt / non-GST) on the portal")
    out_tax = _r2(t31a["iamt"] + t31a["camt"] + t31a["samt"])
    summary = {"period_start": start, "period_end": end, "fp": fp, "gstin": gstin, "invoices": sum(1 for d in docs if d["type"] == "invoice" and d["status"] != "cancelled"),
               "credit_notes": sum(1 for d in docs if d["type"] == "credit_note" and d["status"] != "cancelled"),
               "cancelled": sum(1 for d in docs if d["status"] == "cancelled"), "b2b": sum(len(v) for v in b2b.values()), "b2cl": sum(len(v) for v in b2cl.values()),
               "b2cs_rows": len(rows), "exp": len(exp), "cdnr": sum(len(v) for v in cdnr.values()), "cdnur": len(cdnur),
               "taxable": _r2(t31a["txval"]), "output_tax": out_tax, "itc": _r2(itc["iamt"] + itc["camt"] + itc["samt"]),
               "zero_rated": _r2(t31b["txval"])}
    return {"summary": summary, "json": j, "gstr3b": gstr3b, "checks": sorted(set(checks)), "b2b_names": {c: (invs[0].get("_name") or "") for c, invs in b2b.items()},
            "exp_countries": [e.get("_country") for e in exp], "home_state": home, "states": STATES}


@router.get("/gst/returns")
async def gst_summary(month: Optional[str] = None, quarter: Optional[str] = None, user: dict = Depends(get_current_user)):
    _need(user)
    start, end, fp, label = period_bounds(month, quarter)
    r = await build(start, end, fp)
    return {"label": label, **r["summary"], "gstr3b": r["gstr3b"], "checks": r["checks"]}


@router.get("/gst/returns/gstr1.json")
async def gst_json(month: Optional[str] = None, quarter: Optional[str] = None, user: dict = Depends(get_current_user)):
    _need(user)
    from export_engine import attachment
    start, end, fp, label = period_bounds(month, quarter)
    r = await build(start, end, fp)
    await log_activity(user, "gstr1_json_downloaded", "gst", fp, label)
    return Response(json.dumps(r["json"], indent=1, ensure_ascii=False), media_type="application/json",
                    headers={"Content-Disposition": attachment(f"GSTR1_{r['summary']['gstin'] or 'GSTIN'}_{fp}.json")})


@router.get("/gst/returns/workbook.xlsx")
async def gst_excel(month: Optional[str] = None, quarter: Optional[str] = None, user: dict = Depends(get_current_user)):
    _need(user)
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from export_engine import as_text, attachment, _cell_text as cell_text
    start, end, fp, label = period_bounds(month, quarter)
    r = await build(start, end, fp)
    j, states = r["json"], r["states"]
    pos_txt = lambda p: f"{p}-{states.get(p, '')}" if p else ""
    mon = lambda dmy: datetime.strptime(dmy, "%d-%m-%Y").strftime("%d-%b-%Y")
    wb = Workbook()
    head_fill = PatternFill("solid", fgColor="FDE7D6")

    def sheet(title, headers, rows, first=False):
        ws = wb.active if first else wb.create_sheet(title)
        ws.title = title
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True)
            c.fill = head_fill
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for row in rows:
            ws.append([cell_text(x) if isinstance(x, str) else x for x in row])
            for c in ws[ws.max_row]:
                as_text(c)
        for i, h in enumerate(headers, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, min(42, len(str(h)) + 4))
        ws.freeze_panes = "A2"
        return ws

    s = r["summary"]
    sheet("Summary", ["What", "Value"], [["Period", label], ["GSTIN", s["gstin"] or "add it in Settings → Company"], ["Return period (fp)", s["fp"]],
                                         ["Invoices", s["invoices"]], ["Credit notes", s["credit_notes"]], ["Cancelled", s["cancelled"]],
                                         ["Taxable value (3.1a)", s["taxable"]], ["Output tax", s["output_tax"]], ["Zero-rated (3.1b)", s["zero_rated"]],
                                         ["Input credit from expenses (books)", s["itc"]],
                                         ["Note", "Prepared from dotindot Billing. Check with your CA (and GSTR-2B for credit) before filing."]], first=True)
    sheet("b2b", ["GSTIN/UIN of Recipient", "Receiver Name", "Invoice Number", "Invoice date", "Invoice Value", "Place Of Supply", "Reverse Charge",
                  "Applicable % of Tax Rate", "Invoice Type", "E-Commerce GSTIN", "Rate", "Taxable Value", "Cess Amount"],
          [[c["ctin"], r["b2b_names"].get(c["ctin"], ""), i["inum"], mon(i["idt"]), i["val"], pos_txt(i["pos"]), "N", "", {"R": "Regular B2B", "SEWOP": "SEZ supplies without payment"}.get(i["inv_typ"], i["inv_typ"]),
            "", it["itm_det"]["rt"], it["itm_det"]["txval"], 0] for c in (j.get("b2b") or []) for i in c["inv"] for it in i["itms"]])
    sheet("b2cl", ["Invoice Number", "Invoice date", "Invoice Value", "Place Of Supply", "Applicable % of Tax Rate", "Rate", "Taxable Value", "Cess Amount", "E-Commerce GSTIN"],
          [[i["inum"], mon(i["idt"]), i["val"], pos_txt(p["pos"]), "", it["itm_det"]["rt"], it["itm_det"]["txval"], 0, ""] for p in (j.get("b2cl") or []) for i in p["inv"] for it in i["itms"]])
    sheet("b2cs", ["Type", "Place Of Supply", "Applicable % of Tax Rate", "Rate", "Taxable Value", "Cess Amount", "E-Commerce GSTIN"],
          [["OE", pos_txt(x["pos"]), "", x["rt"], x["txval"], 0, ""] for x in (j.get("b2cs") or [])])
    sheet("exp", ["Export Type", "Invoice Number", "Invoice date", "Invoice Value", "Port Code", "Shipping Bill Number", "Shipping Bill Date", "Rate", "Taxable Value", "Cess Amount"],
          [["WOPAY", i["inum"], mon(i["idt"]), i["val"], "", "", "", 0, it["txval"], 0] for e in (j.get("exp") or []) for i in e["inv"] for it in i["itms"]])
    sheet("cdnr", ["GSTIN/UIN of Recipient", "Receiver Name", "Note Number", "Note Date", "Note Type", "Place Of Supply", "Reverse Charge", "Note Supply Type",
                   "Note Value", "Applicable % of Tax Rate", "Rate", "Taxable Value", "Cess Amount"],
          [[c["ctin"], "", n["nt_num"], mon(n["nt_dt"]), "C", pos_txt(n["pos"]), "N", {"R": "Regular B2B", "SEWOP": "SEZ supplies without payment"}.get(n["inv_typ"], n["inv_typ"]),
            n["val"], "", it["itm_det"]["rt"], it["itm_det"]["txval"], 0] for c in (j.get("cdnr") or []) for n in c["nt"] for it in n["itms"]])
    sheet("cdnur", ["UR Type", "Note Number", "Note Date", "Note Type", "Place Of Supply", "Note Value", "Applicable % of Tax Rate", "Rate", "Taxable Value", "Cess Amount"],
          [[n["typ"], n["nt_num"], mon(n["nt_dt"]), "C", pos_txt(n.get("pos", "")), n["val"], "", it["itm_det"]["rt"], it["itm_det"]["txval"], 0]
           for n in (j.get("cdnur") or []) for it in n["itms"]])
    for part, title in (("hsn_b2b", "hsn(b2b)"), ("hsn_b2c", "hsn(b2c)")):
        sheet(title, ["HSN", "Description", "UQC", "Total Quantity", "Total Value", "Rate", "Taxable Value", "Integrated Tax Amount", "Central Tax Amount",
                      "State/UT Tax Amount", "Cess Amount"],
              [[h["hsn_sc"], h["desc"], "NA-NOT APPLICABLE" if h["uqc"] == "NA" else "OTH-OTHERS", h["qty"], _r2(h["txval"] + h["iamt"] + h["camt"] + h["samt"]), h["rt"],
                h["txval"], h["iamt"], h["camt"], h["samt"], 0] for h in j["hsn"][part]])
    sheet("docs", ["Nature of Document", "Sr. No. From", "Sr. No. To", "Total Number", "Cancelled"],
          [[{1: "Invoices for outward supply", 5: "Credit Note"}[g["doc_num"]], x["from"], x["to"], x["totnum"], x["cancel"]] for g in j["doc_issue"]["doc_det"] for x in g["docs"]])
    g3 = r["gstr3b"]
    rows3 = []
    for k, v in g3.items():
        if isinstance(v, list):
            for x in v:
                rows3.append([k, f"{x['pos']}-{x['state']}", x["txval"], x["iamt"], "", ""])
        else:
            rows3.append([k, "", v.get("txval", ""), v.get("iamt", ""), v.get("camt", ""), v.get("samt", "")])
    sheet("GSTR-3B", ["Table", "Place of supply", "Taxable value", "Integrated tax", "Central tax", "State/UT tax"], rows3)
    sheet("Checks", ["Check before filing"], [[c] for c in r["checks"]] or [["Nothing to fix"]])
    buf = BytesIO()
    wb.save(buf)
    await log_activity(user, "gst_workbook_downloaded", "gst", fp, label)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": attachment(f"GST_{s['gstin'] or 'GSTIN'}_{fp}.xlsx")})
