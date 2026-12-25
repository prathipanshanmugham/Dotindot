// Settings → Backups (super admins): how safe we are, where the copies go, the last ones, and how to bring one back.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { copyText } from "@/lib/native";
import { CouldntLoad, PageHead, Pill, Spinner, download, fmtDate, fmtDateTime, useLoad } from "@/components/kit";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ArrowLeft, Cloud, Copy, DatabaseBackup, Download, KeyRound, Mail, MoreHorizontal, RotateCcw, ScanSearch, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";
import { EmailDialog, LookDialog, PasswordDialog, StoreDialog, amount, insideWords } from "./BackupDialogs";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const STEP = { making: "Copying everything and checking the copy…", sending: "Sending it out of the server…" };
const places = (r) => Object.entries(r?.out || {}).filter(([, v]) => v.ok).map(([k, v]) => (k === "email" ? `email (${v.to})` : v.to));

const LOOKS = {
  good: { icon: ShieldCheck, box: "border-emerald-200 bg-emerald-50", ink: "text-emerald-700", title: "Everything is safe" },
  warn: { icon: ShieldQuestion, box: "border-amber-200 bg-amber-50", ink: "text-amber-700", title: "Not outside the server yet" },
  bad: { icon: ShieldAlert, box: "border-red-200 bg-red-50", ink: "text-red-700", title: "No fresh copy outside the server" },
  off: { icon: ShieldQuestion, box: "border-orange-200 bg-[#FFF7ED]", ink: "text-[#C2410C]", title: "There's no backup yet" },
};

function Standing({ d, onRun, starting }) {
  const l = LOOKS[d.level], Icon = l.icon, now = d.running ? d.runs.find((r) => r.status === "running") : null;
  const text = d.level === "off" ? `If this server is lost, everything in dotindot is. ${d.password.set ? "Now choose where the copies go: email, online storage, or both." : "Choose a password and one place below: it takes about 3 minutes."}`
    : d.level === "good" ? `Last copy: ${fmtDateTime(d.out_at)}, to ${places(d.out).join(" and ")}.`
      : d.last?.error ? d.last.error : "The first backup is made tonight. You can also make one now.";
  return (
    <div className={`rounded-2xl border p-4 sm:p-5 ${l.box}`} data-testid={`backup-level-${d.level}`}>
      <div className="flex items-start gap-3.5">
        <span className={`h-11 w-11 rounded-2xl bg-white flex items-center justify-center shrink-0 ${l.ink}`}><Icon className="h-6 w-6" /></span>
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-gray-900">{now ? "Backing up now" : l.title}</div>
          <p className="text-sm text-gray-700 mt-0.5 [overflow-wrap:anywhere]" role="status">{now ? STEP[now.step] || STEP.making : text}</p>
          {!now && d.next_at && <p className="text-xs text-gray-500 mt-1">Next one: {fmtDateTime(d.next_at)}{d.level === "warn" || d.level === "bad" ? ". A failed one is tried again within the hour, three times a night." : ""}</p>}
        </div>
      </div>
      {d.password.set && <Button className={`mt-3.5 w-full sm:w-auto h-11 ${ORANGE}`} onClick={onRun} disabled={d.running || starting} data-testid="backup-now"><DatabaseBackup className="h-4 w-4 mr-1.5" /> {d.running ? "Backing up…" : "Back up now"}</Button>}
    </div>
  );
}

const Row = ({ icon: Icon, title, text, on, action, onClick, testid }) => (
  <button type="button" onClick={onClick} className="w-full text-left flex items-center gap-3.5 py-3.5 px-4 sm:px-5 hover:bg-gray-50 focus:outline-none focus-visible:bg-orange-50" data-testid={testid}>
    <span className={`h-10 w-10 rounded-xl flex items-center justify-center shrink-0 ${on ? "bg-emerald-50 text-emerald-700" : "bg-gray-100 text-gray-500"}`}><Icon className="h-5 w-5" /></span>
    <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-gray-900">{title}</span><span className="block text-xs text-gray-500 mt-0.5 [overflow-wrap:anywhere]">{text}</span></span>
    <span className={`text-sm font-semibold shrink-0 ${on ? "text-gray-500" : "text-[#C2410C]"}`}>{action}</span>
  </button>
);

function One({ r, store, onLook }) {
  const bad = Object.entries(r.out || {}).filter(([, v]) => !v.ok);
  const state = r.status === "running" ? ["blue", "Being made"] : r.status === "ok" ? ["green", "Safe"] : r.status === "partly" ? ["amber", places(r).length ? "Partly sent" : "Not sent"] : ["red", "Failed"];
  return (
    <li className="py-3.5 flex items-start gap-3" data-testid={`backup-${r.id}`}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="text-sm font-semibold text-gray-900">{fmtDateTime(r.at)}</span><Pill tone={state[0]}>{state[1]}</Pill>{r.size > 0 && <span className="text-xs text-gray-500">{amount(r.size)}</span>}</div>
        {r.inside && <p className="text-xs text-gray-500 mt-1">{insideWords(r.inside)}{r.checked ? ". Opened and counted." : ""}</p>}
        {r.status !== "running" && (places(r).length > 0 || r.here) && <p className="text-xs text-gray-500 mt-0.5 [overflow-wrap:anywhere]">Is at: {[...places(r), ...(r.here ? ["this server"] : [])].join(", ")}</p>}
        {r.out?.email?.light && <p className="text-xs text-amber-700 mt-0.5">The email has the data without the uploaded files; they made it too big.</p>}
        {(bad.length > 0 || r.status === "failed") && <p className="text-xs text-red-700 mt-1 [overflow-wrap:anywhere]">{r.error}</p>}
      </div>
      {(r.here || r.out?.store?.ok) && r.status !== "running" && (
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button variant="ghost" size="icon" className="h-10 w-10 shrink-0" aria-label="More" data-testid={`backup-menu-${r.id}`}><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-60">
            {r.here && <DropdownMenuItem onClick={() => download(`/backups/${r.id}/file`, r.name)} data-testid="backup-download"><Download className="h-4 w-4 mr-2" /> Download the file</DropdownMenuItem>}
            {r.here && <DropdownMenuItem onClick={() => onLook({ run: r, where: "here" })} data-testid="backup-look"><ScanSearch className="h-4 w-4 mr-2" /> See if it opens</DropdownMenuItem>}
            {r.out?.store?.ok && store.on && <DropdownMenuItem onClick={() => onLook({ run: r, where: "store" })} data-testid="backup-look-store"><Cloud className="h-4 w-4 mr-2" /> Check the copy in storage</DropdownMenuItem>}
          </DropdownMenuContent>
        </DropdownMenu>
      )}
    </li>
  );
}

const Line = ({ children }) => (
  <div className="mt-1.5 flex items-center gap-2 rounded-lg bg-gray-900 text-gray-100 pl-3 pr-1 py-1">
    <code className="text-[11px] sm:text-xs font-mono flex-1 min-w-0 overflow-x-auto whitespace-nowrap py-1.5">{children}</code>
    <button type="button" className="h-9 w-9 !min-h-0 flex items-center justify-center rounded-md hover:bg-white/10 shrink-0" onClick={() => copyText(children)} aria-label="Copy this line"><Copy className="h-3.5 w-3.5" /></button>
  </div>
);

function BringBack({ name, server }) {
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="backup-bring-back">
      <CardHeader className="pb-2"><CardTitle className="text-base font-semibold flex items-center gap-2"><RotateCcw className="h-4 w-4 text-[#F26B21]" /> Bringing a backup back</CardTitle></CardHeader>
      <CardContent className="space-y-3 text-sm text-gray-700">
        <p>For one record deleted by mistake you don't need this: the Recycle bin on the Settings page keeps it for 24 hours. This is for when the server or the data is lost.</p>
        <ol className="list-decimal pl-5 space-y-3">
          <li>Put the backup file into the <span className="font-mono text-xs">backend</span> folder on the server. On a new server, set the app up first.</li>
          <li>Stop the app and look inside the file. This changes nothing.
            <Line>pm2 stop dotindot-backend</Line>
            <Line>{`cd ${server.folder} && ${server.python} restore_backup.py ${name} --check`}</Line>
          </li>
          <li>Put it back. It asks for the backup password. When the database has data already, add <span className="font-mono text-xs">--replace</span> at the end; it asks once more before it throws that away.
            <Line>{`${server.python} restore_backup.py ${name}`}</Line>
            <Line>pm2 start dotindot-backend</Line>
          </li>
        </ol>
      </CardContent>
    </Card>
  );
}

export default function BackupsPage() {
  const { user } = useAuth();
  const [d, load, setD, error] = useLoad("/backups");
  const [dialog, setDialog] = useState("");
  const [look, setLook] = useState(null);
  const [starting, setStarting] = useState(false);
  const running = !!d?.running;
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [running, load]);
  if (!d) return error ? <CouldntLoad error={error} onRetry={load} /> : <Spinner />;

  const run = async () => {
    setStarting(true);
    try { await api.post("/backups/run"); await load(); } catch (e) { toast.error(apiError(e)); } finally { setStarting(false); }
  };
  const p = d.password, s = d.store;
  const keepsAll = s.on && s.can && !s.can.delete;
  return (
    <div className="space-y-5 max-w-3xl" data-testid="backups-page">
      <Link to="/settings" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-[#F26B21]"><ArrowLeft className="h-4 w-4" /> Settings</Link>
      <PageHead title="Backups" sub="Everything in dotindot, copied every night at 1:30 to a place outside this server." />
      <Standing d={d} onRun={run} starting={starting} />

      <Card className="border-gray-200/80 shadow-sm overflow-hidden">
        <CardContent className="p-0 divide-y divide-gray-100">
          <Row icon={KeyRound} title="Backup password" on={p.set} text={p.set ? `Set on ${fmtDate(p.at)}${p.by ? ` by ${p.by}` : ""}. Only you have it.` : "The only thing that opens a backup"} action={p.set ? "Change" : "Choose"} onClick={() => setDialog("password")} testid="backup-row-password" />
          <Row icon={Mail} title="By email" on={d.email.on} text={d.email.on ? `Every night to ${d.email.to}` : "Every night to a mailbox of yours"} action={d.email.on ? "Change" : "Set up"} onClick={() => setDialog("email")} testid="backup-row-email" />
          <Row icon={Cloud} title="To online storage" on={s.on} text={s.on ? `${s.name}, ${s.bucket}` : "Cloudflare R2, Backblaze B2 or Amazon S3. Room for big files."} action={s.on ? "Change" : "Set up"} onClick={() => setDialog("store")} testid="backup-row-store" />
        </CardContent>
      </Card>
      <p className="text-xs text-gray-500 px-1 -mt-2">
        In a backup: every record, the uploaded files and the key that opens the saved passwords, locked with your backup password. The last {d.keeps.here} stay on the server too.
        {s.on && (keepsAll ? " This storage key can't delete, which is safer. Old copies stay there until you or a lifecycle rule in the storage deletes them." : ` In online storage: every night for ${Math.round(d.keeps.days / 7)} weeks, then the first of each month for a year.`)}
      </p>

      {d.runs.length > 0 && (
        <Card className="border-gray-200/80 shadow-sm">
          <CardHeader className="pb-1"><CardTitle className="text-base font-semibold">Last backups</CardTitle></CardHeader>
          <CardContent><ul className="divide-y divide-gray-100 -mb-2">{d.runs.slice(0, 14).map((r) => <One key={r.id} r={r} store={s} onLook={setLook} />)}</ul></CardContent>
        </Card>
      )}
      <BringBack server={d.server} name={d.runs.find((r) => r.here)?.name || "dotindot-backup-2026-12-25-0130.dotbak"} />

      <PasswordDialog open={dialog === "password"} had={p.set} onClose={() => setDialog("")} onSaved={setD} />
      <EmailDialog open={dialog === "email"} page={d} me={user?.email} onClose={() => setDialog("")} onSaved={setD} />
      <StoreDialog open={dialog === "store"} page={d} onClose={() => setDialog("")} onSaved={setD} />
      <LookDialog look={look} onClose={() => setLook(null)} />
    </div>
  );
}
