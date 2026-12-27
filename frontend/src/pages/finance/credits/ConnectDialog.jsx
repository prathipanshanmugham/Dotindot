// Connect an LLM account with a key that reads costs: choose the provider, get the key there, paste it here.
import { useEffect, useState } from "react";
import { ChevronRight, ExternalLink, KeyRound, ShieldCheck } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ChoiceSelect } from "@/components/Combo";
import { Field, Trouble } from "@/components/kit";
import { GO } from "@/pages/finance/credits/parts";

const EMPTY = { key: "", name: "", balance: "", plan: "", into: "" };
const TELLS = { true: "Says what is left and what was used", false: "Says what was used. You type in the balance now and then." };

/** start: {provider, account} opens it for one provider or one account; account.connected: another key for the same account. */
export default function ConnectDialog({ open, onOpenChange, meta, accounts, start, onConnected, onByHand }) {
  const [provider, setProvider] = useState("");
  const [f, setF] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  const again = start?.account?.connected ? start.account : null;
  useEffect(() => { if (open) { setProvider(start?.provider || ""); setF({ ...EMPTY, into: start?.account?.id || "" }); setTrouble(""); setBusy(false); } }, [open, start]);
  const p = (meta?.connect || []).find((x) => x.provider === provider);
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e?.target ? e.target.value : e })); setTrouble(""); };
  const here = accounts.filter((a) => a.provider === provider && !a.connected && a.status === "active");
  const byApp = here.some((a) => a.by_app);
  const save = async (e) => {
    e?.preventDefault();
    setBusy(true); setTrouble("");
    try {
      if (again) { await api.put(`/finance/api-credits/accounts/${again.id}/key`, { key: f.key }); onConnected(again.id, true); } else {
        const { data } = await api.post("/finance/api-credits/connect", { provider, key: f.key, name: f.name.trim(), account_id: f.into && f.into !== "new" ? f.into : null,
          balance: p.balance === "checked" && f.balance !== "" ? Number(f.balance) : null, plan_price: provider === "elevenlabs" && f.plan !== "" ? Number(f.plan) : null });
        onConnected(data.id, false);
      }
      onOpenChange(false);
    } catch (err) { setTrouble(apiError(err)); } finally { setBusy(false); setF((x) => ({ ...x })); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg max-h-[92vh] overflow-y-auto" data-testid="llm-connect">
        <DialogHeader>
          <DialogTitle>{again ? `A new key for ${again.name}` : p ? `Connect ${p.label}` : "Connect an LLM account"}</DialogTitle>
          <DialogDescription>{p ? TELLS[p.balance === "live"] : "Its balance and what every key used then come in by themselves, every hour."}</DialogDescription>
        </DialogHeader>
        {!p ? (
          <div className="grid gap-2">
            {(meta?.connect || []).map((x) => (
              <button key={x.provider} type="button" onClick={() => setProvider(x.provider)} data-testid={`llm-connect-${x.provider}`} className="flex items-center gap-3 text-left rounded-xl border border-gray-200 px-3.5 py-3 hover:border-orange-300 hover:bg-orange-50/40">
                <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-gray-900">{x.label}</span><span className="block text-xs text-gray-600 mt-0.5">{TELLS[x.balance === "live"]}</span></span><ChevronRight className="h-4 w-4 text-gray-400 shrink-0" aria-hidden />
              </button>
            ))}
            <button type="button" onClick={() => { onOpenChange(false); onByHand(); }} data-testid="llm-connect-hand" className="flex items-center gap-3 text-left rounded-xl border border-dashed border-gray-300 px-3.5 py-3 hover:border-orange-300">
              <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-gray-900">Gemini, or another one</span><span className="block text-xs text-gray-600 mt-0.5">{meta?.google_note}</span></span><ChevronRight className="h-4 w-4 text-gray-400 shrink-0" aria-hidden />
            </button>
          </div>
        ) : (
          <form onSubmit={save} className="space-y-4 min-w-0">
            <ol className="rounded-xl bg-gray-50 border border-gray-200 px-3.5 py-3 text-[13px] text-gray-700 space-y-1.5 list-decimal list-inside marker:font-semibold marker:text-gray-900">
              {p.steps.map((s) => <li key={s}>{s}</li>)}
              <li>Paste it below.</li>
            </ol>
            <Button asChild variant="outline" size="sm"><a href={p.url} target="_blank" rel="noreferrer" data-testid="llm-connect-link">Open {p.key}s at {p.label}<ExternalLink className="h-3.5 w-3.5" /></a></Button>
            <Field label={p.key}>
              <Input type="password" autoComplete="off" spellCheck={false} value={f.key} onChange={set("key")} placeholder="Paste it here" data-testid="llm-connect-key" />
              <p className="text-xs text-gray-500 flex items-start gap-1.5"><ShieldCheck className="h-3.5 w-3.5 mt-px shrink-0 text-emerald-600" aria-hidden />It is tried first, then kept encrypted. Nobody sees it again, and it is only used to read costs.</p>
            </Field>
            {!again && p.balance === "checked" && (
              <Field label="What is left there now, in $ (if you pay in advance)">
                <Input type="number" inputMode="decimal" min="0" step="any" value={f.balance} onChange={set("balance")} placeholder="For example 42.50" data-testid="llm-connect-balance" />
                <p className="text-xs text-gray-500">{p.label} doesn't tell this to a key. You see it on its <a href={p.billing} target="_blank" rel="noreferrer" className="font-semibold text-[#C2410C]">billing page</a>. What is used from now on is taken off it.</p>
              </Field>
            )}
            {!again && provider === "elevenlabs" && (
              <Field label="What the plan costs a month, in ₹"><Input type="number" inputMode="decimal" min="0" step="any" value={f.plan} onChange={set("plan")} placeholder="For example 1900" data-testid="llm-connect-plan" />
                <p className="text-xs text-gray-500">ElevenLabs counts in credits. With the price, they show up in ₹ too.</p></Field>
            )}
            {!again && !start?.account && here.length > 0 && !byApp && (
              <Field label="Where to"><ChoiceSelect value={f.into || "new"} onChange={set("into")} options={[["new", "A new account"], ...here.map((a) => [a.id, `${a.name}, which is here already`])]} className="bg-white" testid="llm-connect-into" /></Field>
            )}
            {!again && !start?.account && (!f.into || f.into === "new") && (
              <Field label="Name"><Input value={f.name} onChange={set("name")} placeholder={p.label} maxLength={80} data-testid="llm-connect-name" /></Field>
            )}
            <Trouble>{trouble}</Trouble>
            <DialogFooter className="gap-2">
              <Button type="button" variant="outline" onClick={() => (start?.provider ? onOpenChange(false) : setProvider(""))}>{start?.provider ? "Cancel" : "Back"}</Button>
              <Button type="submit" className={GO} disabled={busy || !f.key.trim()} data-testid="llm-connect-save"><KeyRound className="h-4 w-4" />{busy ? "Trying the key…" : again ? "Save the key" : "Connect"}</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
