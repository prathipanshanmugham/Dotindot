import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import api, { formatINR } from "@/lib/api";
import { labelize } from "@/components/Badges";
import { Card, CardContent } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useBranchOptions } from "@/components/BranchFilter";
import { saveBlobResponse } from "@/components/ExportMenu";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { DashboardSwitcher } from "@/components/DashboardSwitcher";
import { CeoExtras } from "@/components/CeoExtras";
import LocationScores from "@/components/LocationScores";
import MorningSummary from "@/components/MorningSummary";
import { ChartCard, TipBox, LegendRow, SERIES, AXIS, GRID } from "@/components/ChartCard";
import { SpecChart, Sparkline, ShareMeter } from "@/components/ReportChart";
import { inrShort, fmtDate } from "@/components/kit";
import { ArrowUpRight, ArrowDownRight, Info, ArrowRight, Globe2, Building2, Download } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";

const PERIODS = [
  { value: "this_month", label: "This month" },
  { value: "quarter", label: "This quarter" },
  { value: "ytd", label: "Year to date" },
  { value: "last_6_months", label: "Last 6 months" },
];
const short = (ym) => new Date(`${ym}-01T00:00:00`).toLocaleDateString("en-IN", { month: "short" });
const cut = (s, n) => (s && s.length > n ? `${s.slice(0, n - 1)}…` : s);

const Delta = ({ change, invert = false, unit = "%", word = "vs before" }) => {
  if (change === null || change === undefined) return <span className="text-[11px] text-gray-400">nothing to compare</span>;
  if (change === 0) return <span className="text-[11px] text-gray-500">no change {word}</span>;
  const good = invert ? change < 0 : change > 0;
  const Icon = change > 0 ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-0.5 text-[11px] font-semibold ${good ? "text-emerald-700" : "text-red-600"}`}>
      <Icon className="h-3 w-3" aria-hidden /> {Math.abs(change)}{unit} {word}
    </span>
  );
};

/** A headline number: label, value, change and (optionally) a sparkline of the last six months or a share meter. */
const Tile = ({ label, value, sub, delta, spark, sparkLabel, meter, link, linkLabel, tooltip, testid }) => (
  <Card className="border-gray-200/80 shadow-sm min-w-0" data-testid={testid}>
    <CardContent className="p-4 sm:p-5">
      <div className="flex items-center gap-1.5 text-xs text-gray-500 font-medium">
        {label}
        {tooltip && <Info className="h-3 w-3 text-gray-300 cursor-help" title={tooltip} aria-label={tooltip} />}
      </div>
      <div className="text-xl sm:text-2xl font-bold tracking-tight text-gray-900 mt-1 break-words">{value}</div>
      {(delta || spark) && (
        <div className="flex flex-col items-start gap-1 sm:flex-row sm:items-end sm:justify-between sm:gap-2 mt-1 min-h-[22px]">
          <div className="min-w-0">{delta}</div>
          {spark && <Sparkline values={spark} label={sparkLabel || `${label}, last 6 months`} width={92} height={30} />}
        </div>
      )}
      {meter !== undefined && <div className="mt-2.5"><ShareMeter value={meter} label={label} /></div>}
      {(sub || link) && (
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 mt-2">
          <span className="text-[11px] text-gray-500 leading-snug">{sub}</span>
          {link && (
            <Link to={link} className="tap-pad text-[11px] font-semibold text-[#F26B21] hover:underline inline-flex items-center gap-0.5 shrink-0" data-testid={`${testid}-link`}>
              {linkLabel || "View"} <ArrowRight className="h-3 w-3" />
            </Link>
          )}
        </div>
      )}
    </CardContent>
  </Card>
);

/** Revenue and open pipeline per location, side by side on one rupee axis (the table view carries clients, projects and staff). */
const LocationBars = ({ rows }) => {
  const series = [{ key: "revenue", label: "Income this period", color: SERIES[0] }, { key: "pipeline_value", label: "Open pipeline", color: SERIES[1] }];
  return (
    <>
      <div style={{ height: Math.max(150, rows.length * 46 + 30) }} data-testid="ceo-branch-chart">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 16, bottom: 0, left: 0 }} barCategoryGap={10} barGap={2}>
            <CartesianGrid horizontal={false} stroke={GRID} />
            <XAxis type="number" tick={AXIS} axisLine={false} tickLine={false} tickFormatter={inrShort} />
            <YAxis type="category" dataKey="name" tick={{ ...AXIS, fill: "#374151" }} axisLine={false} tickLine={false} width={138} tickFormatter={(v) => cut(v, 21)} interval={0} />
            <Tooltip cursor={{ fill: "#F9FAFB" }} content={({ active, payload, label }) => active && payload?.length ? (
              <TipBox title={label} items={[...series.map((s) => ({ label: s.label, color: s.color, value: formatINR(Math.round(payload[0].payload[s.key] || 0)) })),
                { label: "Active clients", color: "#E5E7EB", value: payload[0].payload.clients_active }, { label: "Staff", color: "#E5E7EB", value: payload[0].payload.headcount }]} />
            ) : null} />
            {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.color} radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false} />)}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <LegendRow items={series} />
    </>
  );
};

export default function CeoDashboard() {
  const { user, hasPerm } = useAuth();
  const [period, setPeriod] = useState("this_month");
  const [d, setD] = useState(null);
  const [branches, setBranches] = useState([]);
  const [branch, setBranch] = useState("all");
  const [busy, setBusy] = useState(false);
  const [reports, setReports] = useState([]);
  const allLocations = useBranchOptions();
  const canReports = hasPerm("reports");
  // a location CEO picks between their own locations; the founder between all of them
  const mine = user?.role === "super_admin" || !(user?.ceo_of || []).length ? allLocations : allLocations.filter((b) => user.ceo_of.includes(b.id));
  const downloadReport = async () => {
    setBusy(true);
    try {
      const res = await api.get("/ceo/report.pdf", { params: { period, ...(branch !== "all" ? { branch } : {}) }, responseType: "blob" });
      saveBlobResponse(res, "ceo-report.pdf");
      toast.success("CEO report downloaded");
    } catch { toast.error("Couldn't make the report. Try again."); }
    setBusy(false);
  };

  useEffect(() => {
    setD(null);
    api.get("/ceo/dashboard", { params: { period, ...(branch !== "all" ? { branch } : {}) }, latest: true }).then((r) => setD(r.data)).catch(() => {});
  }, [period, branch]);

  useEffect(() => {
    api.get("/locations/compare").then((r) => setBranches(r.data)).catch(() => {});
    if (canReports) api.get("/reports/templates").then((r) => setReports(r.data.map((t) => t.key))).catch(() => {});
  }, [canReports]);

  if (!d)
    return <div className="h-64 flex items-center justify-center"><div className="h-7 w-7 rounded-full border-2 border-[#F26B21] border-t-transparent animate-spin" /></div>;

  const periodWord = PERIODS.find((p) => p.value === period)?.label.toLowerCase() || "this period";
  const m = d.margin, mrr = d.mrr, cac = d.cac;
  const six = m.trend.map((t) => ({ ...t, name: short(t.month) }));
  const bridgeRows = (mrr.bridge || []).map((b) => ({ ...b }));
  const regionRows = d.regions.by_region.map((r) => ({ name: r.region, value: r.revenue, clients: r.clients }));
  const stageRows = d.pipeline.by_stage.map((s) => ({ name: labelize(s.stage), value: s.value, count: s.count }));

  return (
    <div className="space-y-6 max-w-7xl" data-testid="ceo-dashboard">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-[10px] font-bold uppercase tracking-widest text-[#F26B21]">CEO report · {d.scope?.label || "All locations"}</div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-gray-900">Good to see you, {user.name.split(" ")[0]}</h1>
          <p className="text-sm text-gray-500 mt-0.5">{fmtDate(d.range.start)} – {fmtDate(d.range.end)} · compared with {fmtDate(d.prev_range.start)} – {fmtDate(d.prev_range.end)}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DashboardSwitcher current="ceo" />
          <Select value={branch} onValueChange={setBranch}>
            <SelectTrigger className="w-[190px]" data-testid="ceo-branch-filter"><Building2 className="h-3.5 w-3.5 text-[#F26B21] mr-1.5 shrink-0" /><span className="flex-1 text-left truncate"><SelectValue /></span></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{user?.role === "super_admin" || !(user?.ceo_of || []).length ? "All locations" : mine.length > 1 ? "All my locations" : mine[0]?.name || "My location"}</SelectItem>
              {mine.length > 1 || user?.role === "super_admin" ? mine.map((b) => <SelectItem key={b.id} value={b.id}>{b.name}</SelectItem>) : null}
            </SelectContent>
          </Select>
          <Select value={period} onValueChange={setPeriod}>
            <SelectTrigger className="w-[170px]" data-testid="ceo-period-select"><SelectValue /></SelectTrigger>
            <SelectContent>{PERIODS.map((p) => <SelectItem key={p.value} value={p.value}>{p.label}</SelectItem>)}</SelectContent>
          </Select>
          <Button variant="outline" onClick={downloadReport} disabled={busy} data-testid="ceo-report-pdf">
            <Download className="h-4 w-4 mr-1.5" /> {busy ? "Preparing…" : "Download report"}
          </Button>
        </div>
      </div>
      <MorningSummary branch={branch} />
      {d.team?.contribution !== null && d.team?.contribution !== undefined && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4" data-testid="ceo-location-pnl">
          <Tile label="Income" value={inrShort(m.income)} delta={<Delta change={m.income_change_pct} />} link="/finance/ledger" linkLabel="Ledger" testid="ceo-loc-income" />
          <Tile label="Location expenses" value={inrShort(m.expense)} link="/finance/ledger" linkLabel="Ledger" testid="ceo-loc-expense" />
          <Tile label="Team cost" value={inrShort(d.team.cost)} tooltip={d.team.formula} testid="ceo-loc-team" />
          <Tile label="Contribution" value={inrShort(d.team.contribution)} tooltip={d.team.formula} testid="ceo-loc-contribution" />
        </div>
      )}

      {/* Headline: recurring revenue, margin, pipeline */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <Tile label="MRR" value={formatINR(Math.round(mrr.value))} tooltip={mrr.formula} testid="ceo-mrr" spark={mrr.trend.map((t) => t.value)} sparkLabel="MRR, last 6 months"
          delta={<Delta change={mrr.growth_pct} word={periodWord} />} link={reports.includes("mrr-arr") ? "/reports?t=mrr-arr" : "/finance/revenue"} linkLabel={reports.includes("mrr-arr") ? "MRR & ARR report" : "MRR & ARR"} />
        <Tile label="ARR" value={formatINR(Math.round(mrr.arr))} tooltip="ARR = MRR × 12" testid="ceo-arr"
          sub={mrr.nrr_pct !== null && mrr.nrr_pct !== undefined ? `Net revenue retention ${mrr.nrr_pct}%` : "MRR × 12"} link="/clients" linkLabel="Clients" />
        <Tile label="Profit margin" value={m.value_pct !== null ? `${m.value_pct}%` : "—"} delta={<Delta change={m.change} unit=" pts" />} testid="ceo-margin"
          spark={m.trend.map((t) => t.margin_pct)} sparkLabel="Profit margin, last 6 months" link="/finance/ledger" linkLabel="Ledger" />
        <Tile label="Open pipeline" value={inrShort(d.pipeline.total_value)} sub={`${d.pipeline.open_count} open leads`} link="/sales/pipeline" linkLabel="Pipeline" testid="ceo-pipeline" />
      </div>

      <LocationScores testid="ceo-location-scores" />

      {/* Trends */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <ChartCard title="Income and expenses" sub="Last 6 months, from the ledger" testid="ceo-margin-trend" rows={six}
          columns={[{ key: "name", label: "Month" }, { key: "income", label: "Income", format: (v) => formatINR(Math.round(v)) },
            { key: "expense", label: "Expenses", format: (v) => formatINR(Math.round(v)) }, { key: "margin_pct", label: "Margin", format: (v) => (v === null || v === undefined ? "—" : `${v}%`) }]}>
          <SpecChart height={230} spec={{ type: "bar", fmt: "money", data: six, keys: ["income", "expense"], names: { income: "Income", expense: "Expenses" } }} />
        </ChartCard>
        <ChartCard title={`How MRR changed ${periodWord}`} sub="New and growing clients, minus shrinking and leaving ones" testid="ceo-mrr-bridge" rows={bridgeRows}
          columns={[{ key: "name", label: "Step" }, { key: "value", label: "MRR", format: (v, r) => (r.kind === "total" ? formatINR(Math.round(v)) : `${v > 0 ? "+" : v < 0 ? "−" : ""}${formatINR(Math.round(Math.abs(v)))}`) }]}>
          <SpecChart height={230} spec={{ type: "bridge", fmt: "money", data: bridgeRows }} />
        </ChartCard>
        <ChartCard title="Recurring revenue (MRR)" sub="Last 6 months, from recurring projects and maintenance plans" testid="ceo-mrr-trend" rows={mrr.trend}
          columns={[{ key: "month", label: "Month", format: (v) => short(v) }, { key: "value", label: "MRR", format: (v) => formatINR(Math.round(v)) }]}>
          <SpecChart height={210} spec={{ type: "area", fmt: "money", title: "MRR", data: mrr.trend.map((t) => ({ name: short(t.month), value: t.value })) }} />
        </ChartCard>
        <ChartCard title="Pipeline by stage" sub={`${d.pipeline.open_count} open leads`} testid="ceo-pipeline-chart" rows={stageRows}
          columns={[{ key: "name", label: "Stage" }, { key: "count", label: "Leads" }, { key: "value", label: "Value", format: (v) => formatINR(Math.round(v)) }]}
          actions={<Link to="/sales/pipeline" className="text-xs font-semibold text-[#F26B21] whitespace-nowrap" data-testid="ceo-pipeline-drill">Open board</Link>}>
          <SpecChart spec={{ type: "hbar", fmt: "money", title: "Pipeline value", data: stageRows }} />
        </ChartCard>
      </div>

      {/* Unit economics */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <Tile label="Cost to win a client" value={cac.value !== null ? inrShort(cac.value) : "—"} delta={<Delta change={cac.change_pct} invert />} tooltip={cac.formula} testid="ceo-cac"
          spark={(cac.trend || []).map((t) => t.value)} sparkLabel="Customer acquisition cost, last 6 months"
          sub={`${inrShort(cac.marketing_spend)} spend · ${cac.new_clients_won} new`} link={reports.includes("cac") ? "/reports?t=cac" : "/finance/marketing"} linkLabel={reports.includes("cac") ? "CAC report" : "Marketing"} />
        <Tile label="Clients kept" value={`${d.retention.retained_pct}%`} meter={d.retention.retained_pct} tooltip={d.retention.label} testid="ceo-retention"
          sub={`${d.retention.churned} of ${d.retention.total_clients} left`} link="/clients" linkLabel="Clients" />
        <Tile label="Revenue per person" value={inrShort(d.revenue_per_employee.value)} delta={<Delta change={d.revenue_per_employee.change_pct} />} tooltip={d.revenue_per_employee.formula}
          testid="ceo-rpe" sub={`${d.revenue_per_employee.headcount} people`} link="/finance/employees" linkLabel="Ranking" />
        <Tile label="Team on active projects" value={`${d.utilization.rate_pct}%`} meter={d.utilization.rate_pct} tooltip={d.utilization.formula} testid="ceo-utilization"
          sub={`${d.utilization.utilized} of ${d.utilization.headcount} people`} link="/projects" linkLabel="Projects" />
      </div>

      {/* Where the money comes from */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
        <ChartCard title={<span className="flex items-center gap-2"><Globe2 className="h-4 w-4 text-[#F26B21]" /> Income by region</span>} sub={`Client income ${periodWord}`}
          testid="ceo-global-panel" rows={regionRows} empty="No regional income in this period."
          columns={[{ key: "name", label: "Region" }, { key: "value", label: "Income", format: (v) => formatINR(Math.round(v)) }, { key: "clients", label: "Clients" }]}
          actions={<Link to="/clients" className="text-xs font-semibold text-[#F26B21] whitespace-nowrap">Clients</Link>}>
          <div data-testid="ceo-region-chart"><SpecChart spec={{ type: "hbar", fmt: "money", title: "Income", data: regionRows }} /></div>
        </ChartCard>
        <ChartCard title={<span className="flex items-center gap-2"><Building2 className="h-4 w-4 text-[#F26B21]" /> Performance by location</span>} sub="Income this period and open pipeline"
          testid="ceo-branch-panel" rows={branches} empty="No locations set up yet."
          columns={[{ key: "name", label: "Location" }, { key: "revenue", label: "Income", format: (v) => formatINR(Math.round(v || 0)) },
            { key: "pipeline_value", label: "Pipeline", format: (v) => formatINR(Math.round(v || 0)) }, { key: "clients_active", label: "Clients" },
            { key: "projects_active", label: "Projects" }, { key: "headcount", label: "Staff" }]}
          actions={<Link to="/locations" className="text-xs font-semibold text-[#F26B21] whitespace-nowrap">Locations</Link>}>
          <LocationBars rows={branches} />
        </ChartCard>
      </div>

      <CeoExtras />
      <p className="text-[11px] text-gray-400" data-testid="ceo-value-note">Hover a chart for exact numbers, or use “Show as table”. A dash means there is nothing to measure yet.</p>
    </div>
  );
}
