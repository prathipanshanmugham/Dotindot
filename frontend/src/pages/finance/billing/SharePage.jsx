// v3.2 — public view of a quotation / invoice via its share link (no login).
// v4.1 — clients sign quotations here, and pay invoices (UPI app / QR, or Razorpay — marked paid automatically).
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import axios from "axios";
import { apiError } from "@/lib/api";
import { toast } from "sonner";
import { DotindotWordmark } from "@/components/DotindotLogo";
import { money, STATUS_LABEL, STATUS_TONE, TYPE_LABEL } from "./billingKit";
import { CouldntLoad, Pill, fmtDate } from "@/components/kit";
import { Button } from "@/components/ui/button";
import SignForm from "@/components/SignForm";
import { isTouch } from "@/lib/native";
import { Download, CheckCircle2, Smartphone, CreditCard, PenLine } from "lucide-react";
import { API_ROOT } from "@/lib/base";

const API = API_ROOT;

export default function SharePage() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [pay, setPay] = useState(null);
  const [paying, setPaying] = useState(false);
  const load = () => axios.get(`${API}/share/billing/${token}`).then((r) => {
    setData(r.data);
    if (["invoice", "proforma"].includes(r.data.doc.type)) axios.get(`${API}/share/billing/${token}/pay-options`).then((p) => setPay(p.data)).catch(() => setPay(null));
    setErr(null);
  }).catch((e) => {
    const gone = !!e.response && e.response.status < 500;     // the server says no; anything else is a bad line or a restart
    setErr({ gone, text: gone ? (typeof e.response.data?.detail === "string" ? e.response.data.detail : "This link isn't valid") : apiError(e) });
  });
  useEffect(() => {
    setPay(null);
    // back from Razorpay: confirm the payment (the server checks Razorpay's signature and asks Razorpay what was paid)
    const q = new URLSearchParams(window.location.search);
    if (q.get("razorpay_payment_id") && q.get("razorpay_signature")) {
      const body = Object.fromEntries(["razorpay_payment_id", "razorpay_payment_link_id", "razorpay_payment_link_reference_id", "razorpay_payment_link_status", "razorpay_signature"].map((k) => [k, q.get(k) || ""]));
      axios.post(`${API}/share/billing/${token}/pay/confirm`, body)
        .then(() => toast.success("Payment received — thank you!"))
        .catch((e) => toast.error(e.response?.data?.detail || "We couldn't confirm the payment yet — it will show once Razorpay tells us"))
        .finally(() => { window.history.replaceState(null, "", window.location.pathname); load(); });
    } else {
      load();
    }
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  const payOnline = async () => {
    setPaying(true);
    try { const { data: r } = await axios.post(`${API}/share/billing/${token}/pay`); window.location.href = r.short_url; }
    catch (e) { toast.error(e.response?.data?.detail || "Online payment isn't available right now"); setPaying(false); }
  };
  const pdf = async () => {
    try { const r = await axios.get(`${API}/share/billing/${token}/pdf`, { responseType: "blob" }); const u = URL.createObjectURL(r.data); const a = document.createElement("a"); a.href = u; a.download = `${data.doc.number.replace(/\//g, "-")}.pdf`; a.click(); URL.revokeObjectURL(u); } catch { toast.error("Couldn't download the PDF"); }
  };
  const accept = async (body) => {
    setBusy(true);
    try { await axios.post(`${API}/share/billing/${token}/accept`, body); toast.success("Thank you — the quotation is signed and accepted"); load(); }
    catch (e) { toast.error(e.response?.data?.detail || "Couldn't accept"); } finally { setBusy(false); }
  };
  if (err && !data) return err.gone
    ? <div className="min-h-screen flex items-center justify-center text-gray-500 text-sm p-6 text-center" data-testid="share-error">{err.text}</div>
    : <CouldntLoad error={err.text} onRetry={load} className="min-h-screen" />;
  if (!data) return <div className="min-h-screen flex items-center justify-center"><div className="h-8 w-8 rounded-full border-2 border-[#F26B21] border-t-transparent animate-spin" /></div>;
  const { doc: d, company: co } = data;
  const isGst = d.tax_mode === "gst_intra" || d.tax_mode === "gst_inter";
  return (
    <div className="min-h-screen bg-[#F7F7F8] py-8 px-4" data-testid="share-page">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center justify-between">{co.logo ? <img src={co.logo} alt={co.legal_name} className="h-10 object-contain" /> : <DotindotWordmark className="h-7" />}
          <Button size="sm" variant="outline" onClick={pdf} data-testid="share-pdf"><Download className="h-3.5 w-3.5 mr-1.5" /> PDF</Button></div>
        <div className="rounded-2xl bg-white border border-gray-200 shadow-sm p-6 space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><div className="text-xs font-bold uppercase tracking-widest text-gray-400">{TYPE_LABEL[d.type]}</div><h1 className="text-2xl font-bold font-mono text-gray-900">{d.number}</h1>{d.title && <p className="text-gray-700 mt-1">{d.title}</p>}</div>
            <div className="text-right text-sm text-gray-600"><Pill tone={STATUS_TONE[d.status]}>{STATUS_LABEL[d.status]}</Pill><div className="mt-2">Dated {fmtDate(d.date)}</div>{d.valid_until && <div>Valid until {fmtDate(d.valid_until)}</div>}{d.due_date && <div>Due {fmtDate(d.due_date)}</div>}</div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-sm"><div><div className="text-[11px] font-bold uppercase tracking-widest text-gray-400 mb-1">From</div><div className="font-semibold">{co.legal_name}</div>{co.gstin && <div className="text-xs text-gray-500 font-mono">GSTIN {co.gstin}</div>}<div className="text-xs text-gray-500">{co.email}{co.phone ? ` · ${co.phone}` : ""}</div></div>
            <div><div className="text-[11px] font-bold uppercase tracking-widest text-gray-400 mb-1">To</div><div className="font-semibold">{d.bill_to.company || d.bill_to.name}</div>{d.bill_to.company && d.bill_to.name && <div>{d.bill_to.name}</div>}{d.bill_to.gstin && <div className="text-xs text-gray-500 font-mono">GSTIN {d.bill_to.gstin}</div>}</div></div>
          <div className="sm:hidden divide-y divide-gray-100 border-y border-gray-200" data-testid="share-lines-mobile">{d.items.map((it) => (
            <div key={it.id} className="py-3 text-sm">
              <div className="flex items-start justify-between gap-3"><div className="min-w-0"><div className="font-medium text-gray-900 [overflow-wrap:anywhere]">{it.description}</div>{it.details && <div className="text-xs text-gray-500">{it.details}</div>}</div>
                <div className="font-mono font-semibold whitespace-nowrap">{money(it.net, d.currency)}</div></div>
              <div className="mt-1 text-xs text-gray-500 font-mono">{it.qty} {it.unit} × {money(it.unit_price, d.currency)}</div>
            </div>))}</div>
          <table className="hidden sm:table w-full text-sm" data-testid="share-lines"><thead><tr className="text-[11px] text-gray-500 border-b border-gray-200"><th className="text-left font-semibold py-2">Description</th><th className="text-right font-semibold py-2">Qty</th><th className="text-right font-semibold py-2">Rate</th><th className="text-right font-semibold py-2">Amount</th></tr></thead>
            <tbody>{d.items.map((it) => <tr key={it.id} className="border-b border-gray-100 align-top"><td className="py-2"><div className="font-medium text-gray-900">{it.description}</div>{it.details && <div className="text-xs text-gray-500">{it.details}</div>}</td><td className="py-2 text-right font-mono">{it.qty} <span className="text-xs text-gray-400">{it.unit}</span></td><td className="py-2 text-right font-mono">{money(it.unit_price, d.currency)}</td><td className="py-2 text-right font-mono">{money(it.net, d.currency)}</td></tr>)}</tbody></table>
          <div className="flex justify-end"><div className="w-full sm:w-72 text-sm space-y-1">
            <R l="Subtotal" v={money(d.subtotal, d.currency)} />{d.discount_total > 0 && <R l="Discount" v={`− ${money(d.discount_total, d.currency)}`} />}{isGst && <R l="Taxable" v={money(d.taxable, d.currency)} />}
            {d.cgst > 0 && <><R l="CGST" v={money(d.cgst, d.currency)} /><R l="SGST" v={money(d.sgst, d.currency)} /></>}{d.igst > 0 && <R l="IGST" v={money(d.igst, d.currency)} />}{d.round_off_amount !== 0 && <R l="Round off" v={money(d.round_off_amount, d.currency)} />}
            <div className="flex justify-between border-t border-gray-200 pt-2 text-lg font-bold"><span>Total</span><span className="font-mono" data-testid="share-total">{money(d.total, d.currency)}</span></div>
            {d.balance != null && !d.became && (d.paid > 0 || d.credited > 0) && <>{d.paid > 0 && <R l="Paid" v={money(d.paid, d.currency)} />}{d.credited > 0 && <R l="Credit note" v={money(d.credited, d.currency)} />}
              <div className="flex justify-between font-semibold" data-testid="share-balance"><span>Balance due</span><span className="font-mono">{money(Math.max(d.balance, 0), d.currency)}</span></div></>}
            <div className="text-xs text-gray-400 text-right">{d.amount_words}</div></div></div>
          {d.terms?.length > 0 && <div><div className="text-[11px] font-bold uppercase tracking-widest text-gray-400 mb-1">Terms & conditions</div><ol className="list-decimal pl-5 text-xs text-gray-600 space-y-1">{d.terms.map((t, i) => <li key={i}>{t.title ? <b>{t.title}. </b> : null}{t.text}</li>)}</ol></div>}
          {d.notes && <p className="text-sm text-gray-600">{d.notes}</p>}
        </div>
        {d.became && (
          <div className="rounded-2xl bg-white border border-gray-200 p-4 text-sm text-gray-700" data-testid="share-became">
            This {TYPE_LABEL[d.type].toLowerCase()} became {TYPE_LABEL[d.became.type].toLowerCase()} <b className="font-mono">{d.became.number}</b>. {d.became.path
              ? <Link to={d.became.path} className="font-semibold text-[#F26B21]" data-testid="share-became-link">Open {d.became.number}</Link> : "We'll send it to you soon. There's nothing to pay here."}
          </div>
        )}
        {pay?.can_pay && (
          <div className="rounded-2xl bg-white border border-[#F26B21]/40 shadow-sm p-6 space-y-4" data-testid="share-pay">
            <div className="flex items-end justify-between gap-3">
              <div><div className="text-xs font-bold uppercase tracking-widest text-gray-400">Amount due</div><div className="text-3xl font-bold font-mono text-gray-900">{money(pay.balance, d.currency)}</div></div>
              {d.due_date && <div className="text-sm text-gray-500 text-right">Due {fmtDate(d.due_date)}</div>}
            </div>
            <div className="grid gap-2 sm:grid-cols-2">
              {pay.upi && isTouch() && (
                <a href={pay.upi} className="flex items-center justify-center gap-2 h-12 rounded-xl bg-gray-900 text-white font-semibold" data-testid="share-pay-upi">
                  <Smartphone className="h-4 w-4" /> Pay with a UPI app
                </a>
              )}
              {pay.online && (
                <Button onClick={payOnline} disabled={paying} className="h-12 rounded-xl bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold" data-testid="share-pay-online">
                  <CreditCard className="h-4 w-4 mr-1.5" /> {paying ? "Opening…" : "Pay online — card, UPI, net banking"}
                </Button>
              )}
            </div>
            {pay.upi && !isTouch() && (
              <div className="flex items-center gap-4" data-testid="share-pay-qr">
                <img src={`${API}/share/billing/${token}/upi.svg`} alt="UPI QR code" className="h-36 w-36 rounded-lg border border-gray-200" />
                <div className="text-sm text-gray-600">Scan with any UPI app (GPay, PhonePe, Paytm, BHIM).<div className="font-mono text-gray-900 mt-1">{pay.upi_id}</div></div>
              </div>
            )}
            {pay.upi && <p className="text-xs text-gray-500">Paid by UPI? It shows here once we record it{pay.online ? " — online payments update straight away" : ""}.</p>}
          </div>
        )}
        {d.type === "quotation" && d.status === "sent" && (
          <div className="rounded-2xl bg-white border border-[#F26B21]/40 shadow-sm p-6 space-y-3" data-testid="share-accept">
            <h2 className="font-semibold text-gray-900 flex items-center gap-2"><PenLine className="h-4 w-4 text-[#F26B21]" /> Sign and accept this quotation</h2>
            <p className="text-sm text-gray-600">Sign with your finger or mouse, or type your name. We'll get started right away and send you a signed copy.</p>
            <SignForm total={money(d.total, d.currency)} busy={busy} onSubmit={accept} />
          </div>
        )}
        {d.status === "accepted" && (
          <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-4 text-sm text-emerald-900 space-y-2" data-testid="share-accepted">
            <div className="flex items-center gap-2 font-semibold"><CheckCircle2 className="h-4 w-4" /> {d.signature ? "Signed" : "Accepted"} by {d.signature?.name || d.accepted_by} on {fmtDate(d.accepted_at)}. Thank you!</div>
            {d.signature?.image && <img src={d.signature.image} alt="Signature" className="h-16 bg-white rounded-lg border border-emerald-100 px-2" />}
            {d.signature?.fingerprint && <div className="text-[11px] text-emerald-700 font-mono [overflow-wrap:anywhere]">Document fingerprint {d.signature.fingerprint.slice(0, 32)}…</div>}
          </div>
        )}
        {d.type === "invoice" && d.status === "paid" && <div className="rounded-2xl bg-emerald-50 border border-emerald-200 p-4 text-sm text-emerald-800 flex items-center gap-2" data-testid="share-paid"><CheckCircle2 className="h-4 w-4" /> Paid in full. Thank you!</div>}
        <p className="text-center text-xs text-gray-400">{co.legal_name} · {co.website}</p>
      </div>
    </div>
  );
}
const R = ({ l, v }) => <div className="flex justify-between text-gray-600"><span>{l}</span><span className="font-mono text-gray-900">{v}</span></div>;
