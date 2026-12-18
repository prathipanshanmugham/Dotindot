// v4.1 Leave — the person's own leave (balances, ask, cancel) and the approver's screens.
import { useCallback, useEffect, useMemo, useState } from "react";
import api, { apiError } from "@/lib/api";
import { Pill, Empty, Field, fmtDate, ago } from "@/components/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { CalendarPlus, CalendarOff, Check, X, Plane } from "lucide-react";
import { toast } from "sonner";

export const STATUS_TONE = { pending: "amber", approved: "green", declined: "red", cancelled: "gray" };
export const STATUS_LABEL = { pending: "Waiting", approved: "Approved", declined: "Declined", cancelled: "Cancelled" };
const today = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
export const when = (r) => (r.from === r.to ? fmtDate(r.from) : `${fmtDate(r.from)} – ${fmtDate(r.to)}`) + (r.half ? ` (${r.half} half)` : "");
const days = (n) => `${n % 1 ? n.toFixed(1) : n} day${n === 1 ? "" : "s"}`;

export const BalanceTiles = ({ types }) => (
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="leave-balances">
    {types.map((t) => (
      <Card key={t.key} className="border-gray-200/80 shadow-sm"><CardContent className="p-4">
        <div className="text-xs font-medium text-gray-500">{t.label}</div>
        <div className="text-2xl font-bold font-mono text-gray-900 mt-1">{t.left == null ? "—" : t.left % 1 ? t.left.toFixed(1) : t.left}</div>
        <div className="text-[11px] text-gray-500 mt-0.5">{t.allowed == null ? `${days(t.used)} taken · no limit` : `left of ${t.allowed} · ${days(t.used)} taken${t.pending ? ` · ${days(t.pending)} waiting` : ""}`}</div>
        {!t.paid && <div className="text-[11px] text-amber-700 mt-1">Unpaid — deducted in payroll</div>}
      </CardContent></Card>
    ))}
  </div>
);

export const AskLeaveDialog = ({ open, onClose, onSent, types }) => {
  const [f, setF] = useState({ type: "", from: today(), to: today(), half: "", reason: "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setF({ type: types?.[0]?.key || "casual", from: today(), to: today(), half: "", reason: "" }); }, [open, types]);
  const t = (types || []).find((x) => x.key === f.type);
  const oneDay = f.from === f.to;
  const send = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/leave/requests", { ...f, half: oneDay ? f.half : "" });
      toast.success(`Asked for ${days(data.days)} — you'll hear back in your notifications`);
      onSent && onSent(); onClose();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md" data-testid="leave-ask-dialog">
        <DialogHeader><DialogTitle>Ask for leave</DialogTitle><DialogDescription>Weekly offs and holidays aren't counted. Your manager or Location CEO approves it.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field label="Type">
            <Select value={f.type} onValueChange={(v) => setF({ ...f, type: v, half: "" })}>
              <SelectTrigger data-testid="leave-type"><SelectValue /></SelectTrigger>
              <SelectContent>{(types || []).map((x) => <SelectItem key={x.key} value={x.key}>{x.label}{x.left != null ? ` · ${x.left} left` : ""}</SelectItem>)}</SelectContent>
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="From"><Input type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value, to: e.target.value > f.to ? e.target.value : f.to })} data-testid="leave-from" /></Field>
            <Field label="To"><Input type="date" value={f.to} min={f.from} onChange={(e) => setF({ ...f, to: e.target.value })} data-testid="leave-to" /></Field>
          </div>
          {oneDay && t?.half_day && (
            <Field label="How long">
              <Select value={f.half || "full"} onValueChange={(v) => setF({ ...f, half: v === "full" ? "" : v })}>
                <SelectTrigger data-testid="leave-half"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="full">Full day</SelectItem><SelectItem value="first">First half</SelectItem><SelectItem value="second">Second half</SelectItem></SelectContent>
              </Select>
            </Field>
          )}
          <Field label="Reason (optional)"><Textarea rows={2} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} placeholder="e.g. Family function in Madurai" /></Field>
        </div>
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button disabled={busy || !f.type} onClick={send} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="leave-send">{busy ? "Sending…" : "Ask for leave"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

/** My HR → Leave: balances, ask, my requests. */
export const MyLeave = () => {
  const [bal, setBal] = useState(null);
  const [reqs, setReqs] = useState(null);
  const [ask, setAsk] = useState(false);
  const load = useCallback(() => {
    api.get("/leave/balance").then((r) => setBal(r.data)).catch(() => {});
    api.get("/leave/requests").then((r) => setReqs(r.data.requests)).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);
  const cancel = async (r) => {
    try { await api.post(`/leave/requests/${r.id}/cancel`); toast.success("Request cancelled"); load(); } catch (e) { toast.error(apiError(e)); }
  };
  return (
    <div className="space-y-4" data-testid="my-leave">
      <div className="flex items-center justify-between gap-3">
        <div className="text-sm text-gray-500">{bal ? `Leave year ${fmtDate(bal.year_start)} – ${fmtDate(bal.year_end)}` : ""}</div>
        <Button onClick={() => setAsk(true)} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="leave-ask"><CalendarPlus className="h-4 w-4 mr-1.5" /> Ask for leave</Button>
      </div>
      {bal && <BalanceTiles types={bal.types} />}
      {reqs && reqs.length === 0 && <Empty icon={Plane} title="No leave yet" sub="When you need days off, ask here — your manager gets a notification." />}
      {reqs && reqs.length > 0 && (
        <Card className="border-gray-200/80 shadow-sm"><CardContent className="p-0 divide-y divide-gray-100">
          {reqs.map((r) => (
            <div key={r.id} className="p-4 flex flex-wrap items-start justify-between gap-3" data-testid={`my-leave-${r.id}`}>
              <div className="min-w-0">
                <div className="font-semibold text-gray-900">{r.type_label} · {days(r.days)}</div>
                <div className="text-sm text-gray-600">{when(r)}</div>
                {r.reason && <div className="text-xs text-gray-500 mt-0.5">{r.reason}</div>}
                {r.decided_by_name && <div className="text-xs text-gray-500 mt-0.5">{STATUS_LABEL[r.status]} by {r.decided_by_name}{r.note ? ` — “${r.note}”` : ""}</div>}
              </div>
              <div className="flex items-center gap-2">
                <Pill tone={STATUS_TONE[r.status]}>{STATUS_LABEL[r.status]}</Pill>
                {(r.status === "pending" || (r.status === "approved" && r.from > today())) && <Button size="sm" variant="ghost" className="text-gray-500" onClick={() => cancel(r)}>Cancel</Button>}
              </div>
            </div>
          ))}
        </CardContent></Card>
      )}
      <AskLeaveDialog open={ask} onClose={() => setAsk(false)} onSent={load} types={bal?.types} />
    </div>
  );
};

/** Approver: a request with Approve / Decline. */
export const RequestRow = ({ r, onDone }) => {
  const [declining, setDeclining] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const decide = async (approve) => {
    setBusy(true);
    try {
      await api.post(`/leave/requests/${r.id}/${approve ? "approve" : "decline"}`, { note });
      toast.success(approve ? `Approved — ${r.user_name} is notified` : "Declined");
      setDeclining(false); onDone && onDone();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <div className={`p-4 ${r.status === "pending" ? "bg-amber-50/30" : ""}`} data-testid={`leave-req-${r.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-semibold text-gray-900">{r.user_name} <span className="font-normal text-gray-500">· {r.type_label}</span></div>
          <div className="text-sm text-gray-700">{when(r)} · {days(r.days)}{!r.paid && <span className="text-amber-700"> · unpaid</span>}</div>
          {r.reason && <div className="text-xs text-gray-500 mt-0.5">“{r.reason}”</div>}
          <div className="text-[11px] text-gray-400 mt-0.5">Asked {ago(r.created_at)}{r.decided_by_name ? ` · ${STATUS_LABEL[r.status]} by ${r.decided_by_name}` : ""}</div>
        </div>
        {r.can_decide ? (
          <div className="flex gap-2 w-full sm:w-auto">
            <Button size="sm" disabled={busy} onClick={() => decide(true)} className="flex-1 sm:flex-none bg-emerald-600 hover:bg-emerald-700 text-white h-10 sm:h-8" data-testid={`leave-approve-${r.id}`}><Check className="h-4 w-4 mr-1" /> Approve</Button>
            <Button size="sm" disabled={busy} variant="outline" onClick={() => setDeclining(true)} className="flex-1 sm:flex-none h-10 sm:h-8" data-testid={`leave-decline-${r.id}`}><X className="h-4 w-4 mr-1" /> Decline</Button>
          </div>
        ) : <Pill tone={STATUS_TONE[r.status]}>{STATUS_LABEL[r.status]}</Pill>}
      </div>
      <Dialog open={declining} onOpenChange={setDeclining}>
        <DialogContent className="max-w-sm">
          <DialogHeader><DialogTitle>Decline {r.user_name}'s leave?</DialogTitle><DialogDescription>{when(r)}</DialogDescription></DialogHeader>
          <Textarea rows={3} value={note} onChange={(e) => setNote(e.target.value)} placeholder="A short reason (they'll see it)" />
          <DialogFooter><Button variant="outline" onClick={() => setDeclining(false)}>Back</Button>
            <Button disabled={busy} onClick={() => decide(false)} className="bg-red-600 hover:bg-red-700 text-white">Decline</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export const TeamBalances = () => {
  const [d, setD] = useState(null);
  useEffect(() => { api.get("/leave/team").then((r) => setD(r.data.people)).catch(() => setD([])); }, []);
  const cols = useMemo(() => (d?.[0]?.types || []).map((t) => [t.key, t.label]), [d]);
  if (!d) return null;
  if (!d.length) return <Empty icon={CalendarOff} title="Nobody to show" sub="People you approve leave for appear here." />;
  return (
    <Card className="border-gray-200/80 shadow-sm overflow-hidden"><CardContent className="p-0 overflow-x-auto">
      <table className="w-full text-sm" data-testid="leave-team">
        <thead><tr className="bg-gray-50 text-xs text-gray-500"><th className="text-left font-semibold px-4 py-2">Person</th>{cols.map(([k, l]) => <th key={k} className="text-right font-semibold px-3 py-2 whitespace-nowrap">{l}</th>)}</tr></thead>
        <tbody>{d.map((p) => (
          <tr key={p.id} className="border-t border-gray-100"><td className="px-4 py-2 font-medium text-gray-900 whitespace-nowrap">{p.name}</td>
            {p.types.map((t) => <td key={t.key} className="px-3 py-2 text-right font-mono">{t.left == null ? <span className="text-gray-400">{t.used}</span> : <span className={t.left <= 1 ? "text-red-600" : ""}>{t.left}</span>}</td>)}</tr>
        ))}</tbody>
      </table>
    </CardContent></Card>
  );
};

export const LeaveTypesEditor = () => {
  const [s, setS] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get("/leave/settings").then((r) => setS(r.data)).catch(() => {}); }, []);
  if (!s) return null;
  const set = (i, k, v) => setS({ ...s, types: s.types.map((t, j) => (j === i ? { ...t, [k]: v } : t)) });
  const save = async () => {
    setBusy(true);
    try { setS((await api.put("/leave/settings", s)).data); toast.success("Leave types saved"); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="leave-types"><CardContent className="p-4 space-y-3">
      {s.types.map((t, i) => (
        <div key={i} className="grid grid-cols-2 sm:grid-cols-[1fr_110px_auto_auto_auto] gap-2 items-center border-b border-gray-100 pb-3">
          <Input value={t.label} onChange={(e) => set(i, "label", e.target.value)} className="col-span-2 sm:col-span-1" />
          <Input type="number" inputMode="decimal" placeholder="No limit" value={t.days ?? ""} onChange={(e) => set(i, "days", e.target.value === "" ? null : Number(e.target.value))} aria-label="Days per year" />
          <label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={t.paid} onChange={(e) => set(i, "paid", e.target.checked)} /> Paid</label>
          <label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={t.half_day} onChange={(e) => set(i, "half_day", e.target.checked)} /> Half days</label>
          <label className="text-xs flex items-center gap-1.5"><input type="checkbox" checked={t.active !== false} onChange={(e) => set(i, "active", e.target.checked)} /> In use</label>
        </div>
      ))}
      <div className="flex flex-wrap gap-2 items-center">
        <Button variant="outline" onClick={() => setS({ ...s, types: [...s.types, { key: "", label: "New leave type", days: 0, paid: true, half_day: false, active: true }] })}>Add a type</Button>
        <label className="text-sm text-gray-600 flex items-center gap-2">Leave year starts in
          <select className="h-9 rounded-md border border-gray-200 px-2 text-sm" value={s.year_start_month} onChange={(e) => setS({ ...s, year_start_month: Number(e.target.value) })}>
            {["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"].map((m, i) => <option key={m} value={i + 1}>{m}</option>)}
          </select>
        </label>
        <Button onClick={save} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white ml-auto">Save</Button>
      </div>
    </CardContent></Card>
  );
};
