// Send a client their welcome form, or change one that's still open. Without a client it starts with who it's for, or makes a new client on the way.
import { useEffect, useState } from "react";
import api, { apiError } from "@/lib/api";
import { appUrl } from "@/lib/base";
import { Field, Spinner, Trouble } from "@/components/kit";
import { LocationSelect, useBranchOptions } from "@/components/BranchFilter";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { ShareAsk } from "@/components/stages/StageDialogs";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { CheckCircle2, ExternalLink } from "lucide-react";
import QuestionsEditor, { withKeys } from "./QuestionsEditor";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const ABOUT = { business: "Name, what they do, city, website", people: "Who we talk to, and a second person", billing: "GSTIN, name and address for the bills", brand: "Logo, colours, what they like, files", accounts: "Domain, Instagram, Google and others, with the login" };
const LANGS = [["", "The language of their phone"], ["ta", "Tamil"], ["en", "English"]];
const Tick = ({ checked, onChange, title, sub, testid }) => (
  <label className="flex items-start gap-3 px-3.5 py-3 cursor-pointer"><Checkbox checked={checked} onCheckedChange={(x) => onChange(!!x)} className="mt-0.5 h-5 w-5" data-testid={testid} /><span className="min-w-0"><span className="block text-sm font-medium text-gray-900">{title}</span>{sub && <span className="block text-xs text-gray-500">{sub}</span>}</span></label>
);

/** client: {id, name} or nothing. form: an open one to change. onSaved(form) afterwards. */
export default function SendWelcomeDialog({ open, onClose, client = null, form = null, onSaved }) {
  const [s, setS] = useState(null);
  const [v, setV] = useState(null);
  const [clients, setClients] = useState([]);
  const [who, setWho] = useState({ id: "", fresh: false, name: "", contact: "", phone: "", email: "", branch_id: null });
  const [send, setSend] = useState({ email: true, whatsapp: true });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState(null);
  const branches = useBranchOptions();
  useEffect(() => {
    if (!open) return;
    setProblem(""); setDone(null); setBusy(false); setV(null);
    setWho({ id: client?.id || "", fresh: false, name: "", contact: "", phone: "", email: "", branch_id: null });
    api.get("/welcome-forms/setup").then(({ data }) => {
      setS(data);
      const from = form ? { parts: form.part_list, accounts: form.account_keys, questions: form.questions, message: form.message || "", lang: form.lang || "" } : data.start;
      setV({ name: form?.name === "Welcome form" ? "" : form?.name || "", ...from, questions: withKeys(from.questions), remember: false });
    }).catch((e) => { setProblem(apiError(e)); setS({}); });
    if (!client && !form) api.get("/clients").then((r) => setClients(r.data.map((c) => ({ id: c.id, name: c.name })))).catch(() => {});
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!open) return null;
  const set = (k) => (x) => setV((o) => ({ ...o, [k]: x }));
  const part = (p, on) => setV((o) => ({ ...o, parts: on ? [...o.parts, p] : o.parts.filter((x) => x !== p) }));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setProblem("");
    const body = { ...v, parts: v.questions.length ? [...new Set([...v.parts, "questions"])] : v.parts.filter((p) => p !== "questions"), questions: v.questions.filter((q) => q.text.trim()).map(({ key, ...q }) => ({ ...q, options: (q.options || []).map((o) => o.trim()).filter(Boolean), options_ta: (q.options_ta || []).map((o) => o.trim()).filter(Boolean) })) };
    try {
      if (form) { const { data } = await api.put(`/welcome-forms/${form.id}`, body); onSaved?.(data); onClose(); return; }
      let cid = client?.id || who.id;
      if (!client && who.fresh) {
        const contacts = who.contact.trim() || who.phone.trim() || who.email.trim() ? [{ name: who.contact.trim(), phone: who.phone.trim(), email: who.email.trim(), role: "" }] : [];
        cid = (await api.post("/clients", { name: who.name.trim(), contacts, branch_id: who.branch_id || null })).data.id;
        setWho((o) => ({ ...o, id: cid, fresh: false }));                         // if the next step fails, pressing again doesn't make the client twice
        setClients((o) => [...o, { id: cid, name: who.name.trim() }]);
      }
      const { data } = await api.post("/welcome-forms", { ...body, client_id: cid, channels: [...(s.email && send.email ? ["email"] : []), ...(s.whatsapp && send.whatsapp ? ["whatsapp"] : [])] });
      setDone(data); onSaved?.(data.form);
    } catch (err) { setProblem(apiError(err)); } finally { setBusy(false); }
  };
  const ready = v && (v.parts.some((p) => p !== "questions") || v.questions.some((q) => q.text.trim())) && (client || form || (who.fresh ? who.name.trim().length > 1 : who.id));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-xl sm:max-h-[90vh] sm:overflow-y-auto" data-testid="welcome-dialog">
        {done ? (
          <>
            <DialogHeader><DialogTitle className="flex items-center gap-2 max-sm:justify-center"><CheckCircle2 className="h-5 w-5 text-emerald-600" /> {done.ask.sent ? "The form is on its way" : "The form is ready"}</DialogTitle>
              <DialogDescription>{done.ask.sent ? `Sent to ${done.ask.to.join(" and ")}. You get an alert when ${done.form.client_name} sends it back.` : `${done.ask.why}. Send ${done.form.client_name} the link yourself. They don't need a login.`}</DialogDescription></DialogHeader>
            <ShareAsk title={`Welcome form for ${done.form.client_name}`} path={done.form.path} wa={done.ask.wa_link} />
            <a href={appUrl(done.form.path)} target="_blank" rel="noopener noreferrer" className="text-sm font-semibold text-[#C2410C] inline-flex items-center gap-1.5 justify-center py-1" data-testid="welcome-look"><ExternalLink className="h-4 w-4" /> See it the way they do</a>
            <DialogFooter><Button className={ORANGE} onClick={onClose} data-testid="welcome-done-btn">Done</Button></DialogFooter>
          </>
        ) : (
          <>
            <DialogHeader><DialogTitle>{form ? "Change the form" : client ? `Welcome form for ${client.name}` : "Send a welcome form"}</DialogTitle>
              <DialogDescription>{form ? "What they filled in already stays." : "The client fills in their details from one private link, in English or Tamil."}</DialogDescription></DialogHeader>
            {!v ? (problem ? <Trouble testid="welcome-problem">{problem}</Trouble> : <Spinner className="h-40" />) : (
              <form onSubmit={save} className="space-y-5">
                {!client && !form && (
                  <div className="space-y-3">
                    {who.fresh ? (
                      <div className="rounded-xl border border-orange-200 bg-[#FFF7ED] p-3.5 space-y-3">
                        <Field label="Company name"><Input value={who.name} onChange={(e) => setWho({ ...who, name: e.target.value })} className="bg-white" maxLength={120} autoFocus data-testid="welcome-new-name" /></Field>
                        <div className="grid sm:grid-cols-2 gap-3">
                          <Field label="Contact (optional)"><Input value={who.contact} onChange={(e) => setWho({ ...who, contact: e.target.value })} className="bg-white" maxLength={80} /></Field>
                          <Field label="Phone (optional)"><Input type="tel" inputMode="tel" value={who.phone} onChange={(e) => setWho({ ...who, phone: e.target.value })} className="bg-white" maxLength={30} data-testid="welcome-new-phone" /></Field>
                          <Field label="Email (optional)"><Input type="email" inputMode="email" autoCapitalize="none" value={who.email} onChange={(e) => setWho({ ...who, email: e.target.value })} className="bg-white" maxLength={120} /></Field>
                          {branches.length > 1 && <Field label="Location"><LocationSelect value={who.branch_id} onChange={(b) => setWho({ ...who, branch_id: b })} testid="welcome-new-branch" /></Field>}
                        </div>
                        <button type="button" className="text-sm font-semibold text-[#C2410C] py-1" onClick={() => setWho({ ...who, fresh: false })}>It's a client we have</button>
                      </div>
                    ) : (
                      <Field label="Who is it for?"><PickCombo value={who.id} onChange={(x) => setWho({ ...who, id: x })} options={clients} placeholder="Choose a client…" testid="welcome-client" />
                        <button type="button" className="text-sm font-semibold text-[#C2410C] py-1" onClick={() => setWho({ ...who, fresh: true, id: "" })} data-testid="welcome-new-client">A new client</button></Field>
                    )}
                  </div>
                )}
                <Field label="What do you need from them?">
                  <div className="rounded-xl border border-gray-200 divide-y divide-gray-100 bg-white">
                    {Object.entries(ABOUT).map(([p, sub]) => (
                      <div key={p}><Tick checked={v.parts.includes(p)} onChange={(on) => part(p, on)} title={s.part_names[p]} sub={sub} testid={`welcome-want-${p}`} />
                        {p === "accounts" && v.parts.includes("accounts") && (
                          <div className="px-3.5 pb-3 flex flex-wrap gap-1.5">{s.accounts.map((a) => { const on = v.accounts.includes(a.key); return <button key={a.key} type="button" aria-pressed={on} onClick={() => set("accounts")(on ? v.accounts.filter((x) => x !== a.key) : [...v.accounts, a.key])} className={`rounded-full border px-3 h-8 !min-h-0 text-xs font-semibold ${on ? "border-[#F26B21] bg-[#FFF7ED] text-[#C2410C]" : "border-gray-300 text-gray-600"}`}>{a.name}</button>; })}</div>)}
                      </div>))}
                  </div>
                </Field>
                <Field label={`Our questions${v.questions.length ? ` (${v.questions.length})` : ""}`}><QuestionsEditor value={v.questions} onChange={set("questions")} sets={s.sets} canTranslate={s.translate} /></Field>
                <Field label="A few words from you (optional)" hint="They see this on the first page and in the message with the link"><Textarea rows={2} value={v.message} onChange={(e) => set("message")(e.target.value)} maxLength={1500} data-testid="welcome-message" /></Field>
                <div className="grid sm:grid-cols-2 gap-3">
                  <Field label="Opens in" hint="They can switch at any time"><ChoiceSelect value={v.lang || "auto"} onChange={(x) => set("lang")(x === "auto" ? "" : x)} options={LANGS.map(([k, l]) => [k || "auto", l])} testid="welcome-lang" /></Field>
                  <Field label="Name for us (optional)" hint="The client never sees it"><Input value={v.name} onChange={(e) => set("name")(e.target.value)} maxLength={120} data-testid="welcome-ours" /></Field>
                </div>
                {!form && (
                  <div className="rounded-xl border border-gray-200 divide-y divide-gray-100 bg-white">
                    {s.email && <Tick checked={send.email} onChange={(x) => setSend({ ...send, email: x })} title="Send it by email" sub="To the client's main contact" />}
                    {s.whatsapp && <Tick checked={send.whatsapp} onChange={(x) => setSend({ ...send, whatsapp: x })} title="Send it on WhatsApp" sub="To the client's main contact" />}
                    <Tick checked={v.remember} onChange={set("remember")} title="Start with this next time" sub="The same parts, questions and words" testid="welcome-remember" />
                  </div>
                )}
                <Trouble testid="welcome-problem">{problem}</Trouble>
                <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" className={ORANGE} disabled={busy || !ready} data-testid="welcome-save">{busy ? "One moment…" : form ? "Save" : (s.email && send.email) || (s.whatsapp && send.whatsapp) ? "Send the form" : "Make the link"}</Button></DialogFooter>
              </form>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
