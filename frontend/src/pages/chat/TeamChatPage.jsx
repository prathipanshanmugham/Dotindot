// Team chat: channels and direct messages, like Odoo Discuss but only talk, meeting links, tasks and follow-ups (no files).
// /chat lists conversations; /chat?c=<id> opens one (on phones it takes the whole screen; the tab bar steps aside);
// /chat?view=tasks is Tasks & follow-ups (&t=<id> points at one).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Hash, Lock, Plus, Search, Settings2, Video, Info, ArrowLeft, MessageSquare, Users, X, ListChecks } from "lucide-react";
import { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { useTeamChat } from "@/pages/chat/useTeamChat";
import { Avatar, ConvRow, Composer, MessageList, convTitle, otherPerson, shortWhen } from "@/pages/chat/ChatParts";
import { NewMessageDialog, NewChannelDialog, BrowseChannelsDialog, DetailsSheet, MeetingDialog, PrefsDialog } from "@/pages/chat/ChatDialogs";
import { TaskCard, TaskDialog, TasksEntry, TasksPane, whenLabel } from "@/pages/chat/ChatTasks";

const Section = ({ title, action, children, testid }) => (
  <div className="mb-3" data-testid={testid}>
    <div className="flex items-center justify-between px-3 mb-1">
      <span className="text-[11px] font-bold uppercase tracking-wider text-gray-500">{title}</span>
      {action}
    </div>
    {children}
  </div>
);

export default function TeamChatPage() {
  const [params, setParams] = useSearchParams();
  const openId = params.get("c") || "";
  const jumpTo = params.get("m") || "";
  const view = openId ? "" : params.get("view") || "";
  const taskHi = params.get("t") || "";
  const { s, version, actions } = useTeamChat(openId);
  const [q, setQ] = useState("");
  const [found, setFound] = useState(null);
  const [dialog, setDialog] = useState("");
  const [editing, setEditing] = useState(null);
  const [firstUnread, setFirstUnread] = useState(null);
  const [taskDlg, setTaskDlg] = useState(null);     // {mode, kind, task, conv, source, assignee}
  const [stamp, setStamp] = useState(0);            // bumps after a task is given or changed (the team view reloads)
  const loadingOlder = useRef(false);
  const conv = openId ? s.convs.get(openId) : null;
  const box = openId ? s.msgs.get(openId) : null;

  const open = useCallback((id, msgId) => {
    const next = { c: id };
    if (msgId) next.m = msgId;
    setParams(next);
    setEditing(null);
  }, [setParams]);
  const close = useCallback(() => setParams({}), [setParams]);

  // opening a conversation: load its latest messages (or the ones around a search hit) and remember where "New" starts
  const { loadMessages, markRead } = actions;
  const jumpSeq = Number(params.get("seq")) || 0;
  useEffect(() => {
    if (!openId || !s.ready) return;
    const c = s.convs.get(openId);
    setFirstUnread(c && !jumpSeq && c.unread > 0 ? "pending" : null);
    loadMessages(openId, jumpSeq ? { around: jumpSeq } : undefined)
      .catch(() => { toast.error("That conversation isn't available"); close(); });   // e.g. a private channel you're not in
  }, [openId, jumpSeq, s.ready]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (firstUnread !== "pending" || !box?.loaded || !conv) return;
    const read = conv.read_seq || 0;
    const first = box.list.find((m) => m.seq > read && m.author_id !== s.me && m.kind !== "system");
    setFirstUnread(first ? first.seq : null);
  }, [firstUnread, box, conv, s.me]);

  const lastSeq = box?.list?.filter((m) => !m.pending).slice(-1)[0]?.seq || 0;
  const readNow = useCallback(() => {
    if (conv && lastSeq && !document.hidden) markRead(conv.id, lastSeq);
  }, [conv, lastSeq, markRead]);
  useEffect(() => { readNow(); }, [readNow]);
  useEffect(() => {
    const on = () => { if (!document.hidden) readNow(); };
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, [readNow]);

  const loadOlder = useCallback(async () => {
    if (!openId || loadingOlder.current) return;
    const first = s.msgs.get(openId)?.list?.find((m) => m.seq && m.seq !== Infinity);
    if (!first) return;
    loadingOlder.current = true;
    try { await loadMessages(openId, { before: first.seq }); } catch { /* try again on the next scroll */ } finally { loadingOlder.current = false; }
  }, [openId, s.msgs, loadMessages]);

  const searchMessages = async (e) => {
    e?.preventDefault();
    if (q.trim().length < 2) return;
    try { setFound(await actions.search(q.trim())); } catch (err) { toast.error(apiError(err)); }
  };

  const convs = useMemo(() => [...s.convs.values()].filter((c) => c.member && !c.archived), [s.convs, version]); // eslint-disable-line react-hooks/exhaustive-deps
  const match = (c) => !q.trim() || convTitle(c, s.people, s.me).toLowerCase().includes(q.trim().toLowerCase());
  const channels = convs.filter((c) => c.kind === "channel" && match(c)).sort((a, b) => a.name.localeCompare(b.name));
  const directs = convs.filter((c) => c.kind === "direct" && (!c.hidden || c.id === openId) && match(c)).sort((a, b) => (b.last_at || "").localeCompare(a.last_at || ""));
  const peopleHits = q.trim() ? [...s.people.values()].filter((p) => p.id !== s.me && p.name.toLowerCase().includes(q.trim().toLowerCase())
    && !directs.some((c) => (c.members || []).length === 2 && c.members.includes(p.id))).slice(0, 6) : [];

  const messageSomeone = async (pid) => {
    try { const c = await actions.createDirect([pid]); setQ(""); open(c.id); } catch (e) { toast.error(apiError(e)); }
  };
  const retry = async (m) => {
    actions.dropFailed(m.conversation_id, m.id);
    try { await actions.send(m.conversation_id, m.text, m.mentions || []); } catch { /* shown on the message */ }
  };
  const remove = async (m) => {
    if (!window.confirm("Delete this message for everyone?")) return;
    try { await actions.deleteMessage(m); } catch (e) { toast.error(apiError(e)); }
  };

  // tasks & follow-ups
  const openTask = (t) => {
    if (t.card_message_id) setParams({ c: t.conversation_id, m: t.card_message_id, seq: String(t.card_seq || "") });
    else if (t.conversation_id && t.source) setParams({ c: t.conversation_id, m: t.source.message_id, seq: String(t.source.seq || "") });
    else if (t.can_edit) setTaskDlg({ mode: "edit", task: t });
  };
  const taskOn = {
    open: openTask,
    edit: (t) => setTaskDlg({ mode: "edit", task: t }),
    reschedule: (t) => setTaskDlg({ mode: "reschedule", task: t }),
    toggle: async (t) => {
      const done = t.status !== "done";
      try {
        await actions.updateTask(t.id, { status: done ? "done" : "open" });
        setStamp((x) => x + 1);
        if (done) toast.success(t.kind === "followup" ? "Followed up" : "Task done", { action: { label: "Undo", onClick: () => actions.updateTask(t.id, { status: "open" }).then(() => setStamp((x) => x + 1)).catch(() => {}) } });
      } catch (e) { toast.error(apiError(e)); }
    },
    later: async (t, c) => {
      try { await actions.updateTask(t.id, { due_date: c.date, due_time: c.time }); setStamp((x) => x + 1); toast.success(`Moved to ${whenLabel(c.date, c.time)}`); } catch (e) { toast.error(apiError(e)); }
    },
    remove: async (t) => {
      if (!window.confirm(`Remove “${t.title}”? ${t.private ? "" : "Its card in the conversation goes too."}`)) return;
      try { await actions.deleteTask(t.id); setStamp((x) => x + 1); toast.success("Removed"); } catch (e) { toast.error(apiError(e)); }
    },
  };
  const renderTask = (m) => <TaskCard m={m} s={s} actions={actions} onEdit={(t) => setTaskDlg({ mode: "edit", task: t, conv })} onReschedule={taskOn.reschedule} />;

  if (s.error) {
    return <div className="p-8 text-center text-sm text-gray-600" data-testid="chat-error">Team chat isn't available: {s.error}</div>;
  }

  const person = otherPerson(conv, s.people, s.me);
  const preview = openId && !conv && box?.loaded;   // a public channel you haven't joined
  const paneOpen = !!openId || view === "tasks";
  const height = openId ? "h-[calc(100dvh-4rem-env(safe-area-inset-top))]" : "h-[calc(100dvh-4rem-env(safe-area-inset-top)-3.75rem-env(safe-area-inset-bottom))] md:h-[calc(100dvh-4rem)]";

  return (
    <div className={`flex ${height} md:h-[calc(100dvh-4rem)] bg-white min-w-0`} data-testid="team-chat">
      {/* conversation list */}
      <aside className={`${paneOpen ? "hidden md:flex" : "flex"} w-full md:w-80 lg:w-[22rem] shrink-0 flex-col border-r border-gray-200 min-h-0`}>
        <div className="px-3 pt-3 pb-2 border-b border-gray-100 space-y-2">
          <div className="flex items-center gap-2 px-1">
            <h1 className="text-lg font-bold text-gray-900 flex-1">Team chat</h1>
            <button type="button" onClick={() => setDialog("prefs")} aria-label="Chat settings" className="h-9 w-9 rounded-lg flex items-center justify-center text-gray-500 hover:bg-gray-100" data-testid="chat-settings"><Settings2 className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} /></button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="sm" className="bg-[#F26B21] hover:bg-[#E05A10] text-white h-9" data-testid="chat-new"><Plus className="h-4 w-4 mr-1" /> New</Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => setDialog("message")} data-testid="chat-new-message"><MessageSquare className="h-4 w-4 mr-2" /> New message</DropdownMenuItem>
                <DropdownMenuItem onClick={() => setDialog("channel")} data-testid="chat-new-channel"><Hash className="h-4 w-4 mr-2" /> New channel</DropdownMenuItem>
                <DropdownMenuItem onClick={() => setTaskDlg({ mode: "create", kind: "task" })} data-testid="chat-new-task"><ListChecks className="h-4 w-4 mr-2" /> New task or follow-up</DropdownMenuItem>
                <DropdownMenuItem onClick={() => setDialog("browse")} data-testid="chat-browse-channels"><Users className="h-4 w-4 mr-2" /> Browse channels</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
          <form onSubmit={searchMessages} className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
            <Input value={q} onChange={(e) => { setQ(e.target.value); setFound(null); }} placeholder="Find a person, channel or message" className="pl-9 pr-9" data-testid="chat-search" />
            {q && <button type="button" onClick={() => { setQ(""); setFound(null); }} aria-label="Clear" className="absolute right-2 top-1/2 -translate-y-1/2 h-7 w-7 rounded flex items-center justify-center text-gray-400 hover:text-gray-700"><X className="h-4 w-4" /></button>}
          </form>
        </div>
        <div className="flex-1 overflow-y-auto overscroll-contain px-2 py-3" data-testid="chat-list">
          {!s.ready && <div className="text-sm text-gray-500 px-3 py-6">Loading…</div>}
          {s.ready && (
            <>
              {!q.trim() && <TasksEntry s={s} active={view === "tasks"} onOpen={() => setParams({ view: "tasks" })} />}
              {q.trim().length >= 2 && (
                <button type="button" onClick={searchMessages} className="w-full text-left px-3 py-2 mb-2 rounded-lg text-sm text-[#C2410C] font-medium hover:bg-orange-50" data-testid="chat-search-messages">
                  Search messages for “{q.trim()}”
                </button>
              )}
              {found && (
                <Section title={`Messages (${found.length})`} testid="chat-search-results">
                  {found.length === 0 && <p className="px-3 text-sm text-gray-500">Nothing found.</p>}
                  {found.map((h) => {
                    const c = s.convs.get(h.conversation_id);
                    return (
                      <button type="button" key={h.id} onClick={() => { setParams({ c: h.conversation_id, m: h.id, seq: String(h.seq) }); }}
                        className="w-full text-left px-3 py-2 rounded-lg hover:bg-gray-50">
                        <span className="block text-xs text-gray-500">{c ? (c.kind === "channel" ? `#${c.name}` : convTitle(c, s.people, s.me)) : ""} · {s.people.get(h.author_id)?.name || ""} · {shortWhen(h.created_at)}</span>
                        <span className="block text-sm text-gray-800 line-clamp-2">{h.text}</span>
                      </button>
                    );
                  })}
                </Section>
              )}
              <Section title="Channels" testid="chat-channels"
                action={<button type="button" onClick={() => setDialog("browse")} className="text-xs font-semibold text-[#C2410C] px-1 py-1" data-testid="chat-browse-link">Browse</button>}>
                {channels.map((c) => <ConvRow key={c.id} c={c} s={s} active={c.id === openId} onOpen={open} />)}
                {channels.length === 0 && <p className="px-3 text-sm text-gray-500">No channels{q ? " match" : " yet"}.</p>}
              </Section>
              <Section title="Direct messages" testid="chat-directs"
                action={<button type="button" onClick={() => setDialog("message")} aria-label="New message" className="h-7 w-7 rounded flex items-center justify-center text-gray-500 hover:bg-gray-100"><Plus className="h-4 w-4" /></button>}>
                {directs.map((c) => <ConvRow key={c.id} c={c} s={s} active={c.id === openId} onOpen={open} />)}
                {peopleHits.map((p) => (
                  <button type="button" key={p.id} onClick={() => messageSomeone(p.id)} className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-left hover:bg-gray-50" data-testid={`chat-person-${p.id}`}>
                    <Avatar person={p} online={s.online.has(p.id)} />
                    <span className="min-w-0"><span className="block text-sm font-medium text-gray-800 truncate">{p.name}</span><span className="block text-xs text-gray-500">Start a conversation</span></span>
                  </button>
                ))}
                {directs.length === 0 && peopleHits.length === 0 && <p className="px-3 text-sm text-gray-500">{q ? "No one matches." : "Message someone with New → New message."}</p>}
              </Section>
            </>
          )}
        </div>
      </aside>

      {/* the open conversation */}
      <section className={`${paneOpen ? "flex" : "hidden md:flex"} flex-1 min-w-0 flex-col min-h-0 bg-[#FCFCFD]`}>
        {view === "tasks" ? (
          <TasksPane s={s} version={version} actions={actions} highlight={taskHi} stamp={stamp} on={taskOn} onBack={close}
            onNew={(assignee) => setTaskDlg({ mode: "create", kind: "task", assignee })} />
        ) : !openId ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center px-8" data-testid="chat-empty">
            <span className="h-14 w-14 rounded-2xl bg-[#FFF1E6] text-[#F26B21] flex items-center justify-center mb-4"><MessageSquare className="h-7 w-7" /></span>
            <h2 className="text-base font-semibold text-gray-900">Pick a conversation</h2>
            <p className="text-sm text-gray-500 mt-1 max-w-xs">Message anyone in the company, talk in channels, give tasks and follow-ups, and start a Google Meet, Zoom or Teams call from any conversation.</p>
            <div className="flex gap-2 mt-4">
              <Button variant="outline" onClick={() => setDialog("channel")}><Hash className="h-4 w-4 mr-1.5" /> New channel</Button>
              <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setDialog("message")}><MessageSquare className="h-4 w-4 mr-1.5" /> New message</Button>
            </div>
          </div>
        ) : (
          <>
            <header className="h-14 shrink-0 flex items-center gap-2 px-2 sm:px-4 border-b border-gray-200 bg-white" data-testid="chat-header">
              <button type="button" onClick={close} aria-label="Back to conversations" className="md:hidden h-10 w-10 -ml-1 rounded-lg flex items-center justify-center text-gray-600 hover:bg-gray-100" data-testid="chat-back"><ArrowLeft className="h-5 w-5" /></button>
              {conv?.kind === "channel" || preview ? (
                <span className="h-9 w-9 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0">{conv?.private ? <Lock className="h-4 w-4" /> : <Hash className="h-4 w-4" />}</span>
              ) : person ? <Avatar person={person} online={s.online.has(person.id)} /> : null}
              <button type="button" onClick={() => conv && setDialog("details")} className="min-w-0 flex-1 text-left" data-testid="chat-title">
                <span className="block text-sm font-semibold text-gray-900 truncate">{conv ? convTitle(conv, s.people, s.me) : "Channel"}</span>
                <span className="block text-xs text-gray-500 truncate">
                  {conv?.kind === "channel" ? (conv.topic || `${(conv.members || []).length} members`) : person ? (s.online.has(person.id) ? "Online" : [person.designation, person.location].filter(Boolean).join(" · ") || "Away")
                    : conv ? `${(conv.members || []).length} people` : ""}
                </span>
              </button>
              {conv && (
                <>
                  <Button variant="outline" size="sm" onClick={() => setTaskDlg({ mode: "create", kind: "task", conv })} className="h-9 gap-1.5" aria-label="New task" data-testid="chat-new-task-here"><ListChecks className="h-4 w-4 text-[#F26B21]" /><span className="hidden sm:inline">Task</span></Button>
                  <Button variant="outline" size="sm" onClick={() => setDialog("meeting")} className="h-9 gap-1.5" data-testid="chat-start-meeting"><Video className="h-4 w-4 text-[#F26B21]" /><span className="hidden sm:inline">Meet</span></Button>
                  <button type="button" onClick={() => setDialog("details")} aria-label="Details" className="h-9 w-9 rounded-lg flex items-center justify-center text-gray-500 hover:bg-gray-100" data-testid="chat-details-btn"><Info className="h-4.5 w-4.5" style={{ width: 18, height: 18 }} /></button>
                </>
              )}
            </header>
            <MessageList s={s} conv={conv || { id: openId, kind: "channel", members: [] }} box={box} highlight={jumpTo} firstUnreadSeq={typeof firstUnread === "number" ? firstUnread : null}
              onLoadOlder={loadOlder} onAtBottom={readNow} onEdit={setEditing} onDelete={remove} onRetry={retry} onDropFailed={(m) => actions.dropFailed(m.conversation_id, m.id)}
              onTask={(m, kind) => setTaskDlg({ mode: "create", kind, conv, source: m })} renderTask={renderTask} />
            <div className="shrink-0 border-t border-gray-200 bg-white px-2 sm:px-4 pt-2 pb-[max(0.5rem,env(safe-area-inset-bottom))]">
              {preview ? (
                <div className="flex items-center justify-between gap-3 py-1">
                  <span className="text-sm text-gray-600">You're looking at a channel you haven't joined.</span>
                  <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => actions.join(openId).catch((e) => toast.error(apiError(e)))} data-testid="chat-join">Join</Button>
                </div>
              ) : editing ? (
                <div>
                  <div className="text-xs text-gray-500 mb-1 px-1">Editing your message · Esc to cancel</div>
                  <Composer key={`edit-${editing.id}`} s={s} conv={conv} initial={editing.text} initialMentions={editing.mentions || []} editing
                    onCancel={() => setEditing(null)} onSubmit={async (t, m) => { try { await actions.editMessage(editing, t, m); setEditing(null); } catch (e) { toast.error(apiError(e)); throw e; } }} />
                </div>
              ) : conv ? (
                <Composer key={openId} s={s} conv={conv} placeholder={conv.kind === "channel" ? `Message #${conv.name}` : `Message ${convTitle(conv, s.people, s.me)}`}
                  onSubmit={(t, m) => actions.send(openId, t, m)} />
              ) : null}
            </div>
          </>
        )}
      </section>

      <NewMessageDialog open={dialog === "message"} onOpenChange={(v) => setDialog(v ? "message" : "")} s={s} actions={actions} onOpened={open} />
      <NewChannelDialog open={dialog === "channel"} onOpenChange={(v) => setDialog(v ? "channel" : "")} s={s} actions={actions} onOpened={open} />
      <BrowseChannelsDialog open={dialog === "browse"} onOpenChange={(v) => setDialog(v ? "browse" : "")} actions={actions} onOpened={open} />
      <PrefsDialog open={dialog === "prefs"} onOpenChange={(v) => setDialog(v ? "prefs" : "")} s={s} actions={actions} />
      <TaskDialog open={!!taskDlg} onOpenChange={(v) => { if (!v) setTaskDlg(null); }} s={s} actions={actions} mode={taskDlg?.mode} kind={taskDlg?.kind || taskDlg?.task?.kind}
        task={taskDlg?.task} conv={taskDlg?.conv} source={taskDlg?.source} assignee={taskDlg?.assignee} onSaved={() => setStamp((x) => x + 1)} />
      {conv && <MeetingDialog open={dialog === "meeting"} onOpenChange={(v) => setDialog(v ? "meeting" : "")} s={s} conv={conv} actions={actions} />}
      {conv && <DetailsSheet open={dialog === "details"} onOpenChange={(v) => setDialog(v ? "details" : "")} s={s} conv={conv} actions={actions} onLeft={close} />}
    </div>
  );
}
