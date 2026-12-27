// The API keys at the connected accounts, and which client each one works for.
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { KeyRound, Sparkles } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { PickCombo } from "@/components/Combo";
import { CouldntLoad, Empty, Pill, Spinner, fmtDate } from "@/components/kit";
import { GO, Mark, rs } from "@/pages/finance/credits/parts";

const Row = ({ k, choices, busy, give }) => (
  <li className="px-4 sm:px-5 py-3.5 grid grid-cols-[minmax(0,1fr)_auto] md:grid-cols-[minmax(0,1fr)_7rem_minmax(0,17rem)] gap-x-4 gap-y-2.5 md:items-center" data-testid={`llm-key-${k.id}`}>
    <div className="min-w-0">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{k.name}</span>
        {k.app && <Pill tone="orange">This app's key</Pill>}{k.gone && <Pill>Deleted there</Pill>}</div>
      <div className="text-xs text-gray-500 mt-0.5 [overflow-wrap:anywhere]">{[k.group, k.hint && `ends in ${k.hint}`, k.last_used ? `last used ${fmtDate(k.last_used, { day: "numeric", month: "short" })}` : "not used yet"].filter(Boolean).join(", ")}</div>
    </div>
    <div className="text-right text-sm"><span className="font-mono font-semibold text-gray-900">{rs(k.inr)}</span><span className="block text-xs text-gray-500">this month</span></div>
    <div className="min-w-0 col-span-2 md:col-span-1">
      <PickCombo value={k.whose === "own" ? "own" : k.client_id} none="Nobody yet" options={choices} disabled={busy} onChange={(v) => give(k, v)} testid={`llm-key-for-${k.id}`} />
      {k.app && <p className="text-xs text-gray-500 mt-1">Shared out to the clients by itself. Only what this key does elsewhere counts here.</p>}
      {k.suggest && <button type="button" disabled={busy} onClick={() => give(k, k.suggest.client_id)} className="mt-1.5 inline-flex items-center gap-1.5 text-[13px] font-semibold text-[#C2410C] py-1" data-testid={`llm-key-suggest-${k.id}`}><Sparkles className="h-3.5 w-3.5" />Is it {k.suggest.client_name}?</button>}
    </div>
  </li>
);

export default function Keys({ d, error, load, clients, accounts, paint, onChanged, onAdd, canConnect }) {
  const [busy, setBusy] = useState("");
  const choices = useMemo(() => [{ id: "own", name: "Ourselves" }, ...clients.map((c) => ({ id: c.id, name: c.name }))], [clients]);
  if (!d) return error ? <CouldntLoad error={error} onRetry={load} /> : <Spinner className="h-48" />;
  const run = async (id, work, said) => {
    setBusy(id);
    try { await work(); if (said) toast.success(said); await load(); onChanged(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(""); }
  };
  const send = (id, v) => api.put(`/finance/api-credits/sources/${id}`, v === "own" ? { whose: "own" } : v ? { whose: "client", client_id: v } : { whose: "" });
  const give = (k, v) => run(k.id, () => send(k.id, v), v === "own" ? `${k.name} is ours` : v ? `${k.name} works for ${clients.find((c) => c.id === v)?.name || "this client"}` : `${k.name} is for nobody yet`);
  const named = d.rows.filter((k) => k.suggest);
  const all = () => run("all", async () => { for (const k of named) await send(k.id, k.suggest.client_id); }, `${named.length} keys given to their clients`);
  const groups = accounts.map((a) => [a, d.rows.filter((k) => k.account_id === a.id)]).filter(([, rows]) => rows.length);
  return (
    <div className="space-y-4" data-testid="llm-keys">
      <p className="text-sm text-gray-600 max-w-2xl">Choose the client each key works for. Everything the key used counts for that client, also what it used before today. It is exact when every client has a key of their own.</p>
      {d.lost.map((a) => (
        <Card key={a.id} className="border-amber-200 bg-amber-50/60 px-4 sm:px-5 py-4 space-y-3" data-testid={`llm-lost-${a.id}`}>
          <p className="text-sm text-amber-950">This app's assistants work with a key{a.ends_in.length ? <> that ends in <span className="font-mono font-semibold">{a.ends_in.join(" or ")}</span></> : ""}. It isn't among the keys of {a.name}, so what they used can't be shared out to your clients. Which one is it?</p>
          <div className="flex flex-wrap gap-2">
            <div className="w-full sm:w-72"><PickCombo value={null} placeholder="Choose the key" options={d.rows.filter((k) => k.account_id === a.id).map((k) => ({ id: k.id, name: [k.name, k.hint && `…${k.hint}`].filter(Boolean).join(" ") }))}
              onChange={(v) => v && run(v, () => api.put(`/finance/api-credits/sources/${v}`, { app: true }), "Shared out to the clients from now on")} disabled={!!busy} testid={`llm-lost-key-${a.id}`} /></div>
            <Button variant="outline" disabled={!!busy} onClick={() => run(a.id, () => api.post(`/finance/api-credits/accounts/${a.id}/not-ours`), "Counted in an account of its own")} data-testid={`llm-lost-else-${a.id}`}>It's from another account</Button>
          </div>
        </Card>
      ))}
      {named.length > 1 && (
        <Card className="border-orange-200 bg-[#FFF7ED]/60 px-4 sm:px-5 py-3.5 flex flex-wrap items-center justify-between gap-3" data-testid="llm-named">
          <p className="text-sm text-gray-800 min-w-0 flex-1 basis-60">{named.length} keys are named after a client: {named.slice(0, 4).map((k) => k.suggest.client_name).filter((x, i, l) => l.indexOf(x) === i).join(", ")}{named.length > 4 ? " and more" : ""}.</p>
          <Button size="sm" className={GO} disabled={!!busy} onClick={all} data-testid="llm-named-all">{busy === "all" ? "Giving them…" : "Give them all"}</Button>
        </Card>
      )}
      {groups.length === 0 ? (
        <Card className="border-gray-200/80"><Empty icon={KeyRound} title="No keys yet" sub="Connect OpenAI, Claude or OpenRouter, and the keys you made there show up here with what each one used."
          action={canConnect ? <Button className={GO} onClick={onAdd}>Connect an account</Button> : null} /></Card>
      ) : groups.map(([a, rows]) => (
        <Card key={a.id} className="border-gray-200/80 shadow-sm overflow-hidden">
          <div className="px-4 sm:px-5 py-3 flex items-center gap-3 border-b border-gray-100 bg-gray-50/70"><Mark account={a} paint={paint} size={28} /><h2 className="text-sm font-semibold text-gray-900 min-w-0 truncate">{a.name}</h2>
            <span className="ml-auto text-xs text-gray-500 shrink-0">{a.by_key ? `${rows.length} key${rows.length === 1 ? "" : "s"}` : "counted as a whole"}</span></div>
          <ul className="divide-y divide-gray-100">{rows.map((k) => <Row key={k.id} k={k} choices={choices} busy={!!busy} give={give} />)}</ul>
        </Card>
      ))}
    </div>
  );
}
