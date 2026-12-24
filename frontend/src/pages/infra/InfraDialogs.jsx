// The forms of Domains & hosting: add or change an item, renewed, backup, restore test, the server agent, the backup address,
// provider accounts, webhooks and suggestions.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronDown, ExternalLink, ShieldCheck, KeyRound } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Checkbox } from "@/components/ui/checkbox";
import { Combo, ChoiceSelect, PickCombo } from "@/components/Combo";
import { LocationSelect } from "@/components/BranchFilter";
import { Field, Spinner, fmtDate, localISO } from "@/components/kit";
import { CopyBox, KINDS, KindIcon } from "@/pages/infra/InfraParts";

const GO = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const CYCLES = [["1", "Every month"], ["3", "Every 3 months"], ["6", "Every 6 months"], ["12", "Every year"], ["24", "Every 2 years"], ["36", "Every 3 years"], ["48", "Every 4 years"], ["60", "Every 5 years"], ["120", "Every 10 years"]];
const BACKUPS = [["6", "Every 6 hours"], ["12", "Every 12 hours"], ["24", "Every day"], ["168", "Every week"], ["720", "Every month"]];
const PAYS = [["us", "We pay"], ["rebill", "We pay and bill the client"], ["client", "The client pays"]];
const num = (v) => (v === "" || v === null || v === undefined ? null : Number(v));
const str = (v) => (v === null || v === undefined ? "" : String(v));

let optCache = null;
/** People, clients, servers and logins for the forms (asked again each time a form opens, shown from the last answer meanwhile). */
export const useInfraOptions = (on) => {
  const [o, setO] = useState(optCache);
  useEffect(() => {
    if (!on) return;
    let live = true;
    api.get("/infra/options").then((r) => { optCache = r.data; if (live) setO(r.data); }).catch((e) => toast.error(apiError(e)));
    return () => { live = false; };
  }, [on]);
  return o;
};

const More = ({ title, children, open: first = false, testid }) => {
  const [open, setOpen] = useState(first);
  return (
    <div className="rounded-xl border border-gray-200">
      <button type="button" onClick={() => setOpen((x) => !x)} aria-expanded={open} data-testid={testid} className="w-full flex items-center justify-between gap-2 px-3.5 py-3 text-sm font-medium text-gray-800">
        {title}<ChevronDown className={`h-4 w-4 text-gray-400 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="px-3.5 pb-4 grid sm:grid-cols-2 gap-3.5">{children}</div>}
    </div>
  );
};

const Toggle = ({ label, hint, checked, onChange, testid, disabled }) => (
  <label className={`flex items-start justify-between gap-3 sm:col-span-2 ${disabled ? "opacity-60" : "cursor-pointer"}`}>
    <span className="min-w-0"><span className="block text-sm font-medium text-gray-700">{label}</span>{hint && <span className="block text-xs text-gray-500">{hint}</span>}</span>
    <Switch checked={!!checked} onCheckedChange={onChange} disabled={disabled} data-testid={testid} />
  </label>
);

const blank = (i, kind, preset) => ({
  kind: i?.kind || kind || "domain", names: "", name: i?.name || "", client_id: i?.client_id || preset?.client_id || null, branch_id: i?.branch_id || null, responsible_id: i?.responsible_id || null,
  provider_name: i?.provider_name || "", plan: i?.plan || "", panel_url: i?.panel_url || "", password_id: i?.password_id || null, subscription_id: i?.subscription_id || null,
  renews_on: i?.renews_on || "", auto_renew: i?.auto_renew === undefined || i?.auto_renew === null ? "" : i.auto_renew ? "yes" : "no", cost: str(i?.cost), currency: i?.currency || "INR",
  cycle_months: str(i?.cycle_months || 12), rolling: !!i?.rolling, paid_by: i?.paid_by || "us", client_price: str(i?.client_price), notes: i?.notes || "", watch: i ? i.site?.watch !== false : true,
  site_url: i?.site?.url || "", keyword: i?.site?.keyword || "", runs_on: i?.runs_on || null, ip: i?.ip || "", os: i?.os || "", backup_hours: str(i?.backup?.every_hours || ""), backup_where: i?.backup?.where || "",
  php: i?.php || "", disk_pct: str(i?.usage?.disk ?? ""),
});

/** Add something (kind can still be chosen) or change it. onSaved(ids) */
export const ItemDialog = ({ open, onOpenChange, item, kind, preset, onSaved }) => {
  const { user } = useAuth();
  const [f, setF] = useState(blank(item, kind, preset));
  const [busy, setBusy] = useState(false);
  const o = useInfraOptions(open);
  // only when it opens: the page behind reloads by itself and must not undo what is being typed
  useEffect(() => { if (open) { setF(blank(item, kind, preset)); setBusy(false); } }, [open, item?.id, kind]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const synced = !!item?.account_id;                                    // its dates come from the provider
  const domain = f.kind === "domain", machine = f.kind === "server", plan = f.kind === "hosting";
  const names = [...new Set(f.names.split(/[\s,;]+/).map((x) => x.trim()).filter(Boolean))];

  const body = () => {
    const b = { client_id: f.client_id, branch_id: f.client_id ? null : f.branch_id, responsible_id: f.responsible_id || (item ? null : user.id), provider_name: f.provider_name, plan: f.plan, panel_url: f.panel_url, notes: f.notes,
      cost: num(f.cost), currency: f.currency, cycle_months: num(f.cycle_months), rolling: f.rolling, paid_by: f.paid_by, client_price: f.paid_by === "rebill" ? num(f.client_price) : null };
    if (!synced) Object.assign(b, { renews_on: f.rolling ? "" : f.renews_on, auto_renew: f.auto_renew === "" ? null : f.auto_renew === "yes" });
    if (o?.logins) b.password_id = f.password_id;
    if (o?.subscriptions) b.subscription_id = f.subscription_id;
    if (domain) Object.assign(b, { watch: f.watch, keyword: f.keyword, runs_on: f.runs_on, ...(item && f.site_url ? { site_url: f.site_url } : {}) });
    else Object.assign(b, { name: f.name });
    if (machine || plan) Object.assign(b, { ip: f.ip, backup_hours: num(f.backup_hours) || 0, backup_where: f.backup_where });
    if (machine) b.os = f.os;
    if (plan) { b.php = f.php; if (!item?.agent_on) b.disk_pct = num(f.disk_pct); }
    return b;
  };
  const save = async () => {
    setBusy(true);
    try {
      if (item) {
        await api.put(`/infra/items/${item.id}`, body());
        toast.success("Saved"); onOpenChange(false); onSaved && onSaved([item.id]);
        return;
      }
      if (!domain) {
        const { data } = await api.post("/infra/items", { ...body(), kind: f.kind });
        toast.success(`${data.name} is added`); onOpenChange(false); onSaved && onSaved([data.id]);
        return;
      }
      const ids = [], bad = [];
      for (const name of names) {
        try { ids.push((await api.post("/infra/items", { ...body(), kind: "domain", name })).data.id); } catch (e) { bad.push([name, apiError(e)]); }
      }
      if (ids.length) toast.success(ids.length === 1 ? "Added. The rest is being looked up now." : `${ids.length} domains added. The rest is being looked up now.`);
      if (bad.length) {
        bad.slice(0, 3).forEach(([n, why]) => toast.error(names.length > 1 && !why.includes(n) ? `${n}: ${why}` : why));
        set("names", bad.map(([n]) => n).join("\n"));
      } else onOpenChange(false);
      if (ids.length) onSaved && onSaved(bad.length ? [] : ids);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const ready = item ? (domain || f.name.trim()) : domain ? names.length > 0 : f.name.trim().length > 1;

  const renewal = (
    <>
      <Field label={f.rolling ? "Billed" : domain ? "Expires on" : "Renews on"} hint={synced ? `Comes from ${item.provider_name}` : domain && !item ? "Leave it empty to look it up" : ""}>
        {f.rolling ? <Input value="As you go" disabled /> : <Input type="date" value={f.renews_on} onChange={(e) => set("renews_on", e.target.value)} disabled={synced} data-testid="infra-renews-on" />}
      </Field>
      <Field label="Auto-renew" hint={synced ? `Comes from ${item.provider_name}` : ""}>
        <ChoiceSelect value={f.auto_renew} onChange={(v) => set("auto_renew", v)} disabled={synced} none="Not sure" options={[["yes", "On"], ["no", "Off, we renew it by hand"]]} testid="infra-auto-renew" />
      </Field>
      <Field label="Price each time">
        <div className="flex gap-2">
          <ChoiceSelect value={f.currency} onChange={(v) => set("currency", v || "INR")} options={o?.currencies || ["INR", "USD"]} className="w-[88px] shrink-0" testid="infra-currency" />
          <Input type="number" min="0" step="0.01" inputMode="decimal" value={f.cost} onChange={(e) => set("cost", e.target.value)} placeholder="0" data-testid="infra-cost" />
        </div>
      </Field>
      <Field label="How often">
        <ChoiceSelect value={f.cycle_months} onChange={(v) => set("cycle_months", v || "12")} options={CYCLES} testid="infra-cycle" />
      </Field>
      <Field label="Who pays">
        <ChoiceSelect value={f.paid_by} onChange={(v) => set("paid_by", v || "us")} options={PAYS} testid="infra-paid-by" />
      </Field>
      {f.paid_by === "rebill" && <Field label="What the client pays (₹)"><Input type="number" min="0" inputMode="decimal" value={f.client_price} onChange={(e) => set("client_price", e.target.value)} data-testid="infra-client-price" /></Field>}
      {!domain && !synced && <Toggle label="Billed as you go" hint="Nothing to renew, like a server paid by the hour" checked={f.rolling} onChange={(v) => set("rolling", v)} testid="infra-rolling" />}
    </>
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl sm:max-h-[90dvh] sm:overflow-y-auto" data-testid="infra-item-dialog">
        <DialogHeader>
          <DialogTitle>{item ? `Edit ${item.name}` : "Add to Domains & hosting"}</DialogTitle>
          <DialogDescription>{item ? (synced ? `The dates, state and auto-renew come from ${item.account_name || item.provider_name} every hour.` : "Changes show for everyone straight away.") : "Reminders and checks start as soon as it's added."}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 min-w-0">
          {!item && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2" role="radiogroup" aria-label="What is it">
              {Object.entries(KINDS).map(([k, m]) => (
                <button key={k} type="button" role="radio" aria-checked={f.kind === k} onClick={() => set("kind", k)} data-testid={`infra-kind-${k}`}
                  className={`flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-[13px] font-medium ${f.kind === k ? "border-[#F26B21] bg-orange-50/60 text-gray-900" : "border-gray-200 text-gray-700 hover:border-orange-200"}`}>
                  <m.icon className={`h-4 w-4 shrink-0 ${f.kind === k ? "text-[#F26B21]" : "text-gray-400"}`} />{m.label}
                </button>
              ))}
            </div>
          )}
          {!item && domain && (
            <Field label="Domain" hint="Its expiry date, registrar, DNS, SSL and website are looked up for you. Paste several at once if you like, one per line.">
              <Textarea autoFocus rows={names.length > 1 ? Math.min(8, names.length + 1) : 1} value={f.names} onChange={(e) => set("names", e.target.value)} placeholder="example.in" className="min-h-[42px] resize-none" autoCapitalize="none" autoCorrect="off" spellCheck={false} data-testid="infra-names" />
            </Field>
          )}
          {!domain && (
            <div className="grid sm:grid-cols-2 gap-3.5">
              <Field label="Name"><Input value={f.name} onChange={(e) => set("name", e.target.value)} placeholder={machine ? "Main server" : plan ? "Hostinger Business" : "Google Workspace"} data-testid="infra-name" /></Field>
              <Field label="Company it's from"><Combo value={f.provider_name} onChange={(v) => set("provider_name", v)} options={o?.providers || []} allowCustom clearable placeholder="Hostinger, AWS…" testid="infra-provider" /></Field>
            </div>
          )}
          <div className="grid sm:grid-cols-2 gap-3.5">
            <Field label="Whose is it"><PickCombo value={f.client_id} onChange={(v) => set("client_id", v)} options={o?.clients} none="Ours" testid="infra-client" /></Field>
            <Field label="Who looks after it" hint="Alerts go to this person first"><PickCombo value={f.responsible_id || (item ? null : user.id)} onChange={(v) => set("responsible_id", v)} options={o?.people} none={item ? "Nobody yet" : undefined} testid="infra-responsible" /></Field>
            {!f.client_id && <Field label="Location" className="sm:col-span-2"><LocationSelect value={f.branch_id} onChange={(v) => set("branch_id", v)} none="The whole company" testid="infra-branch" /></Field>}
          </div>
          {!domain && <div className="grid sm:grid-cols-2 gap-3.5">{renewal}</div>}
          {domain && (!item || !item.subdomain) && <More title="Renewal and price" open={!!item} testid="infra-more-renewal">{renewal}
            <Field label="Registrar" className="sm:col-span-2"><Combo value={f.provider_name} onChange={(v) => set("provider_name", v)} options={o?.providers || []} allowCustom clearable placeholder={item ? "GoDaddy, Hostinger…" : "Looked up if you leave it empty"} testid="infra-provider" /></Field></More>}
          {domain && (
            <More title="Website" open={!!item} testid="infra-more-website">
              <Toggle label="Check the website every 5 minutes" hint="Tells you when it goes down or its SSL certificate has a problem" checked={f.watch} onChange={(v) => set("watch", v)} testid="infra-watch" />
              {item && f.watch && <Field label="Address to check" className="sm:col-span-2"><Input value={f.site_url} onChange={(e) => set("site_url", e.target.value)} placeholder={`https://${item.name}/`} data-testid="infra-site-url" /></Field>}
              {f.watch && <Field label="A word that must be on the page" hint="Optional. Catches a page that opens but is broken"><Input value={f.keyword} onChange={(e) => set("keyword", e.target.value)} data-testid="infra-keyword" /></Field>}
              <Field label="Runs on" hint="Found by itself when we track that server"><PickCombo value={f.runs_on} onChange={(v) => set("runs_on", v)} options={o?.hosts} none="Somewhere else" testid="infra-runs-on" /></Field>
            </More>
          )}
          {(machine || plan) && (
            <More title={machine ? "The server and its backups" : "The plan and its backups"} open testid="infra-more-machine">
              <Field label="IP address" hint={machine ? "Links your websites to this server" : ""}><Input value={f.ip} onChange={(e) => set("ip", e.target.value)} placeholder="203.0.113.10" data-testid="infra-ip" /></Field>
              {machine ? <Field label="System"><Input value={f.os} onChange={(e) => set("os", e.target.value)} placeholder="Ubuntu 24.04" disabled={!!item?.agent_on} data-testid="infra-os" /></Field>
                : <Field label="PHP version"><Input value={f.php} onChange={(e) => set("php", e.target.value)} placeholder="8.3" data-testid="infra-php" /></Field>}
              <Field label="How often is it backed up" hint="A missed backup raises an alert"><ChoiceSelect value={f.backup_hours} onChange={(v) => set("backup_hours", v)} none="It isn't, or not sure" options={BACKUPS} testid="infra-backup-hours" /></Field>
              <Field label="Where the backups are"><Input value={f.backup_where} onChange={(e) => set("backup_where", e.target.value)} placeholder="Google Drive, the provider…" data-testid="infra-backup-where" /></Field>
              {plan && !item?.usage?.at && <Field label="How full is it (%)" hint="If nothing reports it for you"><Input type="number" min="0" max="100" value={f.disk_pct} onChange={(e) => set("disk_pct", e.target.value)} data-testid="infra-disk-pct" /></Field>}
            </More>
          )}
          <More title="Login, plan and notes" testid="infra-more-login">
            {o?.logins && <Field label="Its login in the Password Manager" hint="Only the link is kept here, never the password"><PickCombo value={f.password_id} onChange={(v) => set("password_id", v)} options={o.logins} none="Not linked" testid="infra-login" /></Field>}
            <Field label="Control panel address"><Input value={f.panel_url} onChange={(e) => set("panel_url", e.target.value)} placeholder="https://hpanel.hostinger.com" data-testid="infra-panel-url" /></Field>
            <Field label="Plan"><Input value={f.plan} onChange={(e) => set("plan", e.target.value)} placeholder="KVM 2" data-testid="infra-plan" /></Field>
            {o?.subscriptions?.length > 0 && <Field label="In Finance as" hint="Its renewal date then follows this one"><PickCombo value={f.subscription_id} onChange={(v) => set("subscription_id", v)} options={o.subscriptions} none="Not linked" testid="infra-subscription" /></Field>}
            <Field label="Notes" className="sm:col-span-2"><Textarea rows={3} value={f.notes} onChange={(e) => set("notes", e.target.value)} placeholder="No passwords here, please" data-testid="infra-notes" /></Field>
          </More>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={save} disabled={!ready || busy} className={GO} data-testid="infra-save">{busy ? "Saving…" : item ? "Save" : names.length > 1 && domain ? `Add ${names.length} domains` : "Add"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

/** A small form with a send button; keeps the busy state and shows errors. */
const Ask = ({ open, onOpenChange, title, text, children, action, onSend, disabled, testid, danger }) => {
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try { if ((await onSend()) !== false) onOpenChange(false); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md" data-testid={testid}>
        <DialogHeader><DialogTitle>{title}</DialogTitle>{text && <DialogDescription>{text}</DialogDescription>}</DialogHeader>
        {children && <div className="space-y-3.5 min-w-0">{children}</div>}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={send} disabled={busy || disabled} variant={danger ? "destructive" : "default"} className={danger ? "" : GO} data-testid={`${testid}-send`}>{busy ? "Working…" : action}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
export { Ask };

export const RenewedDialog = ({ open, onOpenChange, item, onSaved }) => {
  const next = () => {
    const [y, m, d] = (item.renews_on || localISO()).split("-").map(Number);
    const n = m - 1 + (item.cycle_months || 12);
    const last = new Date(y + Math.floor(n / 12), (n % 12) + 1, 0);
    return localISO(new Date(last.getFullYear(), last.getMonth(), Math.min(d, last.getDate()), 12));
  };
  const [f, setF] = useState({ on: "", cost: "", note: "", ledger: false });
  useEffect(() => { if (open) setF({ on: next(), cost: str(item.cost), note: "", ledger: false }); }, [open, item.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const send = async () => {
    await api.post(`/infra/items/${item.id}/renewed`, { renews_on: f.on, cost: num(f.cost), note: f.note, ledger: f.ledger });
    toast.success(`Renewed until ${fmtDate(f.on)}`); onSaved();
  };
  return (
    <Ask open={open} onOpenChange={onOpenChange} title={`${item.name} is renewed`} text={item.renews_on ? `It was due on ${fmtDate(item.renews_on)}.` : ""} action="Save" onSend={send} disabled={!f.on} testid="infra-renewed-dialog">
      <Field label={item.kind === "domain" ? "New expiry date" : "Next renewal"}><Input type="date" value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} data-testid="renewed-on" /></Field>
      <Field label={`What it cost${item.currency && item.currency !== "INR" ? ` (${item.currency})` : " (₹)"}`}><Input type="number" min="0" inputMode="decimal" value={f.cost} onChange={(e) => setF({ ...f, cost: e.target.value })} data-testid="renewed-cost" /></Field>
      <Field label="Note"><Input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="Optional" data-testid="renewed-note" /></Field>
      {item.can_ledger && <Toggle label="Add it to the ledger" hint="As an expense paid today" checked={f.ledger} onChange={(v) => setF({ ...f, ledger: v })} testid="renewed-ledger" />}
    </Ask>
  );
};

export const BackupDialog = ({ open, onOpenChange, item, onSaved }) => {
  const [f, setF] = useState({ ok: true, size: "", note: "" });
  useEffect(() => { if (open) setF({ ok: true, size: "", note: "" }); }, [open]);
  const send = async () => {
    await api.post(`/infra/items/${item.id}/backup`, { ok: f.ok, size_mb: num(f.size), note: f.note });
    toast.success(f.ok ? "Backup noted" : "Noted. Everyone who looks after it is told."); onSaved();
  };
  return (
    <Ask open={open} onOpenChange={onOpenChange} title="Log a backup" text={`For ${item.name}, when nothing reports it by itself.`} action="Save" onSend={send} testid="infra-backup-dialog">
      <Field label="How did it go"><ChoiceSelect value={f.ok ? "ok" : "fail"} onChange={(v) => setF({ ...f, ok: v === "ok" })} options={[["ok", "It worked"], ["fail", "It failed"]]} testid="backup-ok" /></Field>
      <Field label="Size (MB)"><Input type="number" min="0" inputMode="decimal" value={f.size} onChange={(e) => setF({ ...f, size: e.target.value })} placeholder="Optional" data-testid="backup-size" /></Field>
      <Field label="Note"><Input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder={f.ok ? "Copied to Google Drive" : "Disk full"} data-testid="backup-note" /></Field>
    </Ask>
  );
};

export const RestoreDialog = ({ open, onOpenChange, item, onSaved }) => {
  const [f, setF] = useState({ on: localISO(), ok: true, note: "" });
  useEffect(() => { if (open) setF({ on: localISO(), ok: true, note: "" }); }, [open]);
  const send = async () => {
    await api.post(`/infra/items/${item.id}/restore-test`, f);
    toast.success(f.ok ? "Good. The next try is due in six months." : "Noted"); onSaved();
  };
  return (
    <Ask open={open} onOpenChange={onOpenChange} title="Tried a restore" text="You put a backup back somewhere, to see that it really works." action="Save" onSend={send} testid="infra-restore-dialog">
      <Field label="When"><Input type="date" max={localISO()} value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} data-testid="restore-on" /></Field>
      <Field label="Did it work"><ChoiceSelect value={f.ok ? "ok" : "fail"} onChange={(v) => setF({ ...f, ok: v === "ok" })} options={[["ok", "Yes, everything was there"], ["fail", "No"]]} testid="restore-ok" /></Field>
      <Field label="Note"><Input value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} placeholder="Optional" data-testid="restore-note" /></Field>
    </Ask>
  );
};

/** The command that installs the agent on a server. */
export const AgentDialog = ({ open, onOpenChange, item }) => {
  const [folder, setFolder] = useState("");
  const [cmd, setCmd] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setCmd(null); setFolder(""); } }, [open]);
  const make = async () => {
    setBusy(true);
    try { setCmd((await api.post(`/infra/items/${item.id}/agent`, { backups: folder })).data); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg" data-testid="infra-agent-dialog">
        <DialogHeader>
          <DialogTitle>Connect {item.name}</DialogTitle>
          <DialogDescription>A small program on the server sends its health here every 5 minutes: processor, memory, disk, updates, firewall, services and backups.</DialogDescription>
        </DialogHeader>
        {!cmd ? (
          <div className="space-y-4 min-w-0">
            <Field label="Backup folder on that server" hint="Optional. Its newest file counts as the last backup, so a missed one raises an alert.">
              <Input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="/var/backups" autoCapitalize="none" spellCheck={false} data-testid="agent-folder" />
            </Field>
            <p className="flex items-start gap-2 text-xs text-gray-600"><ShieldCheck className="h-4 w-4 text-emerald-600 shrink-0" />It only reads and sends numbers. It opens no port and ignores whatever comes back, so nobody can use it to run anything there.</p>
          </div>
        ) : (
          <div className="space-y-3 min-w-0">
            <p className="text-sm text-gray-700">Log in to the server and paste this. It works once, within the next hour.</p>
            <CopyBox text={cmd.command} testid="agent-command" label="Command copied" />
            <p className="text-xs text-gray-600">Works on Ubuntu, Debian, AlmaLinux, Rocky and CentOS. To see exactly what it sends, run <code className="font-mono">sudo dotindot-agent --show</code>; to remove it, <code className="font-mono">sudo dotindot-agent --uninstall</code>.</p>
            <p className="text-xs"><a href={cmd.agent_url} target="_blank" rel="noreferrer" className="text-[#C2410C] font-semibold inline-flex items-center gap-1">Read the program first<ExternalLink className="h-3 w-3" /></a></p>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{cmd ? "Done" : "Cancel"}</Button>
          {!cmd && <Button onClick={make} disabled={busy} className={GO} data-testid="agent-make">{busy ? "Making it…" : "Show the command"}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

/** A private address a backup script calls. */
export const BeatDialog = ({ open, onOpenChange, item, onSaved }) => {
  const [d, setD] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setD(null); }, [open]);
  const make = async () => {
    setBusy(true);
    try { setD((await api.post(`/infra/items/${item.id}/beat`)).data); onSaved && onSaved(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg" data-testid="infra-beat-dialog">
        <DialogHeader>
          <DialogTitle>Backup address</DialogTitle>
          <DialogDescription>A private address your backup script opens when it has finished. If it stays quiet for too long, you get an alert.</DialogDescription>
        </DialogHeader>
        {d ? (
          <div className="space-y-3.5 min-w-0">
            <Field label="Put this at the end of the backup script"><CopyBox text={d.ok_line} testid="beat-ok" /></Field>
            <Field label="And this where it fails"><CopyBox text={d.fail_line} testid="beat-fail" /></Field>
            <p className="text-xs text-gray-600">Add <code className="font-mono">?size_mb=120</code> to keep the size too. This address isn't shown again; a new one stops the old one.</p>
          </div>
        ) : <p className="text-sm text-gray-700">{item.beat ? "There is an address already. Making a new one stops the old one." : "It works with any script, cron job or n8n workflow that can open a web address."}</p>}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{d ? "Done" : "Cancel"}</Button>
          {!d && <Button onClick={make} disabled={busy} className={GO} data-testid="beat-make">{busy ? "Making it…" : item.beat ? "Make a new address" : "Make the address"}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

/** Connect a provider account, or give it a new token or name. */
export const AccountDialog = ({ open, onOpenChange, providers, account, start, onSaved }) => {
  const [key, setKey] = useState("");
  const [f, setF] = useState({ name: "", token: "", expires_on: "", import_new: true });
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open) return;
    setKey(account?.provider || start || ""); setBusy(false);
    setF({ name: account?.name || "", token: "", expires_on: account?.expires_on || "", import_new: account ? account.import_new !== false : true });
  }, [open, account, start]);
  const p = providers.find((x) => x.key === key);
  const save = async () => {
    setBusy(true);
    try {
      const b = { name: f.name || undefined, expires_on: f.expires_on || (account ? "" : undefined), import_new: f.import_new, ...(f.token.trim() ? { token: f.token.trim() } : {}) };
      if (account) await api.put(`/infra/accounts/${account.id}`, b); else await api.post("/infra/accounts", { ...b, provider: key });
      toast.success(account ? "Saved" : `${p.label} is connected. Reading it now.`); onOpenChange(false); onSaved();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg" data-testid="infra-account-dialog">
        <DialogHeader>
          <DialogTitle>{account ? account.name : p ? `Connect ${p.label}` : "Connect a provider"}</DialogTitle>
          <DialogDescription>{p ? p.gives : "Renewals, usage, backups and security then arrive by themselves, every hour."}</DialogDescription>
        </DialogHeader>
        {!p ? (
          <div className="grid gap-2">
            {providers.map((x) => (
              <button key={x.key} type="button" onClick={() => setKey(x.key)} data-testid={`account-provider-${x.key}`} className="text-left rounded-xl border border-gray-200 px-3.5 py-3 hover:border-orange-300">
                <span className="block text-sm font-semibold text-gray-900">{x.label}</span><span className="block text-xs text-gray-600 mt-0.5">{x.gives}</span>
              </button>
            ))}
          </div>
        ) : (
          <div className="space-y-3.5 min-w-0">
            <div className="rounded-xl bg-gray-50 border border-gray-200 px-3.5 py-3 text-[13px] text-gray-700">
              <span className="font-semibold text-gray-900">Where to get it: </span>{p.where}{" "}
              <a href={p.url} target="_blank" rel="noreferrer" className="text-[#C2410C] font-semibold inline-flex items-center gap-1 whitespace-nowrap">Open {p.label}<ExternalLink className="h-3 w-3" /></a>
            </div>
            <Field label={account ? `New ${p.token} (the one in use ends in ${account.hint})` : p.token} hint="It's tried first, then encrypted. Nobody can see it again, and dotindot only reads with it.">
              <Input type="password" autoComplete="off" value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} placeholder={account ? "Leave empty to keep it" : "Paste it here"} data-testid="account-token" />
            </Field>
            <div className="grid sm:grid-cols-2 gap-3.5">
              <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={p.label} data-testid="account-name" /></Field>
              <Field label="The token ends on" hint="To be reminded in time"><Input type="date" value={f.expires_on} onChange={(e) => setF({ ...f, expires_on: e.target.value })} data-testid="account-expires" /></Field>
            </div>
            <Toggle label="Add what it finds" hint="Off: only bring items already in the list up to date" checked={f.import_new} onChange={(v) => setF({ ...f, import_new: v })} testid="account-import" />
          </div>
        )}
        {p && (
          <DialogFooter>
            <Button variant="outline" onClick={() => (account || start ? onOpenChange(false) : setKey(""))}>{account || start ? "Cancel" : "Back"}</Button>
            <Button onClick={save} disabled={busy || (!account && !f.token.trim())} className={GO} data-testid="account-save"><KeyRound className="h-4 w-4 mr-1.5" />{busy ? "Trying it…" : account ? "Save" : "Connect"}</Button>
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
};

export const HookDialog = ({ open, onOpenChange, hook, onSaved }) => {
  const [f, setF] = useState({ name: "", url: "", events: "all" });
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) { setSecret(""); setF({ name: hook?.name || "", url: hook?.url || "", events: hook?.events || "all" }); } }, [open, hook]);
  const save = async () => {
    setBusy(true);
    try {
      if (hook) { await api.put(`/infra/hooks/${hook.id}`, f); toast.success("Saved"); onOpenChange(false); } else setSecret((await api.post("/infra/hooks", f)).data.secret);
      onSaved();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg" data-testid="infra-hook-dialog">
        <DialogHeader><DialogTitle>{secret ? "Webhook added" : hook ? `Edit ${hook.name}` : "Send alerts to a webhook"}</DialogTitle>
          <DialogDescription>{secret ? "Keep this signing secret: it's shown only now." : "Every alert is sent as JSON the moment it opens, changes or is solved. Good for n8n, an AI agent or your own tool."}</DialogDescription></DialogHeader>
        {secret ? (
          <div className="space-y-3 min-w-0">
            <CopyBox text={secret} testid="hook-secret" label="Secret copied" />
            <p className="text-xs text-gray-600">To check a message is from us, compare the header <code className="font-mono">X-Dotindot-Signature</code> with the HMAC-SHA256 of the <code className="font-mono">X-Dotindot-Timestamp</code> header, a dot and the body, made with this secret.</p>
          </div>
        ) : (
          <div className="space-y-3.5 min-w-0">
            <Field label="Address"><Input value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} placeholder="https://n8n.example.in/webhook/…" autoCapitalize="none" spellCheck={false} data-testid="hook-url" /></Field>
            <Field label="Name"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="n8n" data-testid="hook-name" /></Field>
            <Field label="Which alerts"><ChoiceSelect value={f.events} onChange={(v) => setF({ ...f, events: v || "all" })} options={[["all", "All of them"], ["critical", "Only urgent ones"]]} testid="hook-events" /></Field>
          </div>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>{secret ? "Done" : "Cancel"}</Button>
          {!secret && <Button onClick={save} disabled={busy || !f.url.trim()} className={GO} data-testid="hook-save">{busy ? "Checking…" : hook ? "Save" : "Add"}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

/** Things the app already knows about: tick what to track. */
export const SuggestDialog = ({ open, onOpenChange, onSaved, canHide }) => {
  const [rows, setRows] = useState(null);
  const [on, setOn] = useState({});
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open) return;
    setRows(null);
    api.get("/infra/suggestions").then((r) => { setRows(r.data.suggestions); setOn(Object.fromEntries(r.data.suggestions.map((x) => [x.key, true]))); }).catch((e) => { toast.error(apiError(e)); setRows([]); });
  }, [open]);
  const keys = (rows || []).filter((x) => on[x.key]).map((x) => x.key);
  const send = async (hide) => {
    setBusy(true);
    try {
      const { data } = await api.post("/infra/suggestions", { keys, hide });
      if (hide) toast.success("They won't be suggested again"); else {
        toast.success(`${data.added} added. The rest is being looked up now.`);
        (data.failed || []).slice(0, 3).forEach((x) => toast.error(`${x.name}: ${x.why}`));
      }
      onOpenChange(false); onSaved();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg" data-testid="infra-suggest-dialog">
        <DialogHeader><DialogTitle>Already in dotindot</DialogTitle><DialogDescription>From client records, Finance and your servers. Pick the ones to keep an eye on.</DialogDescription></DialogHeader>
        {!rows ? <Spinner className="h-32" /> : rows.length === 0 ? <p className="text-sm text-gray-600 py-6 text-center">Nothing left to add.</p> : (
          <div className="max-h-[50vh] overflow-y-auto -mx-1 px-1 divide-y divide-gray-100">
            {rows.map((x) => (
              <label key={x.key} className="flex items-center gap-3 py-2.5 cursor-pointer" data-testid={`suggest-${x.key}`}>
                <Checkbox checked={!!on[x.key]} onCheckedChange={(v) => setOn({ ...on, [x.key]: !!v })} />
                <KindIcon kind={x.kind} className="h-8 w-8" size={15} />
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-gray-900 [overflow-wrap:anywhere]">{x.name}</span>
                  <span className="block text-xs text-gray-500">{x.why}{x.renews_on ? `. Renews ${fmtDate(x.renews_on)}` : ""}</span></span>
              </label>
            ))}
          </div>
        )}
        <DialogFooter>
          {canHide && keys.length > 0 && <Button variant="outline" disabled={busy} onClick={() => send(true)} data-testid="suggest-hide">Don't suggest these</Button>}
          <Button disabled={busy || !keys.length} onClick={() => send(false)} className={GO} data-testid="suggest-add">{busy ? "Adding…" : `Add ${keys.length || ""}`.trim()}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
