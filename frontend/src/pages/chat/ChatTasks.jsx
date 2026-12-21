// Tasks & follow-ups in Team chat: the card a task shows in its conversation, the dialog to give or change one, and the
// Tasks & follow-ups screen — yours, the ones you gave, and (for managers) each person's list.
// Dates are India dates; "today" is today in India wherever the phone is.
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import { AlarmClock, ArrowLeft, Check, ChevronRight, CircleCheck, ListChecks, MessageSquare, MoreHorizontal, Pencil, Plus, Trash2 } from "lucide-react";
import { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Avatar, shortWhen } from "@/pages/chat/ChatParts";

// ---------------------------------------------------------------- dates (India)
const TZ = "Asia/Kolkata";
export const ymd = (d) => new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
const hm = (d) => new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d);
const addDays = (iso, n) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };
const dayDiff = (a, b) => Math.round((Date.parse(`${a}T00:00:00Z`) - Date.parse(`${b}T00:00:00Z`)) / 864e5);
const nextMonday = (today) => addDays(today, ((8 - new Date(`${today}T00:00:00Z`).getUTCDay()) % 7) || 7);
export const timeLabel = (t) => {
  if (!t) return "";
  const [h, m] = t.split(":").map(Number);
  return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "am" : "pm"}`;
};
export const dayName = (iso, today) => {
  const n = dayDiff(iso, today);
  if (n === 0) return "Today";
  if (n === 1) return "Tomorrow";
  if (n === -1) return "Yesterday";
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short",
    year: iso.slice(0, 4) === today.slice(0, 4) ? undefined : "numeric" });
};
export const whenLabel = (date, time, today = ymd(new Date())) => (date ? `${dayName(date, today)}${time ? `, ${timeLabel(time)}` : ""}` : "");

/** How a task's due date reads, and its tone: overdue | today | later | done | none. */
export const dueOf = (t, now = new Date()) => {
  if (!t?.due_date) return { label: "", tone: t?.status === "done" ? "done" : "none" };
  const today = ymd(now);
  const when = whenLabel(t.due_date, t.due_time, today);
  if (t.status === "done") return { label: when, tone: "done" };
  const late = t.due_time || t.kind === "followup" ? new Date(t.due_at) < now : t.due_date < today;
  return { label: late ? `Overdue · ${when}` : when, tone: late ? "overdue" : t.due_date === today ? "today" : "later" };
};
const TONE = { overdue: "bg-red-50 text-red-700", today: "bg-orange-50 text-[#9A3412]", later: "bg-gray-100 text-gray-700", done: "bg-gray-100 text-gray-500" };
export const DueTag = ({ due, className = "" }) => (due.label ? (
  <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-semibold whitespace-nowrap ${TONE[due.tone] || TONE.later} ${className}`} data-testid="task-due">{due.label}</span>
) : null);
export const KindTag = ({ kind }) => (
  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#C2410C]">
    {kind === "followup" ? <AlarmClock className="h-3.5 w-3.5" /> : <ListChecks className="h-3.5 w-3.5" />}{kind === "followup" ? "Follow-up" : "Task"}
  </span>
);
const firstName = (s, id) => (id === s.me ? "you" : s.people.get(id)?.name?.split(" ")[0] || "someone");

/** The quick "later" choices for a follow-up. */
export const laterChoices = (now = new Date()) => {
  const today = ymd(now);
  const soon = new Date(now.getTime() + 60 * 60000);
  soon.setMinutes(Math.ceil(soon.getMinutes() / 5) * 5, 0, 0);
  const out = [{ key: "hour", label: "In 1 hour", date: ymd(soon), time: hm(soon) }];
  if (hm(now) < "17:30") out.push({ key: "evening", label: "This evening, 6:00 pm", date: today, time: "18:00" });
  out.push({ key: "tomorrow", label: "Tomorrow, 10:00 am", date: addDays(today, 1), time: "10:00" });
  out.push({ key: "monday", label: `${dayDiff(nextMonday(today), today) === 1 ? "Tomorrow (Monday)" : "Monday"}, 10:00 am`, date: nextMonday(today), time: "10:00" });
  return out;
};

// ---------------------------------------------------------------- the card in a conversation
export const TaskCard = ({ m, s, actions, onEdit, onReschedule }) => {
  const t = { ...(m.task || {}), ...(s.tasks.get(m.task?.id) || {}) };     // your own list is fresher (ticks show at once)
  const followup = t.kind === "followup";
  if (t.deleted) return <div className="text-sm italic text-gray-400 mt-0.5">{followup ? "Follow-up" : "Task"} removed</div>;
  const me = s.me;
  const canEdit = me === t.created_by || s.canAdmin;
  const canDone = canEdit || me === t.assignee_id;
  const canLater = canEdit || (followup && me === t.assignee_id);
  const done = t.status === "done";
  const due = dueOf(t);
  const toggle = async () => {
    try {
      await actions.updateTask(t.id, { status: done ? "open" : "done" });
      if (!done) toast.success(followup ? "Followed up" : "Task done");
    } catch (e) { toast.error(apiError(e)); }
  };
  const later = async (c) => {
    try { await actions.updateTask(t.id, { due_date: c.date, due_time: c.time }); toast.success(`Moved to ${whenLabel(c.date, c.time)}`); } catch (e) { toast.error(apiError(e)); }
  };
  const srcAuthor = t.source?.author_id ? s.people.get(t.source.author_id)?.name : "";
  return (
    <div className={`mt-1 max-w-md rounded-xl border p-3 ${done ? "border-gray-200 bg-gray-50" : "border-gray-200 bg-white shadow-sm"}`} data-testid="chat-task-card">
      <div className="flex items-center gap-2 text-xs min-w-0">
        <KindTag kind={t.kind} />
        <span className="text-gray-500 truncate">for <span className="font-semibold text-gray-800">{t.assignee_id === me ? "you" : s.people.get(t.assignee_id)?.name || "someone"}</span></span>
        <DueTag due={due} className="ml-auto" />
      </div>
      <div className={`mt-1.5 text-[15px] sm:text-sm font-semibold leading-snug break-words ${done ? "text-gray-500 line-through decoration-gray-300" : "text-gray-900"}`}>{t.title}</div>
      {t.notes && <div className="mt-1 text-sm text-gray-600 whitespace-pre-wrap break-words">{t.notes}</div>}
      {t.source?.text && (
        <div className="mt-2 border-l-2 border-orange-200 pl-2.5 text-xs text-gray-500 line-clamp-3 break-words">“{t.source.text}”{srcAuthor ? ` — ${srcAuthor}` : ""}</div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {done ? (
          <>
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-700"><CircleCheck className="h-4 w-4" />
              Done{t.done_by ? ` by ${t.done_by === me ? "you" : s.people.get(t.done_by)?.name?.split(" ")[0] || "someone"}` : ""}{t.done_at ? ` · ${shortWhen(t.done_at)}` : ""}</span>
            {canDone && <button type="button" onClick={toggle} className="h-8 px-2 rounded-md text-xs font-semibold text-gray-600 hover:bg-gray-100" data-testid="task-reopen">Reopen</button>}
          </>
        ) : (
          <>
            {canDone && (
              <button type="button" onClick={toggle} data-testid="task-done"
                className="inline-flex items-center gap-1.5 h-9 px-3.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-sm font-semibold">
                <Check className="h-4 w-4" /> {followup ? "Done" : "Mark done"}
              </button>
            )}
            {followup && canLater && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button type="button" className="inline-flex items-center gap-1.5 h-9 px-3 rounded-lg border border-gray-200 bg-white text-sm text-gray-700 hover:bg-gray-50" data-testid="task-later">
                    <AlarmClock className="h-4 w-4" /> Later
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="start">
                  {laterChoices().map((c) => <DropdownMenuItem key={c.key} onClick={() => later(c)}>{c.label}</DropdownMenuItem>)}
                  <DropdownMenuItem onClick={() => onReschedule(t)}>Pick a day and time…</DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            )}
            {canEdit && <button type="button" onClick={() => onEdit(t)} className="h-9 px-2.5 rounded-lg text-sm text-gray-600 hover:bg-gray-100" data-testid="task-edit">Edit</button>}
            {!canDone && <span className="text-xs text-gray-500">{t.assignee_id ? `${firstName(s, t.assignee_id)} will tick it off when it's done` : ""}</span>}
          </>
        )}
      </div>
    </div>
  );
};

// ---------------------------------------------------------------- give or change a task / follow-up
const QuickChip = ({ on, onClick, children, testid }) => (
  <button type="button" onClick={onClick} data-testid={testid}
    className={`h-9 px-3 rounded-full border text-sm whitespace-nowrap transition-colors ${on ? "border-[#F26B21] bg-[#FFF1E6] text-[#9A3412] font-semibold" : "border-gray-200 bg-white text-gray-700 hover:bg-gray-50"}`}>
    {children}
  </button>
);

/**
 * mode: create | edit | reschedule. conv: the conversation it's made in (or null: from Tasks — goes to your direct
 * messages with them). source: the message it's made from. assignee: who it's for, when already known.
 */
export const TaskDialog = ({ open, onOpenChange, s, actions, mode = "create", kind: kind0 = "task", task, conv, source, assignee: assignee0, onSaved }) => {
  const [kind, setKind] = useState(kind0);
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [who, setWho] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("");
  const [busy, setBusy] = useState(false);
  const today = ymd(new Date());

  // who it can be for: the people in the conversation (you first), or everyone
  const where = conv || (task?.conversation_id ? s.convs.get(task.conversation_id) : null);
  const candidates = useMemo(() => {
    const ids = where && (where.members || []).length ? where.members : [...s.people.keys()];
    const rest = ids.filter((id) => id !== s.me && s.people.get(id)).sort((a, b) => s.people.get(a).name.localeCompare(s.people.get(b).name));
    return [s.me, ...rest];
  }, [where, s.people, s.me]);

  useEffect(() => {
    if (!open) return;
    const k = task?.kind || kind0;
    setKind(k);
    setTitle(task?.title || (source?.text ? source.text.split("\n")[0].slice(0, 200) : ""));
    setNotes(task?.notes || "");
    let w = task?.assignee_id || assignee0 || "";
    if (!w) {
      const other = where?.kind === "direct" && (where.members || []).length === 2 ? where.members.find((m) => m !== s.me) : "";
      if (k === "followup") w = s.me;
      else if (source && source.author_id && source.author_id !== s.me && (where?.members || []).includes(source.author_id)) w = source.author_id;
      else if (other) w = other;
    }
    setWho(w);
    if (task) { setDate(task.due_date || ""); setTime(task.due_time || ""); } else if (k === "followup") { setDate(addDays(today, 1)); setTime("10:00"); } else { setDate(addDays(today, 1)); setTime(""); }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const switchKind = (k) => {
    setKind(k);
    if (k === "followup") { if (!date) setDate(addDays(today, 1)); if (!time) setTime("10:00"); if (!who) setWho(s.me); }
  };
  const followup = kind === "followup";
  const forName = who === s.me ? "you" : s.people.get(who)?.name?.split(" ")[0] || "";
  const when = whenLabel(date, time, today);
  const ok = (mode === "reschedule" || (title.trim() && who)) && (followup ? date && time : !time || date);
  const note = !who ? "" : who === s.me
    ? `Only you see it (and your manager).${followup ? ` You'll get an alert ${when ? `on ${when}` : "at the time you pick"}.` : date ? " You'll get an alert on the morning it's due." : ""}`
    : `${forName} gets an alert now${followup ? ` and on ${when}` : date ? " and on the morning it's due" : ""}.${!where && mode === "create" ? ` It's posted in your messages with ${forName}.` : ""}`;

  const save = async () => {
    setBusy(true);
    try {
      if (mode === "create") {
        await actions.createTask({ kind, title: title.trim(), notes: notes.trim(), assignee_id: who, due_date: date || null, due_time: time || null,
          conversation_id: source ? undefined : conv?.id, message_id: source?.id });
        toast.success(followup ? `Follow-up set for ${when}` : who === s.me ? "Added to your tasks" : `Task given to ${forName}`);
      } else if (mode === "edit") {
        await actions.updateTask(task.id, { title: title.trim(), notes: notes.trim(), assignee_id: who, due_date: date, due_time: time });
        toast.success("Saved");
      } else {
        await actions.updateTask(task.id, { due_date: date, due_time: time });
        toast.success(`Moved to ${when}`);
      }
      onSaved?.();
      onOpenChange(false);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };

  const heading = mode === "reschedule" ? "Move to another time" : mode === "edit" ? `Edit ${followup ? "follow-up" : "task"}` : followup ? "New follow-up" : "New task";
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg max-h-[92dvh] overflow-y-auto" data-testid="task-dialog"
        onOpenAutoFocus={(e) => { e.preventDefault(); if (!window.matchMedia?.("(hover: none)").matches) document.getElementById("task-title")?.focus(); }}
        onCloseAutoFocus={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{heading}</DialogTitle>
          <DialogDescription>{mode === "reschedule" ? task?.title : followup ? "Come back to something at a set time." : "Give someone (or yourself) something to do, with a due date."}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          {mode === "create" && (
            <div className="grid grid-cols-2 gap-1 rounded-xl bg-gray-100 p-1" role="tablist">
              {[["task", "Task", ListChecks], ["followup", "Follow-up", AlarmClock]].map(([k, label, Icon]) => (
                <button key={k} type="button" role="tab" aria-selected={kind === k} onClick={() => switchKind(k)} data-testid={`task-kind-${k}`}
                  className={`h-9 rounded-lg text-sm font-semibold inline-flex items-center justify-center gap-1.5 ${kind === k ? "bg-white text-gray-900 shadow-sm" : "text-gray-600"}`}>
                  <Icon className="h-4 w-4" />{label}
                </button>
              ))}
            </div>
          )}
          {mode !== "reschedule" && (
            <>
              <div>
                <Label htmlFor="task-title">{followup ? "What to follow up on" : "What needs doing"}</Label>
                <Textarea id="task-title" value={title} onChange={(e) => setTitle(e.target.value)} rows={2} maxLength={200} className="mt-1.5 text-[15px] sm:text-sm"
                  placeholder={followup ? "e.g. Check if Bombay Brew approved the quote" : "e.g. Send the logo drafts to Bombay Brew"} data-testid="task-title" />
                {source?.text && <p className="mt-1.5 text-xs text-gray-500 line-clamp-2 border-l-2 border-orange-200 pl-2">From: “{source.text}”</p>}
              </div>
              <div>
                <Label>For</Label>
                <Select value={who} onValueChange={setWho}>
                  <SelectTrigger className="mt-1.5 h-11" data-testid="task-assignee"><SelectValue placeholder="Choose a person" /></SelectTrigger>
                  <SelectContent className="max-h-72">
                    {candidates.map((id) => (
                      <SelectItem key={id} value={id} data-testid={`task-assignee-${id}`}>
                        <span className="inline-flex items-center gap-2"><Avatar person={s.people.get(id) || { id, name: "?" }} size={22} />{id === s.me ? `Me (${s.people.get(id)?.name || "you"})` : s.people.get(id)?.name}</span>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </>
          )}
          <div>
            <Label>{followup ? "When" : "Due"}</Label>
            <div className="mt-1.5 flex flex-wrap gap-2">
              {followup ? laterChoices().map((c) => (
                <QuickChip key={c.key} on={date === c.date && time === c.time} onClick={() => { setDate(c.date); setTime(c.time); }} testid={`task-when-${c.key}`}>{c.label}</QuickChip>
              )) : (
                <>
                  <QuickChip on={!date} onClick={() => { setDate(""); setTime(""); }} testid="task-when-none">No date</QuickChip>
                  <QuickChip on={date === today} onClick={() => setDate(today)} testid="task-when-today">Today</QuickChip>
                  <QuickChip on={date === addDays(today, 1)} onClick={() => setDate(addDays(today, 1))} testid="task-when-tomorrow">Tomorrow</QuickChip>
                  <QuickChip on={date === nextMonday(today)} onClick={() => setDate(nextMonday(today))} testid="task-when-monday">Next Monday</QuickChip>
                </>
              )}
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Input type="date" value={date} min={followup ? today : undefined} onChange={(e) => setDate(e.target.value)} aria-label="Day" className="h-11" data-testid="task-date" />
              <Input type="time" value={time} onChange={(e) => setTime(e.target.value)} aria-label={followup ? "Time" : "Time (optional)"} className="h-11" data-testid="task-time" />
            </div>
            {!followup && <p className="mt-1 text-xs text-gray-500">The time is optional.</p>}
          </div>
          {mode !== "reschedule" && (
            <div>
              <Label htmlFor="task-notes">Notes <span className="font-normal text-gray-500">(optional)</span></Label>
              <Textarea id="task-notes" value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} maxLength={1000} className="mt-1.5 text-[15px] sm:text-sm" data-testid="task-notes" />
            </div>
          )}
          {mode === "create" && note && <p className="text-xs text-gray-600 bg-gray-50 rounded-lg px-3 py-2" data-testid="task-note">{note} Managers see tasks and follow-ups, not your chats.</p>}
        </div>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={save} disabled={!ok || busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="task-save">
            {mode === "create" ? (followup ? "Set follow-up" : who === s.me ? "Add task" : "Give task") : mode === "edit" ? "Save" : "Move"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

// ---------------------------------------------------------------- the Tasks & follow-ups screen
/** The row at the top of the conversation list. */
export const TasksEntry = ({ s, active, onOpen }) => {
  const now = new Date();
  let over = 0, today = 0, open = 0;
  s.tasks.forEach((t) => {
    if (t.assignee_id !== s.me || t.status !== "open") return;
    open += 1;
    const tone = dueOf(t, now).tone;
    if (tone === "overdue") over += 1; else if (tone === "today") today += 1;
  });
  const sub = over ? `${over} overdue${today ? ` · ${today} due today` : ""}` : today ? `${today} due today` : open ? `${open} open` : "Nothing on your list";
  return (
    <button type="button" onClick={onOpen} data-testid="chat-tasks-entry"
      className={`w-full flex items-center gap-3 px-3 py-2.5 mb-3 rounded-lg text-left transition-colors ${active ? "bg-[#FFF1E6]" : "hover:bg-gray-50"}`}>
      <span className="h-9 w-9 shrink-0 rounded-lg bg-[#FFF1E6] text-[#F26B21] flex items-center justify-center"><ListChecks className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-gray-900">Tasks & follow-ups</span>
        <span className={`block text-xs truncate ${over ? "text-red-700 font-medium" : "text-gray-500"}`}>{sub}</span>
      </span>
      {over + today > 0 && (
        <span className={`shrink-0 min-w-5 h-5 px-1.5 rounded-full text-[11px] font-bold text-white flex items-center justify-center ${over ? "bg-red-600" : "bg-[#F26B21]"}`} data-testid="chat-tasks-due">{over + today}</span>
      )}
    </button>
  );
};

const DoneBox = ({ done, disabled, onClick, label }) => (
  <button type="button" onClick={onClick} disabled={disabled} aria-label={label} aria-pressed={done}
    className="h-10 w-10 -m-2 shrink-0 flex items-center justify-center rounded-full disabled:cursor-default group/box">
    <span className={`h-[22px] w-[22px] rounded-full border-2 flex items-center justify-center transition-colors ${done ? "bg-emerald-600 border-emerald-600 text-white"
      : disabled ? "border-gray-200 bg-gray-50" : "border-gray-300 group-hover/box:border-emerald-500"}`}>
      {done && <Check className="h-3.5 w-3.5" strokeWidth={3} />}
    </span>
  </button>
);

const TaskRow = ({ t, s, show, hi, on }) => {
  const due = dueOf(t);
  const done = t.status === "done";
  const meta = show === "assignee" ? `for ${firstName(s, t.assignee_id)}`
    : t.created_by === t.assignee_id ? (t.assignee_id === s.me ? "" : "their own") : `from ${firstName(s, t.created_by)}`;
  const conv = t.conversation_id ? s.convs.get(t.conversation_id) : null;
  const where = conv?.kind === "direct" ? "" : t.where;
  const inChat = !!(t.card_message_id || (t.conversation_id && t.source));
  const laters = t.kind === "followup" && t.can_snooze && !done;
  return (
    <div id={`task-${t.id}`} data-testid={`task-row-${t.id}`}
      className={`group flex items-start gap-3 px-3 py-3 rounded-xl ${hi ? "bg-amber-50 ring-1 ring-amber-200" : "hover:bg-gray-50"}`}>
      <div className="pt-0.5 pl-0.5"><DoneBox done={done} disabled={!t.can_done} onClick={() => on.toggle(t)} label={done ? "Mark not done" : "Mark done"} /></div>
      <button type="button" onClick={() => on.open(t)} className="min-w-0 flex-1 text-left">
        <span className={`block text-[15px] sm:text-sm font-medium leading-snug break-words ${done ? "text-gray-400 line-through decoration-gray-300" : "text-gray-900"}`}>{t.title}</span>
        <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-500">
          <KindTag kind={t.kind} />
          <DueTag due={due} />
          {meta && <span>{meta}</span>}
          {where && <span className="truncate max-w-[12rem]">in {where}</span>}
          {done && t.done_at && <span>· done {shortWhen(t.done_at)}</span>}
        </span>
      </button>
      {(inChat || t.can_edit || laters || t.can_delete) && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button type="button" aria-label="Task options" className="h-9 w-9 -mr-1 shrink-0 rounded-md flex items-center justify-center text-gray-400 hover:text-gray-700 hover:bg-white border border-transparent hover:border-gray-200">
              <MoreHorizontal className="h-4 w-4" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-52">
            {inChat && <DropdownMenuItem onClick={() => on.open(t)}><MessageSquare className="h-4 w-4 mr-2" /> Open in chat</DropdownMenuItem>}
            {t.can_edit && <DropdownMenuItem onClick={() => on.edit(t)}><Pencil className="h-4 w-4 mr-2" /> Edit</DropdownMenuItem>}
            {laters && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuLabel className="text-xs text-gray-500 font-medium">Move to later</DropdownMenuLabel>
                {laterChoices().map((c) => <DropdownMenuItem key={c.key} onClick={() => on.later(t, c)}>{c.label}</DropdownMenuItem>)}
                <DropdownMenuItem onClick={() => on.reschedule(t)}>Pick a day and time…</DropdownMenuItem>
              </>
            )}
            {t.can_delete && (
              <>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => on.remove(t)} className="text-red-600 focus:text-red-600"><Trash2 className="h-4 w-4 mr-2" /> Remove</DropdownMenuItem>
              </>
            )}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </div>
  );
};

const GROUPS = [["overdue", "Overdue"], ["today", "Today"], ["later", "Coming up"], ["none", "No due date"]];
const byDue = (a, b) => (a.due_at || "9").localeCompare(b.due_at || "9") || (a.created_at || "").localeCompare(b.created_at || "");

/** Open items grouped by when they're due (or done ones, newest first). */
const TaskList = ({ rows, s, show, hiId, on, empty }) => {
  const now = new Date();
  const open = rows.filter((t) => t.status === "open");
  if (!rows.length) return <div className="text-center px-6 py-12">{empty}</div>;
  if (!open.length) {
    return <div className="space-y-0.5">{[...rows].sort((a, b) => (b.done_at || "").localeCompare(a.done_at || "")).map((t) => <TaskRow key={t.id} t={t} s={s} show={show} hi={hiId === t.id} on={on} />)}</div>;
  }
  const g = { overdue: [], today: [], later: [], none: [] };
  open.forEach((t) => g[dueOf(t, now).tone]?.push(t));
  return (
    <div>
      {GROUPS.map(([k, label]) => g[k].length > 0 && (
        <div key={k} className="mb-4" data-testid={`task-group-${k}`}>
          <div className={`px-3 mb-1 text-xs font-semibold ${k === "overdue" ? "text-red-700" : "text-gray-500"}`}>{label} · {g[k].length}</div>
          <div className="space-y-0.5">{g[k].sort(byDue).map((t) => <TaskRow key={t.id} t={t} s={s} show={show} hi={hiId === t.id} on={on} />)}</div>
        </div>
      ))}
    </div>
  );
};

const Count = ({ n, tone, label }) => (n > 0 ? (
  <span className={`inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-semibold ${tone}`}>{n} {label}</span>
) : null);

/** Managers: everyone in their locations, with what's open, overdue and done this week. */
const TeamView = ({ s, actions, stamp, onPick }) => {
  const { teamTasks } = actions;
  const [branch, setBranch] = useState("");
  const [data, setData] = useState(null);
  useEffect(() => {
    let live = true;
    teamTasks(branch).then((d) => { if (live) setData(d); }).catch((e) => toast.error(apiError(e)));
    return () => { live = false; };
  }, [branch, stamp, teamTasks]);
  if (!data) return <div className="px-3 py-8 text-sm text-gray-500">Loading the team…</div>;
  const tt = data.totals;
  return (
    <div data-testid="task-team">
      <div className="flex flex-wrap items-center gap-2 px-3 mb-3">
        {data.branches.length > 1 && (
          <Select value={branch || "all"} onValueChange={(v) => setBranch(v === "all" ? "" : v)}>
            <SelectTrigger className="h-9 w-48" data-testid="task-team-branch"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All locations</SelectItem>
              {data.branches.map((b) => <SelectItem key={b.id} value={b.id}>{b.name}</SelectItem>)}
            </SelectContent>
          </Select>
        )}
        <span className="text-xs text-gray-600">{tt.open} open · <span className={tt.overdue ? "text-red-700 font-semibold" : ""}>{tt.overdue} overdue</span> · {tt.today} due today · {tt.done_week} done this week</span>
      </div>
      <div className="space-y-0.5">
        {data.people.map((p) => (
          <button type="button" key={p.id} onClick={() => onPick(p)} data-testid={`task-person-${p.id}`}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left hover:bg-gray-50">
            <Avatar person={p} size={36} />
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-medium text-gray-900 truncate">{p.id === s.me ? `${p.name} (you)` : p.name}</span>
              <span className="mt-0.5 flex flex-wrap items-center gap-1.5">
                <Count n={p.overdue} tone="bg-red-50 text-red-700" label="overdue" />
                <Count n={p.today} tone="bg-orange-50 text-[#9A3412]" label="today" />
                <span className="text-xs text-gray-500">{p.open ? `${p.open} open` : "Nothing open"}{p.done_week ? ` · ${p.done_week} done this week` : ""}</span>
              </span>
            </span>
            <span className="hidden sm:block text-xs text-gray-500 truncate max-w-[12rem]">{p.location}</span>
            <ChevronRight className="h-4 w-4 text-gray-300 shrink-0" />
          </button>
        ))}
        {data.people.length === 0 && <p className="px-3 py-6 text-sm text-gray-500">No one in {branch ? "this location" : "your locations"} uses Team chat yet.</p>}
      </div>
    </div>
  );
};

/** One person's list, for their manager. */
const PersonView = ({ s, actions, person, show, stamp, on, onNew }) => {
  const { listTasks } = actions;
  const [rows, setRows] = useState(null);
  useEffect(() => {
    let live = true;
    setRows(null);
    listTasks(person.id, show).then((d) => { if (live) setRows(d.items); }).catch((e) => toast.error(apiError(e)));
    return () => { live = false; };
  }, [person.id, show, stamp, listTasks]);
  return (
    <div data-testid="task-person-view">
      <div className="flex items-center gap-3 px-3 mb-3">
        <Avatar person={person} size={40} />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-gray-900 truncate">{person.name}</div>
          <div className="text-xs text-gray-500 truncate">{[person.designation, person.location].filter(Boolean).join(" · ") || "Team member"}</div>
        </div>
        {person.id !== s.me && <Button size="sm" variant="outline" onClick={() => onNew(person.id)} className="h-9" data-testid="task-person-new"><Plus className="h-4 w-4 mr-1" /> Task</Button>}
      </div>
      {!rows ? <div className="px-3 py-6 text-sm text-gray-500">Loading…</div>
        : <TaskList rows={rows} s={s} show="giver" on={on} empty={<p className="text-sm text-gray-500">{show === "done" ? "Nothing done yet." : `${person.name.split(" ")[0]} has nothing open.`}</p>} />}
    </div>
  );
};

export const TasksPane = ({ s, version, actions, highlight, stamp, onBack, onNew, on }) => {
  const mineOrGiven = (t) => (t.assignee_id === s.me ? "mine" : t.created_by === s.me ? "given" : "mine");
  const hiTask = highlight ? s.tasks.get(highlight) : null;
  const [tab, setTab] = useState(hiTask ? mineOrGiven(hiTask) : "mine");
  const [show, setShow] = useState(hiTask?.status === "done" ? "done" : "open");
  const [person, setPerson] = useState(null);
  useEffect(() => {
    if (highlight) document.getElementById(`task-${highlight}`)?.scrollIntoView({ block: "center" });
  }, [highlight, tab, show]);

  const all = useMemo(() => [...s.tasks.values()], [s.tasks, version]); // eslint-disable-line react-hooks/exhaustive-deps
  const mine = all.filter((t) => t.assignee_id === s.me);
  const given = all.filter((t) => t.created_by === s.me && t.assignee_id !== s.me);
  const rows = (tab === "mine" ? mine : given).filter((t) => t.status === show);
  const openCount = (list) => list.filter((t) => t.status === "open").length;
  const tabs = [["mine", "For me", openCount(mine)], ["given", "Given by me", openCount(given)], ...(s.canTeam ? [["team", "Team", null]] : [])];

  return (
    <div className="flex-1 min-h-0 flex flex-col" data-testid="tasks-pane">
      <header className="h-14 shrink-0 flex items-center gap-2 px-2 sm:px-4 border-b border-gray-200 bg-white">
        <button type="button" onClick={person ? () => setPerson(null) : onBack} aria-label="Back" className={`${person ? "" : "md:hidden"} h-10 w-10 -ml-1 rounded-lg flex items-center justify-center text-gray-600 hover:bg-gray-100`} data-testid="tasks-back"><ArrowLeft className="h-5 w-5" /></button>
        <span className="h-9 w-9 rounded-lg bg-[#FFF1E6] text-[#F26B21] flex items-center justify-center shrink-0"><ListChecks className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} /></span>
        <h2 className="min-w-0 flex-1 text-sm font-semibold text-gray-900 truncate">{person ? `${person.name.split(" ")[0]}'s tasks & follow-ups` : "Tasks & follow-ups"}</h2>
        <Button size="sm" onClick={() => onNew(person?.id)} className="bg-[#F26B21] hover:bg-[#E05A10] text-white h-9" data-testid="tasks-new"><Plus className="h-4 w-4 mr-1" /> New</Button>
      </header>
      <div className="shrink-0 flex items-center gap-2 px-3 sm:px-4 py-2 border-b border-gray-100 bg-white overflow-x-auto">
        {!person && tabs.map(([k, label, n]) => (
          <button key={k} type="button" onClick={() => { setTab(k); setPerson(null); }} data-testid={`tasks-tab-${k}`}
            className={`h-9 px-3 rounded-full text-sm whitespace-nowrap ${tab === k ? "bg-gray-900 text-white font-semibold" : "text-gray-700 hover:bg-gray-100"}`}>
            {label}{n ? <span className={`ml-1.5 text-xs ${tab === k ? "text-white/80" : "text-gray-500"}`}>{n}</span> : null}
          </button>
        ))}
        {(tab !== "team" || person) && (
          <div className="ml-auto flex rounded-full bg-gray-100 p-0.5 shrink-0">
            {[["open", "Open"], ["done", "Done"]].map(([k, label]) => (
              <button key={k} type="button" onClick={() => setShow(k)} data-testid={`tasks-show-${k}`}
                className={`h-8 px-3 rounded-full text-xs font-semibold ${show === k ? "bg-white text-gray-900 shadow-sm" : "text-gray-600"}`}>{label}</button>
            ))}
          </div>
        )}
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-1 sm:px-3 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]" data-testid="tasks-list">
        {tab === "team" && person ? <PersonView s={s} actions={actions} person={person} show={show} stamp={stamp} on={on} onNew={onNew} />
          : tab === "team" ? <TeamView s={s} actions={actions} stamp={stamp} onPick={setPerson} />
          : <TaskList rows={rows} s={s} show={tab === "given" ? "assignee" : "giver"} hiId={highlight} on={on} empty={show === "done" ? (
            <p className="text-sm text-gray-500">Nothing done in the last two weeks.</p>
          ) : tab === "given" ? (
            <>
              <p className="text-sm font-semibold text-gray-900">You haven't given anyone a task</p>
              <p className="text-sm text-gray-500 mt-1">Open a message's ⋯ menu and choose Make it a task, or tap New.</p>
            </>
          ) : (
            <>
              <span className="mx-auto mb-3 h-12 w-12 rounded-2xl bg-emerald-50 text-emerald-600 flex items-center justify-center"><CircleCheck className="h-6 w-6" /></span>
              <p className="text-sm font-semibold text-gray-900">You're all caught up</p>
              <p className="text-sm text-gray-500 mt-1">Tasks and follow-ups given to you show up here. Turn any message into one from its ⋯ menu.</p>
            </>
          )} />}
      </div>
    </div>
  );
};
