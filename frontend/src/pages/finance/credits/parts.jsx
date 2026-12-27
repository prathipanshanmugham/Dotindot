// What the parts of Finance → API Credits share: money in an account's own currency, a colour for every LLM account, and the bars.
import { useMemo } from "react";
import { formatINR } from "@/lib/api";
import { ago, fmtDate } from "@/components/kit";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

export const GO = "bg-[#F26B21] hover:bg-[#d95b16] text-white";
const SIGN = { USD: "$", EUR: "€", GBP: "£" };

/** ₹ with paise only where they matter: a chatbot's day can cost less than a rupee. */
export const rs = (v) => {
  const n = Number(v) || 0, a = Math.abs(n);
  if (a > 0 && a < 0.01) return "under ₹0.01";
  if (a < 100 && !Number.isInteger(n)) return `${n < 0 ? "−" : ""}₹${a.toFixed(2)}`;
  return `${n < 0 ? "−" : ""}${formatINR(Math.round(a))}`;
};
export const money = (v, cur) => {
  const n = Number(v) || 0, a = Math.abs(n);
  if (cur === "INR") return rs(n);
  if (cur === "credits") return `${Math.round(n).toLocaleString("en-IN")} credits`;
  const places = a > 0 && a < 0.1 ? 4 : Number.isInteger(n) ? 0 : 2;
  return `${n < 0 ? "−" : ""}${SIGN[cur] || `${cur} `}${a.toLocaleString("en-IN", { minimumFractionDigits: places, maximumFractionDigits: places })}`;
};
export const tokens = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M` : n >= 1e3 ? `${Math.round(n / 1e3)}k` : String(Math.round(n || 0)));

export const lasts = (days) => {
  if (days == null) return null;
  if (days < 1) return "less than a day";
  if (days < 60) return `about ${Math.round(days)} day${Math.round(days) === 1 ? "" : "s"}`;
  return days < 365 ? `about ${Math.round(days / 30)} months` : "over a year";
};

// Six colours that stay apart next to each other in any combination, for colour-blind eyes too. An account keeps its colour: they go by when it was added.
const SLOTS = [["#257de0", "#fff"], ["#f47230", "#111827"], ["#00b894", "#111827"], ["#a11773", "#fff"], ["#541cc4", "#fff"], ["#476f20", "#fff"]];
const REST = ["#6b7280", "#fff"];
export const usePaint = (accounts) => useMemo(() => {
  const order = [...(accounts || [])].sort((a, b) => String(a.created_at || "").localeCompare(String(b.created_at || "")) || a.id.localeCompare(b.id));
  const at = Object.fromEntries(order.map((a, i) => [a.id, SLOTS[i] || REST]));
  return (id) => at[id] || REST;
}, [accounts]);

const LETTERS = { openai: "O", anthropic: "C", google: "G", openrouter: "R", deepseek: "D", elevenlabs: "11", xai: "X", groq: "Gq", mistral: "M", perplexity: "P", azure: "Az", aws: "B", stability: "S", replicate: "Re", twilio: "T" };
export const Mark = ({ account, paint, size = 36 }) => {
  const [bg, ink] = paint(account.id);
  return (
    <span aria-hidden className="rounded-xl flex items-center justify-center font-bold shrink-0" style={{ background: bg, color: ink, height: size, width: size, fontSize: size * 0.4 }}>
      {LETTERS[account.provider] || (account.name || "?").trim()[0]?.toUpperCase()}
    </span>
  );
};
export const Dot = ({ color }) => <span aria-hidden className="inline-block h-2.5 w-2.5 rounded-[3px] shrink-0" style={{ background: color }} />;

/** One client's use as a bar, a piece for each LLM account. parts: {account id: ₹}; most: the longest bar's total. */
export const Split = ({ parts, most, paint, accounts }) => {
  const shown = accounts.filter((a) => parts[a.id] > 0);
  if (!shown.length || !most) return <div className="h-2.5 rounded bg-gray-100 w-full" />;
  return (
    <TooltipProvider delayDuration={120}>
      <Tooltip>
        <TooltipTrigger asChild>
          <div className="h-5 w-full flex items-center" role="img" aria-label={shown.map((a) => `${a.name} ${rs(parts[a.id])}`).join(", ")}>
            <div className="h-2.5 flex gap-[2px] rounded-r overflow-hidden" style={{ width: `${Math.max(1.5, (100 * shown.reduce((s, a) => s + parts[a.id], 0)) / most)}%` }}>
              {shown.map((a) => <span key={a.id} className="h-full min-w-[3px]" style={{ background: paint(a.id)[0], flex: `${parts[a.id]} 1 0` }} />)}
            </div>
          </div>
        </TooltipTrigger>
        <TooltipContent side="top" className="bg-white text-gray-900 border border-gray-200 shadow-md">
          <div className="space-y-1 text-xs">
            {shown.map((a) => <div key={a.id} className="flex items-center gap-2"><Dot color={paint(a.id)[0]} /><span className="text-gray-600">{a.name}</span><span className="ml-auto pl-4 font-mono font-semibold">{rs(parts[a.id])}</span></div>)}
          </div>
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
};

/** How fresh an account is, in a few words. all: its use and its balance, where they come from different places. */
export const freshness = (a, all) => {
  if (a.reading) return "Reading it now";
  const checked = a.balance_from === "checked" ? `Balance checked ${ago(a.balance_at)}` : "", read = a.connected ? (a.read_at ? `Read ${ago(a.read_at)}` : "Not read yet") : a.by_app ? "Counted by this app" : "Kept by hand";
  return all ? [read, checked].filter(Boolean).join(". ") : checked || read;
};
export const renewal = (a) => (a.renews_on ? `new credits on ${fmtDate(a.renews_on, { day: "numeric", month: "short" })}` : "");
export const KIND = { topup: ["Top-up", "green"], usage: ["Usage", "gray"], refund: ["Refund", "blue"], adjustment: ["Correction", "gray"], balance: ["Balance checked", "blue"] };
