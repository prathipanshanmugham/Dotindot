// Team chat unread count, shared by the top-bar button and the phone tab bar: one poll every 30 s for the whole app
// (the chat screen pushes its own exact count in between, so badges change the moment you read or receive a message).
import { useEffect, useState } from "react";
import api from "@/lib/api";

let state = { unread: 0, mentions: 0 };
const subs = new Set();
let timer = null;
let inFlight = false;

const emit = () => subs.forEach((f) => f(state));

export const setChatUnread = (next) => {
  if (next.unread === state.unread && next.mentions === state.mentions) return;
  state = { unread: next.unread || 0, mentions: next.mentions || 0 };
  emit();
};

const poll = async () => {
  if (inFlight || document.hidden) return;
  inFlight = true;
  try {
    const { data } = await api.get("/team-chat/unread");
    setChatUnread(data);
  } catch {
    // no permission or offline — keep the last count
  } finally {
    inFlight = false;
  }
};

const onVisible = () => { if (!document.hidden) poll(); };

export function useChatUnread(enabled = true) {
  const [s, setS] = useState(state);
  useEffect(() => {
    if (!enabled) return undefined;
    subs.add(setS);
    if (subs.size === 1) {
      poll();
      timer = setInterval(poll, 30000);
      document.addEventListener("visibilitychange", onVisible);
    }
    return () => {
      subs.delete(setS);
      if (!subs.size) {
        clearInterval(timer);
        timer = null;
        document.removeEventListener("visibilitychange", onVisible);
      }
    };
  }, [enabled]);
  return s;
}
