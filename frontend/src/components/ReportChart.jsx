// Draws a chart from the chart spec the API sends with a report (the PDF export draws the same spec: backend/pdf_charts.py).
// spec: { type: line | area | bar | stacked | hbar | bridge | donut, title, sub, data: [{ name, <key>: number }], keys, names, colors,
//         fmt: money | pct | num, wide }
// Rules (the app's data-viz rules): one value axis, colour follows the series in a fixed order (one series = brand orange),
// thin marks with rounded data ends, hairline grid, a legend for two or more series, tooltips on hover.
import { useEffect, useState } from "react";
import { ResponsiveContainer, ComposedChart, BarChart, Bar, Line, Area, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine, Cell, LabelList } from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { SERIES, BRAND, AXIS, GRID, TipBox, LegendRow } from "@/components/ChartCard";
import { labelize } from "@/components/Badges";
import { inrShort } from "@/components/kit";
import { formatINR } from "@/lib/api";

export const fmtValue = (v, fmt, full = false) => {
  if (v === null || v === undefined || v === "") return "—";
  const n = Number(v);
  if (fmt === "money") return full ? (n < 0 ? "−" : "") + formatINR(Math.round(Math.abs(n))) : inrShort(n);
  if (fmt === "pct") return `${Math.round(n * 10) / 10}%`;
  return Math.abs(n) >= 10000 && !full ? `${Math.round(n / 1000)}K` : n.toLocaleString("en-IN", { maximumFractionDigits: 1 });
};

const nameOf = (spec, k) => spec.names?.[k] || (k === "value" ? spec.title : labelize(k));
export const colorsFor = (spec) => {
  const keys = spec.keys || ["value"];
  const given = spec.colors || {};
  if (keys.length === 1) return { [keys[0]]: given[keys[0]] || BRAND };
  return Object.fromEntries(keys.map((k, i) => [k, given[k] || SERIES[i % SERIES.length]]));
};
const cut = (s, n) => (s && s.length > n ? `${s.slice(0, n - 1)}…` : s);

const useNarrow = () => {
  const [narrow, setNarrow] = useState(typeof window !== "undefined" && window.innerWidth < 640);
  useEffect(() => {
    const on = () => setNarrow(window.innerWidth < 640);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return narrow;
};

const Empty = ({ h = 160 }) => <div className="flex items-center justify-center text-sm text-gray-400" style={{ height: h }}>No data for this period.</div>;
const hasData = (rows, keys) => rows.some((r) => keys.some((k) => r[k] !== null && r[k] !== undefined && Number(r[k]) !== 0));

/** line · area · bar (grouped) · stacked (positive and negative parts) — one value axis. */
const Cartesian = ({ spec, height, narrow }) => {
  const keys = spec.keys || ["value"];
  const cols = colorsFor(spec);
  const rows = spec.data || [];
  if (!rows.length || !hasData(rows, keys)) return <Empty h={height} />;
  const t = spec.type;
  const dots = rows.length <= 14;
  const negOnly = (k) => rows.every((r) => !r[k] || r[k] <= 0);
  return (
    <>
      <div style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={rows} margin={{ top: 8, right: 10, bottom: 0, left: 0 }} stackOffset={t === "stacked" ? "sign" : undefined} barGap={2}>
            <CartesianGrid vertical={false} stroke={GRID} />
            <XAxis dataKey="name" tick={AXIS} axisLine={false} tickLine={false} interval="preserveStartEnd" minTickGap={narrow ? 4 : 10} />
            <YAxis tick={AXIS} axisLine={false} tickLine={false} width={narrow ? 46 : 58} tickFormatter={(v) => fmtValue(v, spec.fmt)} allowDecimals={spec.fmt === "pct"} />
            {(t === "stacked" || rows.some((r) => keys.some((k) => r[k] < 0))) && <ReferenceLine y={0} stroke="#D1D5DB" />}
            <Tooltip cursor={t === "line" || t === "area" ? { stroke: "#D1D5DB" } : { fill: "#F9FAFB" }} content={({ active, payload, label }) => active && payload?.length ? (
              <TipBox title={label} items={keys.map((k) => ({ label: nameOf(spec, k), color: cols[k], value: fmtValue(payload[0].payload[k], spec.fmt, true) }))} />
            ) : null} />
            {(t === "line" || t === "area" ? [...keys].reverse() : keys).map((k) => {   // lines: the first series is drawn last, so it sits on top
              const i = keys.indexOf(k);
              if (t === "line") return <Line key={k} type="monotone" dataKey={k} name={nameOf(spec, k)} stroke={cols[k]} strokeWidth={2} connectNulls={false}
                dot={dots ? { r: 3, strokeWidth: 0, fill: cols[k] } : false} activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2 }} isAnimationActive={false} />;
              if (t === "area") return <Area key={k} type="monotone" dataKey={k} name={nameOf(spec, k)} stroke={cols[k]} strokeWidth={2} fill={cols[k]} fillOpacity={0.1}
                dot={false} activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2 }} isAnimationActive={false} />;
              const stacked = t === "stacked";
              const top = !stacked || i === keys.length - 1 || negOnly(k) || negOnly(keys[i + 1]);
              return <Bar key={k} dataKey={k} name={nameOf(spec, k)} fill={cols[k]} stackId={stacked ? "s" : undefined} maxBarSize={stacked || keys.length === 1 ? 24 : 14}
                radius={!top ? 0 : negOnly(k) ? [0, 0, 4, 4] : [4, 4, 0, 0]} stroke={stacked ? "#fff" : undefined} strokeWidth={stacked ? 1.5 : 0} isAnimationActive={false} />;
            })}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      {keys.length > 1 && <LegendRow items={keys.map((k) => ({ label: nameOf(spec, k), color: cols[k] }))} />}
    </>
  );
};

/** Ranked horizontal bars with the value at each tip. */
const HBars = ({ spec, narrow }) => {
  const rows = (spec.data || []).filter((r) => r.value !== null && r.value !== undefined);
  if (!rows.length || !rows.some((r) => r.value)) return <Empty h={120} />;
  const color = spec.colors?.value || BRAND;
  const longest = Math.max(...rows.map((r) => String(r.name).length));
  const labelW = Math.min(narrow ? 118 : 190, Math.max(64, longest * 7.1 + 14));
  return (
    <div style={{ height: rows.length * 30 + 10 }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} layout="vertical" margin={{ top: 2, right: 58, bottom: 2, left: 0 }} barCategoryGap={8}>
          <XAxis type="number" hide domain={[0, "dataMax"]} />
          <YAxis type="category" dataKey="name" tick={{ ...AXIS, fill: "#374151" }} axisLine={{ stroke: "#E5E7EB" }} tickLine={false} width={labelW}
            tickFormatter={(v) => cut(String(v), Math.floor((labelW - 8) / 6.6))} interval={0} />
          <Tooltip cursor={{ fill: "#F9FAFB" }} content={({ active, payload }) => active && payload?.length ? (
            <TipBox title={payload[0].payload.name} items={[{ label: spec.names?.value || spec.title, color, value: fmtValue(payload[0].payload.value, spec.fmt, true) }]} />
          ) : null} />
          <Bar dataKey="value" fill={color} radius={[0, 4, 4, 0]} maxBarSize={14} isAnimationActive={false}>
            <LabelList dataKey="value" position="right" formatter={(v) => fmtValue(v, spec.fmt)} style={{ fontSize: 11, fill: "#111827", fontWeight: 600 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
};

/** Bridge: the start total, each rise and fall, then the end total. */
const Bridge = ({ spec, height, narrow }) => {
  const src = spec.data || [];
  if (!src.length || !src.some((r) => r.value)) return <Empty h={height} />;
  const col = { total: "#94A3B8", up: "#2a78d6", down: "#e34948", ...(spec.colors || {}) };
  let run = 0;
  const rows = src.map((r) => {
    const v = Number(r.value) || 0;
    if (r.kind === "total") { run = v; return { ...r, base: 0, size: v, label: fmtValue(v, spec.fmt) }; }
    const a = run, b = run + v;
    run = b;
    return { ...r, base: Math.min(a, b), size: Math.abs(v), label: v ? `${v > 0 ? "+" : ""}${fmtValue(v, spec.fmt)}` : "0" };
  });
  return (
    <div style={{ height }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 18, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="name" tick={AXIS} axisLine={false} tickLine={false} interval={0} />
          <YAxis tick={AXIS} axisLine={false} tickLine={false} width={narrow ? 46 : 58} tickFormatter={(v) => fmtValue(v, spec.fmt)} />
          <Tooltip cursor={{ fill: "#F9FAFB" }} content={({ active, payload }) => active && payload?.length ? (
            <TipBox title={payload[0].payload.name} items={[{ label: payload[0].payload.kind === "total" ? "MRR" : "Change", color: col[payload[0].payload.kind],
              value: payload[0].payload.kind === "total" ? fmtValue(payload[0].payload.value, spec.fmt, true) : `${payload[0].payload.value > 0 ? "+" : ""}${fmtValue(payload[0].payload.value, spec.fmt, true)}` }]} />
          ) : null} />
          <Bar dataKey="base" stackId="w" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="size" stackId="w" radius={[3, 3, 3, 3]} maxBarSize={44} isAnimationActive={false}>
            {rows.map((r, i) => <Cell key={i} fill={col[r.kind] || BRAND} />)}
            <LabelList dataKey="label" position="top" style={{ fontSize: 11, fill: "#111827", fontWeight: 600 }} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
};

/** Part-to-whole as one segmented bar (up to six parts; the rest folds into Other) with a legend. */
const Segmented = ({ spec }) => {
  let parts = (spec.data || []).filter((r) => Number(r.value) > 0).sort((a, b) => b.value - a.value);
  if (!parts.length) return <Empty h={80} />;
  if (parts.length > 6) parts = [...parts.slice(0, 5), { name: "Other", value: parts.slice(5).reduce((s, r) => s + r.value, 0) }];
  const total = parts.reduce((s, r) => s + Number(r.value), 0);
  return (
    <div className="pt-2" data-testid="segmented-bar">
      <div className="flex h-7 w-full gap-[2px]" role="img" aria-label={parts.map((p) => `${p.name} ${Math.round((p.value / total) * 100)}%`).join(", ")}>
        {parts.map((p, i) => {
          const share = (p.value / total) * 100;
          return (
            <div key={p.name} title={`${p.name}: ${fmtValue(p.value, spec.fmt, true)} (${Math.round(share)}%)`} className="h-full rounded-[4px] flex items-center px-1.5 overflow-hidden min-w-[3px]"
              style={{ width: `${share}%`, background: SERIES[i] }}>
              {share >= 12 && <span className={`text-[11px] font-semibold ${i === 3 ? "text-gray-900" : "text-white"}`}>{Math.round(share)}%</span>}
            </div>
          );
        })}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-600 mt-3">
        {parts.map((p, i) => (
          <span key={p.name} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: SERIES[i] }} />
            {p.name} <span className="font-mono text-gray-900">{fmtValue(p.value, spec.fmt)}</span></span>
        ))}
      </div>
    </div>
  );
};

export function SpecChart({ spec, height = 220 }) {
  const narrow = useNarrow();
  if (spec.type === "hbar") return <HBars spec={spec} narrow={narrow} />;
  if (spec.type === "bridge") return <Bridge spec={spec} height={height} narrow={narrow} />;
  if (spec.type === "donut") return <Segmented spec={spec} />;
  return <Cartesian spec={spec} height={height} narrow={narrow} />;
}

/** A report chart in its card: title, a one-line note, the chart. */
export function ReportChartCard({ spec, testid, height }) {
  return (
    <Card className={`border-gray-200/80 shadow-sm min-w-0 ${spec.wide ? "lg:col-span-2" : ""}`} data-testid={testid}>
      <CardHeader className="pb-2 space-y-0">
        <CardTitle className="text-sm font-semibold text-gray-800">{spec.title}</CardTitle>
        {spec.sub && <p className="text-xs text-gray-500 mt-0.5">{spec.sub}</p>}
      </CardHeader>
      <CardContent className="min-w-0">
        <SpecChart spec={spec} height={height || (spec.wide ? 240 : 220)} />
      </CardContent>
    </Card>
  );
}

/** A tiny trend line for a headline tile: the history in a quiet grey, the latest point in brand orange. Gaps stay gaps. */
export function Sparkline({ values, label, width = 112, height = 34 }) {
  const pts = (values || []).map((v) => (v === null || v === undefined ? null : Number(v)));
  const real = pts.filter((v) => v !== null);
  if (real.length < 2) return null;
  const lo = Math.min(...real, 0), hi = Math.max(...real);
  const span = hi - lo || 1;
  const P = 4;
  const x = (i) => P + (i * (width - 2 * P)) / Math.max(pts.length - 1, 1);
  const y = (v) => height - P - ((v - lo) / span) * (height - 2 * P);
  const runs = [];
  let cur = [];
  pts.forEach((v, i) => { if (v === null) { if (cur.length) runs.push(cur); cur = []; } else cur.push([x(i), y(v)]); });
  if (cur.length) runs.push(cur);
  const lastI = pts.map((v, i) => (v === null ? -1 : i)).filter((i) => i >= 0).pop();
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="shrink-0" role="img" aria-label={label}>
      {runs.map((r, i) => r.length > 1
        ? <polyline key={i} points={r.map((p) => p.join(",")).join(" ")} fill="none" stroke="#CBD5E1" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        : <circle key={i} cx={r[0][0]} cy={r[0][1]} r="1.6" fill="#CBD5E1" />)}
      <circle cx={x(lastI)} cy={y(pts[lastI])} r="3.5" fill={BRAND} stroke="#fff" strokeWidth="1.5" />
    </svg>
  );
}

/** A share out of 100% as a bar: the fill in brand orange on a lighter track of the same hue. */
export function ShareMeter({ value, label }) {
  const v = value === null || value === undefined ? null : Math.max(0, Math.min(100, Number(value)));
  return (
    <div className="h-2 w-full rounded-full bg-orange-100 overflow-hidden" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={v ?? undefined} aria-label={label}>
      {v !== null && <div className="h-full rounded-full" style={{ width: `${Math.max(v, 2)}%`, background: BRAND }} />}
    </div>
  );
}
