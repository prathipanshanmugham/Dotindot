// Team chat state: people, conversations, messages and your tasks & follow-ups, kept fresh by long-polling
// /team-chat/updates. Everything is merged by id (a newer `rev` wins), so a reply that repeats something does no harm.
import { useCallback, useEffect, useReducer, useRef } from "react";
import api, { apiError } from "@/lib/api";
import { setChatUnread } from "@/lib/chatUnread";

const sortBySeq = (a, b) => (a.seq || Infinity) - (b.seq || Infinity);

export function useTeamChat(openId) {
  const store = useRef({ ready: false, error: "", me: null, canAdmin: false, canTeam: false, people: new Map(), online: new Set(), convs: new Map(),
    msgs: new Map(), tasks: new Map(), cursor: 0, prefs: {} });
  const [version, bump] = useReducer((x) => x + 1, 0);
  const openRef = useRef(openId);
  openRef.current = openId;

  const pushUnread = useCallback(() => {
    let unread = 0, mentions = 0;
    store.current.convs.forEach((c) => { if (c.member && !c.muted) { unread += c.unread || 0; mentions += c.mentions || 0; } });
    setChatUnread({ unread, mentions });
  }, []);

  const upsertMsgs = useCallback((cid, rows, { replace = false } = {}) => {
    const s = store.current;
    const box = s.msgs.get(cid) || { list: [], moreBefore: true, loaded: false };
    const byId = new Map(replace ? [] : box.list.map((m) => [m.id, m]));
    rows.forEach((m) => {
      const had = byId.get(m.id);
      if (!had || (had.rev || 0) <= (m.rev || 0)) byId.set(m.id, m);
    });
    // a server copy of a message we sent replaces its "sending…" twin
    const ids = new Set(rows.map((m) => m.id));
    box.list.filter((m) => m.pending && rows.some((r) => r.author_id === m.author_id && r.text === m.text && !ids.has(m.id))).forEach((m) => byId.delete(m.id));
    s.msgs.set(cid, { ...box, list: [...byId.values()].sort(sortBySeq) });
  }, []);

  const putTasks = useCallback((rows) => {
    const s = store.current;
    (rows || []).forEach((t) => {
      const had = s.tasks.get(t.id);
      if (had && (had.rev || 0) > (t.rev || 0)) return;
      if (t.gone || t.deleted) s.tasks.delete(t.id); else s.tasks.set(t.id, t);
    });
  }, []);

  const merge = useCallback((data) => {
    const s = store.current;
    putTasks(data.tasks);
    (data.conversations || []).forEach((c) => {
      if (c.member === false) { s.convs.delete(c.id); s.msgs.delete(c.id); return; }
      s.convs.set(c.id, { ...(s.convs.get(c.id) || {}), ...c });
    });
    const touched = new Map();
    (data.messages || []).forEach((m) => {
      if (!s.msgs.get(m.conversation_id)?.loaded) return;   // opened later → loaded then
      if (!touched.has(m.conversation_id)) touched.set(m.conversation_id, []);
      touched.get(m.conversation_id).push(m);
    });
    touched.forEach((rows, cid) => upsertMsgs(cid, rows));
    if (data.online) s.online = new Set(data.online);
    if (typeof data.cursor === "number") s.cursor = Math.max(s.cursor, data.cursor);
    pushUnread();
    bump();
  }, [upsertMsgs, pushUnread, putTasks]);

  // bootstrap, then long-poll until the screen closes
  useEffect(() => {
    let stop = false, round = 0, backoff = 2000;
    const run = async () => {
      try {
        const { data } = await api.get("/team-chat/bootstrap");
        const s = store.current;
        Object.assign(s, { ready: true, error: "", me: data.me, canAdmin: data.can_admin, canTeam: !!data.can_team, cursor: data.cursor, prefs: data.prefs,
          tasks: new Map((data.tasks || []).map((t) => [t.id, t])),
          people: new Map(data.people.map((p) => [p.id, p])), online: new Set(data.people.filter((p) => p.online).map((p) => p.id)),
          convs: new Map(data.conversations.map((c) => [c.id, c])) });
        pushUnread();
        bump();
      } catch (e) {
        store.current.error = apiError(e);
        bump();
        return;
      }
      while (!stop) {
        try {
          round += 1;
          const heal = round % 12 === 0;   // now and then look further back, in case anything slipped past
          const { data } = await api.get("/team-chat/updates", {
            params: { after: heal ? Math.max(0, store.current.cursor - 200) : store.current.cursor, wait: heal ? 0 : 20, open: openRef.current || undefined,
              away: document.hidden ? 1 : undefined },
            timeout: 40000,
          });
          if (stop) break;
          if (data.reset) {
            store.current.msgs = new Map();
            store.current.cursor = data.cursor;
          }
          merge(data);
          backoff = 2000;
        } catch (e) {
          if (stop) break;
          const code = e?.response?.status;
          if (code === 401 || code === 403) break;
          await new Promise((r) => setTimeout(r, backoff));
          backoff = Math.min(backoff * 2, 20000);
        }
      }
    };
    run();
    return () => { stop = true; };
  }, [merge, pushUnread]);

  const loadMessages = useCallback(async (cid, { before, around } = {}) => {
    const { data } = await api.get(`/team-chat/conversations/${cid}/messages`, { params: { before, around, limit: 50 } });
    const s = store.current;
    const box = s.msgs.get(cid) || { list: [], moreBefore: true, loaded: false };
    s.msgs.set(cid, { ...box, loaded: true, moreBefore: before || !box.loaded || around ? data.more_before : box.moreBefore });
    upsertMsgs(cid, data.messages, { replace: !!around });
    bump();
    return data;
  }, [upsertMsgs]);

  const markRead = useCallback(async (cid, seq) => {
    const c = store.current.convs.get(cid);
    if (!c || !c.member || !seq || seq <= (c.read_seq || 0)) return;
    store.current.convs.set(cid, { ...c, read_seq: seq, unread: 0, mentions: 0 });
    pushUnread();
    bump();
    try { await api.post(`/team-chat/conversations/${cid}/read`, { seq }); } catch { /* the next update corrects it */ }
  }, [pushUnread]);

  const send = useCallback(async (cid, text, mentions) => {
    const s = store.current;
    const temp = { id: `tmp-${Date.now()}-${Math.random()}`, conversation_id: cid, author_id: s.me, kind: "text", text, mentions, created_at: new Date().toISOString(), pending: true, seq: Infinity, rev: 0 };
    const box = s.msgs.get(cid) || { list: [], moreBefore: false, loaded: true };
    s.msgs.set(cid, { ...box, list: [...box.list, temp] });
    bump();
    try {
      const { data } = await api.post(`/team-chat/conversations/${cid}/messages`, { text, mentions });
      const b = s.msgs.get(cid);
      s.msgs.set(cid, { ...b, list: b.list.filter((m) => m.id !== temp.id) });
      upsertMsgs(cid, [data]);
      const c = s.convs.get(cid);
      if (c) s.convs.set(cid, { ...c, last_seq: data.seq, last_at: data.created_at, last_author: s.me, last_text: text.slice(0, 140), read_seq: data.seq, hidden: false });
      bump();
      return data;
    } catch (e) {
      const b = s.msgs.get(cid);
      s.msgs.set(cid, { ...b, list: b.list.map((m) => (m.id === temp.id ? { ...m, failed: apiError(e) } : m)) });
      bump();
      throw e;
    }
  }, [upsertMsgs]);

  const dropFailed = useCallback((cid, id) => {
    const b = store.current.msgs.get(cid);
    if (b) { store.current.msgs.set(cid, { ...b, list: b.list.filter((m) => m.id !== id) }); bump(); }
  }, []);

  const editMessage = useCallback(async (m, text, mentions) => {
    const { data } = await api.put(`/team-chat/messages/${m.id}`, { text, mentions });
    upsertMsgs(m.conversation_id, [data]);
    bump();
  }, [upsertMsgs]);

  const deleteMessage = useCallback(async (m) => {
    await api.delete(`/team-chat/messages/${m.id}`);
    upsertMsgs(m.conversation_id, [{ ...m, text: "", deleted: true, rev: (m.rev || 0) + 0.5 }]);
    bump();
  }, [upsertMsgs]);

  const putConv = useCallback((c) => {
    if (c && c.id) { store.current.convs.set(c.id, { ...(store.current.convs.get(c.id) || {}), ...c }); pushUnread(); bump(); }
    return c;
  }, [pushUnread]);

  // tasks & follow-ups: the answer goes straight into the store (and the card into its conversation)
  const createTask = useCallback(async (body) => {
    const { data } = await api.post("/team-chat/tasks", body);
    putTasks([data.task]);
    if (data.message && store.current.msgs.get(data.message.conversation_id)?.loaded) upsertMsgs(data.message.conversation_id, [data.message]);
    bump();
    return data.task;
  }, [putTasks, upsertMsgs]);
  const updateTask = useCallback(async (id, patch) => {
    const s = store.current;
    const had = s.tasks.get(id);
    if (had && patch.status) { s.tasks.set(id, { ...had, status: patch.status, done_at: patch.status === "done" ? new Date().toISOString() : null }); bump(); }
    try {
      const { data } = await api.put(`/team-chat/tasks/${id}`, patch);
      if (data.assignee_id === s.me || data.created_by === s.me) putTasks([data]); else s.tasks.delete(id);
      bump();
      return data;
    } catch (e) {
      if (had) { s.tasks.set(id, had); bump(); }
      throw e;
    }
  }, [putTasks]);
  const deleteTask = useCallback(async (id) => {
    await api.delete(`/team-chat/tasks/${id}`);
    const s = store.current;
    const had = s.tasks.get(id);
    s.tasks.delete(id);
    const box = had?.card_message_id ? s.msgs.get(had.conversation_id) : null;
    const card = box?.list?.find((m) => m.id === had.card_message_id);
    if (card) upsertMsgs(had.conversation_id, [{ ...card, task: { ...card.task, deleted: true }, rev: (card.rev || 0) + 0.5 }]);
    bump();
  }, [upsertMsgs]);
  const listTasks = useCallback(async (who, status = "open") => (await api.get("/team-chat/tasks", { params: { who, status } })).data, []);
  const teamTasks = useCallback(async (branch) => (await api.get("/team-chat/tasks/team", { params: { branch: branch || undefined } })).data, []);

  const actions = {
    loadMessages, markRead, send, dropFailed, editMessage, deleteMessage, createTask, updateTask, deleteTask, listTasks, teamTasks,
    createDirect: async (ids) => putConv((await api.post("/team-chat/conversations", { kind: "direct", member_ids: ids })).data),
    createChannel: async (body) => putConv((await api.post("/team-chat/conversations", { kind: "channel", ...body })).data),
    join: async (cid) => putConv((await api.post(`/team-chat/conversations/${cid}/join`)).data),
    leave: async (cid) => { await api.post(`/team-chat/conversations/${cid}/leave`); store.current.convs.delete(cid); pushUnread(); bump(); },
    mute: async (cid, muted) => putConv((await api.post(`/team-chat/conversations/${cid}/mute`, { muted })).data),
    update: async (cid, patch) => putConv((await api.put(`/team-chat/conversations/${cid}`, patch)).data),
    members: async (cid, add = [], remove = []) => putConv((await api.post(`/team-chat/conversations/${cid}/members`, { add, remove })).data),
    meeting: async (cid, body) => { const { data } = await api.post(`/team-chat/conversations/${cid}/meeting`, body); upsertMsgs(cid, [data]); bump(); return data; },
    savePrefs: async (patch) => { const { data } = await api.put("/team-chat/prefs", patch); store.current.prefs = data; bump(); return data; },
    search: async (q) => (await api.get("/team-chat/search", { params: { q } })).data,
    browse: async () => (await api.get("/team-chat/channels")).data,
  };

  return { s: store.current, version, actions };
}
