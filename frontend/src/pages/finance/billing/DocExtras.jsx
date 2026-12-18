// v4.1 Invoice page extras: payment link, reminders, and the client's signature on a quotation.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { apiError } from "@/lib/api";
import { shareOrCopy } from "@/lib/native";
import { Pill, fmtDateTime } from "@/components/kit";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { BellRing, CreditCard, Mail, MessageCircle, PenLine, FolderKanban } from "lucide-react";
import { toast } from "sonner";

export const PayLinkButton = ({ doc, onMade }) => {
  const [busy, setBusy] = useState(false);
  const make = async () => {
    setBusy(true);
    try {
      const { data } = await api.post(`/billing/docs/${doc.id}/payment-link`);
      await shareOrCopy({ title: `Pay ${doc.number}`, text: `Pay ${doc.number} online`, url: data.short_url, copied: "Payment link copied — send it to the client" });
      onMade && onMade();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Button size="sm" variant="outline" onClick={make} disabled={busy} className="w-full" data-testid="billing-pay-link">
      <CreditCard className="h-3.5 w-3.5 mr-1.5" /> {busy ? "Making link…" : "Online payment link"}
    </Button>
  );
};

export const ReminderCard = ({ doc, canManage, onChanged }) => {
  const [r, setR] = useState(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => api.get(`/billing/docs/${doc.id}/reminder`).then((x) => setR(x.data)).catch(() => setR(null)), [doc.id]);
  useEffect(() => { load(); }, [load, doc.status, doc.payments?.length]);
  if (!r) return null;
  const send = async (channels) => {
    setBusy(channels.join());
    try {
      const { data } = await api.post(`/billing/docs/${doc.id}/remind`, { channels });
      const failed = data.results.filter((x) => x.status !== "sent");
      if (data.sent) toast.success(`Reminder sent by ${data.results.filter((x) => x.status === "sent").map((x) => x.channel).join(" and ")}`);
      if (failed.length) toast.error(failed.map((x) => `${x.channel}: ${x.error}`).join(" · "));
      load(); onChanged && onChanged();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(""); }
  };
  const switchAuto = async (on) => {
    try { await api.put(`/billing/docs/${doc.id}/reminders`, { off: !on }); load(); } catch (e) { toast.error(apiError(e)); }
  };
  const open = !["draft", "cancelled", "paid"].includes(doc.status) && r.balance > 0;
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="billing-reminders">
      <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
        <CardTitle className="text-sm font-semibold flex items-center gap-2"><BellRing className="h-4 w-4 text-[#F26B21]" /> Reminders</CardTitle>
        {open && canManage && <label className="flex items-center gap-2 text-xs text-gray-500">Automatic <Switch checked={!r.reminders_off} onCheckedChange={switchAuto} data-testid="billing-auto-remind" /></label>}
      </CardHeader>
      <CardContent className="pt-0 space-y-2">
        {open && canManage && (
          <div className="grid grid-cols-2 gap-2">
            <Button size="sm" variant="outline" disabled={!r.email_ready || !r.email || !!busy} onClick={() => send(["email"])} data-testid="billing-remind-email"
              title={!r.email ? "No email on this invoice or client" : !r.email_ready ? "Set up email in Settings → Messages & payments" : ""}><Mail className="h-3.5 w-3.5 mr-1.5" /> Email</Button>
            {r.whatsapp_ready
              ? <Button size="sm" variant="outline" disabled={!r.phone || !!busy} onClick={() => send(["whatsapp"])} data-testid="billing-remind-wa"><MessageCircle className="h-3.5 w-3.5 mr-1.5" /> WhatsApp</Button>
              : <a href={r.wa_link} target="_blank" rel="noreferrer" className="inline-flex items-center justify-center h-8 rounded-md border border-input text-xs font-medium hover:bg-gray-50" data-testid="billing-remind-wa-link"><MessageCircle className="h-3.5 w-3.5 mr-1.5 text-emerald-600" /> WhatsApp</a>}
          </div>
        )}
        {open && !r.email_ready && !r.whatsapp_ready && canManage && <p className="text-[11px] text-gray-500">Automatic reminders need email or WhatsApp set up in <Link to="/settings/messaging" className="text-[#F26B21] font-semibold">Settings → Messages & payments</Link>. The WhatsApp button opens a ready message you send yourself.</p>}
        {(r.reminders || []).length === 0 ? <p className="text-xs text-gray-400">No reminders sent yet.</p> : (
          <ul className="space-y-1 text-xs text-gray-600">
            {r.reminders.slice().reverse().slice(0, 6).map((x, i) => (
              <li key={i} className="flex items-center gap-2"><Pill tone={x.status === "sent" ? "green" : x.status === "failed" ? "red" : "gray"}>{x.channel}</Pill>
                <span className="text-gray-400">{fmtDateTime(x.at)}</span>{x.error && <span className="text-red-600 truncate">{x.error}</span>}</li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
};

export const SignedCard = ({ doc }) => {
  const s = doc.signature;
  if (!s && !doc.project_id) return null;
  return (
    <Card className="border-emerald-200 bg-emerald-50/40 shadow-sm" data-testid="billing-signature">
      <CardHeader className="pb-2"><CardTitle className="text-sm font-semibold flex items-center gap-2"><PenLine className="h-4 w-4 text-emerald-600" /> {s ? "Signed by the client" : "Accepted"}</CardTitle></CardHeader>
      <CardContent className="pt-0 space-y-2 text-xs text-gray-600">
        {s?.image && <img src={s.image} alt="Client signature" className="h-16 bg-white rounded-lg border border-emerald-100 px-2" />}
        {s && <div><b className="text-gray-900">{s.name}</b>{s.designation ? `, ${s.designation}` : ""}{s.email ? ` · ${s.email}` : ""}</div>}
        {s && <div>{fmtDateTime(s.signed_at)} · {s.via === "portal" ? "client portal" : "share link"} · IP {s.ip || "—"}</div>}
        {s?.fingerprint && <div className="font-mono text-[10.5px] text-gray-500 [overflow-wrap:anywhere]" title="SHA-256 of what was signed">Fingerprint {s.fingerprint}</div>}
        {doc.project_id && <Link to={`/projects/${doc.project_id}`} className="inline-flex items-center gap-1.5 font-semibold text-[#F26B21]" data-testid="billing-project-link"><FolderKanban className="h-3.5 w-3.5" /> Open the project</Link>}
      </CardContent>
    </Card>
  );
};

/** Billing list: invoices due a reminder today, with a one-tap WhatsApp message for each. */
export const RemindersToday = () => {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(false);
  useEffect(() => { api.get("/reminders/today").then((r) => setD(r.data)).catch(() => setD(null)); }, []);
  if (!d || d.items.length === 0) return null;
  const due = d.items.filter((x) => !x.sent_today);
  return (
    <div className="rounded-xl border border-orange-200 bg-[#FFF7ED] px-4 py-3" data-testid="reminders-today">
      <button type="button" className="w-full flex items-center justify-between gap-3 text-left" onClick={() => setOpen(!open)}>
        <span className="text-sm font-semibold text-gray-900 flex items-center gap-2"><BellRing className="h-4 w-4 text-[#F26B21]" /> {due.length} payment reminder{due.length === 1 ? "" : "s"} for today</span>
        <span className="text-xs font-semibold text-[#C2410C]">{open ? "Hide" : "Show"}</span>
      </button>
      {open && (
        <ul className="mt-3 divide-y divide-orange-100">
          {d.items.map((x) => (
            <li key={x.id} className="py-2 flex flex-wrap items-center gap-2 justify-between">
              <Link to={`/finance/billing/${x.id}`} className="min-w-0 text-sm"><span className="font-mono font-semibold text-gray-900">{x.number}</span> <span className="text-gray-600">{x.client_name}</span>
                <span className="block text-xs text-gray-500">₹{Math.round(x.balance).toLocaleString("en-IN")} · {x.stage === "overdue" ? "overdue" : x.stage === "due" ? "due today" : "due soon"}{x.sent_today ? " · sent today" : ""}</span></Link>
              <a href={x.wa_link} target="_blank" rel="noreferrer" className="inline-flex items-center h-9 px-3 rounded-lg bg-emerald-600 text-white text-xs font-semibold" data-testid={`reminder-wa-${x.id}`}><MessageCircle className="h-3.5 w-3.5 mr-1.5" /> WhatsApp</a>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
};
