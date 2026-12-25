// Maintenance plans: the words and small parts shared by the list, one plan, and the project and client pages (backend: plans.py, routes_plans.py).
import { Link } from "react-router-dom";
import { Pill, fmtDate } from "@/components/kit";
import { CYCLE_MONTHS, CYCLE_WORD, rupees, toMonthly } from "@/lib/revenue";
import { AlertTriangle, Repeat } from "lucide-react";

export const STATE = { active: ["Running", "green"], upcoming: ["Starts later", "blue"], paused: ["Paused", "amber"], ended: ["Ended", "gray"] };
export const StatePill = ({ state }) => <Pill tone={STATE[state]?.[1]} data-testid="plan-state">{STATE[state]?.[0] || state}</Pill>;

export const EARLY = [[0, "On the day the period starts"], [3, "3 days before"], [7, "7 days before"], [15, "15 days before"], [30, "30 days before"]];
export const WAYS = [["draft", "Draft, I check and send it", "Each bill waits in Billing until somebody sends it"], ["send", "Send it to the client by itself", "By email or WhatsApp, with a link to view and pay"]];

export const day = (iso) => fmtDate(iso, { day: "numeric", month: "short", year: "numeric" });
/** Without the year, unless it's more than half a year away ("3 Jan 2028" for a plan billed once a year). */
export const shortDay = (iso) => fmtDate(iso, { day: "numeric", month: "short", ...(Math.abs(new Date(`${iso}T00:00:00`) - Date.now()) > 183 * 86400000 ? { year: "numeric" } : {}) });

/** A first bill that lies well beyond the next period is often a slip in the year. The months until then, or 0 when it's near enough. */
export const farOff = (iso, cycle) => {
  if (!iso) return 0;
  const a = new Date(), b = new Date(`${iso}T00:00:00`), n = (b.getFullYear() - a.getFullYear()) * 12 + b.getMonth() - a.getMonth();
  return n > (CYCLE_MONTHS[cycle] || 1) + 1 ? n : 0;
};

/** "₹10,000 every month = ₹10,000 MRR, ₹1,20,000 a year" */
export const worth = (amount, cycle) => `${rupees(amount)} every ${CYCLE_WORD[cycle] || "month"} = ${rupees(toMonthly(amount, cycle))} MRR, ${rupees(toMonthly(amount, cycle) * 12)} a year`;

/** What happens next with a plan, in one line. */
export const whatsNext = (p) => {
  if (p.state === "ended") return p.end_date ? `Ended ${day(p.end_date)}` : "Ended";
  if (p.state === "paused") return `Paused since ${day(p.paused_since)}`;
  if (!p.next) return p.end_date ? `Last bill made. Ends ${day(p.end_date)}` : "Nothing more to bill";
  return `Next bill ${shortDay(p.next.made_on)}${p.next.made_on !== p.next.start ? ` for ${shortDay(p.next.start)}` : ""}`;
};

/** After a plan was started, or a bill was made by hand: what happened to the bill. */
export const billNews = (b) => (!b ? "" : b.problem ? `No bill yet: ${b.problem}` : b.sent ? `${b.number} was made and sent to the client` : b.why ? `${b.number} is a draft: ${b.why}` : `${b.number} is ready as a draft`);

/** One plan in a list on another page (a client, a project). */
export const PlanLine = ({ p }) => (
  <Link to={`/finance/plans/${p.id}`} className="flex items-center justify-between gap-3 rounded-lg border border-gray-200 px-3.5 py-2.5 hover:border-orange-200" data-testid={`plan-line-${p.id}`}>
    <div className="min-w-0">
      <div className="text-sm font-semibold text-gray-800 truncate flex items-center gap-1.5"><Repeat className="h-3.5 w-3.5 text-[#F26B21] shrink-0" /><span className="truncate">{p.name}</span></div>
      <div className="text-xs text-gray-500">{p.next !== undefined ? whatsNext(p) : p.state === "active" && p.next_bill_date ? `Next bill for ${shortDay(p.next_bill_date)}` : STATE[p.state]?.[0]}</div>
    </div>
    <div className="text-right shrink-0"><div className="font-mono text-sm text-gray-900">{p.label}</div>{p.problem && <AlertTriangle className="h-3.5 w-3.5 text-amber-500 inline" aria-label="Needs a look" />}</div>
  </Link>
);
