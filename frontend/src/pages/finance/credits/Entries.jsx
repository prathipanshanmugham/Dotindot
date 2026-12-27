// Every line of Finance → API Credits: top-ups, checked balances and use. What came in by itself is marked, and can't be deleted here: it would come back.
import { useCallback, useEffect, useState } from "react";
import { ClipboardPaste, Plus } from "lucide-react";
import api, { apiError } from "@/lib/api";
import ExportMenu from "@/components/ExportMenu";
import { BulkDeleteBar, RowDeleteControls, useRecordDelete } from "@/components/RecordDelete";
import { useShowMore } from "@/components/ShowMore";
import { ChoiceSelect } from "@/components/Combo";
import { CouldntLoad, Empty, Pill, Spinner, fmtDate } from "@/components/kit";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { GO, KIND, money, rs, tokens } from "@/pages/finance/credits/parts";

export const EntryLine = ({ t, short, del }) => {
  const [label, tone] = KIND[t.kind] || [t.kind, "gray"];
  const who = t.client_name || (t.own ? "Ourselves" : "");
  const about = [!short && t.account_name, t.model, t.units > 0 && `${tokens(t.units)} ${t.unit_label || ""}`.trim(), t.project_name, t.agent_name, t.note].filter(Boolean).join(", ");
  return (
    <li className="flex items-start gap-3 px-4 sm:px-5 py-3" data-testid={`api-txn-row-${t.id}`}>
      {del && (del.mayDelete(t) ? <RowDeleteControls kit={del} row={t} className="mt-0.5" /> : del.canDelete ? <span className="w-[52px] shrink-0 hidden sm:block" /> : null)}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="text-[13px] text-gray-600">{fmtDate(t.date, { day: "numeric", month: "short", year: "numeric" })}</span><Pill tone={tone}>{label}</Pill>{t.auto && <span className="text-xs text-gray-500">by itself</span>}{t.ledger_tx_id && <span className="text-xs text-emerald-700">in the ledger</span>}</div>
        <div className="text-sm text-gray-900 mt-0.5 [overflow-wrap:anywhere]">{who || (t.kind === "usage" ? "Not given to a client yet" : t.entered_by_name || "")}</div>
        {about && <div className="text-xs text-gray-500 mt-0.5 [overflow-wrap:anywhere]">{about}</div>}
      </div>
      <div className="text-right shrink-0"><div className="font-mono text-sm font-semibold text-gray-900">{t.kind === "usage" ? "−" : t.kind === "topup" || t.kind === "refund" ? "+" : ""}{money(t.amount, t.currency)}</div>
        {t.currency !== "INR" && <div className="text-xs text-gray-500 font-mono">{rs(Math.abs(t.amount_inr))}</div>}{t.unpriced && <div className="text-xs text-amber-800">no price yet</div>}</div>
    </li>
  );
};

const WHICH = [["people", "Typed in by us"], ["itself", "Came in by itself"], ...Object.entries(KIND).map(([k, [l]]) => [k, l])];
const asked = (f) => ({ ...(f.account_id ? { account_id: f.account_id } : {}), ...(f.which === "people" || f.which === "itself" ? { by: f.which } : f.which ? { kind: f.which } : {}) });

export default function Entries({ accounts, start, ver, onChanged, onAdd, onPaste }) {
  const [f, setF] = useState(start ? { account_id: start, which: "" } : { account_id: "", which: "people" });
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    return api.get("/finance/api-credits/txns", { params: { limit: 1000, ...asked(f) }, latest: true }).then((r) => { setRows(r.data); setError(""); }).catch((e) => setError(apiError(e)));
  }, [f]);
  useEffect(() => { load(); }, [load, ver]);
  const list = useShowMore(rows, 60);
  const del = useRecordDelete({ coll: "api_credit_txns", permKey: "finance.delete", rows: list.shown, allowed: (t) => !t.auto, onDeleted: () => { load(); onChanged(); }, labelOf: (t) => `${(KIND[t.kind] || [t.kind])[0]} ${money(t.amount, t.currency)} on ${fmtDate(t.date)}` });
  return (
    <div className="space-y-3" data-testid="llm-entries">
      <div className="flex flex-col sm:flex-row sm:flex-wrap sm:items-center gap-2">
        <div className="grid grid-cols-2 gap-2 sm:flex">
          <ChoiceSelect value={f.account_id} none="All accounts" onChange={(v) => setF((x) => ({ ...x, account_id: v }))} options={accounts.map((a) => [a.id, a.name])} className="h-10 sm:w-52 bg-white" testid="api-filter-account" />
          <ChoiceSelect value={f.which} none="All entries" onChange={(v) => setF((x) => ({ ...x, which: v }))} options={WHICH} className="h-10 sm:w-48 bg-white" testid="api-filter-kind" />
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
          {del.dialog}<BulkDeleteBar kit={del} />
          <ExportMenu dataset="api-credits" params={asked(f)} />
          <Button size="sm" variant="outline" onClick={onPaste} disabled={!accounts.length} data-testid="llm-paste"><ClipboardPaste className="h-3.5 w-3.5" />Paste usage</Button>
          <Button size="sm" className={GO} onClick={onAdd} disabled={!accounts.length} data-testid="llm-entry-add"><Plus className="h-4 w-4" />Add an entry</Button>
        </div>
      </div>
      <Card className="border-gray-200/80 shadow-sm overflow-hidden">
        {error && !rows ? <CouldntLoad error={error} onRetry={load} /> : !rows ? <Spinner className="h-40" /> : rows.length === 0 ? <Empty title={f.which === "people" ? "Nothing typed in yet" : "No entries"} sub={f.which === "people" ? "Add a top-up here when you put money into an account. What comes in by itself is under “Came in by itself”." : ""} /> : (
          <><ul className="divide-y divide-gray-100">{list.shown.map((t) => <EntryLine key={t.id} t={t} del={del} />)}</ul>{list.more}
            {rows.length >= 1000 && <p className="px-4 py-3 text-xs text-gray-500 border-t border-gray-100">These are the latest 1,000. Choose an account or a kind to see older ones.</p>}</>
        )}
      </Card>
    </div>
  );
}
