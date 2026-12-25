// Projects with a repeating fee and no plan: finished ones nobody bills any more, and running ones billed by hand. Each row is a filled-in plan to
// check; nothing starts until the button is pressed.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { localISO } from "@/lib/dates";
import { CYCLES, rupees, toMonthly } from "@/lib/revenue";
import { Empty, Pill, Spinner } from "@/components/kit";
import { ChoiceSelect } from "@/components/Combo";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { AlertTriangle, CheckCircle2, Repeat } from "lucide-react";
import { WAYS, day, farOff } from "./planKit";

export default function FinishedProjects({ open, onOpenChange, onStarted }) {
  const [rows, setRows] = useState(null);
  const [auto, setAuto] = useState("draft");
  const [busy, setBusy] = useState(false);
  const load = () => api.get("/plans/suggestions").then((r) => setRows(r.data.projects.map((p) => ({ ...p, on: p.finished, amount: String(p.amount), error: "" })))).catch((e) => { setRows([]); toast.error(apiError(e)); });
  useEffect(() => { if (open) { setRows(null); setAuto("draft"); load(); } }, [open]);
  const set = (id, patch) => setRows((all) => all.map((r) => (r.project_id === id ? { ...r, ...patch, error: "" } : r)));
  const picked = (rows || []).filter((r) => r.on);
  const ready = picked.filter((r) => Number(r.amount) > 0 && r.next_bill_date && r.name.trim());

  const start = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/plans/bulk", { plans: ready.map((r) => ({ client_id: r.client_id, project_id: r.project_id, name: r.name, amount: Number(r.amount), cycle: r.cycle, service: r.service,
        next_bill_date: r.next_bill_date, start_date: r.start_date && r.start_date <= r.next_bill_date ? r.start_date : null, auto })) });
      const bad = Object.fromEntries(data.results.filter((x) => x.error).map((x) => [x.project_id, x.error]));
      if (data.started) toast.success(`${data.started} plan${data.started === 1 ? "" : "s"} started${data.bills ? `, ${data.bills} bill${data.bills === 1 ? "" : "s"} made today` : ""}`);
      onStarted?.();
      const left = rows.filter((r) => !r.on || bad[r.project_id]).map((r) => ({ ...r, error: bad[r.project_id] || "" }));
      setRows(left);
      if (!Object.keys(bad).length) onOpenChange(false);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const skip = async (r) => {
    try { await api.post(`/plans/suggestions/${r.project_id}/skip`); setRows((all) => all.filter((x) => x.project_id !== r.project_id)); onStarted?.(); toast.success(`${r.project} won't be suggested again`); } catch (e) { toast.error(apiError(e)); }
  };

  const total = ready.reduce((s, r) => s + toMonthly(r.amount, r.cycle), 0), today = localISO();
  // the ones that don't run yet join the MRR with their first bill
  const already = ready.reduce((s, r) => s + ((r.start_date && r.start_date <= r.next_bill_date ? r.start_date : r.next_bill_date) <= today ? toMonthly(r.amount, r.cycle) : 0), 0);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl sm:max-h-[90vh] sm:overflow-y-auto" data-testid="finished-projects">
        <DialogHeader>
          <DialogTitle>Projects with a repeating fee</DialogTitle>
          <DialogDescription>Check the fee and the first bill of each one. Take the tick off where the client doesn't pay any more.</DialogDescription>
        </DialogHeader>
        {!rows ? <Spinner className="h-40" /> : rows.length === 0 ? <Empty icon={CheckCircle2} title="Nothing left to do" sub="Every repeating fee has a plan." /> : (
          <div className="space-y-3">
            {rows.map((r) => (
              <div key={r.project_id} className={`rounded-xl border p-3 sm:p-4 ${r.on ? "border-orange-200 bg-[#FFFBF7]" : "border-gray-200 bg-white"}`} data-testid={`finished-${r.project_id}`}>
                <div className="flex items-start gap-3">
                  <Checkbox className="mt-1 h-5 w-5" checked={r.on} onCheckedChange={(x) => set(r.project_id, { on: !!x })} aria-label={`Start a plan for ${r.project}`} data-testid={`finished-on-${r.project_id}`} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-start justify-between gap-2 flex-wrap">
                      <div className="min-w-0"><div className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{r.client}</div>
                        <Link to={`/projects/${r.project_id}`} className="text-xs text-gray-500 hover:text-[#F26B21] [overflow-wrap:anywhere]">{r.project}</Link></div>
                      <Pill tone={r.finished ? "gray" : "blue"}>{r.finished ? "Finished, not billed any more" : "Running, billed by hand"}</Pill>
                    </div>
                    {r.on && (
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 mt-3">
                        <div className="space-y-1 col-span-2 sm:col-span-4"><Label className="text-xs text-gray-600">Plan name</Label><Input value={r.name} maxLength={120} onChange={(e) => set(r.project_id, { name: e.target.value })} /></div>
                        <div className="space-y-1"><Label className="text-xs text-gray-600">Each time (₹)</Label><Input type="number" min="0" inputMode="decimal" className="font-mono" value={r.amount} onChange={(e) => set(r.project_id, { amount: e.target.value })} data-testid={`finished-amount-${r.project_id}`} /></div>
                        <div className="space-y-1"><Label className="text-xs text-gray-600">Every</Label><ChoiceSelect value={r.cycle} onChange={(x) => set(r.project_id, { cycle: x })} options={CYCLES} /></div>
                        <div className="space-y-1 col-span-2"><Label className="text-xs text-gray-600">First bill is for the period from</Label><Input type="date" value={r.next_bill_date} onChange={(e) => set(r.project_id, { next_bill_date: e.target.value })} data-testid={`finished-next-${r.project_id}`} /></div>
                      </div>
                    )}
                    {r.on && r.late && <p className="text-xs text-amber-800 mt-2">No bill was made for {day(r.next_bill_date)} yet. It's made as soon as you start the plan.</p>}
                    {r.on && farOff(r.next_bill_date, r.cycle) > 0 && <p className="text-xs text-amber-800 mt-2" data-testid={`finished-far-${r.project_id}`}>The first bill comes only in {farOff(r.next_bill_date, r.cycle)} months. Is the date right?</p>}
                    {r.on && !r.has_email && auto === "send" && <p className="text-xs text-amber-800 mt-2 flex items-start gap-1"><AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-px" />This client has no email address yet, so the bill will wait as a draft.</p>}
                    {r.error && <p className="text-xs text-red-700 mt-2" role="alert">{r.error}</p>}
                    {!r.on && <button type="button" onClick={() => skip(r)} className="text-xs font-semibold text-gray-500 hover:text-[#F26B21] mt-2 min-h-[28px]" data-testid={`finished-skip-${r.project_id}`}>Don't suggest this again</button>}
                  </div>
                </div>
              </div>
            ))}
            {picked.length > 0 && (
              <div className="space-y-1.5 pt-1">
                <Label>What happens to each bill?</Label>
                <ChoiceSelect value={auto} onChange={setAuto} options={WAYS.map(([k, l]) => [k, l])} testid="finished-auto" />
                <p className="text-xs text-gray-600" data-testid="finished-total"><Repeat className="h-3.5 w-3.5 inline -mt-0.5 mr-1 text-[#F26B21]" />{ready.length} plan{ready.length === 1 ? "" : "s"} = {rupees(total)} MRR, {rupees(total * 12)} a year{already < total ? `. ${already > 0 ? `${rupees(already)} of it counts now, the rest` : "Each one counts"} from its first bill.` : ""}</p>
              </div>
            )}
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{rows?.length ? "Later" : "Close"}</Button>
          {!!rows?.length && <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" disabled={busy || !ready.length || ready.length !== picked.length} onClick={start} data-testid="finished-start">{busy ? "Starting…" : `Start ${ready.length || ""} plan${ready.length === 1 ? "" : "s"}`}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** The nudge on the plans page and on MRR & ARR. */
export const FinishedNudge = ({ count, worth, onOpen }) => (
  <div className="rounded-xl border border-orange-200 bg-[#FFF7ED] px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-3" data-testid="finished-nudge">
    <div className="min-w-0 flex-1 text-sm text-gray-800"><b>{count} finished project{count === 1 ? " still has" : "s still have"} a repeating fee</b>, worth {rupees(worth)} a year. Nobody bills {count === 1 ? "it" : "them"} any more.</div>
    <Button size="sm" className="bg-[#F26B21] hover:bg-[#E05A10] text-white shrink-0" onClick={onOpen} data-testid="finished-open">Check and start plans</Button>
  </div>
);
