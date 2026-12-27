// One LLM account: what is left, the last 30 days, and everything one can do with it.
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ExternalLink, KeyRound, Loader2, MoreHorizontal, Plus, RefreshCw } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { RecordDeleteDialog } from "@/components/RecordDelete";
import { Spinner } from "@/components/kit";
import { EntryLine } from "@/pages/finance/credits/Entries";
import { GO, Mark, freshness, lasts, money, renewal, rs } from "@/pages/finance/credits/parts";

const Fact = ({ label, value, sub, bad }) => (
  <div className="py-2.5 flex items-baseline justify-between gap-4 text-sm"><span className="text-gray-600">{label}</span>
    <span className="text-right"><span className={`font-mono font-semibold ${bad ? "text-red-700" : "text-gray-900"}`}>{value}</span>{sub && <span className="block text-xs text-gray-500">{sub}</span>}</span></div>
);

export default function AccountSheet({ id, ver, paint, canConnect, canDelete, onClose, onChanged, onDo, onKeys, onEntries }) {
  const [a, setA] = useState(null);
  const [ask, setAsk] = useState("");
  const [busy, setBusy] = useState(false);
  const now = useRef(id);
  now.current = id;
  const load = useCallback(() => {
    if (!id) return Promise.resolve();
    return api.get(`/finance/api-credits/accounts/${id}`).then((r) => { if (now.current === id) setA(r.data); }).catch((e) => { if (now.current === id) { toast.error(apiError(e)); onClose(); } });
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setA(null); setAsk(""); load(); }, [load]);
  useEffect(() => { if (ver) load(); }, [ver, load]);
  const act = async (work, said) => { setBusy(true); try { await work(); if (said) toast.success(said); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); setAsk(""); load(); onChanged(); } };
  const prepaid = a?.billing === "prepaid", left = prepaid && a.balance != null, time = a && lasts(a.runway_days);
  return (
    <Sheet open={!!id} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-xl overflow-y-auto" data-testid="api-account-sheet">
        {!a ? <><SheetHeader><SheetTitle className="sr-only">LLM account</SheetTitle><SheetDescription className="sr-only">Loading</SheetDescription></SheetHeader><Spinner className="h-48" /></> : (
          <div className="space-y-6">
            <SheetHeader className="text-left pr-8 space-y-0">
              <div className="flex items-center gap-3"><Mark account={a} paint={paint} size={40} />
                <div className="min-w-0"><SheetTitle className="[overflow-wrap:anywhere]">{a.name}</SheetTitle><SheetDescription>{[a.provider_label !== a.name && a.provider_label, freshness(a, true), a.connected && a.key_hint && `Key ${a.key_hint}`].filter(Boolean).join(". ")}</SheetDescription></div></div>
            </SheetHeader>
            {a.read_error && (
              <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-900 space-y-2" role="alert" data-testid="llm-read-error"><p className="[overflow-wrap:anywhere]">{a.read_error}</p>
                {canConnect && <Button size="sm" variant="outline" onClick={() => onDo("key", a)}><KeyRound className="h-3.5 w-3.5" />Give it a new key</Button>}</div>
            )}
            <div>
              <div className="text-sm text-gray-600">{prepaid ? "Left" : "Used this month"}</div>
              <div className={`text-3xl font-bold font-mono ${a.low_balance || a.balance < 0 ? "text-red-700" : "text-gray-900"}`} data-testid="llm-sheet-left">{prepaid ? (left ? money(Math.max(0, a.balance), a.currency) : "Not set") : money(a.used_mtd, a.currency)}</div>
              <div className="text-sm text-gray-500 mt-0.5">{a.balance < 0 ? "More was used than put in. Set the balance again." : [a.currency !== "INR" && (prepaid ? left && a.balance_inr != null && rs(a.balance_inr) : rs(a.used_mtd_inr)), left && time && `lasts ${time}`, left && renewal(a)].filter(Boolean).join(", ")}</div>
              {a.connected && (prepaid && !a.tells_balance ? <p className="text-xs text-gray-500 mt-1.5">This provider doesn't tell a key what is left, so check it there now and then.</p> : !a.by_key ? <p className="text-xs text-gray-500 mt-1.5">Use is counted from the day it was connected.</p> : null)}
            </div>
            <div className="flex flex-wrap gap-2">
              {prepaid && !(a.connected && a.tells_balance) && <Button size="sm" className={GO} onClick={() => onDo("balance", a)} data-testid="llm-sheet-balance">Set balance</Button>}
              {a.connected ? <Button size="sm" variant="outline" disabled={busy || a.reading} onClick={() => act(() => api.post(`/finance/api-credits/accounts/${a.id}/sync`), "Up to date")} data-testid="llm-sheet-sync">{busy || a.reading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}Read now</Button>
                : a.can_connect && canConnect && <Button size="sm" variant="outline" onClick={() => onDo("connect", a)} data-testid="llm-sheet-connect"><KeyRound className="h-3.5 w-3.5" />Connect</Button>}
              <Button size="sm" variant="outline" onClick={() => onDo("entry", a)} data-testid="llm-sheet-entry"><Plus className="h-3.5 w-3.5" />Top-up</Button>
              {a.top_up_url && <Button size="sm" variant="outline" asChild><a href={a.top_up_url} target="_blank" rel="noreferrer">Billing page<ExternalLink className="h-3.5 w-3.5" /></a></Button>}
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button size="icon" variant="outline" className="h-8 w-8" aria-label="More" data-testid="llm-sheet-more"><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onClick={() => onDo("edit", a)} data-testid="llm-sheet-edit">Settings and limits</DropdownMenuItem>
                  {a.connected && a.by_key && <DropdownMenuItem onClick={onKeys}>Its keys and clients</DropdownMenuItem>}
                  {a.currency === "credits" && <DropdownMenuItem onClick={() => onDo("plan", a)}>Price of the plan</DropdownMenuItem>}
                  {a.connected && canConnect && <DropdownMenuItem onClick={() => onDo("key", a)}>Another key</DropdownMenuItem>}
                  {a.connected && canConnect && <DropdownMenuItem className="text-red-600" onClick={() => setAsk("off")} data-testid="llm-sheet-off">Disconnect</DropdownMenuItem>}
                  {canDelete && <DropdownMenuItem className="text-red-600" onClick={() => setAsk("delete")} data-testid="api-acc-delete">Delete the account</DropdownMenuItem>}
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
            <section>
              <h3 className="text-sm font-semibold text-gray-900 mb-2">Used a day, last 30 days</h3>
              <div className="h-40">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={a.series} margin={{ top: 6, right: 4, left: -8, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke="#F3F4F6" />
                    <XAxis dataKey="date" tick={{ fontSize: 10, fill: "#6B7280" }} axisLine={false} tickLine={false} tickFormatter={(d) => `${Number(d.slice(3))}/${Number(d.slice(0, 2))}`} minTickGap={22} />
                    <YAxis tick={{ fontSize: 10, fill: "#6B7280" }} axisLine={false} tickLine={false} width={48} />
                    <Tooltip formatter={(v) => [money(v, a.currency), "Used"]} labelFormatter={(d, p) => { const left_ = p?.[0]?.payload?.balance; return `${Number(d.slice(3))}/${Number(d.slice(0, 2))}${left_ != null ? `, ${money(left_, a.currency)} left after it` : ""}`; }} cursor={{ fill: "#FFF7ED" }} />
                    <Bar dataKey="usage" fill="#F26B21" radius={[3, 3, 0, 0]} maxBarSize={14} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>
            <div className="divide-y divide-gray-100 border-y border-gray-100">
              {prepaid && <Fact label="This month" value={money(a.used_mtd, a.currency)} sub={a.currency !== "INR" && rs(a.used_mtd_inr)} />}
              <Fact label="Last month" value={money(a.used_last_month, a.currency)} sub={a.currency !== "INR" && rs(a.used_last_month_inr)} />
              <Fact label="This month, if it goes on like this" value={money(a.projected_month, a.currency)} sub={a.monthly_budget ? `Budget ${money(a.monthly_budget, a.currency)}, ${a.budget_used_pct}% used` : a.currency !== "INR" && rs(a.projected_month_inr)} bad={a.over_budget} />
              {a.currency !== "INR" && a.currency !== "credits" && <Fact label={`₹ for 1 ${a.currency}`} value={`₹${a.fx_rate}`} sub={a.fx_auto ? "Rate of the day" : "Your own rate"} />}
              {a.plan_credits ? <Fact label="Credits in the plan" value={Math.round(a.plan_credits).toLocaleString("en-IN")} sub={a.plan_price ? `${rs(a.plan_price)} a month` : "Its price isn't set, so there is no ₹ yet"} /> : null}
              {a.owner_name && <Fact label="Looked after by" value={<span className="font-sans">{a.owner_name}</span>} />}
            </div>
            {a.notes && <p className="text-sm text-gray-600 whitespace-pre-line [overflow-wrap:anywhere]">{a.notes}</p>}
            <section><div className="flex items-baseline justify-between gap-3 mb-2"><h3 className="text-sm font-semibold text-gray-900">Typed in by us</h3><button type="button" onClick={() => onEntries(a.id)} className="text-[13px] font-semibold text-[#C2410C]" data-testid="llm-sheet-entries">All entries</button></div>
              {a.typed.length > 0 ? <ul className="divide-y divide-gray-100 rounded-xl border border-gray-200">{a.typed.map((t) => <EntryLine key={t.id} t={t} short />)}</ul> : <p className="text-sm text-gray-500">No top-up or balance yet.</p>}</section>
          </div>
        )}
        <AlertDialog open={ask === "off"} onOpenChange={(o) => !o && setAsk("")}>
          <AlertDialogContent><AlertDialogHeader><AlertDialogTitle>Disconnect {a?.name}?</AlertDialogTitle><AlertDialogDescription>Its key is erased here. What was read stays, and from then on the account is kept by hand. Delete the key at the provider too.</AlertDialogDescription></AlertDialogHeader>
            <AlertDialogFooter><AlertDialogCancel>Keep it</AlertDialogCancel><AlertDialogAction className="bg-red-600 hover:bg-red-700" onClick={() => act(() => api.delete(`/finance/api-credits/accounts/${a.id}/key`), "Disconnected")} data-testid="llm-off-yes">Disconnect</AlertDialogAction></AlertDialogFooter></AlertDialogContent>
        </AlertDialog>
        {ask === "delete" && <RecordDeleteDialog coll="api_accounts" target={a} labelOf={(x) => x.name} onClose={() => setAsk("")} onDeleted={() => { setAsk(""); onClose(); onChanged(); }} />}
      </SheetContent>
    </Sheet>
  );
}
