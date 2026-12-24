// v4.1 GST returns — GSTR-1 and GSTR-3B figures from Billing, with an Excel workbook and the portal JSON.
import { useEffect, useState } from "react";
import api, { apiError } from "@/lib/api";
import FinanceLayout from "@/components/FinanceLayout";
import { Stat, Spinner, Pill, download, inr, localISO, thisMonth } from "@/components/kit";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { FileSpreadsheet, FileJson, Receipt, Landmark, AlertTriangle, CheckCircle2, Globe2, ArrowDownLeft } from "lucide-react";

const fyNow = () => { const d = new Date(); return d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1; };
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return localISO(d).slice(0, 7); };

export default function GstReturnsPage() {
  const [mode, setMode] = useState("month");
  const [month, setMonth] = useState(lastMonth());
  const [quarter, setQuarter] = useState(`${fyNow()}-Q${Math.floor(((new Date().getMonth() + 9) % 12) / 3) + 1}`);
  const [d, setD] = useState(null);
  const [err, setErr] = useState("");
  const params = mode === "month" ? { month } : { quarter };
  useEffect(() => {
    setD(null); setErr("");
    api.get("/gst/returns", { params, latest: true }).then((r) => setD(r.data)).catch((e) => setErr(apiError(e)));
  }, [mode, month, quarter]); // eslint-disable-line react-hooks/exhaustive-deps
  const fy = fyNow();
  const quarters = [fy - 1, fy].flatMap((y) => [1, 2, 3, 4].map((q) => [`${y}-Q${q}`, `Q${q} FY ${y}-${String(y + 1).slice(2)} (${["Apr–Jun", "Jul–Sep", "Oct–Dec", "Jan–Mar"][q - 1]})`]));
  const g3 = d?.gstr3b || {};
  return (
    <FinanceLayout title="GST returns" subtitle="GSTR-1 and GSTR-3B from your invoices and credit notes. Download for your CA or the GST portal.">
      <div className="space-y-5" data-testid="gst-page">
        <div className="flex flex-wrap items-end gap-2">
          <Select value={mode} onValueChange={setMode}>
            <SelectTrigger className="w-40" data-testid="gst-mode"><SelectValue /></SelectTrigger>
            <SelectContent><SelectItem value="month">Monthly</SelectItem><SelectItem value="quarter">Quarterly (QRMP)</SelectItem></SelectContent>
          </Select>
          {mode === "month" ? <Input type="month" value={month} max={thisMonth()} onChange={(e) => setMonth(e.target.value)} className="w-44" data-testid="gst-month" /> : (
            <Select value={quarter} onValueChange={setQuarter}>
              <SelectTrigger className="w-72" data-testid="gst-quarter"><SelectValue /></SelectTrigger>
              <SelectContent>{quarters.map(([k, l]) => <SelectItem key={k} value={k}>{l}</SelectItem>)}</SelectContent>
            </Select>
          )}
          <div className="flex gap-2 sm:ml-auto w-full sm:w-auto">
            <Button variant="outline" className="flex-1 sm:flex-none" onClick={() => download("/gst/returns/workbook.xlsx", "gst.xlsx", params)} data-testid="gst-excel"><FileSpreadsheet className="h-4 w-4 mr-1.5 text-emerald-600" /> Excel</Button>
            <Button variant="outline" className="flex-1 sm:flex-none" onClick={() => download("/gst/returns/gstr1.json", "gstr1.json", params)} data-testid="gst-json"><FileJson className="h-4 w-4 mr-1.5 text-[#F26B21]" /> GSTR-1 JSON</Button>
          </div>
        </div>
        {err && <p className="text-sm text-red-600">{err}</p>}
        {!d && !err && <Spinner />}
        {d && (<>
          <div className="text-sm text-gray-500">{d.label} · GSTIN <span className="font-mono text-gray-800">{d.gstin || "not set"}</span> · return period {d.fp}</div>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="gst-tiles">
            <Stat icon={Receipt} label="Invoices" value={d.invoices} sub={`${d.credit_notes} credit note${d.credit_notes === 1 ? "" : "s"} · ${d.cancelled} cancelled`} />
            <Stat icon={Landmark} tone="blue" label="Taxable value" value={inr(d.taxable)} sub={`B2B ${d.b2b} · B2CL ${d.b2cl} · B2CS rows ${d.b2cs_rows}`} />
            <Stat icon={ArrowDownLeft} tone="orange" label="GST on sales" value={inr(d.output_tax)} sub={`Input credit in books ${inr(d.itc)}`} />
            <Stat icon={Globe2} tone="violet" label="Exports / zero-rated" value={inr(d.zero_rated)} sub={`${d.exp} export invoice${d.exp === 1 ? "" : "s"}`} />
          </div>
          <Card className={`shadow-sm ${d.checks.length ? "border-amber-200" : "border-emerald-200"}`} data-testid="gst-checks">
            <CardHeader className="pb-2"><CardTitle className="text-sm font-semibold flex items-center gap-2">
              {d.checks.length ? <><AlertTriangle className="h-4 w-4 text-amber-600" /> Check before filing</> : <><CheckCircle2 className="h-4 w-4 text-emerald-600" /> Nothing to fix</>}</CardTitle></CardHeader>
            {d.checks.length > 0 && <CardContent className="pt-0"><ul className="list-disc pl-5 space-y-1 text-sm text-gray-700">{d.checks.map((c, i) => <li key={i}>{c}</li>)}</ul></CardContent>}
          </Card>
          <Card className="border-gray-200/80 shadow-sm" data-testid="gst-3b">
            <CardHeader className="pb-2"><CardTitle className="text-sm font-semibold">GSTR-3B</CardTitle></CardHeader>
            <CardContent className="pt-0 overflow-x-auto">
              <table className="w-full text-sm min-w-[520px]">
                <thead><tr className="text-xs text-gray-500 border-b border-gray-200"><th className="text-left font-semibold py-2">Table</th><th className="text-right font-semibold py-2">Taxable</th><th className="text-right font-semibold py-2">IGST</th><th className="text-right font-semibold py-2">CGST</th><th className="text-right font-semibold py-2">SGST</th></tr></thead>
                <tbody>
                  {Object.entries(g3).map(([k, v]) => Array.isArray(v) ? v.map((x) => (
                    <tr key={k + x.pos} className="border-b border-gray-100"><td className="py-2 text-gray-700">{k} — {x.state || x.pos}</td><td className="py-2 text-right font-mono">{inr(x.txval)}</td><td className="py-2 text-right font-mono">{inr(x.iamt)}</td><td /><td /></tr>
                  )) : (
                    <tr key={k} className="border-b border-gray-100"><td className="py-2 text-gray-700">{k}{v.bills != null ? <span className="text-xs text-gray-400"> · {v.bills} bills</span> : null}</td>
                      <td className="py-2 text-right font-mono">{v.txval != null ? inr(v.txval) : ""}</td><td className="py-2 text-right font-mono">{v.iamt != null ? inr(v.iamt) : ""}</td>
                      <td className="py-2 text-right font-mono">{v.camt != null ? inr(v.camt) : ""}</td><td className="py-2 text-right font-mono">{v.samt != null ? inr(v.samt) : ""}</td></tr>
                  ))}
                </tbody>
              </table>
              <p className="text-xs text-gray-500 mt-3">Input credit comes from approved expenses that have the vendor's GSTIN and GST amount — match it with GSTR-2B. <Pill tone="amber">Have your CA review before filing</Pill></p>
            </CardContent>
          </Card>
        </>)}
      </div>
    </FinanceLayout>
  );
}
