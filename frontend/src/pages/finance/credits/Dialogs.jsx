// The smaller forms of Finance → API Credits: an account by hand, its balance, entries, pasted usage, and the prices of models.
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { ExternalLink, Pencil, RotateCcw } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { localISO } from "@/lib/dates";
import MultiSelect from "@/components/MultiSelect";
import { labelize } from "@/components/Badges";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { Field, Pill, Spinner, Trouble, fmtDate, useLoad } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { GO, KIND, money, rs, tokens } from "@/pages/finance/credits/parts";

const Num = (props) => <Input type="number" inputMode="decimal" min="0" step="any" {...props} />;

/** What the provider's page shows right now. */
export const BalanceDialog = ({ account: a, onClose, onSaved }) => {
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  useEffect(() => { setV(""); setTrouble(""); setBusy(false); }, [a?.id]);
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setTrouble("");
    try { await api.post(`/finance/api-credits/accounts/${a.id}/balance`, { amount: Number(v) }); toast.success("Balance saved"); onClose(); onSaved(); } catch (err) { setTrouble(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={!!a} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md" data-testid="llm-balance-dialog">
        {a && (
          <form onSubmit={save} className="space-y-4">
            <DialogHeader><DialogTitle>What is left on {a.name}?</DialogTitle>
              <DialogDescription>Type in what the provider shows right now. What is used from here on is taken off it, and top-ups you add here are put on it.</DialogDescription></DialogHeader>
            {a.top_up_url && <Button asChild size="sm" variant="outline"><a href={a.top_up_url} target="_blank" rel="noreferrer">See it at the provider<ExternalLink className="h-3.5 w-3.5" /></a></Button>}
            <Field label={a.currency === "credits" ? "Credits left" : `Left, in ${a.currency}`}><Num value={v} onChange={(e) => setV(e.target.value)} autoFocus placeholder={a.balance > 0 ? String(a.balance) : "42.50"} data-testid="llm-balance" />
              {v !== "" && a.currency !== "INR" && a.fx_rate > 0 && <p className="text-xs text-gray-500">{rs(Number(v) * a.fx_rate)}</p>}</Field>
            <Trouble>{trouble}</Trouble>
            <DialogFooter className="gap-2"><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" className={GO} disabled={busy || v === ""} data-testid="llm-balance-save">{busy ? "Saving…" : "Save"}</Button></DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
};

/** What an ElevenLabs plan costs, so credits have a price. */
export const PlanDialog = ({ account: a, onClose, onSaved }) => {
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setV(a?.plan_price ? String(a.plan_price) : ""); setBusy(false); }, [a]);
  const save = async (e) => {
    e.preventDefault(); setBusy(true);
    try { await api.put(`/finance/api-credits/accounts/${a.id}/plan`, { price: Number(v) || 0 }); toast.success("Saved"); onClose(); onSaved(); } catch (err) { toast.error(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={!!a} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md" data-testid="llm-plan-dialog">
        {a && <form onSubmit={save} className="space-y-4">
          <DialogHeader><DialogTitle>What does the plan cost?</DialogTitle><DialogDescription>{a.name} counts in credits. With the plan's price a month, their use shows up in ₹ as well.</DialogDescription></DialogHeader>
          <Field label="₹ a month"><Num value={v} onChange={(e) => setV(e.target.value)} autoFocus data-testid="llm-plan" /></Field>
          <DialogFooter className="gap-2"><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" className={GO} disabled={busy || v === ""}>Save</Button></DialogFooter>
        </form>}
      </DialogContent>
    </Dialog>
  );
};

const EMPTY = { name: "", provider: "google", billing: "prepaid", currency: "USD", fx_rate: "", monthly_budget: "", low_balance_threshold: "", owner_id: "", agent_ids: [], status: "active", dashboard_url: "", key_hint: "", notes: "" };

/** An account kept by hand, or the settings of any account. */
export const AccountDialog = ({ open, onOpenChange, account, meta, onSaved }) => {
  const [f, setF] = useState(EMPTY);
  const [team, setTeam] = useState([]);
  const [agents, setAgents] = useState([]);
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  useEffect(() => {
    if (!open) return;
    const text = (v) => (v ? String(v) : "");
    setF(account ? { ...Object.fromEntries(Object.keys(EMPTY).map((k) => [k, account[k] ?? EMPTY[k]])), fx_rate: account.fx_auto ? "" : text(account.fx_rate), monthly_budget: text(account.monthly_budget), low_balance_threshold: text(account.low_balance_threshold), owner_id: account.owner_id || "" } : EMPTY);
    setTrouble(""); setBusy(false);
    api.get("/users/team").then((r) => setTeam(r.data)).catch(() => {});
    api.get("/agents").then((r) => setAgents(r.data.map((a) => ({ value: a.id, label: a.name })))).catch(() => setAgents([]));
  }, [open, account]);
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setTrouble(""); };
  const day = account?.fx_auto && account.currency === f.currency ? account.fx_rate : meta?.default_fx?.[f.currency], linked = !!account?.connected, credits = f.currency === "credits";
  const save = async (e) => {
    e.preventDefault();
    if (!f.name.trim()) return setTrouble("Give the account a name");
    setBusy(true);
    const body = { ...f, name: f.name.trim(), fx_rate: Number(f.fx_rate) || null, monthly_budget: Number(f.monthly_budget) || 0, low_balance_threshold: Number(f.low_balance_threshold) || 0, owner_id: f.owner_id || null };
    try {
      if (account) await api.put(`/finance/api-credits/accounts/${account.id}`, body); else await api.post("/finance/api-credits/accounts", body);
      toast.success(account ? "Saved" : "Account added"); onOpenChange(false); onSaved();
    } catch (err) { setTrouble(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl max-h-[92vh] overflow-y-auto" data-testid="api-account-dialog">
        <DialogHeader><DialogTitle>{account ? `Settings of ${account.name}` : "Add an account by hand"}</DialogTitle>
          <DialogDescription>{account ? "Its limits, and who looks after it." : meta?.google_note}</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <Field label="Name" className="sm:col-span-2"><Input value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="For example Gemini, production" data-testid="api-acc-name" /></Field>
            {!linked && <Field label="Provider"><ChoiceSelect value={f.provider} onChange={(v) => set("provider", v)} options={(meta?.providers || []).map((p) => [p.value, p.label])} testid="api-acc-provider" /></Field>}
            <Field label="Paid"><ChoiceSelect value={f.billing} onChange={(v) => set("billing", v)} options={[["prepaid", "In advance (credits)"], ["postpaid", "After use (monthly bill)"]]} testid="api-acc-billing" /></Field>
            {!linked && <Field label="Currency"><ChoiceSelect value={f.currency} onChange={(v) => setF((x) => ({ ...x, currency: v, fx_rate: "" }))} options={(meta?.currencies || ["USD", "INR"]).map((c) => [c, c === "credits" ? "Credits" : c])} testid="api-acc-currency" /></Field>}
            {f.currency !== "INR" && !credits && <Field label={`₹ for 1 ${f.currency}`} hint={f.fx_rate ? "Your own rate, for every line of this account" : "Empty: the rate of the day, by itself"}><Num value={f.fx_rate} placeholder={day ? String(day) : ""} onChange={(e) => set("fx_rate", e.target.value)} data-testid="api-acc-fx" /></Field>}
            {f.billing === "prepaid" && <Field label={`Tell me below (${credits ? "credits" : f.currency})`} hint="Empty: when it would last less than 7 days"><Num value={f.low_balance_threshold} onChange={(e) => set("low_balance_threshold", e.target.value)} data-testid="api-acc-threshold" /></Field>}
            <Field label={`Monthly budget (${credits ? "credits" : f.currency})`} hint="Optional"><Num value={f.monthly_budget} onChange={(e) => set("monthly_budget", e.target.value)} data-testid="api-acc-budget" /></Field>
            <Field label="Who looks after it"><PickCombo value={f.owner_id || null} none="Nobody in particular" options={team} onChange={(v) => set("owner_id", v || "")} testid="api-acc-owner" /></Field>
            <Field label="Status"><ChoiceSelect value={f.status} onChange={(v) => set("status", v)} options={["active", "paused", "closed"].map((s) => [s, labelize(s)])} testid="api-acc-status" /></Field>
            <Field label="AI agents that use it" className="sm:col-span-2"><MultiSelect options={agents} value={f.agent_ids} onChange={(v) => set("agent_ids", v)} placeholder="Optional" testid="api-acc-agents" /></Field>
            <Field label="Link to its billing page" className="sm:col-span-2"><Input type="url" value={f.dashboard_url} onChange={(e) => set("dashboard_url", e.target.value)} placeholder="https://" /></Field>
            <Field label="Notes" className="sm:col-span-2" hint="Never a key: those belong in the Password Manager."><Textarea rows={2} value={f.notes} onChange={(e) => set("notes", e.target.value)} /></Field>
          </div>
          <Trouble>{trouble}</Trouble>
          <DialogFooter className="gap-2"><Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button type="submit" className={GO} disabled={busy} data-testid="api-acc-save">{busy ? "Saving…" : account ? "Save" : "Add account"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

const UNITS = ["tokens", "characters", "images", "minutes", "requests", "credits"];
const blank = (kind, account) => ({ account_id: account?.id || "", kind: kind || "topup", date: localISO(), amount: "", units: "", unit_label: "tokens", who: "", project_id: "", agent_id: "", note: "", post_to_ledger: true });

/** A top-up, or use somebody types in. start: {account, kind} */
export const EntryDialog = ({ start, onClose, accounts, clients, onSaved }) => {
  const [f, setF] = useState(blank());
  const [opts, setOpts] = useState({ projects: [], agents: [] });
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  useEffect(() => {
    if (!start) return;
    setF(blank(start.kind, start.account || (accounts.length === 1 ? accounts[0] : null))); setTrouble(""); setBusy(false);
    Promise.all([api.get("/projects").catch(() => ({ data: [] })), api.get("/agents").catch(() => ({ data: [] }))]).then(([p, a]) => setOpts({ projects: p.data, agents: a.data }));
  }, [start]); // eslint-disable-line react-hooks/exhaustive-deps
  const a = accounts.find((x) => x.id === f.account_id);
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setTrouble(""); };
  const worth = a && f.amount && a.fx_rate > 0 ? rs(Number(f.amount) * a.fx_rate) : "";
  const save = async (e) => {
    e.preventDefault();
    const amount = Number(f.amount);
    if (!a) return setTrouble("Choose the account");
    if (!amount || (f.kind !== "adjustment" && amount < 0)) return setTrouble("Type in an amount");
    setBusy(true);
    const use = f.kind === "usage";
    try {
      await api.post("/finance/api-credits/txns", { account_id: a.id, kind: f.kind, date: f.date, amount, units: use && f.units !== "" ? Number(f.units) : null, unit_label: use ? f.unit_label : "",
        client_id: use && f.who && f.who !== "own" ? f.who : null, own: use && f.who === "own", project_id: (use && f.project_id) || null, agent_id: (use && f.agent_id) || null, note: f.note, post_to_ledger: f.kind === "topup" && f.post_to_ledger });
      toast.success(f.kind === "topup" ? "Top-up added" : "Saved"); onClose(); onSaved();
    } catch (err) { setTrouble(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={!!start} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg max-h-[92vh] overflow-y-auto" data-testid="api-txn-dialog">
        <DialogHeader><DialogTitle>Add an entry</DialogTitle><DialogDescription>{f.kind === "usage" && a?.connected ? `${a.name} brings in its use by itself. Only add what it can't know.` : "Money you put into an account, or use that doesn't come in by itself."}</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-3.5">
          <Field label="Account"><ChoiceSelect value={f.account_id} onChange={(v) => set("account_id", v)} options={accounts.filter((x) => x.status !== "closed").map((x) => [x.id, x.name])} placeholder="Choose the account" testid="api-txn-account" /></Field>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
            {["topup", "usage", "refund", "adjustment"].map((k) => <button key={k} type="button" aria-pressed={f.kind === k} onClick={() => set("kind", k)} data-testid={`api-txn-kind-${k}`} className={`rounded-lg border px-2 text-[13px] font-semibold min-h-[42px] ${f.kind === k ? "border-[#F26B21] bg-[#FFF7ED] text-[#C2410C]" : "border-gray-200 text-gray-600"}`}>{KIND[k][0]}</button>)}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Date"><Input type="date" value={f.date} max={localISO()} onChange={(e) => set("date", e.target.value)} /></Field>
            <Field label={`Amount${a ? ` (${a.currency})` : ""}`} hint={f.kind === "adjustment" ? "With a minus it lowers the balance" : ""}><Num min={f.kind === "adjustment" ? undefined : "0"} value={f.amount} onChange={(e) => set("amount", e.target.value)} data-testid="api-txn-amount" /></Field>
          </div>
          {worth && a.currency !== "INR" && <p className="text-xs text-gray-500">{worth} at ₹{a.fx_rate} for 1 {a.currency}</p>}
          {f.kind === "usage" && (
            <>
              <Field label="Who used it"><PickCombo value={f.who || null} none="Nobody yet" options={[{ id: "own", name: "Ourselves" }, ...clients]} onChange={(v) => set("who", v || "")} testid="api-txn-client_id" /></Field>
              <div className="grid grid-cols-2 gap-3">
                <Field label="Units" hint="Optional"><Num value={f.units} onChange={(e) => set("units", e.target.value)} /></Field>
                <Field label="Of what"><ChoiceSelect value={f.unit_label} onChange={(v) => set("unit_label", v)} options={UNITS.map((u) => [u, labelize(u)])} /></Field>
                <Field label="Project"><PickCombo value={f.project_id || null} none="None" options={opts.projects} onChange={(v) => set("project_id", v || "")} testid="api-txn-project_id" /></Field>
                <Field label="AI agent"><PickCombo value={f.agent_id || null} none="None" options={opts.agents} onChange={(v) => set("agent_id", v || "")} testid="api-txn-agent_id" /></Field>
              </div>
            </>
          )}
          {f.kind === "topup" && (
            <label className="flex items-center justify-between gap-3 rounded-lg border border-gray-200 px-3 py-2.5">
              <span><span className="block text-sm font-medium text-gray-800">Also add it to the ledger</span><span className="block text-xs text-gray-500">As an AI expense of {worth || "the amount in ₹"}, so the finance totals stay right.</span></span>
              <Switch checked={!!f.post_to_ledger} onCheckedChange={(v) => set("post_to_ledger", v)} data-testid="api-txn-ledger" />
            </label>
          )}
          <Field label="Note"><Input value={f.note} onChange={(e) => set("note", e.target.value)} placeholder="Optional" /></Field>
          <Trouble>{trouble}</Trouble>
          <DialogFooter className="gap-2"><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" className={GO} disabled={busy} data-testid="api-txn-save">{busy ? "Saving…" : "Save"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

/** Paste a usage export: one line for each day, with date, amount and, if there are any, units and a note. */
export const ImportDialog = ({ open, onOpenChange, accounts, start, onSaved }) => {
  const [text, setText] = useState("");
  const [id, setId] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setText(""); setId(start?.id || (accounts.length === 1 ? accounts[0].id : "")); } }, [open, start]); // eslint-disable-line react-hooks/exhaustive-deps
  const a = accounts.find((x) => x.id === id);
  const parsed = useMemo(() => text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean).map((l, i) => {
    const [d, amt, units, ...rest] = l.split(/[,\t;]/).map((x) => x.trim().replace(/^"|"$/g, ""));
    const ok = /^\d{4}-\d{2}-\d{2}$/.test(d) && amt !== "" && amt != null && Number(amt) > 0;
    return { i, ok, date: d, amount: Number(amt), units: units && !Number.isNaN(Number(units)) ? Number(units) : null, note: rest.join(" "), raw: l };
  }).filter((r, i) => !(i === 0 && !r.ok && /date/i.test(r.raw))), [text]);
  const good = parsed.filter((r) => r.ok), bad = parsed.filter((r) => !r.ok), total = good.reduce((s, r) => s + r.amount, 0);
  const run = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/finance/api-credits/txns/bulk", { account_id: id, kind: "usage", unit_label: "tokens", rows: good.map(({ date, amount, units, note }) => ({ date, amount, units, note })) });
      toast.success(`${data.imported} lines added`); onOpenChange(false); onSaved();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg max-h-[92vh] overflow-y-auto" data-testid="api-import-dialog">
        <DialogHeader><DialogTitle>Paste usage</DialogTitle><DialogDescription>For accounts that can't be connected. One line for each day: date, amount, units, note. Dates like 2026-12-27.</DialogDescription></DialogHeader>
        <div className="space-y-3.5">
          <Field label="Account"><ChoiceSelect value={id} onChange={setId} options={accounts.map((x) => [x.id, x.name])} placeholder="Choose the account" testid="api-import-account" /></Field>
          {a?.connected && <p className="text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">{a.name} is connected, so its use comes in by itself. Pasted lines are added to that.</p>}
          <Textarea rows={7} className="font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} placeholder={"2026-12-01, 12.40, 220000\n2026-12-02, 9.85, 176000, client chatbot"} data-testid="api-import-text" />
          {parsed.length > 0 && (
            <div className="text-[13px] rounded-lg border border-gray-200 px-3 py-2.5 space-y-1" data-testid="api-import-preview">
              <div><span className="font-semibold text-gray-900">{good.length} line{good.length === 1 ? "" : "s"}</span>{a ? `, ${money(total, a.currency)}` : ""}</div>
              {bad.slice(0, 3).map((r) => <div key={r.i} className="text-red-700 truncate">Can't be read: {r.raw}</div>)}{bad.length > 3 && <div className="text-red-700">and {bad.length - 3} more</div>}
            </div>
          )}
        </div>
        <DialogFooter className="gap-2"><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button className={GO} disabled={busy || !good.length || !id} onClick={run} data-testid="api-import-run">Add {good.length || ""} line{good.length === 1 ? "" : "s"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

const FROM = { own: ["Your price", "orange"], list: ["Public list", "gray"], "built-in": ["Built in", "gray"] };

/** What the app counts its own AI use with. */
export const PricesDialog = ({ open, onOpenChange, onSaved }) => {
  const [d, load] = useLoad(open ? "/finance/api-credits/prices" : null);
  const [edit, setEdit] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setEdit(null); }, [open]);
  const done = async (work, said) => { setBusy(true); try { await work(); toast.success(said); setEdit(null); await load(); onSaved(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); } };
  const save = (e) => { e.preventDefault(); done(() => api.put("/finance/api-credits/prices", { model: edit.model, input: Number(edit.input), output: Number(edit.output), cached: edit.cached === "" ? null : Number(edit.cached) }), "Price saved. It counts from the 1st of this month."); };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg max-h-[92vh] overflow-y-auto" data-testid="llm-prices">
        <DialogHeader><DialogTitle>Prices of the models</DialogTitle>
          <DialogDescription>In $ for a million tokens. This app counts its own assistants with them; where an account is connected, the provider's own figures decide.{d?.at ? ` Public prices of ${fmtDate(d.at)}.` : ""}</DialogDescription></DialogHeader>
        {!d ? <Spinner className="h-32" /> : d.models.length === 0 ? <p className="text-sm text-gray-600 py-4">This app's assistants haven't used a model yet.</p> : (
          <ul className="divide-y divide-gray-100 rounded-xl border border-gray-200">
            {d.models.map((m) => (
              <li key={m.model} className="px-3.5 py-3" data-testid={`llm-price-${m.model}`}>
                {edit?.model === m.model ? (
                  <form onSubmit={save} className="space-y-2.5">
                    <div className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{m.model}</div>
                    <div className="grid grid-cols-3 gap-2">{[["input", "Read"], ["output", "Written"], ["cached", "From cache"]].map(([k, l]) => <Field key={k} label={l}><Num value={edit[k]} required={k !== "cached"} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} data-testid={`llm-price-${k}`} /></Field>)}</div>
                    <div className="flex flex-wrap gap-2"><Button type="submit" size="sm" className={GO} disabled={busy} data-testid="llm-price-save">Save</Button><Button type="button" size="sm" variant="ghost" onClick={() => setEdit(null)}>Cancel</Button>
                      {m.from === "own" && <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => done(() => api.delete(`/finance/api-credits/prices/${encodeURIComponent(m.model)}`), "Back to the public price")}><RotateCcw className="h-3.5 w-3.5" />Public price</Button>}</div>
                  </form>
                ) : (
                  <div className="flex items-center gap-3">
                    <div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><span className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{m.model}</span>{m.input == null ? <Pill tone="amber">No price yet</Pill> : <Pill tone={FROM[m.from][1]}>{FROM[m.from][0]}</Pill>}</div>
                      <div className="text-xs text-gray-500 mt-0.5">{[m.input != null && `$${m.input} read, $${m.output} written`, m.calls > 0 && `${m.calls.toLocaleString("en-IN")} answers, ${tokens(m.tokens)} tokens in 60 days`].filter(Boolean).join(". ")}</div></div>
                    <Button size="icon" variant="ghost" className="h-9 w-9 shrink-0" aria-label={`Price of ${m.model}`} onClick={() => setEdit({ model: m.model, input: m.input ?? "", output: m.output ?? "", cached: m.cached ?? "" })} data-testid={`llm-price-edit-${m.model}`}><Pencil className="h-4 w-4" /></Button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </DialogContent>
    </Dialog>
  );
};
