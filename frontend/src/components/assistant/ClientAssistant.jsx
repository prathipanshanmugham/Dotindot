// v4.7 The assistant in the client login: a button that is always there, a card on the overview until it was used once, and the window.
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import portalApi from "@/lib/portalApi";
import { DotindotMark } from "@/components/DotindotLogo";
import AssistantWindow, { Face } from "./AssistantWindow";
import { useAssistant } from "./useAssistant";
import { ArrowRight, X } from "lucide-react";

const browser = () => navigator.language || "";
const IO = {
  load: () => portalApi.get("/portal/assistant", { params: { browser: browser() } }).then((r) => r.data),
  language: (lang) => portalApi.put("/portal/assistant/language", { lang }, { params: { browser: browser() } }).then((r) => r.data),
  send: ({ text, key }) => portalApi.post("/portal/assistant/messages", { text, key }).then((r) => r.data),
  fresh: () => portalApi.post("/portal/assistant/new", {}, { params: { browser: browser() } }).then((r) => r.data),
  ticket: (body) => portalApi.post("/portal/assistant/ticket", body).then((r) => r.data),
};
const HIDDEN = "dot_assistant_card";
const wasHidden = () => { try { return localStorage.getItem(HIDDEN) === "hidden"; } catch { return false; } };

/** Open and closed live in the address (/portal#ask): the phone's back button closes the window, and the link can be sent to a client. */
export function useClientAssistant() {
  const a = useAssistant(IO);
  const { hash } = useLocation();
  const navigate = useNavigate();
  const open = hash === "#ask" && a.s?.enabled !== false;
  const pushed = useRef(false);
  const [unseen, setUnseen] = useState(false);
  const count = a.s?.messages?.length || 0;
  const was = useRef(null);
  useEffect(() => {
    if (was.current != null && count > was.current && !open && a.s?.messages[count - 1]?.role === "assistant") setUnseen(true);      // the answer came after the window was closed
    if (a.s) was.current = count;
  }, [count, open, a.s]);
  useEffect(() => { if (open) setUnseen(false); }, [open]);
  const show = useCallback(() => { pushed.current = true; navigate({ hash: "ask" }); }, [navigate]);
  const hide = useCallback(() => {
    if (pushed.current) { pushed.current = false; navigate(-1); } else navigate({ hash: "" }, { replace: true });
  }, [navigate]);
  return { a, open, show, hide, unseen };
}

// What the phone's keyboard leaves free. Without it the keyboard covers the question box, or pushes the header off the screen.
const useFree = (on) => {
  const [box, setBox] = useState(null);
  useEffect(() => {
    const v = window.visualViewport;
    if (!on || !v) { setBox(null); return undefined; }
    const fit = () => setBox({ top: v.offsetTop, height: v.height });
    fit();
    v.addEventListener("resize", fit); v.addEventListener("scroll", fit);
    return () => { v.removeEventListener("resize", fit); v.removeEventListener("scroll", fit); };
  }, [on]);
  return box;
};
const usePhone = () => {
  const q = "(max-width: 639px)";
  const [phone, setPhone] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const m = window.matchMedia(q), f = () => setPhone(m.matches);
    m.addEventListener("change", f);
    return () => m.removeEventListener("change", f);
  }, []);
  return phone;
};

export function AssistantCard({ helper }) {
  const { a: { s, speakIn }, show } = helper;
  const [hidden, setHidden] = useState(wasHidden);
  if (!s?.enabled || hidden || s.messages.length) return null;
  const w = s.words;
  const pick = async (code) => { show(); try { await speakIn(code); } catch { /* the window opens anyway, in the language it had */ } };
  const away = () => { setHidden(true); try { localStorage.setItem(HIDDEN, "hidden"); } catch { /* private window: it comes back next time */ } };
  return (
    <section className="relative rounded-2xl border border-orange-200 bg-[#FFF7ED] p-4 sm:p-5" data-testid="assistant-card">
      <button type="button" onClick={show} className="flex w-full items-center gap-3 pe-9 text-start group" lang={s.lang} dir={s.dir} data-testid="assistant-card-open">
        <Face size={40} />
        <span className="min-w-0 flex-1">
          <span className={`flex items-center gap-1.5 font-bold text-gray-900 ${s.lang === "en" ? "" : "leading-7"}`}>{w.ask}<ArrowRight className="h-4 w-4 text-[#F26B21] rtl:rotate-180 motion-safe:transition-transform group-hover:translate-x-0.5" /></span>
          <span className={`block text-sm text-gray-600 ${s.lang === "en" ? "" : "leading-6"}`}>{w.about}</span>
        </span>
      </button>
      <button type="button" onClick={away} aria-label={w.close} className="absolute top-2 right-2 h-8 w-8 rounded-lg flex items-center justify-center text-gray-400 hover:text-gray-700" data-testid="assistant-card-hide"><X className="h-4 w-4" /></button>
      <div className="mt-3 -mx-4 px-4 sm:mx-0 sm:px-0 flex gap-2 overflow-x-auto overscroll-x-contain sm:flex-wrap [scrollbar-width:none] [&::-webkit-scrollbar]:hidden" data-testid="assistant-card-languages">
        {s.languages.filter((l) => l.code !== "en").map((l) => (
          <button key={l.code} type="button" lang={l.code} title={l.name} onClick={() => pick(l.code)} data-testid={`assistant-card-${l.code}`}
            className="shrink-0 rounded-full border border-orange-200 bg-white px-3.5 py-1 text-sm font-medium leading-7 text-gray-800 hover:border-[#F26B21] hover:text-[#C2410C]">{l.native}</button>
        ))}
      </div>
    </section>
  );
}

export default function ClientAssistant({ helper, onPage }) {
  const { a, open, show, hide, unseen } = helper;
  const phone = usePhone();
  const free = useFree(open && phone);
  const button = useRef(null), wasOpen = useRef(false);
  useEffect(() => {
    if (!open || !phone) return undefined;
    const had = document.body.style.overflow;
    document.body.style.overflow = "hidden";                                  // the page behind stays where it is
    return () => { document.body.style.overflow = had; };
  }, [open, phone]);
  useEffect(() => {
    if (wasOpen.current && !open) button.current?.focus({ preventScroll: true });
    wasOpen.current = open;
  }, [open]);
  if (!a.s?.enabled) return null;
  const w = a.s.words;
  return (
    <>
      {!open && (
        <button ref={button} type="button" onClick={show} lang={a.s.lang} dir={a.s.dir} data-testid="assistant-button"
          className="fixed z-40 right-4 sm:right-6 bottom-[calc(1rem+env(safe-area-inset-bottom))] sm:bottom-6 inline-flex items-center gap-2 rounded-full bg-[#F26B21] hover:bg-[#E05A10] py-3 ps-4 pe-5 text-[15px] font-semibold leading-6 text-white shadow-lg shadow-orange-900/20 max-w-[calc(100vw-2rem)]">
          <DotindotMark light size={18} title="" /><span className="truncate">{w.ask}</span>
          {unseen && <span data-slot="dot" className="absolute -top-0.5 right-1 h-3.5 w-3.5 rounded-full bg-emerald-500 ring-2 ring-white" data-testid="assistant-unseen" />}
        </button>
      )}
      {open && (
        <div role="dialog" aria-modal={phone} aria-label={w.ask} data-testid="assistant-panel" onKeyDown={(e) => { if (e.key === "Escape" && !e.defaultPrevented) hide(); }}
          style={phone ? { top: free?.top ?? 0, height: free ? free.height : "100dvh", maxHeight: "none", overflow: "hidden" } : undefined}
          className="fixed z-50 inset-x-0 bg-white pt-[env(safe-area-inset-top)] sm:pt-0 sm:inset-x-auto sm:right-6 sm:bottom-6 sm:w-[420px] sm:h-[min(680px,calc(100dvh-6rem))] sm:rounded-2xl sm:border sm:border-gray-200 sm:shadow-2xl sm:shadow-gray-900/15 sm:overflow-hidden">
          <AssistantWindow a={a} onClose={hide} onPage={(page, ticket) => { if (phone || ticket) hide(); onPage(page, ticket); }} />
        </div>
      )}
    </>
  );
}
