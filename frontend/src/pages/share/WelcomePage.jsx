// /welcome/<token>: a new client fills in their details, in English or Tamil, without signing in (backend: routes_welcome.py).
import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import axios from "axios";
import { apiError } from "@/lib/api";
import { API_ROOT } from "@/lib/base";
import { CouldntLoad, Spinner } from "@/components/kit";
import PublicPage, { speak, usePublicLang } from "@/components/public/PublicPage";
import { WORDS } from "@/components/welcome/words";
import { Accounts, Billing, Brand, Business, People, Questions } from "@/components/welcome/Parts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ArrowLeft, ArrowRight, Check, CheckCircle2, Lock, MessageSquareText, Pencil } from "lucide-react";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const PAGE = 6;                      // questions on one screen
const MINUTES = { business: 1, people: 1, billing: 2, brand: 2, accounts: 3 };
const Card = ({ children, ...rest }) => <div className="rounded-2xl bg-white border border-gray-200 shadow-sm p-5 sm:p-7" {...rest}>{children}</div>;

/** What they typed but haven't saved yet stays on this phone (without passwords): a form is easily lost when they look something up in another app. */
const draft = (token) => {
  const key = `dot_welcome_${token.slice(-10)}`;
  const read = () => { try { return JSON.parse(localStorage.getItem(key) || "{}"); } catch { return {}; } };
  return {
    read, keep: (part, v) => { const safe = part === "accounts" ? Object.fromEntries(Object.entries(v).map(([k, a]) => [k, { ...a, password: "" }])) : v; try { localStorage.setItem(key, JSON.stringify({ ...read(), [part]: safe })); } catch { /* no room, or private mode */ } },
    drop: (part) => { try { const all = read(); delete all[part]; if (Object.keys(all).length) localStorage.setItem(key, JSON.stringify(all)); else localStorage.removeItem(key); } catch { /* nothing to drop */ } },
  };
};
const teamIsLooking = () => { try { return !!localStorage.getItem("dot_token"); } catch { return false; } };

export default function WelcomePage() {
  const { token } = useParams();
  const link = `${API_ROOT}/share/welcome/${token}`;
  const [lang, setLang, suggest] = usePublicLang();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [step, setStep] = useState("intro");          // intro | a part | last | done
  const [page, setPage] = useState(0);                // of the questions
  const [v, setV] = useState({});
  const [bad, setBad] = useState({});
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  const [name, setName] = useState("");
  const top = useRef(null);
  const keep = useRef(draft(token));
  const t = speak(WORDS, lang);

  const load = useCallback(() => {
    setErr(null);
    return axios.get(link).then(({ data }) => {
      setD(data);
      if (data.status === "closed") return;
      suggest(data.lang);
      const saved = data.answers, mine = keep.current.read(), first = {};
      for (const p of data.parts) first[p] = mine[p] || (p === "people" ? { main: saved.people?.main || data.start.people?.main || {}, second: saved.people?.second || {} } : saved[p] && Object.keys(saved[p]).length ? saved[p] : data.start[p] || {});
      if (mine.accounts) for (const [k, a] of Object.entries(first.accounts || {})) a.saved = !!saved.accounts?.[k]?.saved;
      setV(first);
      setName(saved.people?.main?.name || "");
      setStep(data.status === "done" ? "done" : "intro");
      if (!teamIsLooking()) axios.post(`${link}/open`).catch(() => {});
    }).catch((e) => setErr({ gone: [404, 410].includes(e.response?.status), text: apiError(e) }));
  }, [link]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load]);
  useEffect(() => { top.current?.scrollIntoView?.({ block: "start" }); }, [step, page]);

  if (err && !d) return err.gone ? <PublicPage lang={lang} onLang={setLang} testid="welcome-gone"><Card><p className="text-center text-gray-700">{t("gone")}</p></Card></PublicPage> : <CouldntLoad error={err.text} onRetry={load} className="min-h-screen" />;
  if (!d) return <Spinner className="min-h-screen" />;
  if (d.status === "closed") return <PublicPage lang={lang} onLang={setLang} company={d.company} testid="welcome-closed"><Card><p className="text-center text-gray-700">{t("closed")}</p></Card></PublicPage>;

  const parts = d.parts, at = parts.indexOf(step), pages = Math.max(1, Math.ceil(d.questions.length / PAGE));
  const minutes = Math.max(2, Math.round(parts.reduce((n, p) => n + (MINUTES[p] || 0), 0) + (parts.includes("questions") ? d.questions.length * 0.6 : 0)));
  const go = (s, p = 0) => { setBad({}); setTrouble(""); setPage(p); setStep(s); };
  const change = (part) => (x) => { setV((o) => ({ ...o, [part]: x })); keep.current.keep(part, x); if (Object.keys(bad).length) setBad({}); };
  const goOn = () => go(parts.find((p) => !d.done_parts.includes(p)) || "last");
  const save = async (e) => {
    e.preventDefault();
    const more = step === "questions" && page < pages - 1;
    setBusy(true); setTrouble(""); setBad({});
    try {
      const { data } = await axios.put(`${link}/${step}`, { values: v[step], more });
      setD((o) => ({ ...o, ...data }));
      if (step === "accounts") setV((o) => ({ ...o, accounts: data.answers.accounts }));
      if (step === "people" && !name) setName(data.answers.people?.main?.name || "");
      if (more) go("questions", page + 1);
      else { keep.current.drop(step); go(parts[at + 1] || "last"); }
    } catch (er) {
      const problems = er.response?.data?.problems;
      if (problems) { setBad(problems); setTrouble(t("check")); setTimeout(() => { const el = document.querySelector("[data-problem='1']"); el?.scrollIntoView({ block: "center", behavior: "smooth" }); el?.querySelector("input,textarea,select")?.focus({ preventScroll: true }); }, 50); }
      else if (er.response?.status === 410) load();
      else setTrouble(t("trouble"));
    } finally { setBusy(false); }
  };
  const send = async (e) => {
    e.preventDefault();
    setBusy(true); setTrouble("");
    try { await axios.post(`${link}/done`, { name, website_url_hp: e.target.elements.website_url_hp?.value || "" }); setD((o) => ({ ...o, status: "done" })); go("done"); } catch { setTrouble(t("trouble")); } finally { setBusy(false); }
  };
  const back = () => (step === "questions" && page > 0 ? go("questions", page - 1) : step === "last" ? go(parts[parts.length - 1], parts[parts.length - 1] === "questions" ? pages - 1 : 0) : go(at > 0 ? parts[at - 1] : "intro"));

  /** One line about a part, for the lists on the first and last page. */
  const about = (p) => {
    const a = d.answers[p] || {};
    if (p === "business") return [a.name, a.city].filter(Boolean).join(", ");
    if (p === "people") return [a.main?.name, a.main?.phone].filter(Boolean).join(", ");
    if (p === "billing") return a.gstin || a.legal_name || a.address || "";
    if (p === "brand") return [a.colours, d.files.length ? t(d.files.length === 1 ? "files_1" : "files_n", { n: d.files.length }) : ""].filter(Boolean).join(", ");
    if (p === "accounts") { const n = Object.values(a).filter((x) => x.have === "yes").length; return n ? t(n === 1 ? "logins_1" : "logins_n", { n }) : ""; }
    return Object.keys(a).length ? `${Object.keys(a).length} / ${d.questions.length}` : "";
  };
  /** Whether there is anything of theirs: a state that was filled in for them doesn't count. */
  const wrote = (p) => !!about(p) || Object.entries(d.answers[p] || {}).some(([k, x]) => k !== "state_code" && (x && typeof x === "object" ? !!(x.have || x.name || x.phone || x.email) : !!x));
  const List = ({ edit }) => (
    <ul className="rounded-xl border border-gray-200 divide-y divide-gray-100 overflow-hidden" data-testid="welcome-parts">
      {parts.map((p, i) => {
        const ok = d.done_parts.includes(p);
        return (
          <li key={p}><button type="button" onClick={() => go(p)} className="w-full text-left flex items-center gap-3 px-3.5 py-3 min-h-[56px] hover:bg-gray-50" data-testid={`welcome-part-${p}`}>
            <span className={`h-7 w-7 rounded-full flex items-center justify-center text-xs font-bold shrink-0 ${ok && wrote(p) ? "bg-emerald-100 text-emerald-700" : "bg-gray-100 text-gray-600"}`}>{ok ? <Check className="h-4 w-4" /> : i + 1}</span>
            <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-gray-900">{t(p)}</span>{(edit || ok) && <span className="block text-xs text-gray-500 truncate">{about(p) || t(wrote(p) ? "saved" : "empty")}</span>}</span>
            {edit ? <span className="text-xs font-semibold text-[#C2410C] inline-flex items-center gap-1 shrink-0"><Pencil className="h-3 w-3" />{t("edit")}</span> : <ArrowRight className="h-4 w-4 text-gray-300 shrink-0" />}
          </button></li>
        );
      })}
    </ul>
  );
  const props = { v: v[step] || {}, set: change(step), bad, t, lang, d, states: d.states, link, onFiles: (files) => setD((o) => ({ ...o, files })) };

  return (
    <PublicPage lang={lang} onLang={setLang} company={d.company} testid="welcome-page">
      <div ref={top} className="scroll-mt-4" />
      {step === "intro" && (
        <Card>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900 [overflow-wrap:anywhere]" data-testid="welcome-title">{t("welcome", { client: d.client })}</h1>
          <p className="text-gray-700 mt-2 leading-relaxed">{t("lead", { n: minutes })}</p>
          {d.message && <div className="mt-4 rounded-xl bg-gray-50 border border-gray-200 p-3.5"><div className="text-xs font-semibold text-gray-600 flex items-center gap-1.5"><MessageSquareText className="h-3.5 w-3.5" />{t("message")}</div><p className="text-sm text-gray-900 mt-1 whitespace-pre-line [overflow-wrap:anywhere]">{d.message}</p></div>}
          <div className="mt-5"><List /></div>
          <Button className={`mt-5 w-full h-12 text-base ${ORANGE}`} onClick={goOn} data-testid="welcome-start">{d.done_parts.length ? t("go_on") : t("start")} <ArrowRight className="h-4 w-4 ml-1.5" /></Button>
          <p className="text-xs text-gray-500 mt-3 flex items-center justify-center gap-1.5"><Lock className="h-3 w-3" />{t("private")}</p>
        </Card>
      )}

      {at >= 0 && (
        <Card>
          <div className="flex items-center justify-between gap-3 text-xs text-gray-500"><span data-testid="welcome-step">{t("step", { n: at + 1, all: parts.length })}</span><button type="button" onClick={() => go("intro")} className="font-semibold text-[#C2410C] !min-h-0 py-1">{t("all_parts")}</button></div>
          <div className="h-1.5 rounded-full bg-gray-100 mt-1.5 overflow-hidden" aria-hidden="true"><div className="h-full rounded-full bg-[#F26B21] transition-[width] duration-300" style={{ width: `${((at + (step === "questions" ? (page + 1) / pages : 1)) / parts.length) * 100}%` }} /></div>
          <h1 className="text-xl font-bold text-gray-900 mt-4">{t(step)}</h1>
          <form onSubmit={save} className="mt-4 space-y-5" noValidate autoComplete="on">
            {step === "business" ? <Business {...props} /> : step === "people" ? <People {...props} /> : step === "billing" ? <Billing {...props} /> : step === "brand" ? <Brand {...props} /> : step === "accounts" ? <Accounts {...props} />
              : <Questions {...props} rows={d.questions.slice(page * PAGE, (page + 1) * PAGE)} from={page * PAGE} all={d.questions.length} />}
            {trouble && <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-lg px-3 py-2.5" role="alert" data-testid="welcome-trouble">{trouble}</p>}
            <div className="flex gap-2 pt-1">
              <Button type="button" variant="outline" className="h-12 px-4 bg-white" onClick={back} aria-label={t("back")}><ArrowLeft className="h-4 w-4 sm:mr-1.5" /><span className="hidden sm:inline">{t("back")}</span></Button>
              <Button type="submit" className={`flex-1 h-12 text-base ${ORANGE}`} disabled={busy} data-testid="welcome-next">{busy ? t("saving") : t("next")} {!busy && <ArrowRight className="h-4 w-4 ml-1.5" />}</Button>
            </div>
          </form>
        </Card>
      )}

      {step === "last" && (
        <Card>
          <h1 className="text-xl font-bold text-gray-900">{t("last")}</h1>
          <p className="text-gray-700 mt-1.5">{t("last_lead")}</p>
          <div className="mt-4"><List edit /></div>
          <form onSubmit={send} className="mt-5 space-y-4">
            <div><label htmlFor="w-name" className="block text-sm font-medium text-gray-800 mb-1.5">{t("last_name")}</label><Input id="w-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} className="h-12 bg-white" autoComplete="name" data-testid="welcome-name" /></div>
            <input name="website_url_hp" tabIndex={-1} autoComplete="off" aria-hidden="true" className="absolute -left-[9999px] h-px w-px opacity-0" />
            {trouble && <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-lg px-3 py-2.5" role="alert">{trouble}</p>}
            <div className="flex gap-2">
              <Button type="button" variant="outline" className="h-12 px-4 bg-white" onClick={back} aria-label={t("back")}><ArrowLeft className="h-4 w-4" /></Button>
              <Button type="submit" className={`flex-1 h-12 text-base ${ORANGE}`} disabled={busy} data-testid="welcome-send">{busy ? t("sending") : t("send")}</Button>
            </div>
            <p className="text-xs text-gray-500 leading-relaxed text-center">{t("agree")} <a href="/privacy/" target="_blank" rel="noopener noreferrer" className="underline">{t("privacy")}</a></p>
          </form>
        </Card>
      )}

      {step === "done" && (
        <Card data-testid="welcome-done">
          <div className="text-center py-4">
            <span className="mx-auto h-14 w-14 rounded-full bg-emerald-100 text-emerald-700 flex items-center justify-center"><CheckCircle2 className="h-7 w-7" /></span>
            <h1 className="text-xl font-bold text-gray-900 mt-4 [overflow-wrap:anywhere]">{t("done", { name: name || d.answers.people?.main?.name || d.client })}</h1>
            <p className="text-gray-700 mt-2 leading-relaxed">{t("done_lead")}</p>
            <Button variant="outline" className="mt-5 h-11 bg-white" onClick={() => go("intro")} data-testid="welcome-change">{t("done_change")}</Button>
          </div>
        </Card>
      )}
    </PublicPage>
  );
}
