// v4.7 The assistant's window: the conversation, the language, the question box. In the client login it fills a phone's screen and sits in the
// corner of a computer's; the team's "Try it" shows the same window inside its page.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { apiError } from "@/lib/api";
import { isTouch } from "@/lib/native";
import { DotindotMark } from "@/components/DotindotLogo";
import { CouldntLoad, Spinner } from "@/components/kit";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ArrowUp, Check, Languages, Mic, RotateCcw, Send, SquarePen, TriangleAlert, X } from "lucide-react";

// Letters of Indian languages carry signs above and below; Urdu's hang lower still.
const roomy = (lang) => (lang === "ur" ? "leading-[2.15] text-base" : lang && lang !== "en" ? "leading-7" : "leading-6");
const OURS = /(https?:\/\/(?:www\.)?dotindot\.in[^\s,)]*)/g;
const AMOUNT = /((?:₹|\$|€|£)\s?[\d,.]*\d)/g;
// in a line of Urdu the ₹ would jump behind its number
const plain = (text) => text.split(AMOUNT).map((x, i) => (i % 2 ? <bdi key={i} dir="ltr">{x}</bdi> : x));
const linked = (text) => text.split(OURS).map((x, i) => (i % 2 ? <a key={i} href={x} target="_blank" rel="noopener noreferrer" className="text-[#C2410C] underline">{x.replace(/^https?:\/\//, "")}</a> : <span key={i}>{plain(x)}</span>));
// "INV/26-27/0005 · ₹25,000 · آخری تاریخ …": each part keeps its own direction, so they stand in the right order in a right-to-left line
const parts = (line) => line.split(" · ").map((x, i) => <span key={i}>{i > 0 && " · "}<bdi>{linked(x)}</bdi></span>);

export const Face = ({ size = 32 }) => (
  <span className="shrink-0 rounded-full bg-gradient-to-br from-[#FE7A18] to-[#FFAD42] flex items-center justify-center" style={{ width: size, height: size }} aria-hidden="true">
    <DotindotMark light size={size * 0.46} title="" />
  </span>
);

export const Said = ({ text, lang, dir, className = "" }) => (
  <div lang={lang || undefined} dir={dir || "auto"} className={`text-[15px] ${roomy(lang)} text-start text-gray-800 space-y-1 [overflow-wrap:anywhere] ${className}`}>
    {(text || "").split("\n").map((line, i) => (!line.trim() ? <div key={i} className="h-1" /> : line.startsWith("• ")
      ? <div key={i} className="flex gap-2"><span aria-hidden="true" className="text-[#F26B21]">•</span><span className="min-w-0">{parts(line.slice(2))}</span></div>
      : <p key={i}>{parts(line)}</p>))}
  </div>
);

const small = "inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-[13px] font-semibold text-start transition-colors";

function Answer({ m, w, dir, onPage, onTeam }) {
  const page = m.open && onPage ? w[`open_${m.open}`] : "";
  return (
    <div className="flex gap-2.5" data-testid="assistant-answer">
      <Face size={28} />
      <div className="min-w-0 flex-1 pt-0.5">
        <Said text={m.text} lang={m.lang} dir={m.dir} />
        {m.check && <p dir={dir} className="mt-1.5 flex gap-1.5 text-xs text-amber-800"><TriangleAlert className="h-3.5 w-3.5 mt-0.5 shrink-0" />{w.check}</p>}
        {(page || m.team || m.ticket) && (
          <div dir={dir} className="mt-2 flex flex-wrap gap-2">
            {page && <button type="button" onClick={() => onPage(m.open, m.sent)} className={`${small} border-orange-200 bg-[#FFF7ED] text-[#C2410C] hover:bg-orange-100`} data-testid="assistant-open">{page}</button>}
            {m.ticket
              ? <button type="button" onClick={() => onPage?.("support", m.ticket.id)} className={`${small} border-emerald-200 bg-emerald-50 text-emerald-800`} data-testid="assistant-ticket-done"><Check className="h-3.5 w-3.5" /><bdi>{m.ticket.number}</bdi></button>
              : m.team && <button type="button" onClick={() => onTeam(m)} className={`${small} border-gray-200 bg-white text-gray-700 hover:bg-gray-50`} data-testid="assistant-to-team"><Send className="h-3.5 w-3.5 text-gray-400" />{w.to_team}</button>}
          </div>
        )}
      </div>
    </div>
  );
}

function Question({ m, w, dir, onRetry }) {
  return (
    <div className="flex flex-col items-end gap-1" data-testid="assistant-question">
      <div className="max-w-[85%] rounded-2xl rounded-ee-md bg-[#FFEDDC] px-3.5 py-2"><Said text={m.text} lang={m.lang} dir={m.dir} className="text-gray-900" /></div>
      {m.failed && (
        <div dir={dir} className="flex flex-wrap items-center justify-end gap-2 text-xs text-red-700" role="alert">
          <span>{m.failed === "lost" ? w.not_sent : m.failed}</span>
          <button type="button" onClick={onRetry} className="inline-flex items-center gap-1 h-8 px-2 font-semibold underline" data-testid="assistant-retry"><RotateCcw className="h-3 w-3" />{w.retry}</button>
        </div>
      )}
    </div>
  );
}

/** "Send to the dotindot team": nothing is sent before the client presses Send here. */
function TeamForm({ first, w, lang, dir, onSend, onClose }) {
  const [f, setF] = useState({ subject: (first || "").replace(/\s+/g, " ").slice(0, 100), body: first || "" });
  const [busy, setBusy] = useState(false);
  const ready = f.subject.trim().length >= 3 && f.body.trim();
  const go = async (e) => {
    e.preventDefault();
    if (!ready || busy) return;
    setBusy(true);
    try { await onSend(f); } catch (err) { toast.error(apiError(err)); setBusy(false); }
  };
  return (
    <form onSubmit={go} dir={dir} className="border-t border-gray-200 bg-white p-4 space-y-3 pb-[max(1rem,env(safe-area-inset-bottom))]" data-testid="assistant-team-form">
      <div className={`font-semibold text-gray-900 ${roomy(lang)}`}>{w.ticket_title}</div>
      <label className="block space-y-1"><span className="text-xs text-gray-500">{w.ticket_subject}</span>
        <Input dir="auto" value={f.subject} maxLength={160} onChange={(e) => setF({ ...f, subject: e.target.value })} data-testid="assistant-team-subject" autoFocus={!first} /></label>
      <label className="block space-y-1"><span className="text-xs text-gray-500">{w.ticket_body}</span>
        <Textarea dir="auto" rows={3} value={f.body} maxLength={4000} onChange={(e) => setF({ ...f, body: e.target.value })} data-testid="assistant-team-body" /></label>
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onClose} className="rounded-lg border border-gray-200 px-4 py-2 text-sm font-semibold text-gray-700">{w.cancel}</button>
        <button type="submit" disabled={!ready || busy} className="rounded-lg bg-[#F26B21] hover:bg-[#E05A10] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50" data-testid="assistant-team-send">{w.send}</button>
      </div>
    </form>
  );
}

const Hearing = typeof window !== "undefined" ? window.SpeechRecognition || window.webkitSpeechRecognition : null;

/** Speaking instead of typing, where the browser can write it down (Chrome and Edge, Safari). The words land in the question box: the client sends them. */
function useMic({ tag, onText, onBlocked }) {
  const [on, setOn] = useState(false);
  const rec = useRef(null);
  useEffect(() => () => rec.current?.abort?.(), []);
  const toggle = () => {
    if (rec.current) { rec.current.stop(); return; }
    const r = new Hearing();
    r.lang = tag; r.interimResults = true; r.continuous = false;
    r.onresult = (e) => onText(Array.from(e.results).map((x) => x[0].transcript).join(" ").trim());
    r.onerror = (e) => { if (["not-allowed", "service-not-allowed", "audio-capture", "language-not-supported"].includes(e.error)) onBlocked(); };
    r.onend = () => { rec.current = null; setOn(false); };
    rec.current = r;
    try { r.start(); setOn(true); } catch { rec.current = null; onBlocked(); }
  };
  return { can: !!Hearing, on, toggle };
}

function Composer({ s, w, waiting, onSend, focus }) {
  const [text, setText] = useState("");
  const box = useRef(null);
  const tag = s.languages.find((l) => l.code === s.lang)?.speech || "en-IN";
  const mic = useMic({ tag, onText: setText, onBlocked: () => toast.error(w.mic_blocked) });
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [text]);
  useEffect(() => { if (focus && !isTouch()) box.current?.focus({ preventScroll: true }); }, [focus]);
  const go = () => {
    const t = text.trim();
    if (!t || waiting) return;
    if (mic.on) mic.toggle();
    setText("");
    onSend(t);
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); go(); }} className="flex items-end gap-2" dir={s.dir}>
      <div className={`min-w-0 flex-1 flex items-end rounded-2xl border bg-white ${mic.on ? "border-[#F26B21] ring-2 ring-orange-100" : "border-gray-300 focus-within:border-[#F26B21]"}`}>
        <textarea ref={box} rows={1} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} dir={text ? "auto" : s.dir} lang={s.lang} enterKeyHint="send"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) { e.preventDefault(); go(); } }}
          placeholder={mic.on ? w.listening : w.placeholder} aria-label={w.placeholder} data-testid="assistant-input"
          className={`flex-1 min-w-0 resize-none bg-transparent px-3.5 py-2.5 text-[15px] outline-none placeholder:text-gray-400 ${roomy(s.lang)}`} />
        {mic.can && (!text || mic.on) && (
          <button type="button" onClick={mic.toggle} aria-label={w.speak} title={w.speak} aria-pressed={mic.on} data-testid="assistant-mic"
            className={`h-11 w-11 shrink-0 rounded-2xl flex items-center justify-center ${mic.on ? "text-[#F26B21] motion-safe:animate-pulse" : "text-gray-500 hover:text-gray-800"}`}><Mic className="h-5 w-5" /></button>
        )}
      </div>
      <button type="submit" disabled={!text.trim() || waiting} aria-label={w.send} title={w.send} data-testid="assistant-send"
        className="h-11 w-11 shrink-0 rounded-full bg-[#F26B21] hover:bg-[#E05A10] text-white flex items-center justify-center disabled:bg-gray-200 disabled:text-gray-400"><ArrowUp className="h-5 w-5" /></button>
    </form>
  );
}

function LanguageMenu({ s, w, onPick }) {
  const mine = s.languages.find((l) => l.code === s.lang) || s.languages[0];
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" aria-label={w.language} title={w.language} data-testid="assistant-language"
          className="inline-flex items-center gap-1.5 h-9 rounded-lg px-2 text-sm font-semibold text-gray-700 hover:bg-gray-100"><Languages className="h-4 w-4 text-[#F26B21]" /><span lang={mine.code}>{mine.native}</span></button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuRadioGroup value={s.choice} onValueChange={onPick}>
          <DropdownMenuRadioItem value="auto" className="py-2.5 whitespace-normal" data-testid="assistant-language-auto"><span lang={s.lang} dir={s.dir}>{w.auto}</span></DropdownMenuRadioItem>
          {s.languages.map((l) => (
            <DropdownMenuRadioItem key={l.code} value={l.code} className="py-2.5" data-testid={`assistant-language-${l.code}`}>
              <span lang={l.code} className="font-medium">{l.native}</span>{l.code !== "en" && <span className="ms-auto ps-3 text-xs text-gray-400">{l.name}</span>}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const Dots = ({ label }) => (
  <div className="flex items-center gap-2.5" role="status" data-testid="assistant-writing">
    <Face size={28} />
    <span className="flex gap-1" aria-hidden="true">{[0, 1, 2].map((i) => <span key={i} data-slot="dot" className="h-2 w-2 rounded-full bg-orange-300 motion-safe:animate-bounce" style={{ animationDelay: `${i * 140}ms` }} />)}</span>
    <span className="sr-only">{label}</span>
  </div>
);

/** a: useAssistant(io). onPage(page, ticketId): opens a page of the login. onClose: none when the window is part of a page. */
export default function AssistantWindow({ a, onPage, onClose, note }) {
  const { s, waiting } = a;
  const [form, setForm] = useState(null);                  // {from, first}: the question on its way to the team
  const list = useRef(null);
  const w = s?.words || {};
  const count = s?.messages.length || 0;

  // a new question goes to the top, so its answer is read from the beginning; a short conversation simply ends at the bottom
  useLayoutEffect(() => {
    const el = list.current;
    if (!el || !count) return;
    const asked = el.querySelectorAll('[data-testid="assistant-question"]');
    const from = asked[asked.length - 1];
    el.scrollTop = from ? Math.min(from.offsetTop - 12, el.scrollHeight - el.clientHeight) : el.scrollHeight;
  }, [count, waiting, form]);

  const ask = useCallback(async (text, again) => {
    setForm(null);
    const got = await a.send(text, again);
    if (got?.write && a.canSend) setForm({ from: got, first: "" });      // "I want to talk to the team": the form opens, empty
  }, [a]);
  const pass = (m) => {
    if (!a.canSend) { toast("In the client's login this opens a short form that sends the question to you as a support ticket."); return; }
    const at = s.messages.findIndex((x) => x.id === m.id);
    const asked = s.messages.slice(0, at).reverse().find((x) => x.role === "user");
    setForm({ from: m, first: m.write ? "" : asked?.text || "" });
  };
  const act = async (what) => { try { setForm(null); await what(); } catch (e) { toast.error(apiError(e)); } };

  if (!s) return a.error ? <CouldntLoad error={a.error} onRetry={a.load} className="h-full" /> : <Spinner className="h-full" />;
  return (
    <div className="flex flex-col h-full min-h-0 bg-white" data-testid="assistant">
      <header className="flex items-center gap-2.5 border-b border-gray-200 ps-4 pe-2 py-2">
        <Face size={32} />
        <div className="min-w-0 flex-1"><div className="font-bold text-gray-900 leading-tight truncate">{s.name}</div></div>
        <LanguageMenu s={s} w={w} onPick={(l) => act(() => a.speakIn(l))} />
        {count > 0 && <button type="button" onClick={() => act(a.startOver)} aria-label={w.new_chat} title={w.new_chat} className="h-9 w-9 rounded-lg flex items-center justify-center text-gray-500 hover:bg-gray-100" data-testid="assistant-new"><SquarePen className="h-[18px] w-[18px]" /></button>}
        {onClose && <button type="button" onClick={onClose} aria-label={w.close} title={w.close} className="h-9 w-9 rounded-lg flex items-center justify-center text-gray-500 hover:bg-gray-100" data-testid="assistant-close"><X className="h-5 w-5" /></button>}
      </header>

      <div ref={list} className="relative flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 py-4 space-y-5" role="log" aria-live="polite" aria-label={s.name} data-testid="assistant-list">
        {!count && (
          <div lang={s.lang} dir={s.dir} className="pt-2" data-testid="assistant-hello">
            <h2 className={`text-xl font-bold text-gray-900 ${s.lang === "en" ? "leading-snug" : "leading-relaxed"}`}>{w.hello}</h2>
            <p className={`mt-1 text-sm text-gray-600 ${roomy(s.lang)}`}>{w.about}</p>
            <div className="mt-4 divide-y divide-gray-100 border-y border-gray-100">
              {s.suggestions.map((q) => (
                <button key={q} type="button" onClick={() => ask(q)} className={`w-full py-3 text-start text-[15px] font-medium text-[#C2410C] hover:bg-[#FFF7ED] ${roomy(s.lang)}`} data-testid="assistant-suggestion">{q}</button>
              ))}
            </div>
          </div>
        )}
        {s.messages.map((m) => (m.role === "user"
          ? <Question key={m.id} m={m} w={w} dir={s.dir} onRetry={() => ask(m.text, m)} />
          : <Answer key={m.id} m={m} w={w} dir={s.dir} onPage={onPage} onTeam={pass} />))}
        {waiting && <Dots label={w.writing} />}
        {!waiting && !form && count > 0 && s.chips.length > 0 && (
          <div dir={s.dir} className="flex flex-wrap gap-2 ps-[38px]" data-testid="assistant-chips">
            {s.chips.map((c) => <button key={c} type="button" onClick={() => ask(c)} className="rounded-2xl border border-gray-200 bg-white px-3 py-1.5 text-[13px] leading-6 text-start text-gray-700 hover:border-[#F26B21] hover:text-[#C2410C]">{c}</button>)}
          </div>
        )}
      </div>

      {form
        ? <TeamForm key={form.from?.id || "new"} first={form.first} w={w} lang={s.lang} dir={s.dir} onClose={() => setForm(null)} onSend={async (f) => { await a.toTeam({ ...f, from: form.from }); setForm(null); }} />
        : (
          <div className="border-t border-gray-200 px-3 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] space-y-2">
            <Composer s={s} w={w} waiting={waiting} onSend={ask} focus={!!onClose} />
            <p lang={s.lang} dir={s.dir} className={`px-1 text-[11px] text-gray-500 ${s.lang === "en" ? "leading-4" : "leading-5"}`} data-testid="assistant-note">{note || `${s.ai ? `${w.note_ai} ` : ""}${w.note_team}`}</p>
          </div>
        )}
    </div>
  );
}
