// The plan part of a login's form, for admins only: the plan's name, and what it costs. Linked to a subscription in Finance, cost and renewal come from there.
import { Lock } from "lucide-react";
import { Input } from "@/components/ui/input";
import { ChoiceSelect, Combo, PickCombo } from "@/components/Combo";
import { Field, fmtDate } from "@/components/kit";
import { costText, isFree, PER, planNames } from "@/pages/passwords/plans";

/** What the form starts with. The next renewal shows, not a day that has passed. */
export const planStart = (e) => ({ plan: e?.plan || "", subscription_id: e?.subscription_id || "", cost: e?.cost || "", billing_cycle: (e?.cost && e.billing_cycle) || "monthly",
  renewal_date: e?.renews_on || e?.renewal_date || "" });

/** What is sent: only what this admin could see and change. options.subscriptions is null for an admin who doesn't see Finance. */
export const planBody = (f, entry, options) => {
  const out = { plan: f.plan.trim(), ...(options.subscriptions ? { subscription_id: f.subscription_id || null } : {}) };
  if (f.subscription_id || isFree(f.plan)) return out;
  const moved = f.renewal_date !== planStart(entry).renewal_date || !!entry?.subscription_id;
  return { ...out, cost: Number(f.cost) || 0, billing_cycle: f.billing_cycle, ...(moved ? { renewal_date: f.renewal_date || null } : {}) };
};

export const PlanFields = ({ form, set, entry, options }) => {
  const subs = options.subscriptions;
  const link = form.subscription_id;
  const s = (subs || []).find((x) => x.id === link);
  const ended = link && link === entry?.subscription_id && entry.subscription_ended;                 // linked to one that was cancelled since
  const choices = [...(ended ? [{ id: link, name: `${entry.subscription_name} (cancelled)` }] : []),
    ...(subs || []).map((x) => ({ id: x.id, name: [x.name, costText(x.cost, x.billing_cycle)].filter(Boolean).join(" · ") }))];
  const free = isFree(form.plan);
  return (
    <div role="group" aria-label="Plan" className="min-w-0 rounded-xl border border-orange-200 bg-[#FFFBF7] p-3.5 space-y-3" data-testid="pw-form-plan-part">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <span className="text-sm font-semibold text-gray-900">Plan</span>
        <span className="inline-flex items-center gap-1 text-xs text-gray-500"><Lock className="h-3 w-3" aria-hidden />Only admins see this</span>
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="Which plan">
          <Combo value={form.plan} onChange={(v) => set("plan", v)} options={planNames(form.name, options.names)} allowCustom clearable placeholder="Free, Pro, Max…" testid="pw-form-plan" />
        </Field>
        {!free && subs && (
          <Field label="Subscription in Finance">
            <PickCombo value={link || null} onChange={(id) => set("subscription_id", id || "")} options={choices} none="Not linked" testid="pw-form-subscription" />
          </Field>
        )}
      </div>
      {!free && (link ? (
        <p className="text-xs text-gray-600" data-testid="pw-form-linked">
          {ended ? "That subscription was cancelled in Finance. Choose another one, or the plan it is on now."
            : <>{s && <span className="font-semibold text-gray-900">{[costText(s.cost, s.billing_cycle), s.renews_on && `renews ${fmtDate(s.renews_on)}`].filter(Boolean).join(" · ") || s.name}. </span>}Cost and renewal are kept in Finance → Subscriptions.</>}
        </p>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Cost in ₹">
            <div className="flex gap-2">
              <Input type="number" inputMode="decimal" min="0" step="any" value={form.cost} onChange={(e) => set("cost", e.target.value)} placeholder="0" className="min-w-0 flex-1 bg-white" data-testid="pw-form-cost" />
              <ChoiceSelect value={form.billing_cycle} onChange={(v) => set("billing_cycle", v)} options={Object.entries(PER)} className="w-[116px] shrink-0 bg-white" testid="pw-form-cycle" />
            </div>
          </Field>
          <Field label="Renews on"><Input type="date" value={form.renewal_date} onChange={(e) => set("renewal_date", e.target.value)} className="bg-white" data-testid="pw-form-renewal" /></Field>
        </div>
      ))}
    </div>
  );
};
