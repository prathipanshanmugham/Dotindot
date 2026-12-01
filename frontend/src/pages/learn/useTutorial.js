import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { LESSONS, LEVELS, canSee, myCheck, myLessons, MIN_CHECK } from "@/pages/learn/lessons";

// One copy of the signed-in person's progress, shared by every Learn screen (so moving between lessons doesn't flash).
let cache = null;
let cacheUser = null;
const listeners = new Set();
const publish = (p) => { cache = p; listeners.forEach((fn) => fn(p)); };

export const EMPTY = { done: {}, checks: {} };

// "Include lessons for other roles" — a per-browser choice, so someone can read ahead for a role they're growing into.
const ALL_KEY = "dot_learn_all";
let allRoles = (() => { try { return localStorage.getItem(ALL_KEY) === "1"; } catch { return false; } })();
const allListeners = new Set();
const setAll = (v) => {
  allRoles = !!v;
  try { localStorage.setItem(ALL_KEY, allRoles ? "1" : "0"); } catch { /* private mode */ }
  allListeners.forEach((fn) => fn(allRoles));
};

/** The person's lessons (filtered by what they can open), their progress, and actions to change it. */
export default function useTutorial() {
  const { user, hasPerm, views } = useAuth();
  const [progress, setProgress] = useState(cacheUser === user?.id ? cache : null);
  const [error, setError] = useState("");
  const [all, setAllState] = useState(allRoles);

  useEffect(() => {
    const fn = (p) => setProgress(p);
    const fa = (v) => setAllState(v);
    listeners.add(fn);
    allListeners.add(fa);
    return () => { listeners.delete(fn); allListeners.delete(fa); };
  }, []);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/tutorial/progress");
      cacheUser = user?.id;
      publish(data);
      setError("");
    } catch (e) {
      setError(apiError(e));
    }
  }, [user?.id]);

  useEffect(() => {
    if (user?.id && (cacheUser !== user.id || !cache)) load();
  }, [user?.id, load]);

  const mine = useMemo(() => myLessons({ user, hasPerm, views }), [user, hasPerm, views]);
  const lessons = all ? LESSONS : mine;
  const canOpen = useCallback((lesson) => canSee(lesson, { user, hasPerm, views }), [user, hasPerm, views]);

  const levels = useMemo(() => {
    const done = progress?.done || {};
    return LEVELS.map((lv) => {
      const items = lessons.filter((l) => l.level === lv.key);
      const check = myCheck(lv.key, lessons);
      return {
        ...lv, lessons: items,
        done: items.filter((l) => done[l.id]).length,
        minutes: items.reduce((a, l) => a + l.minutes, 0),
        check: check.length >= MIN_CHECK ? check : [],
        result: progress?.checks?.[lv.key] || null,
      };
    }).filter((lv) => lv.lessons.length);
  }, [lessons, progress]);

  const doneCount = lessons.filter((l) => progress?.done?.[l.id]).length;
  const next = lessons.find((l) => !progress?.done?.[l.id]) || null;

  const mark = useCallback(async (lessonId, done = true) => {
    const before = cache || EMPTY;
    const optimistic = { ...before, done: { ...before.done } };
    if (done) optimistic.done[lessonId] = optimistic.done[lessonId] || new Date().toISOString();
    else delete optimistic.done[lessonId];
    publish(optimistic);
    try {
      const { data } = await api.put(`/tutorial/progress/${lessonId}`, { done });
      publish(data);
      return true;
    } catch (e) {
      publish(before);
      toast.error(apiError(e));
      return false;
    }
  }, []);

  const saveCheck = useCallback(async (level, score, total) => {
    try {
      const { data } = await api.put(`/tutorial/checks/${level}`, { score, total });
      const { result, ...rest } = data;
      publish(rest);
      return result;
    } catch (e) {
      toast.error(apiError(e));
      return null;
    }
  }, []);

  const startOver = useCallback(async () => {
    try {
      const { data } = await api.delete("/tutorial/progress");
      publish(data);
      return true;
    } catch (e) {
      toast.error(apiError(e));
      return false;
    }
  }, []);

  return { progress, error, reload: load, lessons, mine, levels, doneCount, next, mark, saveCheck, startOver, canOpen, allRoles: all, setAllRoles: setAll };
}

/** Renders text with **bold** segments (the exact labels you'll see on screen). */
export const Rich = ({ text }) => {
  const parts = String(text || "").split(/\*\*(.+?)\*\*/g);
  return parts.map((p, i) => (i % 2 ? <strong key={i} className="font-semibold text-gray-900">{p}</strong> : p));
};

/** A stable shuffle per question, so the right answer isn't always in the same place. */
export const shuffled = (q) => {
  let h = 2166136261;
  for (const ch of `${q.id}|${q.q}`) h = Math.imul(h ^ ch.charCodeAt(0), 16777619) >>> 0;
  const rand = () => {   // mulberry32
    h = (h + 0x6D2B79F5) >>> 0;
    let t = h;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const rows = q.options.map((text, i) => ({ text, i })).filter((o) => o.i !== q.answer);
  for (let k = rows.length - 1; k > 0; k -= 1) {
    const j = Math.floor(rand() * (k + 1));
    [rows[k], rows[j]] = [rows[j], rows[k]];
  }
  // the right answer takes turns across positions, so no position (and no "always pick the first") is a safe guess
  const n = Number(String(q.id).replace(/\D/g, "")) || 0;
  rows.splice([2, 0, 3, 1][n % 4] % q.options.length, 0, { text: q.options[q.answer], i: q.answer });
  return rows;
};

export const LoadError = ({ error, retry }) => (
  <div className="max-w-md mx-auto py-16 px-4 text-center" data-testid="learn-error">
    <div className="text-lg font-semibold text-gray-900">Couldn't load this</div>
    <p className="text-sm text-gray-500 mt-1">{error}</p>
    <Button variant="outline" className="mt-4" onClick={retry}>Try again</Button>
  </div>
);
