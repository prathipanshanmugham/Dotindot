import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { formatINR } from "@/lib/api";
import { labelize } from "@/components/Badges";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { ShareMeter } from "@/components/ReportChart";
import { Boxes, Users, ShieldAlert, RefreshCw, Activity } from "lucide-react";

const Tile = ({ icon: Icon, title, link, children, testid }) => (
  <Card className="border-gray-200/80 shadow-sm" data-testid={testid}>
    <CardHeader className="pb-2 flex-row items-center justify-between space-y-0">
      <CardTitle className="text-sm font-semibold flex items-center gap-2"><Icon className="h-4 w-4 text-[#F26B21]" /> {title}</CardTitle>
      {link && <Link to={link} className="tap-pad text-[11px] font-semibold text-[#F26B21] hover:underline">View</Link>}
    </CardHeader>
    <CardContent className="pt-0">{children}</CardContent>
  </Card>
);

const Row = ({ label, value, tone }) => (
  <div className="flex items-center justify-between py-1 text-sm"><span className="text-gray-500">{label}</span><span className={`font-mono font-bold ${tone || "text-gray-900"}`}>{value}</span></div>
);

/** A labelled share (x of y) with its bar. */
const Share = ({ label, part, whole, testid }) => {
  const pct = whole ? Math.round((part / whole) * 100) : null;
  return (
    <div className="py-1.5" data-testid={testid}>
      <div className="flex items-center justify-between text-sm"><span className="text-gray-500">{label}</span>
        <span className="font-mono font-bold text-gray-900">{whole ? `${part} of ${whole}` : "—"}</span></div>
      <div className="mt-1"><ShareMeter value={pct} label={label} /></div>
    </div>
  );
};

/** People per location as short bars, longest first. */
const PeopleBars = ({ rows }) => {
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <div className="space-y-1.5 mt-1">
      {[...rows].sort((a, b) => b.count - a.count).map((b) => (
        <div key={b.branch} className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)_2rem] items-center gap-2 text-xs">
          <span className="text-gray-600 truncate">{b.branch}</span>
          <div className="h-2 rounded-r bg-transparent"><div className="h-full rounded-r" style={{ width: `${Math.max(4, (b.count / max) * 100)}%`, background: "#F26B21" }} /></div>
          <span className="font-mono font-semibold text-gray-900 text-right">{b.count}</span>
        </div>
      ))}
    </div>
  );
};

export const CeoExtras = () => {
  const [x, setX] = useState(null);
  useEffect(() => { api.get("/dashboard/ceo").then((r) => setX(r.data)).catch(() => {}); }, []);
  if (!x) return null;
  return (
    <>
      <div className={`grid grid-cols-1 md:grid-cols-2 ${x.scoped ? "" : "lg:grid-cols-4"} gap-4`} data-testid="ceo-extras">
        <Tile icon={Boxes} title="Assets" link="/assets" testid="ceo-assets-card">
          <Row label="Total value" value={formatINR(x.assets.value)} />
          <Share label="In use" part={x.assets.in_use} whole={x.assets.count} testid="ceo-assets-in-use" />
          <Row label="Maintenance due (30d)" value={x.assets.maintenance_due} tone={x.assets.maintenance_due ? "text-amber-600" : "text-emerald-600"} />
        </Tile>
        <Tile icon={Users} title="Employees" link="/employees" testid="ceo-employees-card">
          <Row label="Headcount" value={x.employees.headcount} />
          {x.employees.by_branch.length > 0 && <PeopleBars rows={x.employees.by_branch} />}
        </Tile>
        {x.security && <Tile icon={ShieldAlert} title="Password & security health" link="/passwords" testid="ceo-security-card">
          <Row label="Vault entries" value={x.security.entries} />
          <Share label="With 2FA" part={x.security.entries - x.security.without_2fa} whole={x.security.entries} testid="ceo-security-2fa" />
          <Share label="Changed on time" part={x.security.entries - x.security.overdue_changes} whole={x.security.entries} testid="ceo-security-rotation" />
        </Tile>}
        {x.renewals && <Tile icon={RefreshCw} title="Subscription renewals (30d)" link="/finance/subscriptions" testid="ceo-renewals-card">
          {x.renewals.items.length === 0 && <p className="text-sm text-gray-400">Nothing renewing soon.</p>}
          {x.renewals.items.map((s, i) => <Row key={i} label={`${s.name} · ${s.date}`} value={formatINR(s.cost)} />)}
        </Tile>}
      </div>
      {x.critical_feed && <Card className="border-gray-200/80 shadow-sm" data-testid="ceo-critical-feed">
        <CardHeader className="pb-2"><CardTitle className="text-sm font-semibold flex items-center gap-2"><Activity className="h-4 w-4 text-[#F26B21]" /> Recent critical activity</CardTitle></CardHeader>
        <CardContent className="pt-0 divide-y divide-gray-100">
          {x.critical_feed.length === 0 && <p className="text-sm text-gray-400 py-2">No critical actions recorded.</p>}
          {x.critical_feed.map((a, i) => (
            <div key={i} className="flex items-center justify-between gap-3 py-2 text-sm">
              <span className="truncate"><span className="font-semibold text-gray-800">{a.user_name}</span> <Badge variant="outline" className="text-[10px] mx-1">{labelize(a.action)}</Badge> <span className="text-gray-500">{a.entity_name}</span></span>
              <span className="text-[11px] text-gray-400 shrink-0">{new Date(a.timestamp).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}</span>
            </div>
          ))}
        </CardContent>
      </Card>}
    </>
  );
};
