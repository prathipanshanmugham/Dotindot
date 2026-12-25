// The parts of the welcome form, as the client fills them in on a phone. Values and problems come from the page (pages/share/WelcomePage.jsx).
import { useRef, useState } from "react";
import axios from "axios";
import { PasswordInput } from "@/components/PasswordInput";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { CheckCircle2, FileText, Lock, Paperclip, ShieldCheck, Trash2 } from "lucide-react";

const BIG = "h-12 bg-white";
/** One field: its name, the box, and what's wrong with it. */
const Box = ({ id, label, hint, problem, t, more, children, className = "" }) => (
  <div className={className} data-problem={problem ? "1" : undefined}>
    <label htmlFor={id} className="block text-sm font-medium text-gray-800 mb-1.5">{label}{more && <span className="font-normal text-gray-500"> ({more})</span>}</label>
    {children}
    {problem ? <p className="text-sm text-red-700 mt-1.5" role="alert" data-testid={`problem-${id}`}>{t(`e_${problem}`)}</p> : hint ? <p className="text-xs text-gray-500 mt-1.5 leading-relaxed">{hint}</p> : null}
  </div>
);

const Text = ({ id, label, value, onChange, problem, t, hint, more, className, ...rest }) => (
  <Box {...{ id, label, hint, problem, t, more, className }}><Input id={id} value={value || ""} onChange={(e) => onChange(e.target.value)} aria-invalid={!!problem} className={`${BIG} ${problem ? "border-red-400" : ""}`} data-testid={id} {...rest} /></Box>
);
const Long = ({ id, label, value, onChange, problem, t, hint, more, rows = 3, ...rest }) => (
  <Box {...{ id, label, hint, problem, t, more }}><Textarea id={id} rows={rows} value={value || ""} onChange={(e) => onChange(e.target.value)} aria-invalid={!!problem} className={`bg-white leading-relaxed ${problem ? "border-red-400" : ""}`} data-testid={id} {...rest} /></Box>
);
/** The phone's own list: easiest with a long one. */
const StatePick = ({ id, value, onChange, states, t }) => (
  <Box id={id} label={t("state")} t={t}>
    <select id={id} value={value || ""} onChange={(e) => onChange(e.target.value)} className="h-12 w-full rounded-md border border-input bg-white px-3 text-base md:text-sm shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring" data-testid={id}>
      <option value="">{t("choose")}</option>
      {states.map(([k, n]) => <option key={k} value={k}>{n}</option>)}
    </select>
  </Box>
);
/** A few answers next to each other, big enough for a thumb. */
const Pick = ({ value, onChange, options, label, testid, column }) => (
  <div className={column ? "grid gap-2" : "flex gap-2"} role="radiogroup" aria-label={label} data-testid={testid}>
    {options.map(([k, l]) => (
      <button key={k} type="button" role="radio" aria-checked={value === k} onClick={() => onChange(value === k ? "" : k)} data-testid={`${testid}-${k}`}
        className={`flex-1 rounded-lg border px-3 min-h-[46px] text-sm font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-[#F26B21]/40 ${column ? "text-left py-2.5" : ""} ${value === k ? "border-[#F26B21] bg-[#FFF7ED] text-[#C2410C]" : "border-gray-300 bg-white text-gray-700"}`}>{l}</button>
    ))}
  </div>
);

const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
/** The same check as on the server (welcome.gstin_ok): the last character has to fit the other fourteen. */
export const gstinOk = (g, states) => {
  if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(g) || !states.some(([k]) => k === g.slice(0, 2))) return false;
  let sum = 0;
  for (let i = 0; i < 14; i++) { const n = CHARS.indexOf(g[i]) * (i % 2 ? 2 : 1); sum += Math.floor(n / 36) + (n % 36); }
  return CHARS[(36 - (sum % 36)) % 36] === g[14];
};

export function Business({ v, set, bad, t, states }) {
  const on = (k) => (x) => set({ ...v, [k]: x });
  return (
    <>
      <Text id="b-name" label={t("b_name")} value={v.name} onChange={on("name")} problem={bad.name} t={t} maxLength={120} autoComplete="organization" />
      <Long id="b-about" label={t("b_about")} value={v.about} onChange={on("about")} t={t} placeholder={t("b_about_ph")} maxLength={1500} />
      <div className="grid sm:grid-cols-2 gap-4">
        <Text id="b-city" label={t("city")} value={v.city} onChange={on("city")} t={t} maxLength={80} autoComplete="address-level2" />
        <StatePick id="b-state" value={v.state_code} onChange={on("state_code")} states={states} t={t} />
      </div>
      <Text id="b-website" label={t("b_website")} value={v.website} onChange={on("website")} t={t} inputMode="url" autoCapitalize="none" autoCorrect="off" maxLength={300} />
    </>
  );
}

const Person = ({ pre, v = {}, set, bad, t, main }) => {
  const on = (k) => (x) => set({ ...v, [k]: x });
  const b = (k) => bad[`${pre}.${k}`];
  return (
    <div className="grid sm:grid-cols-2 gap-4">
      <Text id={`${pre}-name`} label={t("name")} value={v.name} onChange={on("name")} problem={b("name")} t={t} maxLength={80} autoComplete={main ? "name" : "off"} />
      <Text id={`${pre}-role`} label={t("role")} value={v.role} onChange={on("role")} t={t} placeholder={t("role_ph")} maxLength={60} />
      <Text id={`${pre}-phone`} label={t("phone")} value={v.phone} onChange={on("phone")} problem={b("phone")} t={t} type="tel" inputMode="tel" maxLength={30} autoComplete={main ? "tel" : "off"} />
      <Text id={`${pre}-email`} label={t("email")} value={v.email} onChange={on("email")} problem={b("email")} t={t} type="email" inputMode="email" autoCapitalize="none" maxLength={120} autoComplete={main ? "email" : "off"} />
    </div>
  );
};
export function People({ v, set, bad, t }) {
  return (
    <>
      <section className="space-y-3"><h3 className="text-sm font-semibold text-gray-900">{t("p_main")}</h3><Person pre="main" main v={v.main} set={(x) => set({ ...v, main: x })} bad={bad} t={t} /></section>
      <section className="space-y-3 border-t border-gray-100 pt-5"><h3 className="text-sm font-semibold text-gray-900">{t("p_second")} <span className="font-normal text-gray-500">({t("optional")})</span></h3><Person pre="second" v={v.second} set={(x) => set({ ...v, second: x })} bad={bad} t={t} /></section>
    </>
  );
}

export function Billing({ v, set, bad, t, states }) {
  const on = (k) => (x) => set({ ...v, [k]: x });
  const g = (v.gstin || "").replace(/[\s-]/g, "").toUpperCase(), ok = gstinOk(g, states);
  return (
    <>
      <div><div className="text-sm font-medium text-gray-800 mb-1.5">{t("g_registered")}</div><Pick value={v.registered} onChange={on("registered")} options={[["yes", t("yes")], ["no", t("no")]]} label={t("g_registered")} testid="g-registered" /></div>
      {v.registered === "yes" && (
        <Text id="g-gstin" label={t("g_gstin")} value={v.gstin} onChange={(x) => { const n = x.replace(/[\s-]/g, "").toUpperCase(); set({ ...v, gstin: x.toUpperCase(), ...(gstinOk(n, states) ? { state_code: n.slice(0, 2) } : {}) }); }} problem={ok ? "" : bad.gstin || (g.length >= 15 ? "gstin" : "")} t={t}
          hint={ok ? <span className="text-emerald-700 font-medium inline-flex items-center gap-1" data-testid="g-ok"><CheckCircle2 className="h-3.5 w-3.5" />{t("g_ok", { state: states.find(([k]) => k === g.slice(0, 2))?.[1] || "" })}</span> : ""}
          placeholder="33ABCDE1234F1Z5" autoCapitalize="characters" autoCorrect="off" autoComplete="off" spellCheck={false} maxLength={20} style={{ letterSpacing: "0.04em" }} />
      )}
      <Text id="g-legal" label={t("g_legal")} value={v.legal_name} onChange={on("legal_name")} t={t} placeholder={v.registered === "yes" ? t("g_legal_ph") : ""} maxLength={160} />
      <Long id="g-address" label={t("g_address")} value={v.address} onChange={on("address")} t={t} rows={2} maxLength={400} autoComplete="street-address" />
      <div className="grid sm:grid-cols-2 gap-4">
        <Text id="g-city" label={t("city")} value={v.city} onChange={on("city")} t={t} maxLength={80} />
        <Text id="g-pin" label={t("g_pin")} value={v.pin} onChange={on("pin")} problem={bad.pin} t={t} inputMode="numeric" maxLength={7} autoComplete="postal-code" />
      </div>
      {!ok && <StatePick id="g-state" value={v.state_code} onChange={on("state_code")} states={states} t={t} />}
      <Text id="g-email" label={t("g_email")} value={v.email} onChange={on("email")} problem={bad.email} t={t} type="email" inputMode="email" autoCapitalize="none" maxLength={120} />
    </>
  );
}

const size = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
function Files({ kind, label, hint, files, link, types, most, onFiles, t }) {
  const pick = useRef(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const mine = files.filter((f) => f.kind === kind);
  const add = async (e) => {
    const chosen = [...(e.target.files || [])];
    e.target.value = "";
    setBusy(true); setProblem("");
    let all = files;
    for (const f of chosen) {
      if (f.size > most) { setProblem(t("f_size", { mb: Math.round(most / 1048576) })); continue; }
      const body = new FormData();
      body.append("kind", kind); body.append("file", f);
      try { const { data } = await axios.post(`${link}/files`, body); all = [...all, data]; onFiles(all); } catch (err) {
        const why = err.response?.data?.detail;
        setProblem(["type", "size", "many", "broken"].includes(why) ? t(`f_${why}`, { mb: Math.round(most / 1048576) }) : t("trouble"));
        if (why === "many" || !err.response) break;
      }
    }
    setBusy(false);
  };
  const drop = async (id) => { try { await axios.delete(`${link}/files/${id}`); onFiles(files.filter((f) => f.id !== id)); } catch { setProblem(t("trouble")); } };
  return (
    <div>
      <div className="text-sm font-medium text-gray-800">{label}</div>
      <p className="text-xs text-gray-500 mt-0.5 mb-2 leading-relaxed">{hint}</p>
      {mine.length > 0 && <ul className="space-y-2 mb-2">{mine.map((f) => (
        <li key={f.id} className="flex items-center gap-3 rounded-lg border border-gray-200 bg-white pl-3 pr-1 min-h-[48px]" data-testid="welcome-file"><FileText className="h-4 w-4 text-[#F26B21] shrink-0" /><span className="min-w-0 flex-1 text-sm text-gray-800 truncate">{f.name}</span><span className="text-xs text-gray-500 shrink-0">{size(f.size)}</span>
          <button type="button" onClick={() => drop(f.id)} aria-label={`${t("r_remove")}: ${f.name}`} className="h-11 w-11 flex items-center justify-center text-gray-500 shrink-0"><Trash2 className="h-4 w-4" /></button></li>))}</ul>}
      <input ref={pick} type="file" multiple={kind !== "logo"} accept={types.map((x) => `.${x}`).join(",")} onChange={add} className="hidden" data-testid={`welcome-pick-${kind}`} />
      <Button type="button" variant="outline" className="h-12 w-full sm:w-auto bg-white" disabled={busy} onClick={() => pick.current?.click()}><Paperclip className="h-4 w-4 mr-1.5" /> {busy ? t("r_adding") : t("r_add")}</Button>
      {problem && <p className="text-sm text-red-700 mt-2" role="alert" data-testid="welcome-file-problem">{problem}</p>}
    </div>
  );
}
export function Brand({ v, set, t, d, link, onFiles }) {
  const on = (k) => (x) => set({ ...v, [k]: x });
  const files = { files: d.files, link, types: d.file_types, most: d.file_most, onFiles, t };
  return (
    <>
      <Files kind="logo" label={t("r_logo")} hint={t("r_logo_hint")} {...files} />
      <Text id="r-colours" label={t("r_colours")} value={v.colours} onChange={on("colours")} t={t} placeholder={t("r_colours_ph")} maxLength={200} />
      <Long id="r-likes" label={t("r_likes")} value={v.likes} onChange={on("likes")} t={t} rows={2} maxLength={2000} />
      <Files kind="file" label={t("r_files")} hint={t("r_files_hint", { n: 15 })} {...files} />
      <Long id="r-notes" label={t("r_notes")} value={v.notes} onChange={on("notes")} t={t} maxLength={3000} />
    </>
  );
}

export function Accounts({ v, set, t, d, lang }) {
  return (
    <>
      <p className="text-sm text-gray-600 leading-relaxed">{t("a_lead")}</p>
      <p className="flex items-start gap-2 text-sm text-gray-800 rounded-lg bg-emerald-50 border border-emerald-100 px-3 py-2.5"><ShieldCheck className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" />{t("a_never")}</p>
      {d.accounts.map((a) => {
        const x = v[a.key] || {}, on = (k) => (n) => set({ ...v, [a.key]: { ...x, [k]: n } }), name = lang === "ta" ? a.ta : a.en;
        return (
          <fieldset key={a.key} className="rounded-xl border border-gray-200 p-3.5 space-y-3" data-testid={`welcome-account-${a.key}`}>
            <legend className="sr-only">{name}</legend>
            <div className="text-sm font-semibold text-gray-900" aria-hidden="true">{name}</div>
            <Pick value={x.have} onChange={on("have")} options={[["yes", t("a_yes")], ["no", t("a_no")], ["later", t("a_later")]]} label={name} testid={`have-${a.key}`} />
            {x.have === "yes" && (
              <div className="grid sm:grid-cols-2 gap-3 pt-1">
                <Text id={`a-${a.key}-username`} label={t("a_username")} value={x.username} onChange={on("username")} t={t} autoCapitalize="none" autoCorrect="off" autoComplete="off" spellCheck={false} maxLength={200} />
                <Box id={`a-${a.key}-password`} label={t("a_password")} t={t} hint={x.saved ? <span className="text-emerald-700 font-medium inline-flex items-center gap-1" data-testid={`locked-${a.key}`}><Lock className="h-3 w-3" />{t("a_locked")}</span> : ""}>
                  <PasswordInput id={`a-${a.key}-password`} value={x.password || ""} onChange={(e) => on("password")(e.target.value)} autoComplete="new-password" autoCapitalize="none" autoCorrect="off" maxLength={300} className={BIG} placeholder={x.saved ? t("a_change") : ""} data-testid={`a-${a.key}-password`} />
                </Box>
                <Text id={`a-${a.key}-link`} label={a.key === "domain" || a.key === "hosting" ? t("a_link_domain") : t("a_link")} value={x.link} onChange={on("link")} t={t} autoCapitalize="none" autoCorrect="off" maxLength={300} more={t("optional")} />
                <Text id={`a-${a.key}-note`} label={t("a_note")} value={x.note} onChange={on("note")} t={t} maxLength={1000} more={t("optional")} />
              </div>
            )}
          </fieldset>
        );
      })}
    </>
  );
}

export function Questions({ v, set, bad, t, lang, rows, from, all }) {
  return rows.map((q, i) => {
    const id = `q-${q.id}`, text = (lang === "ta" && q.text_ta) || q.text, on = (x) => set({ ...v, [q.id]: x }), opts = lang === "ta" && q.options_ta?.length === q.options?.length ? q.options_ta : q.options;
    const label = <><span className="block text-xs font-medium text-gray-500 mb-0.5">{t("q_of", { n: from + i + 1, all })}</span><span className="block text-[15px] font-medium leading-snug text-gray-900 whitespace-pre-line">{text}</span></>;
    const common = { id, label, value: v[q.id], onChange: on, problem: bad[q.id], t };
    return (
      <div key={q.id} className="border-t border-gray-100 first:border-t-0 pt-5 first:pt-0" data-testid="welcome-question">
        {q.type === "short" ? <Text {...common} maxLength={500} /> : q.type === "number" ? <Text {...common} inputMode="decimal" maxLength={20} /> : q.type === "date" ? <Text {...common} type="date" />
          : q.type === "yesno" || q.type === "choice" ? <div><div className="mb-2">{label}</div><Pick value={v[q.id]} onChange={on} column={q.type === "choice"} options={q.type === "yesno" ? [["yes", t("q_yes")], ["no", t("q_no")]] : q.options.map((o, n) => [o, opts[n]])} label={text} testid={id} /></div>
            : <Long {...common} maxLength={5000} />}
      </div>
    );
  });
}
