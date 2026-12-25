// v4.7 The assistant's conversation, whoever it is with: `io` knows the addresses (a client's own login, or the team trying it as a client).
import { useCallback, useEffect, useRef, useState } from "react";
import { apiError } from "@/lib/api";

const newKey = () => window.crypto?.randomUUID?.() || `${Date.now()}-${Math.round(Math.random() * 1e9)}`;

export function useAssistant(io) {
  const [s, setS] = useState(null);                  // {enabled, name, ai, choice, lang, dir, words, languages, suggestions, messages, chips}
  const [error, setError] = useState("");
  const [waiting, setWaiting] = useState(false);
  const now = useRef(null);                          // the newest state, for answers that arrive later
  now.current = s;
  const live = useRef(io);                           // another client was picked meanwhile: the old one's answer is no longer wanted
  live.current = io;

  const take = useCallback((mine, data, keep) => {
    if (live.current !== mine) return;
    setS((old) => ({ ...old, ...data, messages: data.messages || (keep ? old?.messages : null) || [], chips: data.chips || [] }));
    setError("");
  }, []);
  const load = useCallback(() => io.load().then((d) => take(io, d)).catch((e) => { if (live.current === io) setError(apiError(e)); }), [io, take]);
  useEffect(() => { setS(null); setError(""); setWaiting(false); load(); }, [load]);

  /** Send a question; `again` is one that didn't get through. Resolves with the answer, or nothing when it failed. */
  const send = useCallback(async (text, again) => {
    const mine = io, key = again?.key || newKey();
    const before = (now.current?.messages || []).filter((m) => m.key !== key);
    setS((x) => ({ ...x, chips: [], messages: [...x.messages.filter((m) => m.key !== key), { id: key, key, role: "user", text, dir: "auto" }] }));
    setWaiting(true);
    try {
      const d = await mine.send({ text, key, lang: now.current?.choice, before: before.filter((m) => !m.failed) });
      if (live.current !== mine) return undefined;
      setS((x) => ({ ...x, lang: d.lang, dir: d.dir, words: d.words, chips: d.chips || [],
        messages: [...x.messages.map((m) => (m.key === key ? { ...d.question, key } : m)), { ...d.answer, mode: d.mode }] }));
      return d.answer;
    } catch (e) {
      if (live.current !== mine) return undefined;
      const status = e?.response?.status;
      setS((x) => x && ({ ...x, messages: x.messages.map((m) => (m.key === key ? { ...m, failed: status && status < 500 ? apiError(e) : "lost" } : m)) }));
      return undefined;
    } finally { if (live.current === mine) setWaiting(false); }
  }, [io]);

  const speakIn = useCallback(async (lang) => { const mine = io; take(mine, await mine.language(lang), true); }, [io, take]);
  const startOver = useCallback(async () => { const mine = io; take(mine, await mine.fresh(now.current?.choice)); }, [io, take]);

  /** The question as a support ticket. Its number then stands under the answer it was sent from. */
  const toTeam = useCallback(async ({ subject, body, from }) => {
    const d = await io.ticket({ subject, body, message_id: from?.id });
    setS((x) => ({ ...x, chips: [], messages: [...x.messages.map((m) => (from && m.id === from.id ? { ...m, ticket: { id: d.id, number: d.number } } : m)),
      { id: d.id, role: "assistant", text: d.message, lang: x.lang, dir: x.dir, open: "support", sent: d.id }] }));
    return d;
  }, [io]);

  return { s, error, waiting, load, send, speakIn, startOver, toTeam, canSend: !!io.ticket };
}
