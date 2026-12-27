// What each client used in a month: a line for each client, and everything about one of them in a sheet.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Bot, KeyRound, Users } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import ExportMenu from "@/components/ExportMenu";
import { ChoiceSelect } from "@/components/Combo";
import { CouldntLoad, Empty, Pill, Spinner, fmtDate, monthLabel, useLoad } from "@/components/kit";
import { Dot, GO, Split, money, rs, tokens } from "@/pages/finance/credits/parts";

const change = (now, last) => (last > 0 ? Math.round((100 * (now - last)) / last) : null);

const LimitPill = ({ c, short }) => (c.limit ? <Pill tone={c.limit_state === "over" ? "red" : c.limit_state === "near" ? "amber" : "gray"}>{c.limit_pct}% {short ? "used" : `of ${rs(c.limit)}`}</Pill> : null);

const Row = ({ name, x, most, paint, accounts, onOpen, action, testid, quiet }) => (
  <li className="relative px-4 sm:px-5 py-3 hover:bg-gray-50/70" data-testid={testid}>
    <div className="grid grid-cols-[minmax(0,1fr)_auto] md:grid-cols-[minmax(0,14rem)_minmax(0,1fr)_7rem_8rem] gap-x-4 gap-y-1 items-center">
      <button type="button" onClick={onOpen} className={`!min-h-0 text-left truncate text-sm after:absolute after:inset-0 ${quiet ? "text-gray-600" : "font-semibold text-gray-900"}`}>{name}</button>
      <div className="col-span-2 row-start-2 md:col-span-1 md:row-start-1 md:col-start-2"><Split parts={x.by_account} most={most} paint={paint} accounts={accounts} /></div>
      <div className="text-right font-mono text-sm font-semibold text-gray-900 md:col-start-3">{rs(x.inr)}</div>
      <div className="col-span-2 md:col-span-1 md:col-start-4 text-xs text-gray-500 md:text-right flex flex-wrap items-center md:justify-end gap-x-2 gap-y-1">
        {x.limit ? <LimitPill c={x} /> : null}
        {action || (x.last_inr > 0 ? <span>{rs(x.last_inr)} last month</span> : null)}
      </div>
    </div>
  </li>
);

export default function ClientUse({ d, error, retry, month, setMonth, paint, onOpen, onKeys, onPrices }) {
  if (!d) return error ? <CouldntLoad error={error} onRetry={retry} /> : <Card className="border-gray-200/80"><Spinner className="h-48" /></Card>;
  const all = [...d.clients, d.own, d.none], most = Math.max(...all.map((x) => x.inr), 0);
  const nothing = !all.some((x) => x.inr || x.last_inr || x.limit);
  return (
    <Card className="border-gray-200/80 shadow-sm overflow-hidden" data-testid="llm-clients">
      <div className="px-4 sm:px-5 pt-4 pb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-gray-900">What each client used</h2>
          <div className="mt-1 flex flex-wrap items-baseline gap-x-2"><span className="text-2xl font-bold font-mono text-gray-900" data-testid="llm-clients-total">{rs(d.clients_inr)}</span>
            <span className="text-sm text-gray-500">by clients, of {rs(d.total_inr)} in all</span></div>
        </div>
        <div className="flex items-center gap-2">
          <ChoiceSelect value={d.month} onChange={setMonth} options={(d.months.includes(d.month) ? d.months : [d.month, ...d.months]).map((m) => [m, monthLabel(m)])} className="h-9 w-[10.5rem] bg-white" testid="llm-month" />
          <ExportMenu dataset="ai-clients" params={{ month: d.month }} />
        </div>
      </div>
      {d.accounts.length > 0 && (
        <div className="px-4 sm:px-5 pb-3 flex flex-wrap gap-x-4 gap-y-1.5" aria-label="LLM accounts">
          {d.accounts.map((a) => <span key={a.id} className="inline-flex items-center gap-1.5 text-xs text-gray-700"><Dot color={paint(a.id)[0]} />{a.name}<span className="font-mono text-gray-500">{rs(a.inr)}</span></span>)}
        </div>
      )}
      {d.unpriced.length > 0 && (
        <div className="mx-4 sm:mx-5 mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[13px] text-amber-900 flex flex-wrap items-center justify-between gap-2" data-testid="llm-unpriced">
          <span className="min-w-0 [overflow-wrap:anywhere]">No price is known for {d.unpriced.join(", ")}, so its use isn't in here yet.</span>
          <button type="button" onClick={onPrices} className="font-semibold underline underline-offset-2">Type in the price</button>
        </div>
      )}
      {nothing ? (
        <Empty icon={Bot} title={`Nothing was used in ${monthLabel(d.month)}`} sub="What your keys and this app's assistants use shows up here by itself." />
      ) : (
        <ul className="divide-y divide-gray-100 border-t border-gray-100">
          {d.clients.map((c) => <Row key={c.client_id} name={c.name} x={c} most={most} paint={paint} accounts={d.accounts} onOpen={() => onOpen(c.client_id)} testid={`llm-client-${c.client_id}`} />)}
          {d.clients.length === 0 && <li className="px-4 sm:px-5 py-4 text-sm text-gray-600">No client yet. Say on <button type="button" className="font-semibold text-[#C2410C]" onClick={onKeys}>Keys</button> which client each key works for.</li>}
          {(d.own.inr > 0 || d.own.last_inr > 0) && <Row quiet name="Our own use" x={d.own} most={most} paint={paint} accounts={d.accounts} onOpen={() => onOpen("own")} testid="llm-client-own" />}
          {(d.none.inr > 0 || d.none.last_inr > 0) && <Row quiet name="Not given to a client yet" x={d.none} most={most} paint={paint} accounts={d.accounts} onOpen={() => onOpen("none")} testid="llm-client-none"
            action={d.waiting_keys > 0 ? <button type="button" onClick={onKeys} className="relative z-10 font-semibold text-[#C2410C] py-1" data-testid="llm-give-keys">Choose for {d.waiting_keys} key{d.waiting_keys === 1 ? "" : "s"}</button> : null} />}
        </ul>
      )}
    </Card>
  );
}

const Limit = ({ d, onSaved }) => {
  const [open, setOpen] = useState(false);
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setOpen(false); setV(d.limit ? String(d.limit) : ""); }, [d.client_id, d.limit]);
  const save = async (amount) => {
    setBusy(true);
    try { await api.put(`/finance/api-credits/clients/${d.client_id}/limit`, { monthly_limit: amount }); toast.success(amount ? "Limit saved" : "Limit removed"); setOpen(false); onSaved(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  if (!open)
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-gray-200 px-3.5 py-3">
        <div className="text-sm text-gray-700">{d.limit ? <span className="inline-flex flex-wrap items-center gap-2">Monthly limit {rs(d.limit)}<LimitPill c={d} short /></span> : "No monthly limit. With one, you hear about it at 80% and at 100%."}</div>
        <Button size="sm" variant="outline" onClick={() => setOpen(true)} data-testid="llm-limit-open">{d.limit ? "Change" : "Set a limit"}</Button>
      </div>
    );
  return (
    <form className="rounded-xl border border-gray-200 px-3.5 py-3 space-y-2.5" onSubmit={(e) => { e.preventDefault(); save(Number(v) || 0); }}>
      <label className="text-sm font-medium text-gray-700" htmlFor="llm-limit">Monthly limit in ₹</label>
      <div className="flex flex-wrap gap-2"><Input id="llm-limit" type="number" inputMode="decimal" min="0" step="any" autoFocus value={v} onChange={(e) => setV(e.target.value)} className="flex-1 min-w-[8rem]" data-testid="llm-limit" />
        <Button type="submit" className={GO} disabled={busy || !(Number(v) > 0)} data-testid="llm-limit-save">Save</Button>
        {d.limit ? <Button type="button" variant="outline" disabled={busy} onClick={() => save(0)}>Remove</Button> : <Button type="button" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>}</div>
      <p className="text-xs text-gray-500">Nothing is switched off by itself.</p>
    </form>
  );
};

const Head = ({ children, aside }) => <div className="flex items-baseline justify-between gap-3 mb-2"><h3 className="text-sm font-semibold text-gray-900">{children}</h3>{aside && <span className="text-xs text-gray-500">{aside}</span>}</div>;

export const ClientSheet = ({ id, month, setMonth, months, paint, onClose, onChanged, onKeys }) => {
  const [d, load, , error] = useLoad(id ? `/finance/api-credits/clients/${id}` : null, { month: month || undefined }, [id]);
  const real = id && id !== "own" && id !== "none";
  const up = d && change(d.inr, d.last_inr);
  const most = d ? Math.max(...d.by_month.map((m) => m.inr), 0) : 0;
  return (
    <Sheet open={!!id} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-xl overflow-y-auto" data-testid="llm-client-sheet">
        <SheetHeader className="text-left pr-8">
          <SheetTitle className="[overflow-wrap:anywhere]">{d?.name || "AI use"}</SheetTitle>
          <SheetDescription>{real ? <Link to={`/clients/${id}`} className="inline-flex items-center gap-1.5 font-semibold text-[#C2410C]"><Users className="h-3.5 w-3.5" />Open the client's page</Link>
            : id === "none" ? <button type="button" onClick={onKeys} className="inline-flex items-center gap-1.5 font-semibold text-[#C2410C]"><KeyRound className="h-3.5 w-3.5" />Say which client each key is for</button> : "Our website's chat, our team trying things out, and keys that are for ourselves."}</SheetDescription>
        </SheetHeader>
        {!d ? (error ? <CouldntLoad error={error} onRetry={load} /> : <Spinner className="h-48" />) : (
          <div className="mt-5 space-y-6">
            <div className="flex flex-wrap items-end justify-between gap-3">
              <div>
                <div className="text-3xl font-bold font-mono text-gray-900" data-testid="llm-client-total">{rs(d.inr)}</div>
                <div className="text-sm text-gray-500 mt-0.5">{d.last_inr > 0 ? `${rs(d.last_inr)} the month before${up ? `, ${Math.abs(up)}% ${up > 0 ? "more" : "less"} now` : ""}` : "Nothing the month before"}</div>
              </div>
              <ChoiceSelect value={d.month} onChange={setMonth} options={months.map((m) => [m, monthLabel(m)])} className="h-9 w-[10.5rem] bg-white" testid="llm-sheet-month" />
            </div>
            {real && <Limit d={d} onSaved={() => { load(); onChanged(); }} />}
            <section>
              <Head aside="₹ a day">Day by day</Head>
              <div className="h-44" data-testid="llm-days">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={d.days} margin={{ top: 6, right: 4, left: -8, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke="#F3F4F6" />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#6B7280" }} axisLine={false} tickLine={false} tickFormatter={(x) => String(Number(x.slice(8)))} minTickGap={14} />
                    <YAxis tick={{ fontSize: 10, fill: "#6B7280" }} axisLine={false} tickLine={false} width={48} allowDecimals />
                    <Tooltip formatter={(v) => [rs(v), "Used"]} labelFormatter={(x) => fmtDate(x)} cursor={{ fill: "#FFF7ED" }} />
                    <Bar dataKey="inr" fill="#F26B21" radius={[3, 3, 0, 0]} maxBarSize={16} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
            {d.accounts.length > 0 && (
              <section data-testid="llm-client-models">
                <Head>LLMs and models</Head>
                <div className="rounded-xl border border-gray-200 divide-y divide-gray-100">
                  {d.accounts.map((a) => (
                    <div key={a.id} className="px-3.5 py-3">
                      <div className="flex items-center gap-2 text-sm font-semibold text-gray-900"><Dot color={paint(a.id)[0]} /><span className="min-w-0 truncate">{a.name}</span><span className="ml-auto font-mono">{rs(a.inr)}</span></div>
                      {a.models.filter((m) => m.model || a.models.length > 1).map((m) => (
                        <div key={m.model} className="mt-1.5 flex items-baseline gap-2 text-[13px] text-gray-600"><span className="min-w-0 [overflow-wrap:anywhere]">{m.model || "Not split by model yet"}</span>
                          <span className="ml-auto shrink-0 text-xs text-gray-500">{[m.units > 0 && `${tokens(m.units)} tokens`, a.currency !== "INR" && money(m.amount, a.currency)].filter(Boolean).join(", ")}</span><span className="font-mono shrink-0 w-16 text-right">{rs(m.inr)}</span></div>
                      ))}
                    </div>
                  ))}
                </div>
              </section>
            )}
            {d.uses.length > 0 && (
              <section data-testid="llm-client-uses">
                <Head>What it was for</Head>
                <ul className="rounded-xl border border-gray-200 divide-y divide-gray-100">
                  {d.uses.map((u) => (
                    <li key={`${u.what}-${u.account}`} className="px-3.5 py-2.5 flex items-center gap-2.5 text-sm">
                      {u.by_app ? <Bot className="h-4 w-4 text-gray-400 shrink-0" aria-hidden /> : <KeyRound className="h-4 w-4 text-gray-400 shrink-0" aria-hidden />}
                      <div className="min-w-0"><div className="text-gray-900 [overflow-wrap:anywhere]">{u.what}</div><div className="text-xs text-gray-500">{u.by_app ? `This app, on ${u.account}` : u.account}</div></div>
                      <span className="ml-auto font-mono text-sm shrink-0">{rs(u.inr)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            <section>
              <Head>Six months</Head>
              <ul className="space-y-1.5">
                {d.by_month.map((m) => (
                  <li key={m.month} className="grid grid-cols-[5.5rem_minmax(0,1fr)_5rem] items-center gap-3 text-[13px]"><span className="text-gray-600">{monthLabel(m.month).replace(/^(\p{L}{3})\p{L}*/u, "$1")}</span>
                    <span className="h-2.5 rounded-r" style={{ width: most ? `${Math.max(m.inr ? 1.5 : 0, (100 * m.inr) / most)}%` : 0, background: "#F26B21" }} /><span className="text-right font-mono text-gray-900">{rs(m.inr)}</span></li>
                ))}
              </ul>
            </section>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
};
