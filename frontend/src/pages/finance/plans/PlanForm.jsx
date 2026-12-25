// Start a maintenance plan, or change one. Used on Finance → Maintenance plans, on a finished project and on a client.
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { localISO } from "@/lib/dates";
import { CYCLES, CYCLE_WORD, SERVICES, rupees } from "@/lib/revenue";
import { Field, Trouble } from "@/components/kit";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ChevronDown } from "lucide-react";
import { EARLY, WAYS, billNews, day, farOff, worth } from "./planKit";

const blank = { client_id: "", project_id: "", name: "", service: "", amount: "", cycle: "monthly", next_bill_date: "", start_date: "", end_date: "", auto: "draft", days_before: 0, due_days: "", bill_note: "", note: "" };

export const Choices = ({ value, onChange, options, testid }) => (
  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2" role="radiogroup" data-testid={testid}>
    {options.map(([k, title, sub]) => (
      <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(k)} data-testid={`${testid}-${k}`}
        className={`text-left rounded-xl border p-3 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#F26B21]/40 ${value === k ? "border-[#F26B21] bg-[#FFF7ED] ring-1 ring-[#F26B21]" : "border-gray-200 hover:border-gray-300 bg-white"}`}>
        <span className="block text-sm font-semibold text-gray-900">{title}</span>
        <span className="block text-xs text-gray-500 mt-0.5 leading-snug">{sub}</span>
      </button>
    ))}
  </div>
);

/**
 * plan: the plan to change, or nothing for a new one. start: what is known about a new one (client_id, project_id, name, amount…).
 * onSaved(plan) after saving.
 */
export default function PlanForm({ open, onOpenChange, plan = null, start = null, onSaved }) {
  const [v, setV] = useState(blank);
  const [clients, setClients] = useState(null);
  const [projects, setProjects] = useState([]);
  const [more, setMore] = useState(false);
  const [priceFrom, setPriceFrom] = useState("next");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const set = (patch) => { setProblem(""); setV((x) => ({ ...x, ...patch })); };

  useEffect(() => {
    if (!open) return;
    setProblem(""); setPriceFrom("next"); setBusy(false);
    if (plan) {
      setV({ ...blank, ...Object.fromEntries(Object.keys(blank).map((k) => [k, plan[k] ?? blank[k]])), amount: String(plan.bills_at.amount), cycle: plan.bills_at.cycle, due_days: plan.due_days ?? "" });
      setMore(!!(plan.end_date || plan.bill_note || plan.note || plan.due_days != null));
      return;
    }
    setV({ ...blank, next_bill_date: localISO(), ...(start || {}), amount: start?.amount ? String(start.amount) : "" });
    setMore(false);
    api.get("/clients").then((r) => setClients(r.data)).catch(() => setClients([]));
  }, [open, plan]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!open || plan || !v.client_id) { setProjects([]); return undefined; }
    let live = true;
    api.get("/projects", { params: { client_id: v.client_id, kind: "client" } }).then((r) => live && setProjects(r.data.filter((p) => !p.plan || p.plan.state === "ended"))).catch(() => {});
    return () => { live = false; };
  }, [open, plan, v.client_id]);

  const amount = Number(v.amount) || 0;
  const changedPrice = plan && (amount !== plan.bills_at.amount || v.cycle !== plan.bills_at.cycle);
  const madeOn = useMemo(() => {
    if (!v.next_bill_date) return "";
    const d = new Date(`${v.next_bill_date}T00:00:00`);
    d.setDate(d.getDate() - Number(v.days_before || 0));
    const iso = localISO(d), today = localISO();
    return iso <= today ? "today" : `on ${day(iso)}`;
  }, [v.next_bill_date, v.days_before]);

  const save = async () => {
    if (!plan && !v.client_id) return setProblem("Pick the client");
    if (!v.name.trim()) return setProblem("Give the plan a name. It's printed on the bill.");
    if (!(amount > 0)) return setProblem("Add what the client pays each time");
    if (!v.next_bill_date && (!plan || plan.state !== "paused")) return setProblem("Add the date of the next bill");
    const body = { name: v.name, service: v.service || (plan ? undefined : ""), amount, cycle: v.cycle, end_date: v.end_date || null, auto: v.auto, days_before: Number(v.days_before) || 0,
      due_days: v.due_days === "" ? null : Number(v.due_days), bill_note: v.bill_note, note: v.note };
    setBusy(true);
    try {
      if (plan) {
        const { data } = await api.put(`/plans/${plan.id}`, { ...body, price_from: priceFrom, ...(plan.state !== "paused" && v.next_bill_date !== plan.next_bill_date ? { next_bill_date: v.next_bill_date } : {}),
          ...(v.start_date && v.start_date !== plan.start_date ? { start_date: v.start_date } : {}) });
        toast.success("Plan saved");
        onSaved?.(data);
      } else {
        const { data } = await api.post("/plans", { ...body, client_id: v.client_id, project_id: v.project_id || null, next_bill_date: v.next_bill_date, start_date: v.start_date || null });
        const news = billNews(data.first_bill);
        (data.first_bill?.problem || data.first_bill?.why ? toast.warning : toast.success)(news ? `Plan started. ${news}` : "Plan started");
        onSaved?.(data);
      }
      onOpenChange(false);
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(false); }
    return undefined;
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-xl sm:max-h-[90vh] sm:overflow-y-auto" data-testid="plan-form">
        <DialogHeader>
          <DialogTitle>{plan ? "Change this plan" : "Start a maintenance plan"}</DialogTitle>
          <DialogDescription>{plan ? "Bills already made stay as they are." : "The client is billed for it again and again, and the bills make themselves."}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {!plan && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label="Client *"><PickCombo value={v.client_id} onChange={(id) => set({ client_id: id || "", project_id: "" })} options={clients} placeholder={clients ? "Choose the client" : "Loading…"} disabled={!clients || !!start?.client_id} testid="plan-client" /></Field>
              <Field label="Project"><PickCombo value={v.project_id} onChange={(id) => { const p = projects.find((x) => x.id === id); set({ project_id: id || "", ...(p && !v.name ? { name: `${p.name} maintenance` } : {}), ...(p && !v.service ? { service: p.service || "" } : {}) }); }}
                options={projects} none="No project" disabled={!v.client_id || !!start?.project_id} testid="plan-project" /></Field>
            </div>
          )}
          <Field label="Plan name *" hint="Printed on every bill, with the period it's for"><Input value={v.name} maxLength={120} onChange={(e) => set({ name: e.target.value })} placeholder="e.g. Website maintenance" data-testid="plan-name" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Each time (₹, before GST) *"><Input type="number" min="0" inputMode="decimal" value={v.amount} onChange={(e) => set({ amount: e.target.value })} placeholder="e.g. 10000" className="font-mono" data-testid="plan-amount" /></Field>
            <Field label="Every"><ChoiceSelect value={v.cycle} onChange={(x) => set({ cycle: x })} options={CYCLES} testid="plan-cycle" /></Field>
          </div>
          {changedPrice && amount > 0 && plan.next && (
            <Field label="From when?">
              <Choices value={priceFrom} onChange={setPriceFrom} testid="plan-price-from" options={[
                ["next", "From the next bill", `${rupees(amount)} from ${day(v.next_bill_date || plan.next.start)}. Earlier months keep the old price.`],
                ["always", "It was always this", "The old price was a typing mistake"]]} />
            </Field>
          )}
          {!(plan && plan.state === "paused") && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <Field label={plan ? "Next bill is for the period from" : "First bill is for the period from *"} hint={!plan && farOff(v.next_bill_date, v.cycle) ? <span className="text-amber-800">That's in {farOff(v.next_bill_date, v.cycle)} months. Is the date right?</span> : null}><Input type="date" value={v.next_bill_date || ""} onChange={(e) => set({ next_bill_date: e.target.value })} data-testid="plan-next" /></Field>
              <Field label="Make the bill"><ChoiceSelect value={String(v.days_before)} onChange={(x) => set({ days_before: Number(x) })} options={EARLY.map(([k, l]) => [String(k), l])} testid="plan-early" /></Field>
            </div>
          )}
          <Field label="What happens to each bill?"><Choices value={v.auto} onChange={(x) => set({ auto: x })} options={WAYS} testid="plan-auto" /></Field>
          {amount > 0 && (
            <p className="text-xs text-gray-600 bg-[#FFF7ED] border border-orange-200 rounded-lg px-3 py-2" data-testid="plan-preview">
              {worth(amount, v.cycle)}.{v.next_bill_date && !(plan && plan.state === "paused") ? ` The ${plan ? "next" : "first"} bill is made ${madeOn}${v.auto === "send" ? " and goes to the client" : ""}, then one every ${CYCLE_WORD[v.cycle]}.` : ""}
            </p>
          )}
          <button type="button" onClick={() => setMore((x) => !x)} aria-expanded={more} className="inline-flex items-center gap-1 text-sm font-semibold text-gray-700 hover:text-[#F26B21] min-h-[36px]" data-testid="plan-more">
            More options <ChevronDown className={`h-4 w-4 transition-transform ${more ? "rotate-180" : ""}`} />
          </button>
          {more && (
            <div className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <Field label="Last day" hint="Empty: until somebody ends it"><Input type="date" value={v.end_date || ""} onChange={(e) => set({ end_date: e.target.value })} data-testid="plan-end" /></Field>
                <Field label="Days to pay" hint="Empty: the usual from your company details"><Input type="number" min="0" max="90" inputMode="numeric" value={v.due_days} onChange={(e) => set({ due_days: e.target.value })} placeholder="e.g. 7" data-testid="plan-due" /></Field>
                <Field label="Running since" hint="For MRR over time. Empty: from the first bill"><Input type="date" value={v.start_date || ""} onChange={(e) => set({ start_date: e.target.value })} data-testid="plan-since" /></Field>
                <Field label="Service" hint="Splits MRR by service"><ChoiceSelect value={v.service} onChange={(x) => set({ service: x })} options={SERVICES} none="Work it out from the name" testid="plan-service" /></Field>
              </div>
              <Field label="What it includes" hint="Printed under the line on every bill"><Textarea rows={2} maxLength={600} value={v.bill_note} onChange={(e) => set({ bill_note: e.target.value })} placeholder="e.g. Updates, backups, security checks and 2 hours of small changes" data-testid="plan-bill-note" /></Field>
              <Field label="Note for us" hint="The client never sees this"><Textarea rows={2} maxLength={1000} value={v.note} onChange={(e) => set({ note: e.target.value })} data-testid="plan-note" /></Field>
            </div>
          )}
          <Trouble testid="plan-problem">{problem}</Trouble>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" disabled={busy} onClick={save} data-testid="plan-save">{busy ? "Saving…" : plan ? "Save changes" : "Start plan"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
