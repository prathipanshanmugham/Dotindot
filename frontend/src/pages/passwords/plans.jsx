// Which plan a saved login is on: the names to choose from, the mark in the list, and the line with cost and renewal.
// Only super admins and Admin / CEOs see plans: the server leaves them out of everybody else's answers.
import { Check, ChevronDown, Crown } from "lucide-react";
import { formatINR } from "@/lib/api";
import { fmtDate } from "@/components/kit";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

export const seesPlans = (user) => ["super_admin", "admin"].includes(user?.role);

// The plans these tools had on their price pages on 27 Dec 2026. Any other name can be typed, so a new plan is never in the way.
const KNOWN = [
  [/\bclaude\b|anthropic/i, ["Free", "Pro", "Max", "Ultra", "Team", "Enterprise"]],
  [/chat\s*-?gpt/i, ["Free", "Go", "Plus", "Pro", "Business", "Enterprise"]],
  [/\bgemini\b|google ai\b/i, ["Free", "Plus", "Pro", "Ultra"]],
  [/\bcanva\b/i, ["Free", "Pro", "Business", "Enterprise"]],
];
const COMMON = ["Free", "Basic", "Starter", "Plus", "Pro", "Premium", "Max", "Team", "Business", "Enterprise", "Pay as you go"];

const plain = (s) => (s || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
const once = (names) => names.filter((n, i) => plain(n) && names.findIndex((m) => plain(m) === plain(n)) === i);

/** Plan names for a tool, its own first. more: names in use elsewhere, for the form. */
export const planNames = (tool, more = []) => {
  const own = KNOWN.find(([rx]) => rx.test(tool || ""))?.[1];
  return once([...(own || COMMON), ...(more.length ? [...COMMON, ...more] : [])]);
};

/** The same rule as on the server (login_plans.py): a free trial turns into a paid plan, and "Ad-free" isn't free. */
export const isFree = (plan) => !/trial/i.test(plan || "") && /(^|[^\w-])free\b/i.test(plan || "");

export const PER = { monthly: "a month", quarterly: "a quarter", yearly: "a year" };
export const costText = (cost, cycle) => (cost > 0 ? `${formatINR(cost)} ${PER[cycle] || "a year"}` : "");

/** "Premium · Max", "Free", or "" when nobody has said. */
export const planText = (e) => {
  const plan = (e.plan || "").trim();
  if (e.level === "free") return plan;
  if (e.level !== "premium") return "";
  return !plan || plain(plan) === "premium" ? "Premium" : `Premium · ${plan}`;
};

/** "5 Jan"; with the year when that isn't within 11 months of today. */
export const shortDay = (iso) => fmtDate(iso, Math.abs(new Date(`${iso}T00:00:00`) - Date.now()) < 335 * 864e5 ? { day: "numeric", month: "short" } : undefined);

/** What a premium login costs and when it renews. */
export const PlanLine = ({ e, className = "" }) => {
  if (e.level !== "premium") return null;
  if (e.subscription_ended) return <span className={`text-xs font-medium text-amber-700 ${className}`}>Cancelled in Finance</span>;
  const parts = [costText(e.cost, e.billing_cycle), e.renews_on && `renews ${shortDay(e.renews_on)}`].filter(Boolean);
  if (!parts.length && e.subscription_id) parts.push("Paid through Finance");
  return parts.length ? <span className={`text-xs text-gray-500 ${className}`}>{parts.join(" · ")}</span> : null;
};

const TONE = {
  premium: "bg-[#FFF7ED] text-[#C2410C] border-orange-200 hover:border-orange-300",
  free: "bg-gray-100 text-gray-700 border-gray-200 hover:border-gray-300",
  none: "bg-white text-gray-500 border-dashed border-gray-300 hover:text-gray-800 hover:border-gray-400",
};

/** The plan in the list. Tap it to choose another one; it is saved at once. */
export const PlanPill = ({ e, onPick, onMore, testid }) => {
  const now = (e.plan || "").trim();
  const names = once([...planNames(e.name), now]);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" title={planText(e) || undefined} aria-label={`Plan of ${e.name}: ${planText(e) || "not set"}. Change it`} data-testid={testid}
          className={`tap-pad inline-flex items-center gap-1 h-8 md:h-7 max-w-full rounded-full border px-2.5 text-xs font-semibold transition-colors ${TONE[e.level] || TONE.none}`}>
          {e.level === "premium" && <Crown className="h-3.5 w-3.5 shrink-0" aria-hidden />}
          <span className="truncate">{planText(e) || "Set plan"}</span>
          <ChevronDown className="h-3 w-3 shrink-0 opacity-60" aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-60" data-testid="pw-plan-menu">
        <DropdownMenuLabel className="text-xs font-medium text-gray-500 truncate">{e.name}</DropdownMenuLabel>
        {names.map((n) => (
          <DropdownMenuItem key={n} onClick={() => n !== now && onPick(n)} className="min-h-10 md:min-h-0" data-testid={`pw-plan-opt-${plain(n)}`}>
            <Check className={n === now ? "text-[#F26B21]" : "opacity-0"} aria-hidden />{n}
          </DropdownMenuItem>
        ))}
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={onMore} className="min-h-10 md:min-h-0" data-testid="pw-plan-more"><span className="w-4 shrink-0" />Another name, cost, renewal…</DropdownMenuItem>
        {now && <DropdownMenuItem onClick={() => onPick("")} className="min-h-10 md:min-h-0 text-gray-500" data-testid="pw-plan-clear"><span className="w-4 shrink-0" />Take the plan off</DropdownMenuItem>}
      </DropdownMenuContent>
    </DropdownMenu>
  );
};
