// Small pieces shared by the Domains & hosting screens: signals, alert rows, meters, the 90-day uptime strip.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Globe, HardDrive, Server, Mail, CircleCheck, TriangleAlert, OctagonAlert, Info, CircleDashed, BellOff, Hand, Check, Copy, Undo2 } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Pill, ago, fmtDate, inr } from "@/components/kit";
import { TipBox } from "@/components/ChartCard";

export const KINDS = {
  domain: { label: "Domain or website", tab: "domains", plural: "Domains", icon: Globe, box: "bg-blue-50 text-blue-600" },
  hosting: { label: "Hosting plan", tab: "hosting", plural: "Hosting", icon: HardDrive, box: "bg-violet-50 text-violet-600" },
  server: { label: "Server (VPS)", tab: "servers", plural: "Servers", icon: Server, box: "bg-[#FFF7ED] text-[#F26B21]" },
  other: { label: "Email or other", tab: "other", plural: "Email & other", icon: Mail, box: "bg-emerald-50 text-emerald-600" },
};

export const KindIcon = ({ kind, className = "h-9 w-9", size = 17 }) => {
  const k = KINDS[kind] || KINDS.other;
  return <span className={`${className} rounded-xl flex items-center justify-center shrink-0 ${k.box}`} title={k.label}><k.icon style={{ height: size, width: size }} aria-hidden /></span>;
};

// Status colours always come with an icon and words, never on their own.
const SIG = {
  ok: { icon: CircleCheck, cls: "text-emerald-600", word: "Fine" },
  warn: { icon: TriangleAlert, cls: "text-amber-600", word: "Look at this" },
  bad: { icon: OctagonAlert, cls: "text-red-600", word: "Problem" },
  none: { icon: CircleDashed, cls: "text-gray-400", word: "Not known" },
};
export const SIGNALS = [["renewal", "Renewal"], ["online", "Online"], ["ssl", "SSL"], ["backup", "Backup"], ["usage", "Space"], ["security", "Security"]];

export const Signal = ({ s, label, chip }) => {
  if (!s) return <span className="text-gray-300" aria-label="Doesn't apply">–</span>;
  const m = SIG[s.state] || SIG.none;
  const text = s.grade ? `${s.grade} · ${s.text}` : s.text;
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap ${chip ? "text-xs rounded-full border border-gray-200 bg-white pl-1.5 pr-2 py-0.5" : "text-[13px]"} ${s.state === "none" ? "text-gray-500" : "text-gray-800"}`}
      title={`${label}: ${text} (${m.word})`}>
      <m.icon className={`h-3.5 w-3.5 shrink-0 ${m.cls}`} aria-label={m.word} />
      {chip && <span className="text-gray-500">{label}</span>}
      <span className={s.state === "bad" ? "font-semibold" : ""}>{text}</span>
    </span>
  );
};

export const LEVEL = {
  critical: { icon: OctagonAlert, cls: "text-red-600", box: "bg-red-50", word: "Urgent", tone: "red" },
  warning: { icon: TriangleAlert, cls: "text-amber-600", box: "bg-amber-50", word: "Soon", tone: "amber" },
  info: { icon: Info, cls: "text-blue-600", box: "bg-blue-50", word: "Note", tone: "blue" },
  ok: { icon: CircleCheck, cls: "text-emerald-600", box: "bg-emerald-50", word: "Fine", tone: "green" },
  paused: { icon: BellOff, cls: "text-gray-500", box: "bg-gray-100", word: "Paused", tone: "gray" },
};
export const LevelPill = ({ level }) => {
  const l = LEVEL[level] || LEVEL.ok;
  return <Pill tone={l.tone}><l.icon className="h-3 w-3" aria-hidden />{l.word}</Pill>;
};

export const priceOf = (i) => {
  if (i.cost === null || i.cost === undefined || i.cost === "") return "";
  const money = !i.currency || i.currency === "INR" ? inr(i.cost) : `${i.currency} ${Number(i.cost).toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  return `${money} ${every(i.cycle_months)}`;
};
export const every = (m) => ({ 1: "a month", 3: "every 3 months", 6: "every 6 months", 12: "a year", 24: "for 2 years", 36: "for 3 years", 48: "for 4 years", 60: "for 5 years" }[m || 12] || `every ${m} months`);
export const leftWords = (d) => (d === null || d === undefined ? "" : d === 0 ? "today" : d === 1 ? "tomorrow" : d < 0 ? `${-d} day${d === -1 ? "" : "s"} late` : `in ${d} days`);
export const gb = (mb) => (mb === null || mb === undefined ? "—" : mb >= 1048576 ? `${(mb / 1048576).toFixed(1)} TB` : mb >= 1024 ? `${(mb / 1024).toFixed(mb >= 10240 ? 0 : 1)} GB` : `${Math.round(mb)} MB`);
export const upFor = (s) => (!s ? "—" : s >= 172800 ? `${Math.floor(s / 86400)} days` : s >= 7200 ? `${Math.floor(s / 3600)} hours` : `${Math.max(1, Math.floor(s / 60))} min`);

/** One alert, with what you can do about it. */
export const AlertRow = ({ a, canManage, onChanged, showItem = true, compact }) => {
  const [busy, setBusy] = useState(false);
  const l = LEVEL[a.level] || LEVEL.info;
  const solved = a.status === "resolved";
  const act = async (body, said) => {
    setBusy(true);
    try { await api.post(`/infra/alerts/${a.id}`, body); if (said) toast.success(said); onChanged && onChanged(); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const to = a.item_id ? `/infra/${a.item_id}` : "/infra?tab=connections";
  const quiet = solved || a.snoozed || a.status === "ack";
  return (
    <div className={`flex items-start gap-3 ${compact ? "py-3" : "px-4 py-3.5"}`} data-testid={`infra-alert-${a.key}`} data-alert-id={a.id}>
      <span className={`h-8 w-8 rounded-lg flex items-center justify-center shrink-0 ${solved ? "bg-emerald-50" : quiet ? "bg-gray-100" : l.box}`} title={solved ? "Solved" : l.word}>
        {solved ? <CircleCheck className="h-4 w-4 text-emerald-600" aria-label="Solved" /> : <l.icon className={`h-4 w-4 ${quiet ? "text-gray-500" : l.cls}`} aria-label={l.word} />}
      </span>
      <div className="min-w-0 flex-1 sm:flex sm:items-start sm:gap-4">
        <div className="min-w-0 flex-1">
          {showItem ? <Link to={to} className="text-sm font-semibold text-gray-900 hover:text-[#F26B21] [overflow-wrap:anywhere]">{a.title}</Link>
            : <div className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{a.title}</div>}
          {a.detail && <p className="text-[13px] text-gray-600 mt-0.5 [overflow-wrap:anywhere]">{a.detail}</p>}
          <p className="text-xs text-gray-500 mt-1">
            {solved ? `Solved ${ago(a.resolved_at)}, came up ${ago(a.opened_at)}` : `Since ${ago(a.opened_at)}`}
            {a.status === "ack" && a.ack_by_name ? `. ${a.ack_by_name} is on it` : ""}
            {a.snoozed ? `. Snoozed until ${fmtDate(a.snoozed_until, { day: "numeric", month: "short" })}` : ""}
          </p>
        </div>
        {canManage && !solved && (
          <div className="flex flex-wrap items-center gap-2 mt-2.5 sm:mt-0 shrink-0">
            {a.sticky && <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "done" }, "Closed")} data-testid="alert-done"><Check className="h-3.5 w-3.5 mr-1.5" />It's fine</Button>}
            {a.status === "ack"
              ? <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "release" })} data-testid="alert-release"><Undo2 className="h-3.5 w-3.5 mr-1.5" />Hand back</Button>
              : <Button size="sm" variant="outline" disabled={busy} onClick={() => act({ action: "take" }, "Everyone can see you're on it")} data-testid="alert-take"><Hand className="h-3.5 w-3.5 mr-1.5" />I'm on it</Button>}
            {!a.snoozed && (
              <DropdownMenu>
                <DropdownMenuTrigger asChild><Button size="sm" variant="ghost" disabled={busy} className="text-gray-600" data-testid="alert-snooze"><BellOff className="h-3.5 w-3.5 mr-1.5" />Snooze</Button></DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuLabel className="text-xs text-gray-500 font-normal">Quiet for</DropdownMenuLabel>
                  {[[1, "1 day"], [3, "3 days"], [7, "1 week"], [30, "30 days"]].map(([d, t]) => (
                    <DropdownMenuItem key={d} onClick={() => act({ action: "snooze", days: d }, `Snoozed for ${t}`)} data-testid={`alert-snooze-${d}`}>{t}</DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

/** How full something is. The bar turns amber or red only past the limits, and then says so in words. */
export const Meter = ({ label, value, warn = 80, bad = 90, note, className = "" }) => {
  const v = value === null || value === undefined ? null : Math.min(100, Math.max(0, value));
  const st = v === null ? "none" : v >= bad ? "bad" : v >= warn ? "warn" : "ok";
  const m = SIG[st];
  return (
    <div className={className}>
      <div className="flex items-center justify-between gap-2 text-xs h-4">
        <span className="text-gray-600">{label}</span>
        <span className="font-semibold text-gray-900 inline-flex items-center gap-1">
          {(st === "bad" || st === "warn") && <m.icon className={`h-3 w-3 ${m.cls}`} aria-label={m.word} />}
          {v === null ? <span className="font-normal text-gray-400">not known</span> : `${Math.round(v)}%`}
        </span>
      </div>
      <div className="mt-1 h-1.5 rounded-full bg-gray-100 overflow-hidden" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={v === null ? undefined : Math.round(v)}>
        {v !== null && <div className="h-full rounded-full" style={{ width: `${Math.max(2, v)}%`, background: st === "bad" ? "#DC2626" : st === "warn" ? "#D97706" : "#2a78d6" }} />}
      </div>
      {note && <div className="text-[11px] text-gray-500 mt-1">{note}</div>}
    </div>
  );
};

const dayTone = (u) => (u === null || u === undefined ? ["#E5E7EB", "No checks"] : u >= 99.9 ? ["#059669", "No trouble"] : u >= 97 ? ["#D97706", "Short outage"] : ["#DC2626", "Longer outage"]);

/** One bar per day for 90 days; point at (or tap) a day for its numbers. */
export const UptimeStrip = ({ days }) => {
  const [at, setAt] = useState(null);
  const box = useRef(null);
  if (!days?.length) return null;
  const move = (e) => {
    const r = box.current.getBoundingClientRect();
    const n = Math.min(days.length - 1, Math.max(0, Math.floor(((e.clientX - r.left) / r.width) * days.length)));
    setAt(n);
  };
  const d = at === null ? null : days[at];
  const known = days.filter((x) => x.uptime !== null);
  const bad = known.filter((x) => x.uptime < 99.9).length;
  return (
    <div data-testid="uptime-strip">
      <div className="relative" onPointerLeave={() => setAt(null)}>
        <div ref={box} onPointerMove={move} onPointerDown={move} role="img" aria-label={`${known.length} of the last 90 days checked, ${bad} with an outage`} className="flex gap-px sm:gap-0.5 h-9 touch-pan-y cursor-default">
          {days.map((x, i) => <span key={x.day} className="flex-1 min-w-0 rounded-[2px]" style={{ background: dayTone(x.uptime)[0], opacity: at === null || at === i ? 1 : 0.55 }} />)}
        </div>
        {d && (
          <div className="absolute z-10 bottom-full mb-2 pointer-events-none" style={{ left: `${((at + 0.5) / days.length) * 100}%`, transform: `translateX(-${Math.round((at / days.length) * 100)}%)` }}>
            <TipBox title={fmtDate(d.day)} items={[{ label: dayTone(d.uptime)[1], color: dayTone(d.uptime)[0], value: d.uptime === null ? "—" : `${d.uptime}%` }, ...(d.down_min ? [{ label: "Down for about", color: "transparent", value: `${d.down_min} min` }] : [])]} />
          </div>
        )}
      </div>
      <div className="flex items-center justify-between gap-3 text-[11px] text-gray-500 mt-1.5">
        <span>90 days ago</span>
        <span className="flex flex-wrap justify-center gap-x-3 gap-y-0.5">
          {[100, 98, 50].map((u) => <span key={u} className="inline-flex items-center gap-1"><span className="h-2 w-2 rounded-sm" style={{ background: dayTone(u)[0] }} />{dayTone(u)[1]}</span>)}
        </span>
        <span>Today</span>
      </div>
    </div>
  );
};

/** A score out of 100 as a ring with its grade. */
export const ScoreRing = ({ score, size = 76 }) => {
  const v = score?.value;
  const r = 32, c = 2 * Math.PI * r;
  const col = v === null || v === undefined ? "#E5E7EB" : v >= 75 ? "#059669" : v >= 60 ? "#D97706" : "#DC2626";
  return (
    <svg width={size} height={size} viewBox="0 0 76 76" role="img" aria-label={v === null || v === undefined ? "Not scored yet" : `Security score ${v} of 100, grade ${score.grade}`} className="shrink-0">
      <circle cx="38" cy="38" r={r} fill="none" stroke="#F3F4F6" strokeWidth="7" />
      {v !== null && v !== undefined && <circle cx="38" cy="38" r={r} fill="none" stroke={col} strokeWidth="7" strokeLinecap="round" strokeDasharray={`${(c * v) / 100} ${c}`} transform="rotate(-90 38 38)" />}
      <text x="38" y="37" textAnchor="middle" fontSize="20" fontWeight="700" fill="#111827">{score?.grade || "–"}</text>
      <text x="38" y="51" textAnchor="middle" fontSize="11" fill="#6B7280">{v === null || v === undefined ? "" : v}</text>
    </svg>
  );
};

/** Text with a copy button (a command, an address, a secret). */
export const CopyBox = ({ text, testid, label = "Copied", dark }) => {
  const [done, setDone] = useState(false);
  const t = useRef(null);
  useEffect(() => () => clearTimeout(t.current), []);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); setDone(true); toast.success(label); t.current = setTimeout(() => setDone(false), 2000); }
    catch { toast.error("Select the text and copy it by hand"); }
  };
  return (
    <div className={`flex items-start gap-2 rounded-lg border p-2.5 ${dark ? "border-gray-300 bg-gray-50" : "border-gray-200 bg-gray-50"}`}>
      <code className="flex-1 min-w-0 text-xs text-gray-800 font-mono [overflow-wrap:anywhere] select-all" data-testid={testid}>{text}</code>
      <Button type="button" size="sm" variant="outline" onClick={copy} className="shrink-0 h-8" data-testid={testid && `${testid}-copy`}>{done ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}<span className="ml-1.5">{done ? "Copied" : "Copy"}</span></Button>
    </div>
  );
};

/** A label and its value on one line (stacks when it's long). */
export const Row = ({ label, children, testid }) => (
  <div className="flex items-start justify-between gap-4 py-2 text-sm border-b border-gray-100 last:border-0" data-testid={testid}>
    <span className="text-gray-500 shrink-0">{label}</span>
    <span className="text-gray-900 text-right min-w-0 [overflow-wrap:anywhere]">{children || <span className="text-gray-400">—</span>}</span>
  </div>
);
