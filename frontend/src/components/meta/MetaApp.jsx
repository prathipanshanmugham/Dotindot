// Our app at Meta: its number and secret, typed in once. WhatsApp chats and ad leads both use it.
import { useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { copyText } from "@/lib/native";
import { Field, Trouble } from "@/components/kit";
import { PasswordInput } from "@/components/PasswordInput";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { CheckCircle2, ChevronDown, Copy, Loader2 } from "lucide-react";

export const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";

/** One numbered step of a set-up: done, or what is still missing. */
export const Step = ({ n, done, title, children, testid }) => (
  <li className="flex gap-3" data-testid={testid} data-done={!!done}>
    <span className={`mt-0.5 h-7 w-7 shrink-0 rounded-full flex items-center justify-center text-sm font-bold ${done ? "bg-emerald-50 text-emerald-700" : "bg-[#FFF1E6] text-[#C2410C]"}`}>{done ? <CheckCircle2 className="h-4.5 w-4.5" style={{ height: 18, width: 18 }} /> : n}</span>
    <div className="min-w-0 flex-1 space-y-2.5 pb-1"><div className="font-semibold text-gray-900 leading-8">{title}</div>{children}</div>
  </li>
);

export const CopyLine = ({ label, value, testid }) => (
  <div>
    <div className="text-xs text-gray-500">{label}</div>
    <div className="mt-1 flex items-center gap-1.5 rounded-lg border border-gray-200 bg-gray-50 pl-3 pr-1 py-1">
      <code className="min-w-0 flex-1 text-[13px] text-gray-800 [overflow-wrap:anywhere]" data-testid={testid}>{value}</code>
      <Button type="button" size="icon" variant="ghost" className="h-9 w-9 shrink-0" onClick={() => copyText(value)} aria-label={`Copy ${label.toLowerCase()}`}><Copy className="h-4 w-4" /></Button>
    </div>
  </div>
);

export const More = ({ title, children, testid }) => (
  <details className="group rounded-xl border border-gray-200 bg-white" data-testid={testid}>
    <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3.5 py-2.5 text-sm font-medium text-gray-700 [&::-webkit-details-marker]:hidden">{title}<ChevronDown className="h-4 w-4 text-gray-400 transition-transform group-open:rotate-180" /></summary>
    <div className="space-y-3 border-t border-gray-100 px-3.5 py-3 text-sm text-gray-700">{children}</div>
  </details>
);

/** App ID and App secret. onSaved(meta) with what the server knows afterwards. */
export function MetaAppForm({ meta, onSaved }) {
  const ready = meta.app_id && meta.secret_set;
  const [open, setOpen] = useState(!ready);
  const [f, setF] = useState({ app_id: meta.app_id || "", secret: "" });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setProblem("");
    try {
      const { data } = await api.put("/messaging/meta-app", { app_id: f.app_id, ...(f.secret.trim() ? { secret: f.secret } : {}) });
      setF({ app_id: data.app_id, secret: "" });
      if (data.app_id && data.secret_set) setOpen(false);
      toast.success("Saved");
      onSaved(data);
    } catch (err) { setProblem(apiError(err)); } finally { setBusy(false); }
  };
  if (!open) return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-gray-700"><span>App {meta.app_id}, secret saved ({meta.secret_hint})</span>
      <button type="button" onClick={() => setOpen(true)} className="font-semibold text-[#C2410C]" data-testid="meta-app-change">Change</button></div>
  );
  return (
    <form onSubmit={save} className="space-y-3">
      <p className="text-sm text-gray-600">On <a className="font-semibold text-[#C2410C]" href="https://developers.facebook.com/apps" target="_blank" rel="noopener noreferrer">developers.facebook.com/apps</a>, open your app, then <b>App settings → Basic</b>. Both are at the top.</p>
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="App ID"><Input inputMode="numeric" value={f.app_id} onChange={(e) => setF({ ...f, app_id: e.target.value })} placeholder="e.g. 1234567890123456" data-testid="meta-app-id" /></Field>
        <Field label="App secret" hint={meta.secret_set ? "Saved. Leave empty to keep it." : "Tap Show next to it at Meta, then copy it here."}><PasswordInput value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} autoComplete="off" data-testid="meta-app-secret" /></Field>
      </div>
      <Trouble testid="meta-app-problem">{problem}</Trouble>
      <Button type="submit" disabled={busy || !f.app_id.trim() || (!meta.secret_set && !f.secret.trim())} className={ORANGE} data-testid="meta-app-save">{busy && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />}Save</Button>
    </form>
  );
}

/** Another tool gets this app's news now: go on only when that's fine. */
export const TakeOver = ({ text, busy, onYes, onNo }) => (
  <div className="rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-sm text-amber-900 space-y-2.5" role="alert" data-testid="meta-take-over">
    <p>{text} If you go on, that tool stops getting it. If you still need it, make a second app at Meta for dotindot.</p>
    <div className="flex flex-wrap gap-2"><Button size="sm" className={ORANGE} disabled={busy} onClick={onYes} data-testid="meta-take-over-yes">Send it here instead</Button><Button size="sm" variant="outline" onClick={onNo}>Leave it</Button></div>
  </div>
);
