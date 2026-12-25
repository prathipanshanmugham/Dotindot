// v4.7 Clients → Client assistant: what clients ask it, which clients can reach it, trying it as a client, and how it answers.
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useLoad, ago, Empty, Field, fmtDateTime, PageHead, Pill, PillTabs, Spinner } from "@/components/kit";
import AssistantWindow, { Face, Said } from "@/components/assistant/AssistantWindow";
import { useAssistant } from "@/components/assistant/useAssistant";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { RecordDeleteDialog } from "@/components/RecordDelete";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { AlertTriangle, ArrowLeft, Building2, Languages, MessageCircle, Plus, Search, Sparkles, Trash2 } from "lucide-react";

const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";

function Status({ d }) {
  const s = d.settings;
  const [Icon, tone, title, text] = !s.enabled
    ? [AlertTriangle, "border-gray-200 bg-gray-50", `${s.name} is switched off.`, "Clients don't see it in their login."]
    : d.provider
      ? [Sparkles, "border-emerald-200 bg-emerald-50/50", `${s.name} answers with ${d.provider_label}.`, `It understands any language, also typed in English letters. ${d.answers_today} of ${s.daily_limit} AI answers used today.`]
      : [AlertTriangle, "border-amber-200 bg-amber-50/60", "No AI key is connected yet.",
        `Until then ${s.name} answers the common questions by itself, in ${d.languages.length} languages. With a key it understands any question.`];
  return (
    <Card className={`shadow-sm ${tone}`} data-testid="ca-status">
      <CardContent className="p-4 flex flex-wrap items-start gap-3">
        <Icon className={`h-5 w-5 mt-0.5 shrink-0 ${!s.enabled ? "text-gray-500" : d.provider ? "text-emerald-600" : "text-amber-600"}`} />
        <div className="min-w-0 flex-1 basis-60 text-sm"><div className="font-semibold text-gray-900">{title}</div><div className="text-gray-700">{text}</div>
          {d.last_error && <div className="mt-1.5 text-red-700">The last AI answer failed {ago(d.last_error.at)}: {d.last_error.text}. The client got the answer without AI.</div>}</div>
        {d.can_set_up && !d.provider && <Button size="sm" variant="outline" asChild><Link to="/settings/ai?tab=providers">Add a key in Settings → AI</Link></Button>}
      </CardContent>
    </Card>
  );
}

function Transcript({ id, d, onClose, onDeleted }) {
  const [c, , setC] = useLoad(`/client-assistant/chats/${id}`);
  const [english, setEnglish] = useState(false);
  const [busy, setBusy] = useState(false);
  const [bin, setBin] = useState(null);
  const other = c?.messages.some((m) => m.lang && m.lang !== "en");
  const translate = async () => {
    if (english) { setEnglish(false); return; }
    if (c.messages.some((m) => m.lang && m.lang !== "en" && !m.english)) {
      setBusy(true);
      try { setC((await api.post(`/client-assistant/chats/${id}/english`)).data); } catch (e) { toast.error(apiError(e)); setBusy(false); return; }
      setBusy(false);
    }
    setEnglish(true);
  };
  return (
    <Sheet open onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full sm:max-w-lg p-0 flex flex-col" data-testid="ca-transcript">
        <SheetHeader className="p-5 pb-3 border-b border-gray-100 text-left">
          <SheetTitle className="text-lg leading-snug pr-6">{c ? c.client_name : "Conversation"}</SheetTitle>
          <SheetDescription>{c ? `${c.user_name} · ${c.language} · started ${fmtDateTime(c.created_at)}` : "Loading…"}</SheetDescription>
          {c && (
            <div className="flex flex-wrap gap-2 pt-1">
              {other && d.provider && <Button size="sm" variant="outline" className="h-8" disabled={busy} onClick={translate} data-testid="ca-english"><Languages className="h-3.5 w-3.5 mr-1.5" />{busy ? "Translating…" : english ? "Hide the English" : "In English"}</Button>}
              <Button size="sm" variant="outline" className="h-8" asChild><Link to={`/clients/${c.client_id}`}><Building2 className="h-3.5 w-3.5 mr-1.5" />Client</Link></Button>
              {c.can_delete && <Button size="sm" variant="ghost" className="h-8 text-gray-500 hover:text-red-600" onClick={() => setBin(c)} data-testid="ca-delete"><Trash2 className="h-3.5 w-3.5 mr-1.5" />Delete</Button>}
            </div>
          )}
        </SheetHeader>
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {!c ? <Spinner className="h-40" /> : c.messages.map((m) => (
            <div key={m.id} className={m.role === "user" ? "flex justify-end" : "flex gap-2.5"}>
              {m.role !== "user" && <Face size={26} />}
              <div className={m.role === "user" ? "max-w-[85%] rounded-2xl rounded-ee-md bg-[#FFEDDC] px-3.5 py-2" : "min-w-0 flex-1"}>
                <Said text={m.text} lang={m.lang} dir={m.dir} />
                {english && m.english && <p className="mt-1.5 border-s-2 border-gray-200 ps-2.5 text-[13px] leading-5 text-gray-600 whitespace-pre-line">{m.english}</p>}
                {m.role !== "user" && (!m.known || m.ticket) && (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {!m.known && <Pill tone="amber">Didn't know this</Pill>}
                    {m.ticket && <Link to={`/support?ticket=${m.ticket.id}`}><Pill tone="green">{m.ticket.number}</Pill></Link>}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
        {bin && <RecordDeleteDialog coll="portal_chats" target={bin} labelOf={(r) => `the conversation with ${r.user_name}`} onClose={() => setBin(null)} onDeleted={() => { setBin(null); onDeleted(); }} />}
      </SheetContent>
    </Sheet>
  );
}

function Conversations({ d, reload, toClients }) {
  const [sp, setSp] = useSearchParams();
  const client = sp.get("client") || "", only = sp.get("only") || "";
  const [rows, again] = useLoad("/client-assistant/chats", { client_id: client, only, limit: 100 }, [client, only]);
  const [open, setOpen] = useState(null);
  const set = (k, v) => setSp((x) => { const n = new URLSearchParams(x); if (v) n.set(k, v); else n.delete(k); return n; }, { replace: true });
  const withLogin = d.clients.filter((c) => c.logins).length;
  return (
    <Card className="border-gray-200/80 shadow-sm">
      <CardContent className="p-4 sm:p-5 space-y-3">
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2 sm:gap-3 pb-1">
          {[[d.counts.conversations, d.counts.conversations === 1 ? "conversation" : "conversations"], [d.counts.unanswered, "with something it didn't know"], [d.counts.tickets, "sent to us as a ticket"], [`${withLogin} of ${d.clients.length}`, "clients have a login"]]
            .map(([n, label]) => <div key={label} className="rounded-xl bg-gray-50 px-3 py-2.5"><div className="text-lg font-bold text-gray-900 tabular-nums">{n}</div><div className="text-xs text-gray-600">{label}</div></div>)}
        </div>
        <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 sm:gap-3">
          <PillTabs value={only || "all"} onChange={(v) => set("only", v === "all" ? "" : v)} testid="ca-only" tabs={[["all", "All"], ["unanswered", "Didn't know", d.counts.unanswered], ["tickets", "Sent to us", d.counts.tickets]]} />
          <PickCombo value={client} onChange={(v) => set("client", v)} options={d.clients} none="Every client" testid="ca-client" className="sm:ml-auto sm:w-60" />
        </div>
        {!rows ? <Spinner className="h-32" /> : !rows.length ? (
          <Empty icon={MessageCircle} title={only || client ? "Nothing here" : "No conversations yet"}
            sub={only || client ? "No conversation fits these filters." : `${withLogin} of ${many(d.clients.length, "client")} ${withLogin === 1 ? "has" : "have"} a login. Once they sign in and ask something, it appears here.`}
            action={!only && !client && withLogin < d.clients.length ? <Button size="sm" variant="outline" onClick={toClients}>See who can sign in</Button> : null} />
        ) : (
          <div className="divide-y divide-gray-100 border-y border-gray-100" data-testid="ca-chats">
            {rows.map((c) => (
              <button key={c.id} type="button" onClick={() => setOpen(c.id)} className="w-full flex items-start gap-3 py-3 px-1 text-left hover:bg-gray-50/80" data-testid={`ca-chat-${c.id}`}>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm"><span className="font-semibold text-gray-900">{c.client_name}</span><span className="text-gray-500">{c.user_name}</span></div>
                  <div className="text-sm text-gray-700 leading-7 truncate" lang={c.lang} dir="auto">{c.title}</div>
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-gray-500"><Pill tone="gray">{c.language}</Pill>{c.unanswered > 0 && <Pill tone="amber">Didn't know {c.unanswered}</Pill>}{c.tickets > 0 && <Pill tone="green">Sent to us</Pill>}
                    <span>{many(c.asked, "question")} · {ago(c.updated_at)}</span></div>
                </div>
              </button>
            ))}
          </div>
        )}
      </CardContent>
      {open && <Transcript id={open} d={d} onClose={() => setOpen(null)} onDeleted={() => { setOpen(null); again(); reload(); }} />}
    </Card>
  );
}

function ClientList({ d, setD }) {
  const [q, setQ] = useState("");
  const rows = useMemo(() => d.clients.filter((c) => c.name.toLowerCase().includes(q.trim().toLowerCase())).sort((a, b) => !!a.logins - !!b.logins || a.name.localeCompare(b.name)), [d.clients, q]);
  const names = Object.fromEntries(d.languages.map((l) => [l.code, l.name]));
  const without = d.clients.filter((c) => !c.logins).length;
  const turn = async (c, on) => {
    const put = (value) => setD((x) => ({ ...x, clients: x.clients.map((y) => (y.id === c.id ? { ...y, on: value } : y)) }));
    put(on);
    try { await api.put(`/client-assistant/clients/${c.id}`, { on }); toast.success(`${d.settings.name} is ${on ? "on" : "off"} for ${c.name}`); } catch (e) { put(!on); toast.error(apiError(e)); }
  };
  return (
    <Card className="border-gray-200/80 shadow-sm">
      <CardContent className="p-4 sm:p-5 space-y-3">
        <p className="text-sm text-gray-600">{without ? `${many(without, "client")} ${without === 1 ? "has" : "have"} no login yet, so they can't reach the assistant. Add one and send them the details.` : "Every client has a login."}</p>
        {d.clients.length > 8 && <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search clients…" className="pl-9" data-testid="ca-search" /></div>}
        <div className="divide-y divide-gray-100 border-y border-gray-100" data-testid="ca-clients">
          {rows.map((c) => (
            <div key={c.id} className="flex items-center gap-3 py-3" data-testid={`ca-client-${c.id}`}>
              <div className="min-w-0 flex-1">
                <Link to={`/clients/${c.id}`} className="block font-semibold text-sm text-gray-900 truncate hover:text-[#F26B21]">{c.name}</Link>
                <div className="text-xs text-gray-500">{c.logins ? many(c.logins, "login") : "No login yet"}{c.language !== "en" ? ` · ${names[c.language]} is offered first` : ""}</div>
              </div>
              {!c.logins && d.can_manage_logins && <Button size="sm" variant="outline" className="h-8 shrink-0" asChild><Link to={`/clients/${c.id}/dashboard#logins`}><Plus className="h-3.5 w-3.5 mr-1" />Add login</Link></Button>}
              <Switch checked={c.on} disabled={!d.can_manage_logins} onCheckedChange={(v) => turn(c, v)} aria-label={`${d.settings.name} for ${c.name}`} data-testid={`ca-switch-${c.id}`} />
            </div>
          ))}
          {!rows.length && <p className="py-6 text-center text-sm text-gray-400">No client matches.</p>}
        </div>
      </CardContent>
    </Card>
  );
}

const tryAs = (client_id) => {
  const post = (body) => api.post("/client-assistant/try", { client_id, lang: "auto", ...body }).then((r) => r.data);
  return {
    load: () => post({}), language: (lang) => post({ lang }), fresh: (lang) => post({ lang: lang || "auto" }),
    send: ({ text, lang, before }) => post({ text, lang: lang || "auto", before: before.map((m) => ({ role: m.role, text: m.text, lang: m.lang || "" })) }),
  };
};
const TryWindow = ({ client, said }) => {
  const io = useMemo(() => tryAs(client), [client]);
  const a = useAssistant(io);
  const { s, waiting, send } = a;
  const ready = !!s, busy = useRef(false);
  busy.current = waiting;
  useEffect(() => { if (said.n && ready && !busy.current) send(said.text); }, [said, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  return <AssistantWindow a={a} note="A try-out: the answers are real, nothing is kept and no ticket is made." />;
};
const EXAMPLES = [["ta", "என் பில் எவ்வளவு?"], ["ta", "project epdi poguthu"], ["hi", "इस महीने कितनी लीड आईं?"], ["hi", "kitna paisa dena hai"], ["te", "నా ప్రాజెక్ట్ ఎలా సాగుతోంది?"],
  ["kn", "ಯಾವ ಕೊಟೇಶನ್ ನನ್ನ ಒಪ್ಪಿಗೆಗಾಗಿ ಕಾಯುತ್ತಿದೆ?"], ["ml", "വെബ്സൈറ്റിലെ ഫോട്ടോ മാറ്റണം"]];

function TryIt({ d }) {
  const [sp] = useSearchParams();
  const first = d.clients.find((c) => c.id === sp.get("client")) || d.clients.find((c) => c.logins) || d.clients[0];
  const [client, setClient] = useState(first?.id || "");
  const [said, setSaid] = useState({ n: 0, text: "" });
  const box = useRef(null);
  const ask = (text) => { setSaid((x) => ({ n: x.n + 1, text })); box.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); };      // on a phone the answer would come below the screen
  if (!first) return <Empty icon={Building2} title="No clients yet" sub="Add a client first. Then you can ask as them." />;
  return (
    <div className="grid lg:grid-cols-[1fr_420px] gap-4 lg:gap-6 items-start">
      <div className="min-w-0 space-y-4">
        <Field label="Ask as this client" className="lg:max-w-sm"><PickCombo value={client} onChange={(c) => { setClient(c); setSaid({ n: 0, text: "" }); }} options={d.clients} testid="ca-try-client" /></Field>
        <div className="space-y-2">
          <div className="text-sm font-medium text-gray-700">Tap one to ask it, or type your own</div>
          <div className="flex gap-2 overflow-x-auto overscroll-x-contain -mx-4 px-4 lg:mx-0 lg:px-0 lg:flex-wrap [scrollbar-width:none] [&::-webkit-scrollbar]:hidden" data-testid="ca-examples">
            {EXAMPLES.map(([l, t]) => <button key={t} type="button" lang={l} onClick={() => ask(t)} className="shrink-0 rounded-full border border-gray-200 bg-white px-3.5 py-1 text-sm leading-7 text-gray-800 hover:border-[#F26B21] hover:text-[#C2410C]">{t}</button>)}
          </div>
        </div>
        <p className="hidden lg:block text-sm text-gray-600 max-w-prose">The answers come from this client's own records. Check a few amounts and dates against <Link to={`/clients/${client}/dashboard`} className="font-semibold text-[#C2410C]">their page</Link> before you send them their login.</p>
      </div>
      <div ref={box} className="h-[min(600px,calc(100dvh-10.5rem))] scroll-mt-20 scroll-mb-24 lg:scroll-mb-6 rounded-2xl border border-gray-200 shadow-sm overflow-hidden bg-white" data-testid="ca-try"><TryWindow key={client} client={client} said={said} /></div>
    </div>
  );
}

function Setup({ d, setD }) {
  const s = d.settings;
  const [f, setF] = useState(s);
  const [busy, setBusy] = useState(false);
  useEffect(() => setF(s), [s]);
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try { setD((await api.put("/client-assistant", { ...f, per_person: Number(f.per_person) || 0, daily_limit: Number(f.daily_limit) || 0 })).data); toast.success("Saved"); } catch (err) { toast.error(apiError(err)); } finally { setBusy(false); }
  };
  const dis = !d.can_set_up || busy;
  return (
    <form onSubmit={save}>
      <Card className="border-gray-200/80 shadow-sm">
        <CardContent className="p-4 sm:p-5 space-y-4">
          <label className="flex items-center gap-3 text-sm cursor-pointer"><Switch checked={f.enabled} onCheckedChange={(v) => set("enabled", v)} disabled={dis} data-testid="ca-enabled" />
            <span><span className="font-medium text-gray-800">Show the assistant in client logins</span><span className="text-gray-500"> (single clients are switched under Clients)</span></span></label>
          <Field label="Name" className="sm:max-w-xs"><Input value={f.name} onChange={(e) => set("name", e.target.value)} maxLength={30} disabled={dis} data-testid="ca-name" /></Field>
          <Field label="What it should know" hint="Office hours, how you'd like it to talk, what to say about payments, what never to say. Used when an AI key is connected. It already knows each client's own records. Write nothing here a client mustn't read: an AI can be talked into repeating it.">
            <Textarea rows={5} value={f.instructions} onChange={(e) => set("instructions", e.target.value)} maxLength={4000} disabled={dis} data-testid="ca-instructions"
              placeholder={"e.g. We're in the office Monday to Saturday, 9:30 am to 6:30 pm.\nWebsite changes take two working days after approval."} /></Field>
          <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <Field label="AI provider"><ChoiceSelect value={f.provider} onChange={(v) => set("provider", v)} options={Object.entries(d.providers)} none="The default in Settings → AI" disabled={dis} testid="ca-provider" /></Field>
            <Field label="Model" hint="Blank uses the provider's model."><Input value={f.model} onChange={(e) => set("model", e.target.value)} maxLength={100} disabled={dis} placeholder="e.g. claude-haiku-5-5" data-testid="ca-model" /></Field>
            <Field label="AI answers per person a day"><Input type="number" min={0} max={500} value={f.per_person} onChange={(e) => set("per_person", e.target.value)} disabled={dis} data-testid="ca-per-person" /></Field>
            <Field label="AI answers for everyone a day" hint="After that it answers without AI until tomorrow."><Input type="number" min={0} max={5000} value={f.daily_limit} onChange={(e) => set("daily_limit", e.target.value)} disabled={dis} data-testid="ca-daily" /></Field>
          </div>
          {d.can_set_up ? <div className="flex justify-end"><Button type="submit" disabled={busy || !f.name.trim()} className={ORANGE} data-testid="ca-save">{busy ? "Saving…" : "Save"}</Button></div>
            : <p className="text-xs text-gray-500">Changing this needs the AI settings permission.</p>}
        </CardContent>
      </Card>
    </form>
  );
}

export default function ClientAssistantPage() {
  const [d, reload, setD, error] = useLoad("/client-assistant");
  const [sp, setSp] = useSearchParams();
  const asked = sp.get("tab");
  const tabs = [["chats", "Conversations"], ["clients", "Clients"], ["try", "Try it"], ["setup", "How it answers"]].filter(([k]) => !d || (k === "chats" ? d.can_read : k === "try" ? d.can_manage_logins || d.can_set_up : true));
  const tab = tabs.some(([k]) => k === asked) ? asked : tabs[0][0];
  const go = (k) => setSp((x) => { const n = new URLSearchParams(x); n.set("tab", k); return n; }, { replace: true });
  if (!d) return error ? <Empty icon={AlertTriangle} title="This couldn't be loaded" sub={error} action={<Button size="sm" variant="outline" onClick={() => reload()}>Try again</Button>} /> : <Spinner />;
  return (
    <div className="space-y-4 max-w-7xl" data-testid="client-assistant-page">
      <Link to="/clients" className="inline-flex items-center gap-1.5 text-sm text-gray-500 hover:text-[#F26B21]"><ArrowLeft className="h-4 w-4" /> Clients</Link>
      <PageHead title="Client assistant" sub="The chat inside every client's login. It answers from that client's own projects, bills and results, in the language they write in." />
      <PillTabs value={tab} onChange={go} testid="ca-tabs" tabs={tabs} />
      <Status d={d} />
      {tab === "chats" && <Conversations d={d} reload={reload} toClients={() => go("clients")} />}
      {tab === "clients" && <ClientList d={d} setD={setD} />}
      {tab === "try" && <TryIt d={d} />}
      {tab === "setup" && <Setup d={d} setD={setD} />}
    </div>
  );
}
