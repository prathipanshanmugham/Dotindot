// One domain, hosting plan, server or service (/infra/:id): renewal, health, usage, backups, security checks and its story.
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { ResponsiveContainer, ComposedChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ReferenceLine } from "recharts";
import { ArrowLeft, RefreshCw, Pencil, MoreHorizontal, ExternalLink, CircleCheck, TriangleAlert, OctagonAlert, Lightbulb, Clock, ChevronDown, CalendarClock, Activity, ShieldCheck, DatabaseBackup, Terminal, KeyRound, Globe, Plus, CircleX, Info } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { useRecordDelete } from "@/components/RecordDelete";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Missing, Pill, PillTabs, Spinner, ago, fmtDate, fmtDateTime } from "@/components/kit";
import { AXIS, BRAND, GRID, LegendRow, SERIES, TipBox } from "@/components/ChartCard";
import { AgentDialog, BackupDialog, BeatDialog, ItemDialog, RenewedDialog, RestoreDialog, Ask } from "@/pages/infra/InfraDialogs";
import { AlertRow, KINDS, KindIcon, LevelPill, Meter, Row, SIGNALS, ScoreRing, Signal, UptimeStrip, gb, priceOf, upFor } from "@/pages/infra/InfraParts";

const GO = "bg-[#F26B21] hover:bg-[#E05A10] text-white";

const Panel = ({ icon: Icon, title, action, children, testid, className = "" }) => (
  <Card className={`border-gray-200/80 shadow-sm min-w-0 ${className}`} data-testid={testid}>
    <CardContent className="p-4 sm:p-5">
      <div className="flex items-center justify-between gap-3 mb-3">
        <h2 className="text-sm font-semibold text-gray-900 inline-flex items-center gap-2 min-w-0">{Icon && <Icon className="h-4 w-4 text-[#F26B21] shrink-0" />}{title}</h2>
        {action}
      </div>
      {children}
    </CardContent>
  </Card>
);
const Mini = (p) => <button type="button" className="text-xs font-semibold text-[#C2410C] whitespace-nowrap" {...p} />;

// ───────────── readings ─────────────
const SPANS = [["24h", "24 hours"], ["7d", "7 days"], ["30d", "30 days"], ["90d", "90 days"]];
const LINES = { cpu: ["Processor", SERIES[0]], ram: ["Memory", SERIES[1]], disk: ["Disk", SERIES[2]] };

const Readings = ({ item, version }) => {
  const web = item.kind === "domain";
  const [span, setSpan] = useState("24h");
  const [h, setH] = useState(null);
  useEffect(() => {
    let live = true;
    api.get(`/infra/items/${item.id}/history`, { params: { span } }).then((r) => live && setH(r.data)).catch((e) => live && toast.error(apiError(e)));
    return () => { live = false; };
  }, [item.id, span, version]);
  const rows = useMemo(() => (h?.points || []).map((p) => ({ ...p, t: new Date(p.at.length <= 10 ? `${p.at}T00:00:00` : p.at).getTime(), ...(web && p.ok === false ? { ms: null } : {}) })), [h, web]);
  const keys = web ? ["ms"] : Object.keys(LINES).filter((k) => rows.some((r) => r[k] !== null && r[k] !== undefined));
  const any = rows.some((r) => keys.some((k) => r[k] !== null && r[k] !== undefined));
  const down = web ? rows.filter((r) => r.ok === false) : [];
  const watched = (h?.days || []).filter((d) => d.uptime !== null).length;
  const tick = (t) => (span === "24h" ? new Date(t).toLocaleTimeString("en-IN", { hour: "numeric" }) : new Date(t).toLocaleDateString("en-IN", { day: "numeric", month: "short" }));
  return (
    <>
      {web && (
        <Panel icon={Activity} title="Uptime" testid="infra-uptime" action={h?.uptime_90 != null && <span className="text-sm font-semibold text-gray-900">{h.uptime_90}%<span className="font-normal text-gray-500"> {watched < 2 ? "today" : `in ${watched} days`}</span></span>}>
          {!h ? <Spinner className="h-16" /> : <UptimeStrip days={h.days} />}
        </Panel>
      )}
      <Panel icon={Activity} title={web ? "How fast it answers (milliseconds)" : "Processor, memory and disk"} testid="infra-readings">
        <PillTabs tabs={SPANS} value={span} onChange={setSpan} testid="infra-span" />
        {!h ? <Spinner className="h-52" /> : !any ? <p className="text-sm text-gray-500 py-16 text-center">{web ? "Readings appear here within the hour." : item.agent_on || item.account_id ? "Readings appear here soon." : "Connect its provider or install the agent to see readings."}</p> : (
          <div className="mt-4">
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={rows} margin={{ top: 6, right: 10, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke={GRID} />
                  <XAxis dataKey="t" type="number" scale="time" domain={["dataMin", "dataMax"]} tick={AXIS} axisLine={false} tickLine={false} tickFormatter={tick} minTickGap={36} />
                  <YAxis tick={AXIS} axisLine={false} tickLine={false} width={web ? 44 : 40} domain={web ? [0, "auto"] : [0, 100]} tickFormatter={(v) => (web ? v : `${v}%`)} />
                  <Tooltip cursor={{ stroke: "#D1D5DB" }} content={({ active, payload }) => active && payload?.length ? (
                    <TipBox title={payload[0].payload.at.length <= 10 ? fmtDate(payload[0].payload.at) : fmtDateTime(payload[0].payload.at)}
                      items={web ? [{ label: payload[0].payload.ok === false ? "Didn't answer" : "Answered in", color: payload[0].payload.ok === false ? "#DC2626" : BRAND, value: payload[0].payload.ms != null ? `${Math.round(payload[0].payload.ms)} ms` : "—" }]
                        : keys.map((k) => ({ label: LINES[k][0], color: LINES[k][1], value: payload[0].payload[k] != null ? `${Math.round(payload[0].payload[k])}%` : "—" }))} />
                  ) : null} />
                  {down.slice(0, 60).map((r) => <ReferenceLine key={r.t} x={r.t} stroke="#DC2626" strokeWidth={2} strokeOpacity={0.55} />)}
                  {keys.map((k) => <Line key={k} type="monotone" dataKey={k} stroke={web ? BRAND : LINES[k][1]} strokeWidth={2} dot={rows.length < 3 ? { r: 3 } : false} activeDot={{ r: 5, stroke: "#fff", strokeWidth: 2 }} connectNulls={!web} isAnimationActive={false} />)}
                </ComposedChart>
              </ResponsiveContainer>
            </div>
            {!web && keys.length > 1 && <LegendRow items={keys.map((k) => ({ label: LINES[k][0], color: LINES[k][1] }))} />}
            {down.length > 0 && <LegendRow items={[{ label: "Times it didn't answer", color: "#DC2626" }]} />}
          </div>
        )}
      </Panel>
    </>
  );
};

// ───────────── the security checklist ─────────────
const STATE = { fail: [OctagonAlert, "text-red-600", "Fix this"], warn: [TriangleAlert, "text-amber-600", "Improve this"], idea: [Lightbulb, "text-blue-600", "A good extra"], wait: [Clock, "text-gray-400", "Not checked yet"], pass: [CircleCheck, "text-emerald-600", "Fine"] };
const ORDER = { fail: 0, warn: 1, wait: 2, idea: 3, pass: 4 };
const TICK = { access: "Mark as checked", contact: "They're right", payment: "It works" };

const Check = ({ c, item, onConfirm }) => {
  const [Icon, cls, word] = STATE[c.state];
  return (
    <div className="flex items-start gap-3 py-3" data-testid={`check-${c.key}`} data-state={c.state}>
      <Icon className={`h-4 w-4 mt-0.5 shrink-0 ${cls}`} aria-label={word} />
      <div className="min-w-0 flex-1 sm:flex sm:items-start sm:gap-4">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium text-gray-900">{c.title}</div>
          {c.why && <p className="text-[13px] text-gray-600 [overflow-wrap:anywhere]">{c.why}</p>}
          {c.fix && <p className="text-[13px] text-gray-800 mt-1 [overflow-wrap:anywhere]"><span className="font-semibold">Do this: </span>{c.fix}</p>}
        </div>
        {TICK[c.key] && item.can_manage && c.state !== "pass" && <Button size="sm" variant="outline" className="shrink-0 mt-2 sm:mt-0" onClick={() => onConfirm(c.key)} data-testid={`confirm-${c.key}`}>{TICK[c.key]}</Button>}
      </div>
    </div>
  );
};

const Security = ({ item, onConfirm }) => {
  const [all, setAll] = useState(false);
  const [more, setMore] = useState(false);
  const rows = [...item.checks].sort((a, b) => ORDER[a.state] - ORDER[b.state] || b.weight - a.weight);
  const todo = rows.filter((c) => c.state === "fail" || c.state === "warn"), rest = rows.filter((c) => c.state !== "fail" && c.state !== "warn");
  const fails = todo.filter((c) => c.state === "fail").length, sc = item.score || {};
  const shown = more ? todo : todo.slice(0, 5);
  return (
    <Panel icon={ShieldCheck} title="Security and care" testid="infra-security">
      <div className="flex items-center gap-4">
        <ScoreRing score={sc} />
        <div className="min-w-0">
          <div className="text-sm font-semibold text-gray-900">{todo.length === 0 ? "Everything we can check is fine" : [fails && `${fails} to fix`, todo.length - fails > 0 && `${todo.length - fails} to improve`].filter(Boolean).join(", ")}</div>
          <p className="text-[13px] text-gray-600">{sc.value == null ? (item.kind === "server" ? "Connect this server to see its score." : "A score appears after the first checks.") : todo.length ? "The ones that matter most come first." : "In very good shape."}</p>
        </div>
      </div>
      {todo.length > 0 && <div className="divide-y divide-gray-100 mt-3 border-t border-gray-100">{shown.map((c) => <Check key={c.key} c={c} item={item} onConfirm={onConfirm} />)}</div>}
      {todo.length > 5 && <button type="button" onClick={() => setMore((x) => !x)} className="w-full py-3 text-xs font-semibold text-[#C2410C] border-t border-gray-100" data-testid="checks-todo-more">{more ? "Show fewer" : `Show ${todo.length - 5} more to improve`}</button>}
      {rest.length > 0 && (
        <div className="border-t border-gray-100">
          <button type="button" onClick={() => setAll((x) => !x)} aria-expanded={all} className="w-full flex items-center justify-between py-3 text-xs font-semibold text-gray-700" data-testid="checks-more">
            <span>{rest.filter((c) => c.state === "pass").length} fine{rest.some((c) => c.state !== "pass") ? `, ${rest.filter((c) => c.state !== "pass").length} optional or waiting` : ""}</span><ChevronDown className={`h-4 w-4 transition-transform ${all ? "rotate-180" : ""}`} />
          </button>
          {all && <div className="divide-y divide-gray-100">{rest.map((c) => <Check key={c.key} c={c} item={item} onConfirm={onConfirm} />)}</div>}
        </div>
      )}
    </Panel>
  );
};

// ───────────── the side column ─────────────
const Renewal = ({ item, onRenewed }) => {
  const d = item.days_left;
  const tone = d === null || d === undefined ? "text-gray-900" : d < 0 || (d <= 7 && !item.auto_renew) ? "text-red-700" : d <= 30 && !item.auto_renew ? "text-amber-700" : "text-gray-900";
  return (
    <Panel icon={CalendarClock} title="Renewal" testid="infra-renewal">
      {item.renews_on ? (
        <><div className={`text-2xl font-bold tracking-tight ${tone}`}>{d < 0 ? `${-d} days late` : d === 0 ? "Today" : d === 1 ? "Tomorrow" : `${d} days left`}</div>
          <p className="text-sm text-gray-600">{item.kind === "domain" ? "Expires" : "Renews"} {fmtDate(item.renews_on)}</p></>
      ) : <p className="text-sm text-gray-700">{item.rolling ? "Billed as you go, nothing to renew." : "No date yet. Add it to get reminders."}</p>}
      <div className="mt-3">
        <Row label="Auto-renew">{item.auto_renew === true ? "On" : item.auto_renew === false ? "Off, by hand" : "Not sure"}</Row>
        <Row label="Price">{priceOf(item)}</Row>
        {item.bills_on && item.auto_renew && <Row label="Charged on">{fmtDate(item.bills_on)}</Row>}
        <Row label="Who pays">{{ us: "We do", rebill: `We do, then bill ${item.client_name || "the client"}`, client: "The client" }[item.paid_by]}</Row>
        <Row label="Company">{item.provider_name}</Row>
      </div>
      {item.can_manage && !item.rolling && <Button onClick={onRenewed} variant={d !== null && d <= 30 && !item.auto_renew ? "default" : "outline"} className={`w-full mt-4 ${d !== null && d <= 30 && !item.auto_renew ? GO : ""}`} data-testid="infra-renewed-btn">It's renewed</Button>}
      {item.renewals?.length > 0 && (
        <div className="mt-4 text-xs text-gray-600 space-y-1">
          <div className="font-semibold text-gray-800">Earlier renewals</div>
          {[...item.renewals].reverse().slice(0, 4).map((r) => <div key={r.id} className="flex justify-between gap-3"><span>{fmtDate(r.at)}, {r.by}</span><span>until {fmtDate(r.to)}</span></div>)}
        </div>
      )}
    </Panel>
  );
};

const Backups = ({ item, on }) => {
  const b = item.backup || {};
  const s = item.signals.backup || {};
  return (
    <Panel icon={DatabaseBackup} title="Backups" testid="infra-backups" action={item.can_manage && <Mini onClick={() => on("backup")} data-testid="infra-log-backup">Log one</Mini>}>
      <Row label="Last good one">{b.last_ok_at ? <span title={fmtDateTime(b.last_ok_at)}>{s.state === "bad" ? <span className="font-semibold text-red-700">{ago(b.last_ok_at)}</span> : ago(b.last_ok_at)}</span> : "None seen yet"}</Row>
      <Row label="Should run">{b.every_hours ? ({ 6: "Every 6 hours", 12: "Every 12 hours", 24: "Every day", 168: "Every week", 720: "Every month" }[b.every_hours] || `Every ${b.every_hours} hours`) : "Not set"}</Row>
      {b.size_mb ? <Row label="Size">{gb(b.size_mb)}</Row> : null}
      {b.where && <Row label="Kept at">{b.where}</Row>}
      {b.source && <Row label="Seen by">{b.source}</Row>}
      <Row label="Restore tried">{b.restore_test ? `${fmtDate(b.restore_test.on)}, ${b.restore_test.by}` : "Never"}</Row>
      {item.can_manage && (
        <div className="flex flex-wrap gap-2 mt-3">
          <Button size="sm" variant="outline" onClick={() => on("restore")} data-testid="infra-restore-btn">I tried a restore</Button>
          <Button size="sm" variant="outline" onClick={() => on("beat")} data-testid="infra-beat-btn">{item.beat ? "New backup address" : "Backup address"}</Button>
        </div>
      )}
    </Panel>
  );
};

const DomainFacts = ({ item }) => {
  const r = item.registry || {}, dns = item.dns || {}, site = item.site || {}, cert = site.cert || {};
  return (
    <>
      {site.watch && (
        <Panel icon={Globe} title="Website" testid="infra-website" action={site.url && <a href={site.url} target="_blank" rel="noreferrer" className="text-xs font-semibold text-[#C2410C] inline-flex items-center gap-1">Open<ExternalLink className="h-3 w-3" /></a>}>
          <Row label="Right now">{!site.checked_at ? "Checking" : site.state === "down" ? <span className="font-semibold text-red-700">Down, {site.error}</span> : `Up, answered in ${site.ms} ms`}</Row>
          {site.since && <Row label={site.state === "down" ? "Down since" : "Up since"}>{fmtDateTime(site.since)}</Row>}
          <Row label="SSL certificate">{site.cert_ok === false ? <span className="font-semibold text-red-700">{site.cert_error}</span> : cert.expires_at ? `Until ${fmtDate(cert.expires_at)}` : ""}</Row>
          {cert.issuer && <Row label="Issued by">{cert.issuer}</Row>}
          {site.tls && <Row label="Encryption">{site.tls.replace("TLSv", "TLS ")}</Row>}
          <Row label="Runs on">{item.runs_on_name ? <Link to={`/infra/${item.runs_on}`} className="font-medium text-[#C2410C]">{item.runs_on_name}</Link> : "Somewhere else"}</Row>
          {site.keyword && <Row label="Must show">“{site.keyword}”</Row>}
        </Panel>
      )}
      <Panel icon={Info} title={item.subdomain ? "DNS" : "Domain and DNS"} testid="infra-dns">
        {!item.subdomain && <><Row label="Registered">{fmtDate(item.registered_on)}</Row>
          <Row label="Transfer lock">{(item.provider_info?.locked ?? r.locked) == null ? "Not known" : (item.provider_info?.locked ?? r.locked) ? "On" : "Off"}</Row></>}
        <Row label="Nameservers">{(dns.ns?.length ? dns.ns : r.ns || []).slice(0, 4).map((x) => <span key={x} className="block">{x}</span>)}</Row>
        <Row label="Points to">{dns.cname || (dns.a || []).slice(0, 3).join(", ")}</Row>
        <Row label="Mail goes to">{(dns.mx || []).slice(0, 3).map((x) => <span key={x} className="block">{x}</span>)}</Row>
        {item.provider_info?.dns_host && <Row label="DNS kept at">{item.provider_info.dns_host}</Row>}
        {r.error && <p className="text-xs text-gray-600 mt-2">The registry didn't answer last time: {r.error}</p>}
      </Panel>
    </>
  );
};

const Machine = ({ item, on, act }) => {
  const u = item.usage || {}, r = item.report || {};
  return (
    <>
      <Panel icon={Activity} title={item.kind === "server" ? "Right now" : "Space"} testid="infra-usage" action={u.at && <span className="text-xs text-gray-500">{ago(u.at)}</span>}>
        <div className="space-y-3">
          {item.kind === "server" && <><Meter label="Processor" value={u.cpu} warn={90} bad={95} note={item.cpus ? `${item.cpus} core${item.cpus === 1 ? "" : "s"}${r.load?.length ? `, load ${r.load.join(" ")}` : ""}` : ""} />
            <Meter label="Memory" value={u.ram} warn={90} bad={95} note={item.ram_mb ? `${gb(item.ram_mb)} in all` : ""} /></>}
          <Meter label="Disk" value={u.disk} note={[u.disk_name && `fullest: ${u.disk_name}`, item.disk_mb && `${gb(item.disk_mb)} in all`, u.disk_full_days && `full in about ${u.disk_full_days} days at this pace`].filter(Boolean).join(", ")} />
          {(r.disks || []).length > 1 && r.disks.filter((x) => x.t >= 2048).map((x) => <div key={x.m} className="flex justify-between text-xs text-gray-600"><span className="font-mono truncate">{x.m}</span><span>{gb(x.u)} of {gb(x.t)}</span></div>)}
        </div>
        {item.kind === "server" && (
          <div className="mt-3">
            <Row label="State">{item.silent ? <span className="font-semibold text-red-700">Not reporting since {fmtDateTime(item.seen_at)}</span> : item.agent_on || item.state === "running" || item.state === "active" ? "Running" : item.state || "Not known"}</Row>
            {u.uptime_s && <Row label="Running for">{upFor(u.uptime_s)}</Row>}
            <Row label="System">{item.os}</Row>
            {item.os_ends && <Row label="Gets fixes until">{fmtDate(item.os_ends)}</Row>}
          </div>
        )}
        <div className={item.kind === "server" ? "" : "mt-3"}><Row label="IP address">{item.ip}</Row></div>
        {item.location && <Row label="Data centre">{item.location}</Row>}
        {item.php && <Row label="PHP">{item.php}</Row>}
        {u.traffic_30d_mb ? <Row label="Traffic, 30 days">{gb(u.traffic_30d_mb)}</Row> : null}
      </Panel>

      {item.kind === "server" && r.services?.length > 0 && (
        <Panel icon={Terminal} title="Services" testid="infra-services">
          <div className="divide-y divide-gray-100 -my-1.5">
            {[...r.services].sort((a, b) => Number(a.ok) - Number(b.ok)).map((s) => {
              const muted = (item.muted || []).includes(s.name);
              return (
                <div key={`${s.kind}-${s.name}`} className="flex items-center gap-2.5 py-2 text-sm" data-testid={`service-${s.name}`}>
                  {s.ok ? <CircleCheck className="h-4 w-4 text-emerald-600 shrink-0" aria-label="Running" /> : <CircleX className={`h-4 w-4 shrink-0 ${muted ? "text-gray-400" : "text-red-600"}`} aria-label="Not running" />}
                  <span className="min-w-0 flex-1 truncate text-gray-900">{s.name}<span className="text-gray-500 text-xs"> {s.kind === "systemd" ? "" : s.kind}{!s.ok && s.note ? ` ${s.note}` : ""}</span></span>
                  {item.can_manage && (!s.ok || muted) && <Mini onClick={() => act(() => api.post(`/infra/items/${item.id}/service`, { service: s.name, watch: muted }), muted ? `${s.name} is watched again` : `No more alerts about ${s.name}`)} data-testid={`service-watch-${s.name}`}>{muted ? "Watch again" : "It's meant to be off"}</Mini>}
                </div>
              );
            })}
          </div>
        </Panel>
      )}

      {item.kind === "server" && (
        <Panel icon={Terminal} title="Server agent" testid="infra-agent">
          {item.agent_on ? (
            <><p className="text-sm text-gray-700">Reports every 5 minutes. Last heard {ago(item.seen_at)}.</p>
              {item.can_manage && <div className="flex gap-2 mt-3"><Button size="sm" variant="outline" onClick={() => on("agent")}>Install it again</Button><Button size="sm" variant="ghost" className="text-red-600" onClick={() => on("drop")} data-testid="infra-agent-drop">Disconnect</Button></div>}</>
          ) : (
            <><p className="text-sm text-gray-700">{item.agent ? "Waiting for its first report." : item.account_id ? "Its provider reports usage. The agent adds services, updates, SSH, firewall and the websites on it." : "One command shows its health, services, updates and firewall here."}</p>
              {item.can_manage && <Button size="sm" className={`mt-3 ${GO}`} onClick={() => on("agent")} data-testid="infra-agent-btn"><Plus className="h-3.5 w-3.5 mr-1.5" />Connect this server</Button>}</>
          )}
        </Panel>
      )}
    </>
  );
};

const Sites = ({ item, act }) => {
  if (!item.sites_here?.length && !item.sites_untracked?.length) return null;
  const add = (n) => act(() => api.post("/infra/items", { kind: "domain", name: n, client_id: item.client_id, branch_id: item.client_id ? null : item.branch_id, runs_on: item.id }), `${n} is watched from now on`);
  return (
    <Panel icon={Globe} title={`Websites on it (${item.sites_here.length + item.sites_untracked.length})`} testid="infra-sites">
      <div className="divide-y divide-gray-100 -my-1.5">
        {item.sites_here.map((s) => <Link key={s.id} to={`/infra/${s.id}`} className="flex items-center justify-between gap-3 py-2 text-sm group"><span className="truncate text-gray-900 group-hover:text-[#C2410C]">{s.name}</span><LevelPill level={s.level || "ok"} /></Link>)}
        {item.sites_untracked.map((n) => <div key={n} className="flex items-center justify-between gap-3 py-2 text-sm"><span className="truncate text-gray-600">{n}</span>{item.can_manage && <Mini onClick={() => add(n)} data-testid={`track-${n}`}>Watch it</Mini>}</div>)}
      </div>
    </Panel>
  );
};

const LOG = { alert: [OctagonAlert, "text-red-600"], warn: [TriangleAlert, "text-amber-600"], ok: [CircleCheck, "text-emerald-600"], renewed: [CalendarClock, "text-blue-600"], backup: [DatabaseBackup, "text-violet-600"], change: [RefreshCw, "text-amber-600"], note: [Info, "text-gray-400"] };
const Story = ({ log }) => {
  const [all, setAll] = useState(false);
  if (!log?.length) return null;
  return (
    <Panel icon={Clock} title="What happened" testid="infra-log">
      <ul className="space-y-3">
        {(all ? log : log.slice(0, 8)).map((l) => {
          const [Icon, cls] = LOG[l.kind] || LOG.note;
          return <li key={l.id} className="flex items-start gap-3 text-sm"><Icon className={`h-4 w-4 mt-0.5 shrink-0 ${cls}`} aria-hidden /><span className="min-w-0"><span className="block text-gray-800 [overflow-wrap:anywhere]">{l.text}</span><span className="block text-xs text-gray-500">{fmtDateTime(l.at)}{l.by && !l.text.includes(l.by) ? `, ${l.by}` : ""}</span></span></li>;
        })}
      </ul>
      {log.length > 8 && <button type="button" onClick={() => setAll((x) => !x)} className="mt-3 text-xs font-semibold text-[#C2410C]">{all ? "Show fewer" : "Show more"}</button>}
    </Panel>
  );
};

export default function InfraItemPage() {
  const { id } = useParams();
  const nav = useNavigate();
  const [item, setItem] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState("");                          // edit | renewed | backup | restore | agent | beat | drop
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const take = useCallback((d) => { setItem(d); setVersion((v) => v + 1); }, []);
  const load = useCallback(() => api.get(`/infra/items/${id}`).then((r) => { take(r.data); setError(""); }).catch((e) => setError(apiError(e))), [id, take]);
  useEffect(() => { setItem(null); setError(""); load(); }, [load]);
  const waiting = item && item.kind === "domain" && item.status === "active" && (!item.checked_at || item.checking);
  const awaited = item && item.kind === "server" && open === "agent";
  useEffect(() => {                                              // quick while the first look (or a new agent) is on its way, then once a minute
    const t = setInterval(() => { if (document.visibilityState === "visible") load(); }, waiting ? 2000 : awaited ? 4000 : 60000);
    return () => clearInterval(t);
  }, [load, waiting, awaited]);
  const act = async (fn, said) => {
    try { await fn(); if (said) toast.success(said); await load(); } catch (e) { toast.error(apiError(e)); }
  };
  const kit = useRecordDelete({ coll: "infra_items", permKey: "infra.delete", rows: item ? [item] : [], onDeleted: () => nav("/infra") });
  if (error && !item) return <Missing error={error} back="/infra" backLabel="Back to Domains & hosting" />;
  if (!item) return <Spinner />;
  const m = KINDS[item.kind];
  const check = async () => {
    setBusy(true);
    try { take((await api.post(`/infra/items/${id}/check`)).data); toast.success(item.kind === "domain" ? "Checked just now" : "Up to date"); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const confirm = (key) => act(() => api.post(`/infra/items/${id}/confirm`, { key }), "Marked as checked");
  const status = (s, said) => act(() => api.put(`/infra/items/${id}`, { status: s }), said);
  const saved = () => load();
  return (
    <div className="space-y-5 max-w-7xl" data-testid="infra-item">
      <div>
        <Link to={`/infra?tab=${m.tab}`} className="inline-flex items-center gap-1.5 text-xs font-semibold text-gray-600 hover:text-[#C2410C]"><ArrowLeft className="h-3.5 w-3.5" />{m.plural}</Link>
        <div className="flex flex-wrap items-start justify-between gap-3 mt-2">
          <div className="flex items-start gap-3 min-w-0 flex-1 basis-72">
            <KindIcon kind={item.kind} className="h-11 w-11" size={21} />
            <div className="min-w-0">
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-gray-900 [overflow-wrap:anywhere]" data-testid="infra-title">{item.name}</h1>
              <div className="flex flex-wrap items-center gap-2 mt-1.5">
                <LevelPill level={item.level || "ok"} />
                {item.client_id ? <Link to={`/clients/${item.client_id}`} className="inline-flex"><Pill tone="blue">{item.client_name}</Pill></Link> : <Pill>Ours</Pill>}
                {item.branch_name && <Pill>{item.branch_name}</Pill>}
                <span className="text-xs text-gray-500">{[item.plan && item.plan !== item.name ? item.plan : "", item.responsible_name ? `${item.responsible_name} looks after it` : "Nobody looks after it yet"].filter(Boolean).join(", ")}</span>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {(item.kind === "domain" || item.account_id) && <Button variant="outline" onClick={check} disabled={busy || waiting} data-testid="infra-check"><RefreshCw className={`h-4 w-4 mr-1.5 ${busy || waiting ? "animate-spin" : ""}`} />{busy || waiting ? "Checking…" : "Check now"}</Button>}
            {item.can_manage && <Button variant="outline" onClick={() => setOpen("edit")} data-testid="infra-edit"><Pencil className="h-4 w-4 sm:mr-1.5" /><span className="hidden sm:inline">Edit</span></Button>}
            {(item.can_manage || item.panel_url || item.login) && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button variant="outline" size="icon" aria-label="More" data-testid="infra-more"><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  {item.panel_url && <DropdownMenuItem asChild><a href={item.panel_url} target="_blank" rel="noreferrer"><ExternalLink className="h-3.5 w-3.5 mr-2" />Control panel</a></DropdownMenuItem>}
                  {item.login && <DropdownMenuItem onClick={() => nav("/passwords")}><KeyRound className="h-3.5 w-3.5 mr-2" />Login: {item.login.name}</DropdownMenuItem>}
                  {item.can_manage && <><DropdownMenuSeparator />
                    {item.status === "active" ? <DropdownMenuItem onClick={() => status("paused", "Paused. No checks and no alerts until you start it again.")} data-testid="infra-pause">Pause checks and alerts</DropdownMenuItem> : <DropdownMenuItem onClick={() => status("active", "Watched again")} data-testid="infra-resume">Start again</DropdownMenuItem>}
                    {item.status !== "ended" && <DropdownMenuItem onClick={() => status("ended", "Marked as ended")}>We don't use it any more</DropdownMenuItem>}</>}
                  {item.can_delete && <DropdownMenuItem onClick={() => kit.requestDelete(item)} className="text-red-600" data-testid="infra-delete">Delete</DropdownMenuItem>}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        </div>
      </div>

      <div className="lg:hidden flex flex-wrap gap-1.5" data-testid="infra-signals">{SIGNALS.map(([k, l]) => item.signals[k] && <Signal key={k} s={item.signals[k]} label={l} chip />)}</div>
      {item.status !== "active" && <div className="rounded-xl border border-gray-200 bg-gray-50 px-4 py-3 text-sm text-gray-700">{item.status === "paused" ? "Paused: no checks and no alerts." : "Ended: kept for the record."}</div>}
      {item.alerts.length > 0 && <Card className="border-gray-200/80 shadow-sm divide-y divide-gray-100" data-testid="infra-item-alerts">{item.alerts.map((a) => <AlertRow key={a.id} a={a} canManage={item.can_manage} onChanged={load} showItem={false} />)}</Card>}

      <div className="grid lg:grid-cols-3 gap-5 items-start">
        <div className="lg:col-span-2 space-y-5 min-w-0">
          {(item.kind === "server" || (item.kind === "domain" && item.site?.watch) || (item.kind === "hosting" && item.usage?.at)) && <Readings item={item} version={version} />}
          <Security item={item} onConfirm={confirm} />
          <Sites item={item} act={act} />
          <div className="hidden lg:block"><Story log={item.log} /></div>
        </div>
        <div className="space-y-5 min-w-0">
          {!item.subdomain && <Renewal item={item} onRenewed={() => setOpen("renewed")} />}
          {(item.kind === "server" || item.kind === "hosting") && <><Machine item={item} on={setOpen} act={act} /><Backups item={item} on={setOpen} /></>}
          {item.kind === "domain" && <DomainFacts item={item} />}
          {item.notes && <Panel title="Notes"><p className="text-sm text-gray-700 whitespace-pre-wrap [overflow-wrap:anywhere]">{item.notes}</p></Panel>}
          <p className="text-xs text-gray-500 px-1">Added {fmtDate(item.created_at)}{item.added_by ? ` by ${item.added_by}` : ""}{item.account_name ? `. Kept up to date by ${item.account_name}` : ""}{item.synced_at ? `, last ${ago(item.synced_at)}` : ""}.</p>
          <div className="lg:hidden"><Story log={item.log} /></div>
        </div>
      </div>

      <ItemDialog open={open === "edit"} onOpenChange={(o) => setOpen(o ? "edit" : "")} item={item} onSaved={saved} />
      <RenewedDialog open={open === "renewed"} onOpenChange={(o) => setOpen(o ? "renewed" : "")} item={item} onSaved={saved} />
      <BackupDialog open={open === "backup"} onOpenChange={(o) => setOpen(o ? "backup" : "")} item={item} onSaved={saved} />
      <RestoreDialog open={open === "restore"} onOpenChange={(o) => setOpen(o ? "restore" : "")} item={item} onSaved={saved} />
      <AgentDialog open={open === "agent"} onOpenChange={(o) => setOpen(o ? "agent" : "")} item={item} />
      <BeatDialog open={open === "beat"} onOpenChange={(o) => setOpen(o ? "beat" : "")} item={item} onSaved={saved} />
      <Ask open={open === "drop"} onOpenChange={(o) => setOpen(o ? "drop" : "")} title="Disconnect the agent?" text="dotindot stops listening to this server. To remove the program there too, run: sudo dotindot-agent --uninstall" action="Disconnect" danger testid="infra-drop"
        onSend={async () => { await api.delete(`/infra/items/${id}/agent`); toast.success("Disconnected"); load(); }} />
      {kit.dialog}
    </div>
  );
}

