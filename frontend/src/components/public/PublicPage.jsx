// Pages a client opens from a private link, without signing in: our logo on top, and the page in English or Tamil.
import { useState } from "react";
import { DotindotWordmark } from "@/components/DotindotLogo";

const KEY = "dot_public_lang";
export const usePublicLang = (first = "") => {
  const [lang, set] = useState(() => { try { return localStorage.getItem(KEY) || first || (/^ta/i.test(navigator.language || "") ? "ta" : "en"); } catch { return first || "en"; } });
  /** the language somebody chose for them, unless they chose one themselves on this phone */
  const suggest = (l) => { let own = ""; try { own = localStorage.getItem(KEY) || ""; } catch { /* private mode */ } if (!own && (l === "en" || l === "ta")) set(l); };
  return [lang === "ta" ? "ta" : "en", (l) => { set(l); try { localStorage.setItem(KEY, l); } catch { /* it's only a convenience */ } }, suggest];
};

/** words: {en: {key: text}, ta: {…}} → t("key", {name: "…"}) */
export const speak = (words, lang) => (key, fill = {}) => Object.entries(fill).reduce((s, [k, v]) => s.split(`{${k}}`).join(v), words[lang]?.[key] ?? words.en[key] ?? key);

const MONTHS_TA = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"];
export const dayIn = (lang, iso) => {
  if (!iso) return "";
  const d = new Date(String(iso).length <= 10 ? `${iso}T00:00:00` : iso);
  return lang === "ta" ? `${d.getDate()} ${MONTHS_TA[d.getMonth()]} ${d.getFullYear()}` : d.toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });
};

export const LangSwitch = ({ lang, onChange }) => (
  <div className="inline-flex rounded-lg border border-gray-200 bg-white p-0.5" role="group" aria-label="Language / மொழி" data-testid="public-lang">
    {[["en", "English"], ["ta", "தமிழ்"]].map(([k, l]) => (
      <button key={k} type="button" lang={k} aria-pressed={lang === k} onClick={() => onChange(k)} data-testid={`public-lang-${k}`} className={`rounded-md px-3 min-h-[36px] text-sm font-medium ${lang === k ? "bg-[#FFF7ED] text-[#C2410C]" : "text-gray-600"}`}>{l}</button>))}
  </div>
);

export default function PublicPage({ lang, onLang, company, children, testid, width = "max-w-xl" }) {
  return (
    <div className="min-h-screen bg-[#F7F7F8] px-4 py-6 sm:py-10" lang={lang} data-testid={testid}>
      <div className={`${width} mx-auto space-y-4`}>
        <header className="flex items-center justify-between gap-3">
          {company?.logo ? <img src={company.logo} alt={company.trade_name || company.legal_name || ""} className="h-9 max-w-[50%] object-contain object-left" /> : <DotindotWordmark height={24} />}
          <LangSwitch lang={lang} onChange={onLang} />
        </header>
        {children}
        {company && <footer className="text-center text-xs text-gray-500 pt-2">{[company.legal_name, company.phone, company.email].filter(Boolean).join(" · ")}</footer>}
      </div>
    </div>
  );
}
