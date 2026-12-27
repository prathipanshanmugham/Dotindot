// What's left on every LLM account, one line each.
import { ChevronRight, ExternalLink, Loader2, Plus } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Pill } from "@/components/kit";
import { GO, Mark, freshness, lasts, money, renewal, rs } from "@/pages/finance/credits/parts";

// The one thing worth doing on an account right now, if there is any
const next = (a, canConnect) => {
  if (a.status !== "active" || a.reading) return null;
  if (a.read_error && canConnect) return ["key", "New key"];
  if (a.billing === "prepaid" && a.balance == null) return a.can_connect && !a.connected && canConnect ? ["connect", "Connect"] : ["balance", "Set balance"];
  if (a.balance != null && a.balance < 0) return ["balance", "Set balance"];
  if (a.low_balance && a.top_up_url) return ["topup", "Top up"];
  return null;
};

const Row = ({ a, paint, canConnect, onOpen, onDo }) => {
  const todo = next(a, canConnect), prepaid = a.billing === "prepaid", left = prepaid && a.balance != null;
  const time = lasts(a.runway_days);
  return (
    <li className="relative" data-testid={`llm-${a.id}`}>
      <div className="px-4 sm:px-5 py-3.5 grid grid-cols-[auto_minmax(0,1fr)_auto] md:grid-cols-[auto_minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_112px] gap-x-3 gap-y-2 items-center hover:bg-gray-50/70">
        <Mark account={a} paint={paint} />
        <div className="min-w-0">
          <button type="button" onClick={() => onOpen(a.id)} className="!min-h-0 font-semibold text-gray-900 text-left truncate max-w-full block after:absolute after:inset-0" data-testid={`llm-open-${a.id}`}>{a.name}</button>
          <div className={`text-xs truncate ${a.read_error ? "text-red-700" : "text-gray-500"}`}>
            {a.reading && <Loader2 className="inline h-3 w-3 mr-1 animate-spin" />}{a.read_error ? "Can't be read right now" : freshness(a)}
          </div>
        </div>
        <div className="text-right md:text-left" data-testid={`llm-left-${a.id}`}>
          {left ? (
            <>
              <div className={`font-mono font-bold text-base leading-tight ${a.low_balance || a.balance < 0 ? "text-red-700" : "text-gray-900"}`}>{money(Math.max(0, a.balance), a.currency)}</div>
              {a.currency !== "INR" && a.balance_inr != null && <div className="text-xs text-gray-500">{rs(Math.max(0, a.balance_inr))}</div>}
            </>
          ) : <div className="text-sm text-gray-500">{prepaid ? "Not set" : "Billed after use"}</div>}
        </div>
        <div className="hidden md:block text-sm text-gray-700">{a.balance < 0 ? <span className="text-red-700">More was used than put in</span> : (time && left ? <>{a.low_balance && <Pill tone="red" className="mr-1.5">Low</Pill>}{time}</> : "—")}{left && renewal(a) && <div className="text-xs text-gray-500">{renewal(a)}</div>}</div>
        <div className="hidden md:block"><div className="text-sm font-mono text-gray-900">{rs(a.used_mtd_inr)}</div><div className="text-xs text-gray-500">{a.used_last_month_inr ? `${rs(a.used_last_month_inr)} last month` : a.currency === "INR" ? "" : money(a.used_mtd, a.currency)}</div></div>
        <div className="col-span-3 md:col-span-1 flex items-center justify-between gap-2 md:justify-end pl-12 md:pl-0">
          <span className="md:hidden text-xs text-gray-600 min-w-0">
            {a.low_balance && <Pill tone="red" className="mr-1.5">Low</Pill>}
            {[left && time && `Lasts ${time}`, `${rs(a.used_mtd_inr)} used this month`].filter(Boolean).join(", ")}
          </span>
          {todo?.[0] === "topup" ? (
            <Button size="sm" variant="outline" asChild className="relative z-10"><a href={a.top_up_url} target="_blank" rel="noreferrer">{todo[1]}<ExternalLink className="h-3.5 w-3.5" /></a></Button>
          ) : todo ? (
            <Button size="sm" variant="outline" className="relative z-10 shrink-0" onClick={() => onDo(todo[0], a)} data-testid={`llm-do-${a.id}`}>{todo[1]}</Button>
          ) : <ChevronRight className="hidden md:block h-4 w-4 text-gray-400" aria-hidden />}
        </div>
      </div>
    </li>
  );
};

export default function Balances({ accounts, paint, canConnect, onOpen, onDo, onAdd }) {
  const active = accounts.filter((a) => a.status === "active"), rest = accounts.filter((a) => a.status !== "active");
  const known = active.filter((a) => a.balance_inr != null), blank = active.filter((a) => a.billing === "prepaid" && a.balance == null).length;
  return (
    <Card className="border-gray-200/80 shadow-sm overflow-hidden" data-testid="llm-balances">
      <div className="px-4 sm:px-5 pt-4 pb-3 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold text-gray-900">What's left</h2>
          {known.length > 0 ? (
            <div className="mt-1 flex flex-wrap items-baseline gap-x-2"><span className="text-2xl font-bold font-mono text-gray-900" data-testid="llm-total-left">{rs(known.reduce((s, a) => s + Math.max(0, a.balance_inr), 0))}</span>
              <span className="text-sm text-gray-500">on {known.length} account{known.length === 1 ? "" : "s"}{blank ? `, ${blank} not set` : ""}</span></div>
          ) : <p className="mt-1 text-sm text-gray-600">No balance is known yet. Connect the account, or type in what the provider shows.</p>}
        </div>
        <Button size="sm" className={GO} onClick={onAdd} data-testid="llm-add"><Plus className="h-4 w-4" />{canConnect ? "Connect an account" : "Add an account"}</Button>
      </div>
      <div className="hidden md:grid grid-cols-[auto_minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)_112px] gap-x-3 px-5 py-2 border-y border-gray-100 bg-gray-50/70 text-xs font-medium text-gray-500">
        <span className="w-9" /><span>Account</span><span>Left</span><span>Lasts</span><span>This month</span><span />
      </div>
      <ul className="divide-y divide-gray-100 border-t border-gray-100 md:border-t-0">
        {active.map((a) => <Row key={a.id} a={a} paint={paint} canConnect={canConnect} onOpen={onOpen} onDo={onDo} />)}
        {rest.map((a) => (
          <li key={a.id} className="px-4 sm:px-5 py-3 flex items-center gap-3 opacity-70"><Mark account={a} paint={paint} size={28} />
            <button type="button" onClick={() => onOpen(a.id)} className="text-sm text-gray-800 truncate">{a.name}</button><Pill>{a.status === "paused" ? "Paused" : "Closed"}</Pill></li>
        ))}
      </ul>
    </Card>
  );
}
