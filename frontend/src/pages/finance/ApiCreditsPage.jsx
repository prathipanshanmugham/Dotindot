// Finance → API Credits: what is left on every LLM account, and what each client used. The parts are in ./credits.
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Bot, KeyRound, Plug, Tags, Users } from "lucide-react";
import FinanceLayout from "@/components/FinanceLayout";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { CouldntLoad, PillTabs, Spinner, useLoad } from "@/components/kit";
import AccountSheet from "@/pages/finance/credits/AccountSheet";
import Balances from "@/pages/finance/credits/Balances";
import ClientUse, { ClientSheet } from "@/pages/finance/credits/ClientUse";
import ConnectDialog from "@/pages/finance/credits/ConnectDialog";
import { AccountDialog, BalanceDialog, EntryDialog, ImportDialog, PlanDialog, PricesDialog } from "@/pages/finance/credits/Dialogs";
import Entries from "@/pages/finance/credits/Entries";
import Keys from "@/pages/finance/credits/Keys";
import { GO, usePaint } from "@/pages/finance/credits/parts";

const STEPS = [
  [Plug, "Connect each LLM account once", "OpenAI, Claude, OpenRouter, DeepSeek or ElevenLabs, with a key that may read costs."],
  [KeyRound, "Give every client a key of their own", "Make it at the provider, and use it in that client's chatbot or app."],
  [Users, "Choose the client for each key here", "From then on you see what each client used, every hour."],
];

const Start = ({ canConnect, onAdd, onByHand }) => (
  <Card className="border-gray-200/80 shadow-sm p-5 sm:p-8" data-testid="llm-start">
    <h2 className="text-lg font-bold text-gray-900">See what is left on every LLM, and what each client uses</h2>
    <ol className="mt-5 grid gap-4 sm:grid-cols-3">
      {STEPS.map(([Icon, title, text], i) => (
        <li key={title} className="flex sm:flex-col gap-3"><span className="h-9 w-9 rounded-xl bg-[#FFF7ED] text-[#F26B21] flex items-center justify-center shrink-0"><Icon className="h-[18px] w-[18px]" aria-hidden /></span>
          <div><div className="text-sm font-semibold text-gray-900">{i + 1}. {title}</div><p className="text-[13px] text-gray-600 mt-0.5">{text}</p></div></li>
      ))}
    </ol>
    <p className="mt-5 text-[13px] text-gray-600 flex items-start gap-2"><Bot className="h-4 w-4 text-[#F26B21] shrink-0 mt-0.5" aria-hidden />This app's own assistants, in the client login and on WhatsApp, are counted for each client by themselves.</p>
    <div className="mt-6 flex flex-wrap gap-2">
      <Button className={GO} onClick={onAdd} data-testid="llm-start-connect">Connect an account</Button>
      <Button variant="outline" onClick={onByHand}>Add one by hand</Button>
    </div>
    {!canConnect && <p className="mt-3 text-xs text-gray-500">Connecting needs the AI settings permission. A super admin can do it, or give it to you.</p>}
  </Card>
);

export default function ApiCreditsPage() {
  const [sp, setSp] = useSearchParams();
  const view = ["keys", "entries"].includes(sp.get("view")) ? sp.get("view") : "overview";
  const [month, setMonth] = useState("");
  const [ver, setVer] = useState(0);
  const [dialog, setDialog] = useState({});                                          // {what: "connect" | "hand" | "balance" | "plan" | "entry" | "paste" | "prices", account, kind}
  const [meta] = useLoad("/finance/api-credits/meta");
  const [accounts, loadAccounts, , error] = useLoad("/finance/api-credits/accounts");
  const [use, loadUse, , useError] = useLoad("/finance/api-credits/clients", { month: month || undefined });
  const [keys, loadKeys, , keysError] = useLoad(view === "keys" ? "/finance/api-credits/sources" : null);
  const paint = usePaint(accounts);
  const go = useCallback((changes) => setSp((old) => {
    const p = new URLSearchParams(old);
    Object.entries(changes).forEach(([k, v]) => (v ? p.set(k, v) : p.delete(k)));
    return p;
  }), [setSp]);
  const refresh = useCallback(() => { loadAccounts(); loadUse(); if (view === "keys") loadKeys(); setVer((v) => v + 1); }, [loadAccounts, loadUse, loadKeys, view]);

  // while an account is being read for the first time, look again until it is done
  const reading = (accounts || []).some((a) => a.reading);
  useEffect(() => {
    if (!reading) return undefined;
    const t = setInterval(refresh, 2500);
    return () => clearInterval(t);
  }, [reading, refresh]);

  if (!accounts) return <FinanceLayout title="API Credits">{error ? <CouldntLoad error={error} onRetry={loadAccounts} /> : <Spinner />}</FinanceLayout>;
  const canConnect = !!meta?.can_connect;
  const close = () => setDialog({});
  const doIt = (what, account) => {
    if (what === "connect" || what === "key") setDialog({ what: "connect", start: { provider: account.provider, account } });
    else if (what === "edit") setDialog({ what: "hand", account });
    else setDialog({ what, account, kind: "topup" });
  };
  const add = () => (canConnect ? setDialog({ what: "connect" }) : setDialog({ what: "hand" }));
  const connected = (id, again) => { toast.success(again ? "The new key works. Reading it now." : "Connected. Reading it now."); if (!again) go({ account: "", client: "" }); refresh(); };
  const waiting = use?.waiting_keys || 0;
  const people = meta?.clients || [];
  return (
    <FinanceLayout title="API Credits" subtitle="What is left on every LLM account, and what each client used.">
      {accounts.length === 0 ? <Start canConnect={canConnect} onAdd={add} onByHand={() => setDialog({ what: "hand" })} /> : (
        <>
          <PillTabs testid="llm-tabs" value={view} onChange={(v) => go({ view: v === "overview" ? "" : v, of: "" })} tabs={[["overview", "Balances and clients"], ["keys", "Keys", waiting || null], ["entries", "Entries"]]} />
          {view === "overview" && (
            <div className="space-y-5">
              <Balances accounts={accounts} paint={paint} canConnect={canConnect} onOpen={(id) => go({ account: id })} onDo={doIt} onAdd={add} />
              <ClientUse d={use} error={useError} retry={loadUse} month={month} setMonth={setMonth} paint={paint} onOpen={(id) => go({ client: id })} onKeys={() => go({ view: "keys", client: "" })} onPrices={() => setDialog({ what: "prices" })} />
              <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2 text-xs text-gray-500">
                <p className="max-w-xl">Days are the providers' own (UTC). Costs of the last hours can still change, until the provider has counted them.</p>
                <button type="button" onClick={() => setDialog({ what: "prices" })} className="inline-flex items-center gap-1.5 font-semibold text-[#C2410C]" data-testid="llm-prices-open"><Tags className="h-3.5 w-3.5" aria-hidden />Prices this app counts with</button>
              </div>
            </div>
          )}
          {view === "keys" && <Keys d={keys} error={keysError} load={loadKeys} clients={people} accounts={accounts} paint={paint} canConnect={canConnect} onAdd={add} onChanged={() => { loadAccounts(); loadUse(); }} />}
          {view === "entries" && <Entries key={sp.get("of") || ""} start={sp.get("of")} accounts={accounts} ver={ver} onChanged={refresh} onAdd={() => setDialog({ what: "entry", kind: "topup" })} onPaste={() => setDialog({ what: "paste" })} />}
        </>
      )}
      <ConnectDialog open={dialog.what === "connect"} onOpenChange={(o) => !o && close()} meta={meta} accounts={accounts} start={dialog.start} onConnected={connected} onByHand={() => setDialog({ what: "hand" })} />
      <AccountDialog open={dialog.what === "hand"} onOpenChange={(o) => !o && close()} account={dialog.what === "hand" ? dialog.account : null} meta={meta} onSaved={refresh} />
      <BalanceDialog account={dialog.what === "balance" ? dialog.account : null} onClose={close} onSaved={refresh} />
      <PlanDialog account={dialog.what === "plan" ? dialog.account : null} onClose={close} onSaved={refresh} />
      <EntryDialog start={dialog.what === "entry" ? dialog : null} onClose={close} accounts={accounts} clients={people} onSaved={refresh} />
      <ImportDialog open={dialog.what === "paste"} onOpenChange={(o) => !o && close()} accounts={accounts} start={dialog.account} onSaved={refresh} />
      <PricesDialog open={dialog.what === "prices"} onOpenChange={(o) => !o && close()} onSaved={refresh} />
      <AccountSheet id={sp.get("account")} ver={ver} paint={paint} canConnect={canConnect} canDelete={!!meta?.can_delete} onClose={() => go({ account: "" })} onChanged={() => { loadAccounts(); loadUse(); }} onDo={doIt} onKeys={() => go({ account: "", view: "keys" })} onEntries={(id) => go({ account: "", view: "entries", of: id })} />
      <ClientSheet id={sp.get("client")} month={month || use?.month} setMonth={setMonth} months={use?.months || []} paint={paint} onClose={() => go({ client: "" })} onChanged={loadUse} onKeys={() => go({ client: "", view: "keys" })} />
    </FinanceLayout>
  );
}
