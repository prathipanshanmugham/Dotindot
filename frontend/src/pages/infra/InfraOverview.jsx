// Domains & hosting → Overview: what needs attention, the health of everything on one board, what renews next and what it costs.
import { useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, Activity, DatabaseBackup, ShieldCheck, IndianRupee, CircleCheck, RefreshCw, Hand, ChevronRight, Lightbulb } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Pill, ago, fmtDate, inr, inrShort } from "@/components/kit";
import { SpecChart } from "@/components/ReportChart";
import { ChartCard } from "@/components/ChartCard";
import { AlertRow, KINDS, KindIcon, Meter, SIGNALS, Signal, leftWords, priceOf } from "@/pages/infra/InfraParts";

const Section = ({ title, sub, action, children, testid }) => (
  <Card className="border-gray-200/80 shadow-sm min-w-0" data-testid={testid}>
    <div className="flex items-start justify-between gap-3 px-4 pt-4 pb-2">
      <div className="min-w-0"><h2 className="text-sm font-semibold text-gray-900">{title}</h2>{sub && <p className="text-xs text-gray-500 mt-0.5">{sub}</p>}</div>
      {action}
    </div>
    {children}
  </Card>
);

const Renews = ({ r }) => (r.renews_on ? (
  <span className="block text-xs text-gray-500 whitespace-nowrap">{fmtDate(r.renews_on)}, {r.auto_renew ? "by itself" : "by hand"}</span>
) : null);

const TONE = { green: "bg-emerald-50 text-emerald-600", red: "bg-red-50 text-red-600", amber: "bg-amber-50 text-amber-600", blue: "bg-blue-50 text-blue-600", gray: "bg-gray-100 text-gray-600", violet: "bg-violet-50 text-violet-600" };
/** A headline number with its note on a line of its own. */
const Tile = ({ icon: Icon, label, value, sub, tone, testid, className = "" }) => (
  <Card className={`border-gray-200/80 shadow-sm min-w-0 ${className}`} data-testid={testid}>
    <CardContent className="p-3.5 sm:p-4 flex items-start gap-3">
      <span className={`h-9 w-9 rounded-xl flex items-center justify-center shrink-0 ${TONE[tone]}`}><Icon style={{ height: 18, width: 18 }} aria-hidden /></span>
      <span className="min-w-0"><span className="block text-xs text-gray-600">{label}</span><span className="block text-lg font-bold text-gray-900 leading-snug">{value}</span>{sub && <span className="block text-xs text-gray-500">{sub}</span>}</span>
    </CardContent>
  </Card>
);

/** Every item, one line of signals each (price: also when it renews and what it costs). A table on wide screens, a list with chips on phones. */
export const Board = ({ rows, first = 10, testid = "infra-board", price }) => {
  const [all, setAll] = useState(false);
  const list = all ? rows : rows.slice(0, first);
  const cols = SIGNALS.filter(([k]) => rows.some((r) => r.signals[k]));
  return (
    <div data-testid={testid}>
      <div className="hidden md:block overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-xs text-gray-500 border-b border-gray-100">
            <th className="text-left font-medium px-4 py-2">Name</th>
            {cols.map(([k, l]) => <th key={k} className="text-left font-medium px-3 py-2 whitespace-nowrap">{l}</th>)}
            {price && <th className="text-right font-medium px-3 py-2">Price</th>}
            <th className="w-8" aria-hidden />
          </tr></thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.id} className="border-b border-gray-50 last:border-0 hover:bg-gray-50/70 group" data-testid={`infra-row-${r.id}`}>
                <td className="px-4 py-2.5 max-w-[320px]">
                  <Link to={`/infra/${r.id}`} className="flex items-center gap-3 min-w-0">
                    <KindIcon kind={r.kind} className="h-8 w-8" size={15} />
                    <span className="min-w-0">
                      <span className="block font-medium text-gray-900 truncate group-hover:text-[#C2410C]">{r.name}</span>
                      <span className="block text-xs text-gray-500 truncate">{[r.client_name || "Ours", r.provider_name].filter(Boolean).join(", ")}</span>
                    </span>
                  </Link>
                </td>
                {cols.map(([k, l]) => <td key={k} className="px-3 py-2.5"><Signal s={r.signals[k]} label={l} />{price && k === "renewal" && <Renews r={r} />}</td>)}
                {price && <td className="px-3 py-2.5 text-right text-[13px] text-gray-800 whitespace-nowrap">{priceOf(r) || <span className="text-gray-300">–</span>}{r.paid_by === "client" && <span className="block text-xs text-gray-500">client pays</span>}</td>}
                <td className="pr-3"><Link to={`/infra/${r.id}`} aria-label={`Open ${r.name}`} tabIndex={-1}><ChevronRight className="h-4 w-4 text-gray-300 group-hover:text-[#F26B21]" /></Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="md:hidden divide-y divide-gray-100">
        {list.map((r) => (
          <Link key={r.id} to={`/infra/${r.id}`} className="block px-4 py-3 active:bg-gray-50" data-testid={`infra-card-${r.id}`}>
            <span className="flex items-center gap-3">
              <KindIcon kind={r.kind} className="h-8 w-8" size={15} />
              <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-gray-900 truncate">{r.name}</span>
                <span className="block text-xs text-gray-500 truncate">{[r.client_name || "Ours", r.provider_name].filter(Boolean).join(", ")}</span></span>
              <ChevronRight className="h-4 w-4 text-gray-300 shrink-0" />
            </span>
            {price && (r.renews_on || priceOf(r)) && <span className="block text-xs text-gray-600 mt-1.5 pl-11">{[r.renews_on && `${KINDS[r.kind].tab === "domains" ? "Expires" : "Renews"} ${fmtDate(r.renews_on)}`, priceOf(r)].filter(Boolean).join(", ")}</span>}
            <span className="flex flex-wrap gap-1.5 mt-2 pl-11">{cols.map(([k, l]) => r.signals[k] && <Signal key={k} s={r.signals[k]} label={l} chip />)}</span>
          </Link>
        ))}
      </div>
      {rows.length > first && (
        <button type="button" onClick={() => setAll((x) => !x)} className="w-full py-3 text-xs font-semibold text-[#C2410C] border-t border-gray-100" data-testid={`${testid}-more`}>{all ? "Show fewer" : `Show all ${rows.length}`}</button>
      )}
    </div>
  );
};

const DateBlock = ({ iso, late }) => (
  <span className={`h-11 w-11 rounded-xl border flex flex-col items-center justify-center shrink-0 ${late ? "border-red-200 bg-red-50" : "border-gray-200 bg-white"}`}>
    <span className="text-[15px] font-bold leading-none text-gray-900">{Number(iso.slice(8, 10))}</span>
    <span className="text-[10px] text-gray-500 mt-0.5">{fmtDate(iso, { month: "short" })}</span>
  </span>
);

const ComingUp = ({ rows }) => (
  <Section title="Renewing next" sub="In the next 90 days" testid="infra-upcoming">
    <CardContent className="px-4 pb-3 pt-0">
      {rows.length === 0 ? <p className="text-sm text-gray-500 py-8 text-center">Nothing renews in the next 90 days.</p> : (
        <div className="divide-y divide-gray-100">
          {rows.slice(0, 7).map((r) => (
            <Link key={r.id} to={`/infra/${r.id}`} className="flex items-center gap-3 py-2.5 group">
              <DateBlock iso={r.renews_on} late={r.days_left < 0} />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-gray-900 truncate group-hover:text-[#C2410C]">{r.name}</span>
                <span className="block text-xs text-gray-500 truncate">{[KINDS[r.kind].label.split(" ")[0], priceOf(r), r.paid_by === "client" ? "client pays" : ""].filter(Boolean).join(", ")}</span>
              </span>
              <span className="text-right shrink-0">
                <span className={`block text-xs font-semibold ${r.days_left < 0 ? "text-red-700" : "text-gray-800"}`}>{leftWords(r.days_left)}</span>
                <span className="inline-flex items-center gap-1 text-[11px] text-gray-500 mt-0.5">{r.auto_renew ? <><RefreshCw className="h-3 w-3" />by itself</> : <><Hand className="h-3 w-3" />by hand</>}</span>
              </span>
            </Link>
          ))}
        </div>
      )}
    </CardContent>
  </Section>
);

const Servers = ({ rows }) => (
  <Section title="Servers" sub="Processor, memory and disk right now" testid="infra-servers">
    <CardContent className="px-4 pb-4 pt-1 grid sm:grid-cols-2 gap-3">
      {rows.map((s) => (
        <Link key={s.id} to={`/infra/${s.id}`} className="rounded-xl border border-gray-200 p-3.5 hover:border-orange-300 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-semibold text-gray-900 truncate">{s.name}</span>
            {s.silent ? <Pill tone="red">Silent</Pill> : s.usage?.at ? <span className="text-[11px] text-gray-500 whitespace-nowrap">{ago(s.usage.at)}</span> : <Pill>Not connected</Pill>}
          </div>
          <div className="text-xs text-gray-500 truncate mt-0.5">{[s.provider_name, s.os].filter(Boolean).join(", ") || "No details yet"}</div>
          {s.usage?.at ? (
            <div className="grid grid-cols-3 gap-3 mt-3">
              <Meter label="CPU" value={s.usage.cpu} warn={90} bad={95} /><Meter label="Memory" value={s.usage.ram} warn={90} bad={95} /><Meter label="Disk" value={s.usage.disk} />
            </div>
          ) : <p className="text-xs text-gray-600 mt-3">Connect its provider, or install the agent, to see how it's doing.</p>}
        </Link>
      ))}
    </CardContent>
  </Section>
);

export default function InfraOverview({ d, reload, onTab, onSuggest }) {
  const awake = d.alerts.filter((a) => !a.snoozed);
  const [more, setMore] = useState(false);
  const shown = more ? awake : awake.slice(0, 5);
  const months = d.months.map((m) => ({ ...m, name: m.name }));
  const costs = d.months.some((m) => m.value > 0);
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
        <Tile icon={CalendarClock} label="Renew in 30 days" value={d.renew_30.count} sub={d.renew_30.count ? [d.renew_30.cost ? inrShort(d.renew_30.cost) : "", d.renew_30.manual ? `${d.renew_30.manual} by hand` : "all by themselves"].filter(Boolean).join(", ") : "Nothing due"} tone={d.renew_30.manual ? "amber" : "blue"} testid="stat-renew" />
        <Tile icon={Activity} label="Websites up" value={d.sites.watched ? `${d.sites.watched - d.sites.down} of ${d.sites.watched}` : "None yet"} sub={d.sites.uptime != null ? `${d.sites.uptime}% this month` : ""} tone={!d.sites.watched ? "gray" : d.sites.down ? "red" : "green"} testid="stat-sites" />
        <Tile icon={DatabaseBackup} label="Backups fine" value={d.backups.total ? `${d.backups.ok} of ${d.backups.total}` : "None yet"} sub={d.backups.unset ? `${d.backups.unset} not set up` : ""} tone={!d.backups.total ? "gray" : d.backups.ok < d.backups.total ? "amber" : "green"} testid="stat-backups" />
        <Tile icon={ShieldCheck} label="Security score" value={d.security.score != null ? `${d.security.score} of 100` : "None yet"} sub={d.security.weak ? `${d.security.weak} weak` : ""} tone={d.security.score == null ? "gray" : d.security.score >= 75 ? "green" : d.security.score >= 60 ? "amber" : "red"} testid="stat-security" />
        <Tile icon={IndianRupee} label="Cost a year" value={inr(d.yearly)} sub="Everything we pay for" tone="violet" testid="stat-cost" className="col-span-2 lg:col-span-1" />
      </div>

      {d.suggestions > 0 && d.can_manage && (
        <button type="button" onClick={onSuggest} className="w-full flex items-center gap-3 rounded-xl border border-orange-200 bg-[#FFF7ED] px-4 py-3 text-left" data-testid="infra-suggest-strip">
          <Lightbulb className="h-4 w-4 text-[#F26B21] shrink-0" />
          <span className="text-sm text-gray-800 flex-1">{d.suggestions === 1 ? "1 thing dotindot already knows about isn't" : `${d.suggestions} things dotindot already knows about aren't`} tracked here yet.</span>
          <span className="text-sm font-semibold text-[#C2410C] whitespace-nowrap">Look at {d.suggestions === 1 ? "it" : "them"}</span>
        </button>
      )}

      <Section title={awake.length ? "Needs attention" : "Nothing needs attention"} testid="infra-attention"
        sub={awake.length ? [d.attention.critical && `${d.attention.critical} urgent`, d.attention.warning && `${d.attention.warning} soon`, d.attention.info && `${d.attention.info} to know`].filter(Boolean).join(", ") : ""}
        action={<button type="button" onClick={() => onTab("alerts")} className="text-xs font-semibold text-[#C2410C] whitespace-nowrap">All alerts</button>}>
        {awake.length === 0 ? (
          <div className="flex items-center gap-3 px-4 pb-4 text-sm text-gray-600"><CircleCheck className="h-5 w-5 text-emerald-600 shrink-0" />Websites are checked every 5 minutes. You'll get an alert the moment something is wrong.</div>
        ) : (
          <div className="divide-y divide-gray-100">
            {shown.map((a) => <AlertRow key={a.id} a={a} canManage={d.can_manage} onChanged={reload} />)}
            {awake.length > 5 && <button type="button" onClick={() => setMore((x) => !x)} className="w-full py-3 text-xs font-semibold text-[#C2410C]" data-testid="attention-more">{more ? "Show fewer" : `Show ${awake.length - 5} more`}</button>}
          </div>
        )}
      </Section>

      <Section title="Health of everything" sub="The ones with a problem come first" testid="infra-health"><Board rows={d.board} /></Section>

      <div className="grid lg:grid-cols-2 gap-5">
        <ComingUp rows={d.upcoming} />
        <ChartCard title="Renewal costs, next 12 months" sub={costs ? "What we pay, in the month it's due" : ""} testid="infra-months" rows={costs ? months : []} empty="Add prices to see what's coming."
          columns={[{ key: "key", label: "Month", format: (v) => fmtDate(`${v}-01`, { month: "short", year: "numeric" }) }, { key: "count", label: "Renewals" }, { key: "value", label: "Cost", format: (v) => inr(v) }]}>
          <SpecChart spec={{ type: "bar", title: "Renewal costs", data: months, keys: ["value"], names: { value: "Due" }, fmt: "money" }} height={Math.max(240, Math.min(7, d.upcoming.length) * 62 - 40)} />
        </ChartCard>
      </div>

      {d.servers.length > 0 && <Servers rows={d.servers} />}

      {d.by_provider.length > 1 && (
        <ChartCard title="Cost a year by company" testid="infra-by-provider" rows={d.by_provider} columns={[{ key: "name", label: "Company" }, { key: "value", label: "A year", format: (v) => inr(v) }]}>
          <SpecChart spec={{ type: "hbar", title: "Cost a year", data: d.by_provider, names: { value: "A year" }, fmt: "money" }} />
        </ChartCard>
      )}
    </div>
  );
}
