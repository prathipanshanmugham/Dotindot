// Team chat building blocks: avatars, the conversation list, messages (text, meeting cards, task cards, notes) and the composer.
import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Hash, Lock, Video, Copy, ExternalLink, MoreHorizontal, Pencil, Trash2, Send, AtSign, BellOff, AlertCircle, ListChecks, AlarmClock } from "lucide-react";
import { toast } from "sonner";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

export const initials = (name) => (name || "?").split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
const TINTS = ["bg-orange-100 text-orange-800", "bg-sky-100 text-sky-800", "bg-emerald-100 text-emerald-800", "bg-violet-100 text-violet-800",
  "bg-amber-100 text-amber-900", "bg-rose-100 text-rose-800", "bg-teal-100 text-teal-800", "bg-indigo-100 text-indigo-800"];
const tintOf = (id) => TINTS[[...(id || "x")].reduce((n, ch) => (n * 31 + ch.charCodeAt(0)) >>> 0, 7) % TINTS.length];

export const Avatar = ({ person, size = 36, online }) => (
  <span className="relative inline-flex shrink-0" style={{ width: size, height: size }}>
    <span className={`inline-flex items-center justify-center rounded-full font-semibold w-full h-full ${tintOf(person?.id)}`} style={{ fontSize: Math.round(size * 0.36) }}>
      {initials(person?.name)}
    </span>
    {online !== undefined && (
      <span className={`absolute -bottom-0.5 -right-0.5 h-3 w-3 rounded-full ring-2 ring-white ${online ? "bg-emerald-500" : "bg-gray-300"}`} aria-label={online ? "Online" : "Away"} />
    )}
  </span>
);

const sameDay = (a, b) => a.toDateString() === b.toDateString();
export const dayLabel = (iso) => {
  const d = new Date(iso), now = new Date(), y = new Date(now.getTime() - 864e5);
  if (sameDay(d, now)) return "Today";
  if (sameDay(d, y)) return "Yesterday";
  return d.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: d.getFullYear() === now.getFullYear() ? undefined : "numeric" });
};
export const timeOf = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
export const shortWhen = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (sameDay(d, new Date())) return timeOf(iso);
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
};

/** The name a conversation shows: #channel, a person, or a few people. */
export const convTitle = (c, people, me) => {
  if (!c) return "";
  if (c.kind === "channel") return c.name;
  const others = (c.members || []).filter((m) => m !== me).map((m) => people.get(m)?.name || "Someone");
  return others.length ? others.join(", ") : "Just you";
};
export const otherPerson = (c, people, me) => (c?.kind === "direct" && (c.members || []).length === 2 ? people.get(c.members.find((m) => m !== me)) : null);

/** One row in the conversation list. */
export const ConvRow = ({ c, s, active, onOpen }) => {
  const person = otherPerson(c, s.people, s.me);
  const title = convTitle(c, s.people, s.me);
  const author = c.last_author && c.last_author !== s.me ? s.people.get(c.last_author)?.name?.split(" ")[0] : c.last_author === s.me ? "You" : "";
  const unread = c.unread > 0 && !c.muted;
  return (
    <button type="button" onClick={() => onOpen(c.id)} data-testid={`chat-conv-${c.id}`}
      className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-left transition-colors ${active ? "bg-[#FFF1E6]" : "hover:bg-gray-50"}`}>
      {c.kind === "channel" ? (
        <span className="h-9 w-9 shrink-0 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center">{c.private ? <Lock className="h-4 w-4" /> : <Hash className="h-4 w-4" />}</span>
      ) : person ? <Avatar person={person} online={s.online.has(person.id)} /> : (
        <span className="h-9 w-9 shrink-0 rounded-full bg-gray-100 text-gray-600 text-xs font-semibold flex items-center justify-center">{(c.members || []).length}</span>
      )}
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2">
          <span className={`truncate text-sm ${unread ? "font-bold text-gray-900" : "font-medium text-gray-800"}`}>{title}</span>
          {c.muted && <BellOff className="h-3 w-3 text-gray-400 shrink-0" aria-label="Muted" />}
          <span className="ml-auto text-[11px] text-gray-400 shrink-0">{shortWhen(c.last_at)}</span>
        </span>
        <span className="flex items-center gap-2 mt-0.5">
          <span className={`truncate text-xs ${unread ? "text-gray-700" : "text-gray-500"}`}>
            {c.last_text ? `${author ? `${author}: ` : ""}${c.last_text}` : c.kind === "channel" ? c.topic || "No messages yet" : "Say hello"}
          </span>
          {unread && (
            <span className={`ml-auto shrink-0 min-w-5 h-5 px-1.5 rounded-full text-[11px] font-bold flex items-center justify-center ${c.mentions ? "bg-[#F26B21] text-white" : "bg-gray-900 text-white"}`}
              data-testid={`chat-unread-${c.id}`}>
              {c.mentions ? <><AtSign className="h-3 w-3 mr-0.5" />{c.unread}</> : c.unread > 99 ? "99+" : c.unread}
            </span>
          )}
        </span>
      </span>
    </button>
  );
};

// ---------------------------------------------------------------- message text: links and @mentions
const LINK = /(https?:\/\/[^\s<]+[^\s<.,;:!?)\]'"])/g;
const esc = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const RichText = ({ text, mentionNames, meName }) => {
  const parts = useMemo(() => {
    const names = (mentionNames || []).filter(Boolean).sort((a, b) => b.length - a.length);
    const rx = names.length ? new RegExp(`(@(?:${names.map(esc).join("|")}))`, "g") : null;
    return String(text || "").split(LINK).map((chunk, i) => {
      if (i % 2 === 1) return { link: chunk };
      if (!rx) return { text: chunk };
      return { pieces: chunk.split(rx).map((p, j) => (j % 2 === 1 ? { mention: p } : { text: p })) };
    });
  }, [text, mentionNames]);
  return (
    <span className="whitespace-pre-wrap break-words">
      {parts.map((p, i) => p.link ? (
        <a key={i} href={p.link} target="_blank" rel="noopener noreferrer" className="text-[#C2410C] underline underline-offset-2 break-all">{p.link}</a>
      ) : p.pieces ? p.pieces.map((q, j) => q.mention ? (
        <span key={`${i}-${j}`} className={`font-semibold rounded px-0.5 ${q.mention === `@${meName}` ? "bg-orange-100 text-[#C2410C]" : "text-[#C2410C]"}`}>{q.mention}</span>
      ) : <Fragment key={`${i}-${j}`}>{q.text}</Fragment>) : <Fragment key={i}>{p.text}</Fragment>)}
    </span>
  );
};

export const MeetingCard = ({ m, author }) => {
  const mt = m.meeting || {};
  const copy = async () => { try { await navigator.clipboard.writeText(mt.url); toast.success("Meeting link copied"); } catch { toast.error("Couldn't copy — open the meeting instead"); } };
  return (
    <div className="mt-1 max-w-sm rounded-xl border border-orange-200 bg-[#FFF8F1] p-3" data-testid="chat-meeting-card">
      <div className="flex items-start gap-3">
        <span className="h-9 w-9 rounded-lg bg-[#F26B21] text-white flex items-center justify-center shrink-0"><Video className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} /></span>
        <div className="min-w-0">
          <div className="text-sm font-semibold text-gray-900 truncate">{mt.title || "Meeting"}</div>
          <div className="text-xs text-gray-600">{mt.label || "Meeting"} · started by {author}</div>
        </div>
      </div>
      <div className="flex flex-wrap gap-2 mt-3">
        <a href={mt.url} target="_blank" rel="noopener noreferrer" data-testid="chat-meeting-join"
          className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-[#F26B21] hover:bg-[#E05A10] text-white text-sm font-semibold">
          <ExternalLink className="h-4 w-4" /> Join
        </a>
        <button type="button" onClick={copy} className="inline-flex items-center gap-1.5 h-9 px-3 rounded-lg border border-gray-200 bg-white text-sm text-gray-700 hover:bg-gray-50">
          <Copy className="h-4 w-4" /> Copy link
        </button>
      </div>
    </div>
  );
};

/** Messages, grouped by day and by author (a new header after 5 minutes), with a "New" line at the first unread. */
export const MessageList = ({ s, conv, box, onLoadOlder, onEdit, onDelete, onRetry, onDropFailed, highlight, firstUnreadSeq, onAtBottom, onTask, renderTask }) => {
  const scroller = useRef(null);
  const atBottom = useRef(true);
  const [showJump, setShowJump] = useState(false);
  const list = useMemo(() => box?.list || [], [box]);
  const lastId = list.length ? list[list.length - 1].id : "";
  const prevFirst = useRef(null);
  const prevHeight = useRef(0);
  const meName = s.people.get(s.me)?.name;

  // keep the view pinned to the bottom as messages arrive (unless you scrolled up to read)
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const firstId = list[0]?.id;
    if (prevFirst.current && firstId !== prevFirst.current && prevHeight.current) {
      el.scrollTop = el.scrollHeight - prevHeight.current + el.scrollTop;   // older messages loaded above: stay put
    } else if (atBottom.current && !highlight) {
      el.scrollTop = el.scrollHeight;
    }
    prevFirst.current = firstId;
    prevHeight.current = el.scrollHeight;
  }, [list, highlight]);

  useEffect(() => { atBottom.current = true; setShowJump(false); prevFirst.current = null; }, [conv?.id]);
  useEffect(() => {
    if (highlight) document.getElementById(`msg-${highlight}`)?.scrollIntoView({ block: "center" });
  }, [highlight, lastId]);

  const onScroll = () => {
    const el = scroller.current;
    const near = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    atBottom.current = near;
    setShowJump(!near);
    prevHeight.current = el.scrollHeight;
    if (near) onAtBottom();
    if (el.scrollTop < 60 && box?.moreBefore && !box.loadingOlder) onLoadOlder();
  };

  const directOther = otherPerson(conv, s.people, s.me);
  const member = (conv.members || []).includes(s.me);
  const manager = conv.kind === "channel" && (s.canAdmin || (conv.admins || []).includes(s.me));
  const myLast = [...list].reverse().find((m) => m.author_id === s.me && !m.pending && m.kind !== "system");
  const seen = directOther && myLast && (conv.reads?.[directOther.id] || 0) >= myLast.seq;

  let lastDay = "", lastAuthor = "", lastAt = 0;
  return (
    <div className="relative flex-1 min-h-0">
      <div ref={scroller} onScroll={onScroll} className="h-full overflow-y-auto overscroll-contain px-3 sm:px-5 py-4" data-testid="chat-messages">
        {box?.moreBefore && <div className="text-center text-xs text-gray-400 py-2">Loading earlier messages…</div>}
        {box?.loaded && !box.moreBefore && list.length === 0 && (
          <div className="text-center text-sm text-gray-500 py-10">{conv.kind === "channel" ? `This is the start of #${conv.name}.` : "No messages yet. Say hello 👋"}</div>
        )}
        {list.map((m) => {
          const d = dayLabel(m.created_at);
          const t = new Date(m.created_at).getTime();
          const dayBreak = d !== lastDay;
          const head = dayBreak || m.kind !== "text" || m.author_id !== lastAuthor || t - lastAt > 5 * 60000;
          lastDay = d; lastAuthor = m.kind === "text" ? m.author_id : ""; lastAt = t;
          const author = s.people.get(m.author_id);
          const mine = m.author_id === s.me;
          const unreadLine = firstUnreadSeq && m.seq === firstUnreadSeq;
          return (
            <Fragment key={m.id}>
              {dayBreak && <div className="flex items-center gap-3 my-3"><span className="h-px flex-1 bg-gray-100" /><span className="text-[11px] font-semibold text-gray-500">{d}</span><span className="h-px flex-1 bg-gray-100" /></div>}
              {unreadLine && <div className="flex items-center gap-3 my-2" data-testid="chat-new-line"><span className="h-px flex-1 bg-[#F26B21]/50" /><span className="text-[11px] font-semibold text-[#C2410C]">New</span><span className="h-px flex-1 bg-[#F26B21]/50" /></div>}
              {m.kind === "system" ? (
                <div className="text-center text-xs text-gray-500 my-2">{m.text} · {timeOf(m.created_at)}</div>
              ) : (
                <div id={`msg-${m.id}`} className={`group relative flex gap-3 rounded-lg px-2 -mx-2 ${head ? "mt-3" : "mt-0.5"} ${highlight === m.id ? "bg-amber-50 ring-1 ring-amber-200" : "hover:bg-gray-50/80"}`}>
                  <div className="w-9 shrink-0">{head && <Avatar person={author || { id: m.author_id, name: "?" }} />}</div>
                  <div className="min-w-0 flex-1 py-0.5">
                    {head && (
                      <div className="flex items-baseline gap-2">
                        <span className="text-sm font-semibold text-gray-900">{mine ? "You" : author?.name || "Former teammate"}</span>
                        <span className="text-[11px] text-gray-400">{timeOf(m.created_at)}</span>
                      </div>
                    )}
                    {m.deleted ? (
                      <div className="text-sm italic text-gray-400">Message deleted</div>
                    ) : m.kind === "meeting" ? (
                      <MeetingCard m={m} author={mine ? "you" : author?.name || "someone"} />
                    ) : m.kind === "task" ? (
                      renderTask(m)
                    ) : (
                      <div className={`text-sm text-gray-800 leading-relaxed ${m.pending ? "opacity-60" : ""}`}>
                        <RichText text={m.text} meName={meName} mentionNames={(m.mentions || []).map((id) => s.people.get(id)?.name)} />
                        {m.edited_at && <span className="text-[11px] text-gray-400 ml-1">(edited)</span>}
                      </div>
                    )}
                    {m.failed && (
                      <div className="flex items-center gap-2 text-xs text-red-600 mt-0.5"><AlertCircle className="h-3.5 w-3.5" /> Not sent: {m.failed}
                        <button type="button" className="font-semibold underline" onClick={() => onRetry(m)}>Try again</button>
                        <button type="button" className="text-gray-500 underline" onClick={() => onDropFailed(m)}>Remove</button>
                      </div>
                    )}
                    {seen && m.id === myLast?.id && <div className="text-[11px] text-gray-400 mt-0.5" data-testid="chat-seen">Seen</div>}
                  </div>
                  {!m.deleted && !m.pending && !m.failed && m.kind !== "system" && member && !(m.kind === "task" && m.task?.deleted) && (
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <button type="button" aria-label="Message options" data-testid={`chat-msg-menu-${m.id}`} className="absolute right-1 top-1 h-8 w-8 rounded-md flex items-center justify-center text-gray-400 hover:text-gray-700 hover:bg-white border border-transparent hover:border-gray-200 opacity-60 md:opacity-0 md:group-hover:opacity-100 focus:opacity-100 data-[state=open]:opacity-100">
                          <MoreHorizontal className="h-4 w-4" />
                        </button>
                      </DropdownMenuTrigger>
                      <DropdownMenuContent align="end" className="min-w-48">
                        {m.kind === "text" && <DropdownMenuItem onClick={() => onTask(m, "task")} data-testid="chat-make-task"><ListChecks className="h-4 w-4 mr-2" /> Make it a task</DropdownMenuItem>}
                        <DropdownMenuItem onClick={() => onTask(m, "followup")} data-testid="chat-follow-up"><AlarmClock className="h-4 w-4 mr-2" /> Follow up</DropdownMenuItem>
                        {((mine && m.kind === "text") || ((mine || manager) && m.kind !== "task")) && <DropdownMenuSeparator />}
                        {mine && m.kind === "text" && <DropdownMenuItem onClick={() => onEdit(m)}><Pencil className="h-4 w-4 mr-2" /> Edit</DropdownMenuItem>}
                        {(mine || manager) && m.kind !== "task" && <DropdownMenuItem onClick={() => onDelete(m)} className="text-red-600 focus:text-red-600"><Trash2 className="h-4 w-4 mr-2" /> Delete</DropdownMenuItem>}
                      </DropdownMenuContent>
                    </DropdownMenu>
                  )}
                </div>
              )}
            </Fragment>
          );
        })}
      </div>
      {showJump && (
        <button type="button" onClick={() => { const el = scroller.current; el.scrollTop = el.scrollHeight; }}
          className="absolute bottom-3 left-1/2 -translate-x-1/2 rounded-full bg-gray-900 text-white text-xs font-semibold px-3.5 py-2 shadow-lg">Jump to latest</button>
      )}
    </div>
  );
};

/** Type, @mention people (pick from the list), Enter to send on a keyboard (Shift+Enter for a new line). */
export const Composer = ({ s, conv, initial = "", initialMentions = [], onSubmit, onCancel, placeholder, autoFocus = true, editing = false }) => {
  const [text, setText] = useState(initial);
  const [mentions, setMentions] = useState(initialMentions);
  const [pick, setPick] = useState(null);   // {query, start, index}
  const ta = useRef(null);
  const touch = typeof window !== "undefined" && window.matchMedia?.("(hover: none)").matches;
  const members = useMemo(() => (conv?.members || []).filter((m) => m !== s.me).map((m) => s.people.get(m)).filter(Boolean), [conv, s.people, s.me]);
  const options = pick ? members.filter((p) => p.name.toLowerCase().includes(pick.query.toLowerCase())).slice(0, 6) : [];

  useEffect(() => { if (autoFocus && !touch) ta.current?.focus(); }, [conv?.id, autoFocus, touch]);
  useEffect(() => {
    const el = ta.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  const onChange = (e) => {
    const v = e.target.value;
    setText(v);
    const pos = e.target.selectionStart;
    const m = /(^|\s)@([^\s@]{0,30})$/.exec(v.slice(0, pos));
    setPick(m && members.length ? { query: m[2], start: pos - m[2].length - 1, index: 0 } : null);
  };
  const choose = (p) => {
    const before = text.slice(0, pick.start), after = text.slice(ta.current.selectionStart);
    const next = `${before}@${p.name} ${after}`;
    setText(next);
    setMentions((x) => [...new Set([...x, p.id])]);
    setPick(null);
    requestAnimationFrame(() => { const at = before.length + p.name.length + 2; ta.current?.focus(); ta.current?.setSelectionRange(at, at); });
  };
  const submit = async () => {
    const t = text.trim();
    if (!t) return;
    const used = mentions.filter((id) => t.includes(`@${s.people.get(id)?.name}`));
    try {
      await onSubmit(t, used);
      if (!editing) { setText(""); setMentions([]); }
    } catch { /* the message shows "Not sent" with Try again */ }
  };
  const onKey = (e) => {
    if (pick && options.length) {
      if (e.key === "ArrowDown") { e.preventDefault(); setPick({ ...pick, index: (pick.index + 1) % options.length }); return; }
      if (e.key === "ArrowUp") { e.preventDefault(); setPick({ ...pick, index: (pick.index + options.length - 1) % options.length }); return; }
      if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); choose(options[pick.index]); return; }
      if (e.key === "Escape") { setPick(null); return; }
    }
    if (e.key === "Escape" && onCancel) { onCancel(); return; }
    if (e.key === "Enter" && !e.shiftKey && !touch && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
  };

  return (
    <div className="relative">
      {pick && options.length > 0 && (
        <div className="absolute bottom-full left-0 mb-2 w-72 max-w-full rounded-xl border border-gray-200 bg-white shadow-lg overflow-hidden z-10" data-testid="chat-mention-list">
          {options.map((p, i) => (
            <button type="button" key={p.id} onMouseDown={(e) => { e.preventDefault(); choose(p); }}
              className={`w-full flex items-center gap-2.5 px-3 py-2 text-left text-sm ${i === pick.index ? "bg-[#FFF1E6]" : "hover:bg-gray-50"}`}>
              <Avatar person={p} size={26} /> <span className="truncate">{p.name}</span>
            </button>
          ))}
        </div>
      )}
      <div className="flex items-end gap-2 rounded-xl border border-gray-200 bg-white px-2 py-1.5 focus-within:border-[#F26B21] focus-within:ring-2 focus-within:ring-[#F26B21]/15">
        <textarea ref={ta} rows={1} value={text} onChange={onChange} onKeyDown={onKey} placeholder={placeholder} aria-label="Message"
          className="flex-1 resize-none bg-transparent px-1.5 py-1.5 text-[15px] sm:text-sm leading-6 outline-none max-h-40" data-testid="chat-input" maxLength={4000} />
        {editing ? (
          <div className="flex gap-1.5 pb-0.5">
            <button type="button" onClick={onCancel} className="h-9 px-3 rounded-lg text-sm text-gray-600 hover:bg-gray-100">Cancel</button>
            <button type="button" onClick={submit} className="h-9 px-3 rounded-lg text-sm font-semibold bg-[#F26B21] text-white hover:bg-[#E05A10]" data-testid="chat-save-edit">Save</button>
          </div>
        ) : (
          <button type="button" onClick={submit} disabled={!text.trim()} aria-label="Send" data-testid="chat-send"
            className="h-10 w-10 shrink-0 rounded-lg flex items-center justify-center bg-[#F26B21] text-white disabled:bg-gray-200 disabled:text-gray-400 hover:bg-[#E05A10] transition-colors">
            <Send className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );
};
