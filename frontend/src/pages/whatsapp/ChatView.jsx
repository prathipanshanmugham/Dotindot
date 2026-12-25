// One WhatsApp chat: what was said, who answers, and writing back.
import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { isTouch, waHref } from "@/lib/native";
import { Said } from "@/components/assistant/AssistantWindow";
import { CouldntLoad, Field, Spinner, Trouble } from "@/components/kit";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { RecordDeleteDialog } from "@/components/RecordDelete";
import { Avatar, dayLabel, timeOf } from "@/pages/chat/ChatParts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ArrowLeft, Ban, Building2, Check, CornerUpLeft, Languages, LifeBuoy, Link2, Loader2, Mic, MoreVertical, Phone, Send, Trash2, UserPlus } from "lucide-react";
import { digitsOf, FileView, Ticks, usePoll } from "./waKit";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";

function Bubble({ m, dot, english }) {
  if (m.role === "note") return <div className="mx-auto max-w-[90%] text-center text-xs text-gray-500 py-0.5" data-testid="wa-note">{m.text} · {timeOf(m.at)}</div>;
  const theirs = m.role === "user";
  return (
    <div className={`flex flex-col ${theirs ? "items-start" : "items-end"}`} data-testid={`wa-${m.role}`}>
      <div className={`max-w-[86%] sm:max-w-[75%] rounded-2xl px-3.5 py-2 ${theirs ? "rounded-es-md bg-white border border-gray-200" : m.role === "team" ? "rounded-ee-md bg-emerald-50 border border-emerald-100" : "rounded-ee-md bg-[#FFEDDC]"}`}>
        {!theirs && <div className={`text-[11px] font-semibold ${m.role === "team" ? "text-emerald-800" : "text-[#C2410C]"}`}>{m.role === "team" ? m.by_name || "Us" : dot}</div>}
        {m.reply_to && <div className="mb-1.5 flex gap-1.5 border-s-2 border-gray-300 ps-2 text-xs text-gray-600"><CornerUpLeft className="h-3 w-3 mt-0.5 shrink-0" /><span className="line-clamp-2">{m.reply_to.text}</span></div>}
        {m.file && <div className={m.text ? "mb-1.5" : ""}><FileView m={m} /></div>}
        {m.heard && <div className="flex items-center gap-1 text-[11px] text-gray-500"><Mic className="h-3 w-3" /> Written down by AI</div>}
        {m.text ? <Said text={m.text.replace(/^\*(.+)\*$/m, "$1")} lang={m.lang} dir={m.dir} /> : !m.file && <span className="text-sm text-gray-500">Something this app can't show</span>}
        {english && m.english && <p className="mt-1.5 border-s-2 border-gray-300 ps-2.5 text-[13px] leading-5 text-gray-600 whitespace-pre-line" data-testid="wa-english">{m.english}</p>}
        <div className="mt-0.5 flex items-center justify-end gap-1 text-[11px] text-gray-500">{m.reaction && <span className="mr-1 text-sm">{m.reaction}</span>}{timeOf(m.at)} {!theirs && <Ticks status={m.status} />}</div>
      </div>
      {m.status === "failed" && <p className="mt-1 max-w-[86%] text-right text-xs text-red-700" role="alert">Not sent. {m.error}</p>}
    </div>
  );
}

/** Who has to do something here, in one line above the messages. */
function Turn({ c, dot, act, busy, canLetIn, onConnect }) {
  const until = c.until ? ` ${dot} is quiet until ${timeOf(c.until)}${new Date(c.until).toDateString() !== new Date().toDateString() ? `, ${dayLabel(c.until)}` : ""}.` : ` ${dot} stays quiet.`;
  const link = "font-semibold text-[#C2410C] disabled:opacity-50 py-1";
  const outside = c.kind === "contact";
  return (
    <div className="border-b border-gray-100 divide-y divide-gray-100 text-sm" data-testid="wa-turn">
      {c.waiting ? (
        <div className="flex items-center gap-3 bg-amber-50 px-4 py-2 text-amber-900"><span className="min-w-0 flex-1"><b>Your turn.</b> {c.why}</span>
          <button type="button" disabled={busy} onClick={() => act("done")} className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-white px-2.5 py-1 font-semibold text-amber-900" data-testid="wa-done"><Check className="h-3.5 w-3.5" /> Done</button></div>
      ) : c.answers === "team" ? (
        <div className="flex items-center gap-3 px-4 py-1.5 text-gray-700"><span className="min-w-0 flex-1">{c.taken_by || "Somebody of us"} answers.{until}</span><button type="button" disabled={busy} onClick={() => act("who", { answers: "dot" })} className={link} data-testid="wa-to-dot">Let {dot} answer</button></div>
      ) : null}
      {outside && canLetIn && c.client_id && (
        <div className="flex items-center gap-3 px-4 py-1.5 text-gray-700"><span className="min-w-0 flex-1">{dot} may not tell {c.name} anything about {c.client_name} yet.</span><button type="button" disabled={busy} onClick={() => act("let-in")} className={link} data-testid="wa-let-in">Let them ask</button></div>
      )}
      {c.kind === "new" && (
        <div className="flex flex-wrap items-center gap-x-5 px-4 py-1 text-gray-700"><span className="flex-1">{c.lead ? "Now a lead in Sales" : "Somebody new"}</span>
          {c.lead && <Link to={`/sales/leads/${c.lead.id}`} className={link} data-testid="wa-lead">Open it</Link>}
          {canLetIn && <button type="button" onClick={onConnect} className={link} data-testid="wa-connect">It's a client</button>}</div>
      )}
    </div>
  );
}

function Composer({ c, onSend }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const box = useRef(null);
  const key = useRef("");
  useLayoutEffect(() => { const el = box.current; if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 140)}px`; } }, [text]);
  const own = waHref(digitsOf(c.phone), text.trim());
  if (c.blocked) return <p className="border-t border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-600">This number is blocked: nothing from it comes in.</p>;
  const send = async () => {
    const t = text.trim();
    if (!t || busy) return;
    key.current = key.current || `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;       // pressed again after a lost connection, it isn't sent twice
    setBusy(true); setProblem("");
    try { await onSend(t, key.current); setText(""); key.current = ""; } catch (e) { setProblem(apiError(e)); if (e.response) key.current = ""; } finally { setBusy(false); if (!isTouch()) box.current?.focus(); }
  };
  return (
    <div className="border-t border-gray-200 bg-white px-3 pt-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))] space-y-2">
      {!c.window.open && <p className="text-sm text-gray-600" data-testid="wa-closed">WhatsApp lets us write freely only within 24 hours of their last message. {own ? "Until they write again, use your own WhatsApp." : "They have to write first."}</p>}
      <Trouble testid="wa-problem">{problem}</Trouble>
      {(c.window.open || own) && (
        <form onSubmit={(e) => { e.preventDefault(); if (c.window.open) send(); }} className="flex items-end gap-2">
          <textarea ref={box} rows={1} value={text} maxLength={4000} dir="auto" onChange={(e) => setText(e.target.value)} placeholder={c.window.open ? "Write a message" : "What do you want to say?"} aria-label="Message" data-testid="wa-text"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && !isTouch() && c.window.open) { e.preventDefault(); send(); } }}
            className="flex-1 min-w-0 resize-none rounded-2xl border border-gray-300 px-3.5 py-2.5 text-[15px] leading-6 outline-none focus:border-[#F26B21]" />
          {c.window.open ? <Button type="submit" size="icon" disabled={!text.trim() || busy} aria-label="Send" className={`h-11 w-11 shrink-0 rounded-full ${ORANGE}`} data-testid="wa-send">{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}</Button>
            : <Button asChild variant="outline" className="h-11 shrink-0"><a href={own} target="_blank" rel="noopener noreferrer" data-testid="wa-own">My WhatsApp</a></Button>}
        </form>
      )}
    </div>
  );
}

function ConnectDialog({ c, onClose, onDone }) {
  const [clients, setClients] = useState(null);
  const [f, setF] = useState({ client_id: "", name: c.name, let_in: true });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => { api.get("/whatsapp/people").then((r) => setClients(r.data)).catch((e) => setProblem(apiError(e))); }, []);
  const go = async () => {
    setBusy(true); setProblem("");
    try { onDone((await api.post(`/whatsapp/chats/${c.id}/connect`, f)).data); } catch (e) { setProblem(apiError(e)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="wa-connect-dialog">
        <DialogHeader><DialogTitle>Which client is it?</DialogTitle><DialogDescription>{c.phone ? `${c.phone} is added to the client's contacts.` : "WhatsApp hides their number, so only this chat is connected."}{c.lead ? " The lead that was made for this chat goes, unless somebody worked on it." : ""}</DialogDescription></DialogHeader>
        <div className="space-y-4">
          <Field label="Client"><PickCombo value={f.client_id} onChange={(v) => setF({ ...f, client_id: v })} options={clients || []} testid="wa-connect-client" /></Field>
          <Field label="Their name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} maxLength={120} data-testid="wa-connect-name" /></Field>
          <label className="flex items-start gap-3 text-sm"><Switch checked={f.let_in} onCheckedChange={(v) => setF({ ...f, let_in: v })} data-testid="wa-connect-let" /><span><span className="font-medium text-gray-900">Let them ask about this client</span><span className="block text-gray-600">Projects, bills, results and support tickets.</span></span></label>
          <Trouble>{problem}</Trouble>
        </div>
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button className={ORANGE} disabled={!f.client_id || !f.name.trim() || busy} onClick={go} data-testid="wa-connect-go">{busy ? "Connecting…" : "Connect"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

const CATEGORIES = [["website", "Website & technical"], ["campaigns", "Campaigns & ads"], ["social", "Social media"], ["billing", "Billing & invoices"], ["reports", "Reports & data"], ["access", "Account & access"], ["other", "Something else"]];

function TicketDialog({ c, onClose, onDone }) {
  const last = [...c.messages].reverse().find((m) => m.role === "user" && m.text)?.text || "";
  const [f, setF] = useState({ subject: last.replace(/\s+/g, " ").slice(0, 100), body: last, category: "other" });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const go = async () => {
    setBusy(true); setProblem("");
    try { const { data } = await api.post(`/whatsapp/chats/${c.id}/ticket`, f); toast.success(`Ticket ${data.number} is on the support desk`); onDone(); } catch (e) { setProblem(apiError(e)); setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="wa-ticket-dialog">
        <DialogHeader><DialogTitle>Make a ticket</DialogTitle><DialogDescription>For work somebody has to follow up. The conversation is added as a note. Answer them here in WhatsApp.</DialogDescription></DialogHeader>
        <div className="space-y-4">
          <Field label="Subject"><Input value={f.subject} maxLength={160} onChange={(e) => setF({ ...f, subject: e.target.value })} data-testid="wa-ticket-subject" /></Field>
          <Field label="What has to be done"><Textarea rows={4} value={f.body} maxLength={4000} onChange={(e) => setF({ ...f, body: e.target.value })} data-testid="wa-ticket-body" /></Field>
          <Field label="About"><ChoiceSelect value={f.category} onChange={(v) => setF({ ...f, category: v })} options={CATEGORIES} testid="wa-ticket-category" /></Field>
          <Trouble>{problem}</Trouble>
        </div>
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button className={ORANGE} disabled={f.subject.trim().length < 3 || !f.body.trim() || busy} onClick={go} data-testid="wa-ticket-go">Make the ticket</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function ChatView({ id, d, onBack, onChanged }) {
  const { hasPerm } = useAuth();
  const [c, setC] = useState(null);
  const [error, setError] = useState("");
  const [older, setOlder] = useState([]);
  const [busy, setBusy] = useState(false);
  const [english, setEnglish] = useState(false);
  const [dlg, setDlg] = useState("");
  const scroller = useRef(null), low = useRef(true), shown = useRef(id), grows = useRef(null), top = useRef(0);
  shown.current = id;
  const take = useCallback((x) => { if (x.id === shown.current) { setC(x); setError(""); } }, []);
  const load = useCallback(() => api.get(`/whatsapp/chats/${id}`).then((r) => take(r.data)).catch((e) => { if (id === shown.current) setError(apiError(e)); }), [id, take]);
  useEffect(() => { setC(null); setOlder([]); setEnglish(false); setError(""); low.current = true; load(); }, [load]);
  usePoll(load, 4000);
  useEffect(() => {                                                        // looked at: they see the blue ticks
    if (c?.id === id && c.unread > 0 && !document.hidden) api.post(`/whatsapp/chats/${id}/read`).then(onChanged).catch(() => {});
  }, [c?.id, c?.unread, id]); // eslint-disable-line react-hooks/exhaustive-deps
  const newest = c?.messages[c.messages.length - 1]?.id;
  const down = () => { const el = scroller.current; if (el && low.current) el.scrollTop = el.scrollHeight; };
  useLayoutEffect(down, [newest, c?.id, english]);
  const scrolled = (e) => {                                               // only somebody who scrolls up leaves the end; a chat that grows doesn't
    const el = e.currentTarget, end = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    if (end || el.scrollTop < top.current - 2) low.current = end;
    top.current = el.scrollTop;
  };
  const inside = useCallback((el) => {                                    // a photo that has loaded makes the chat longer: stay at its end
    grows.current?.disconnect();
    if (el && window.ResizeObserver) { grows.current = new ResizeObserver(down); grows.current.observe(el); }
  }, []);
  if (error && !c) return <CouldntLoad error={error} onRetry={load} className="h-full min-h-64" />;
  if (!c) return <Spinner className="h-full min-h-64" />;
  const act = async (what, body) => {
    setBusy(true);
    try {
      if (what === "let-in") { await api.put(`/whatsapp/people/${c.client_id}`, { phone: digitsOf(c.phone), on: true }); toast.success(c.waiting && c.window?.open && c.answers === "dot" ? `${d.name} answers ${c.name} now` : `${c.name} can ask ${d.name} about ${c.client_name}`); await load(); } else take((await api.post(`/whatsapp/chats/${id}/${what}`, body || {})).data);
      onChanged();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const send = async (text, key) => { low.current = true; take((await api.post(`/whatsapp/chats/${id}/messages`, { text, key })).data); onChanged(); };
  const translate = async () => {
    if (english) { setEnglish(false); return; }
    if (c.foreign) { try { take((await api.post(`/whatsapp/chats/${id}/english`)).data); } catch (e) { toast.error(apiError(e)); return; } }
    setEnglish(true);
  };
  const loadOlder = async () => {
    const first = older[0] || c.messages[0], el = scroller.current, was = el.scrollHeight;
    try {
      const { data } = await api.get(`/whatsapp/chats/${id}`, { params: { before: first.at } });
      setOlder((o) => [...data.messages, ...o]); setC((x) => ({ ...x, noMore: !data.more }));
      requestAnimationFrame(() => { el.scrollTop += el.scrollHeight - was; });
    } catch (e) { toast.error(apiError(e)); }
  };
  const have = new Set(c.messages.map((m) => m.id));
  const all = [...older.filter((m) => !have.has(m.id)), ...c.messages];
  const other = all.some((m) => m.lang && m.lang !== "en"), own = waHref(digitsOf(c.phone));
  const canLetIn = d.can_let_in;
  return (
    <div className="flex flex-col h-full min-h-0 bg-white" data-testid="wa-chat">
      <header className="flex items-center gap-2.5 border-b border-gray-200 px-2 sm:px-4 py-2.5 shrink-0">
        <button type="button" onClick={onBack} aria-label="Back to the chats" className="md:hidden h-10 w-10 shrink-0 rounded-lg flex items-center justify-center text-gray-600" data-testid="wa-back"><ArrowLeft className="h-5 w-5" /></button>
        <Avatar person={{ id: c.id, name: c.name }} size={38} />
        <div className="min-w-0 flex-1"><div className="font-semibold text-gray-900 truncate leading-5">{c.name}</div>
          <div className="text-xs text-gray-600 truncate">{c.companies.length ? c.companies.join(", ") : c.client_name || (c.kind === "team" ? "One of us" : "New person")}{c.phone ? ` · ${c.phone}` : c.username ? ` · @${c.username}` : " · number hidden"}</div></div>
        {c.phone && <a href={`tel:+${digitsOf(c.phone)}`} aria-label={`Call ${c.name}`} className="h-10 w-10 shrink-0 rounded-lg flex items-center justify-center text-gray-600 hover:bg-gray-100"><Phone className="h-4 w-4" /></a>}
        <DropdownMenu>
          <DropdownMenuTrigger asChild><button type="button" aria-label="More" className="h-10 w-10 shrink-0 rounded-lg flex items-center justify-center text-gray-600 hover:bg-gray-100" data-testid="wa-more"><MoreVertical className="h-4 w-4" /></button></DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-60">
            {c.client_id && hasPerm("clients") && <DropdownMenuItem asChild><Link to={`/clients/${c.client_id}`}><Building2 className="h-4 w-4 mr-2" /> Open {c.client_name}</Link></DropdownMenuItem>}
            {c.client_id && d.can_make_tickets && <DropdownMenuItem onClick={() => setDlg("ticket")} data-testid="wa-ticket"><LifeBuoy className="h-4 w-4 mr-2" /> Make a ticket</DropdownMenuItem>}
            {canLetIn && c.kind !== "team" && <DropdownMenuItem onClick={() => setDlg("connect")} data-testid="wa-connect-menu"><Link2 className="h-4 w-4 mr-2" /> {c.client_id ? "Connect to another client" : "Connect to a client"}</DropdownMenuItem>}
            {other && <DropdownMenuItem onClick={translate} data-testid="wa-translate"><Languages className="h-4 w-4 mr-2" /> {english ? "Hide the English" : "Show in English"}</DropdownMenuItem>}
            {c.answers === "dot" && <DropdownMenuItem onClick={() => act("who", { answers: "team" })} data-testid="wa-take"><UserPlus className="h-4 w-4 mr-2" /> I answer here, {d.name} stays quiet</DropdownMenuItem>}
            {own && <DropdownMenuItem asChild><a href={own} target="_blank" rel="noopener noreferrer"><Send className="h-4 w-4 mr-2" /> Write from my own WhatsApp</a></DropdownMenuItem>}
            <DropdownMenuSeparator />
            <DropdownMenuItem onClick={() => act("block", { blocked: !c.blocked })} data-testid="wa-block"><Ban className="h-4 w-4 mr-2" /> {c.blocked ? "Unblock" : "Block"} this number</DropdownMenuItem>
            {c.can_delete && <DropdownMenuItem onClick={() => setDlg("delete")} className="text-red-600 focus:text-red-600" data-testid="wa-delete"><Trash2 className="h-4 w-4 mr-2" /> Delete the chat</DropdownMenuItem>}
          </DropdownMenuContent>
        </DropdownMenu>
      </header>
      <Turn c={c} dot={d.name} act={act} busy={busy} canLetIn={canLetIn} onConnect={() => setDlg("connect")} />
      <div ref={scroller} onScroll={scrolled} className="flex-1 min-h-0 overflow-y-auto overscroll-contain bg-gray-50" data-testid="wa-messages">
        <div ref={inside} className="px-3 sm:px-5 py-4 space-y-2.5">
        {c.more && !c.noMore && <div className="text-center"><Button size="sm" variant="outline" onClick={loadOlder} data-testid="wa-older">Show older messages</Button></div>}
        {all.map((m, i) => (
          <Fragment key={m.id}>
            {(!i || dayLabel(all[i - 1].at) !== dayLabel(m.at)) && <div className="text-center"><span className="inline-block rounded-full bg-white border border-gray-200 px-3 py-0.5 text-xs text-gray-600">{dayLabel(m.at)}</span></div>}
            <Bubble m={m} dot={d.name} english={english} />
          </Fragment>
        ))}
        </div>
      </div>
      <Composer key={c.id} c={c} onSend={send} />
      {dlg === "connect" && <ConnectDialog c={c} onClose={() => setDlg("")} onDone={(x) => { setDlg(""); take(x); onChanged(); toast.success(`Connected to ${x.client_name}`); }} />}
      {dlg === "ticket" && <TicketDialog c={c} onClose={() => setDlg("")} onDone={() => { setDlg(""); load(); }} />}
      {dlg === "delete" && <RecordDeleteDialog coll="wa_chats" target={c} labelOf={(r) => `the chat with ${r.name}`} onClose={() => setDlg("")} onDeleted={() => { setDlg(""); onBack(); onChanged(); }} />}
    </div>
  );
}
