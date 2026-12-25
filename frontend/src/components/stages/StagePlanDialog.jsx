// The payment plan of a project: its stages, what is billed for each, and which ones the client approves.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { rupees } from "@/lib/revenue";
import { Field } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ArrowDown, ArrowUp, ChevronDown, Lock, Plus, Trash2 } from "lucide-react";
import { Choices } from "@/pages/finance/plans/PlanForm";
import { billNews } from "@/pages/finance/plans/planKit";
import { PLANS, split } from "./stageKit";

const row = (x = {}) => ({ key: Math.random().toString(36).slice(2), title: "", amount: "", due_date: "", details: "", link: "", needs_ok: true, bill_now: false, ...x });

export default function StagePlanDialog({ open, onOpenChange, project, data, onSaved }) {
  const [rows, setRows] = useState([]);
  const [bills, setBills] = useState("draft");
  const [openRow, setOpenRow] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    if (!open || !data) return;
    setProblem(""); setOpenRow(""); setBusy(false);
    setBills(data.bills || "draft");
    setRows(data.stages.map((s) => row({ ...s, key: s.id, amount: s.amount ? String(s.amount) : "", due_date: s.due_date || "", billed: !!s.bill, agreed: ["asked", "approved"].includes(s.state) })));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!data) return null;
  const set = (key, patch) => { setProblem(""); setRows((all) => all.map((r) => (r.key === key ? { ...r, ...patch } : r))); };
  const move = (i, d) => setRows((all) => { const out = [...all]; [out[i], out[i + d]] = [out[i + d], out[i]]; return out; });
  const free = rows.every((r) => !r.billed && !r.agreed && !r.done);
  const total = rows.reduce((s, r) => s + (Number(r.amount) || 0), 0);
  const gap = Math.round(data.value - total);
  const fill = (plan) => {
    const parts = split(data.value, plan.map((p) => p[1]));
    setRows(plan.map(([title, , ok], i) => row({ title, needs_ok: ok, amount: parts[i] ? String(parts[i]) : "", bill_now: i === 0 && !ok && data.can_bill && parts[i] > 0 })));
  };

  const save = async () => {
    const kept = rows.filter((r) => r.title.trim() || r.id);
    if (kept.some((r) => !r.title.trim())) return setProblem("Every stage needs a name");
    setBusy(true);
    try {
      const { data: d } = await api.put(`/projects/${project.id}/stages`, { bills, stages: kept.map((r) => ({ id: r.id || null, title: r.title, due_date: r.due_date || null, amount: Number(r.amount) || 0, details: r.details, link: r.link,
        needs_ok: r.needs_ok, bill_now: !!r.bill_now && !r.billed && !r.needs_ok && Number(r.amount) > 0 })) });
      const news = (d.made || []).map(billNews).join(". ");
      (d.made?.some((b) => b.problem || b.why) ? toast.warning : toast.success)(news ? `Stages saved. ${news}` : "Stages saved");
      onSaved(d);
      onOpenChange(false);
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(false); }
    return undefined;
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl sm:max-h-[90vh] sm:overflow-y-auto" data-testid="stage-plan">
        <DialogHeader><DialogTitle>Stages and payments</DialogTitle><DialogDescription>When the client approves a stage, its bill is made. Amounts are before GST.</DialogDescription></DialogHeader>
        <div className="space-y-4">
          {free && data.value > 0 && (
            <Field label={`Split ${rupees(data.value)} into`}>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" data-testid="stage-templates">
                {PLANS.map(([name, sub, plan]) => (
                  <button key={name} type="button" onClick={() => fill(plan)} className="rounded-xl border border-gray-200 bg-white px-3 py-2.5 text-left hover:border-[#F26B21]" data-testid={`stage-template-${name.replace(/\W+/g, "-").toLowerCase()}`}>
                    <span className="block text-sm font-semibold text-gray-900">{name}</span><span className="block text-xs text-gray-500 leading-snug">{sub}</span>
                  </button>))}
              </div>
            </Field>
          )}
          <div className="space-y-2.5" data-testid="stage-rows">
            {rows.length === 0 && <p className="text-sm text-gray-500">No stages yet. Pick a split above, or add your own.</p>}
            {rows.map((r, i) => {
              const fixed = r.billed || r.agreed;
              return (
                <div key={r.key} className="rounded-xl border border-gray-200 bg-white p-3 space-y-2.5" data-testid={`stage-row-${i}`}>
                  <div className="flex items-center gap-2">
                    <span className="h-6 w-6 rounded-full bg-gray-100 text-xs font-bold text-gray-600 flex items-center justify-center shrink-0">{i + 1}</span>
                    <Input value={r.title} maxLength={200} disabled={fixed} onChange={(e) => set(r.key, { title: e.target.value })} placeholder="Stage, e.g. Design" aria-label="Stage name" data-testid={`stage-title-${i}`} />
                    {fixed ? <span className="h-9 w-9 flex items-center justify-center text-gray-400 shrink-0" title={r.billed ? "Billed" : "With the client"}><Lock className="h-4 w-4" /></span>
                      : <Button type="button" variant="ghost" size="icon" className="h-9 w-9 text-gray-400 hover:text-red-600 shrink-0" onClick={() => setRows((all) => all.filter((x) => x.key !== r.key))} aria-label={`Remove ${r.title || "stage"}`} data-testid={`stage-remove-${i}`}><Trash2 className="h-4 w-4" /></Button>}
                  </div>
                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="space-y-1"><Label className="text-xs text-gray-600">Bill (₹)</Label><Input type="number" min="0" inputMode="decimal" className="font-mono" value={r.amount} disabled={fixed} onChange={(e) => set(r.key, { amount: e.target.value })} placeholder="0" data-testid={`stage-amount-${i}`} /></div>
                    <div className="space-y-1"><Label className="text-xs text-gray-600">By</Label><Input type="date" value={r.due_date} onChange={(e) => set(r.key, { due_date: e.target.value })} aria-label="Due date" data-testid={`stage-date-${i}`} /></div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    {fixed ? <span className="text-xs text-gray-500">{r.billed ? "Billed, so its name and amount stay" : "With the client, so its name and amount stay"}</span> : (
                      <label className="inline-flex items-center gap-2 text-sm text-gray-700 cursor-pointer min-h-[32px]"><Switch checked={r.needs_ok} onCheckedChange={(x) => set(r.key, { needs_ok: x, ...(x ? { bill_now: false } : {}) })} data-testid={`stage-ok-${i}`} /> The client approves it</label>
                    )}
                    <div className="flex items-center">
                      <Button type="button" variant="ghost" size="icon" className="h-8 w-8 text-gray-400" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up"><ArrowUp className="h-3.5 w-3.5" /></Button>
                      <Button type="button" variant="ghost" size="icon" className="h-8 w-8 text-gray-400" disabled={i === rows.length - 1} onClick={() => move(i, 1)} aria-label="Move down"><ArrowDown className="h-3.5 w-3.5" /></Button>
                      <button type="button" onClick={() => setOpenRow((k) => (k === r.key ? "" : r.key))} aria-expanded={openRow === r.key} className="inline-flex items-center gap-1 text-xs font-semibold text-gray-600 hover:text-[#F26B21] px-2 min-h-[32px]">Details <ChevronDown className={`h-3.5 w-3.5 transition-transform ${openRow === r.key ? "rotate-180" : ""}`} /></button>
                    </div>
                  </div>
                  {!r.needs_ok && !fixed && Number(r.amount) > 0 && data.can_bill && (
                    <label className="flex items-start gap-2 text-sm text-gray-700 cursor-pointer"><Checkbox className="mt-0.5" checked={!!r.bill_now} onCheckedChange={(x) => set(r.key, { bill_now: !!x })} data-testid={`stage-bill-now-${i}`} /> Make this bill when I save</label>
                  )}
                  {openRow === r.key && (
                    <div className="space-y-2.5">
                      <div className="space-y-1"><Label className="text-xs text-gray-600">What the client gets</Label><Textarea rows={2} maxLength={2000} value={r.details} disabled={r.state === "approved"} onChange={(e) => set(r.key, { details: e.target.value })} placeholder="e.g. Home page and two inside pages, for phone and computer" /></div>
                      <div className="space-y-1"><Label className="text-xs text-gray-600">Where they can see it</Label><Input inputMode="url" value={r.link} disabled={r.state === "approved"} onChange={(e) => set(r.key, { link: e.target.value })} placeholder="https://preview…" autoCapitalize="none" /></div>
                    </div>
                  )}
                </div>
              );
            })}
            <Button type="button" variant="outline" size="sm" onClick={() => setRows((all) => [...all, row()])} disabled={rows.length >= 40} data-testid="stage-add"><Plus className="h-3.5 w-3.5 mr-1" /> Add a stage</Button>
          </div>
          <Field label="What happens to each bill?"><Choices value={bills} onChange={setBills} testid="stage-bills" options={[["draft", "Draft, I check and send it", "It waits in Billing until somebody sends it"], ["send", "Send it to the client by itself", "Straight after they approve, with a link to pay"]]} /></Field>
          <p className={`text-xs rounded-lg px-3 py-2 border ${gap === 0 || !total ? "text-gray-600 bg-[#FFF7ED] border-orange-200" : "text-amber-900 bg-amber-50 border-amber-200"}`} data-testid="stage-total">
            {!total ? "No stage is billed yet." : gap === 0 ? `The stages add up to the project's value, ${rupees(data.value)}.` : gap > 0 ? `The stages add up to ${rupees(total)}. ${rupees(gap)} of the project's value isn't in a stage.` : `The stages add up to ${rupees(total)}, ${rupees(-gap)} more than the project's value.`}
          </p>
          {problem && <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-lg px-3 py-2" role="alert" data-testid="stage-problem">{problem}</p>}
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" disabled={busy} onClick={save} data-testid="stage-save">{busy ? "Saving…" : "Save stages"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
