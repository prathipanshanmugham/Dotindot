// Domains & hosting → Connections: provider accounts, AI agents (the app's MCP server), webhooks, and when to alert.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Plus, RefreshCw, MoreHorizontal, Bot, Webhook, BellRing, Plug, CircleCheck, TriangleAlert, OctagonAlert, Lightbulb, Server } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ChoiceSelect } from "@/components/Combo";
import { Empty, Field, Pill, Spinner, ago, fmtDate } from "@/components/kit";
import { AccountDialog, Ask, HookDialog } from "@/pages/infra/InfraDialogs";
import { CopyBox } from "@/pages/infra/InfraParts";

const GO = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const LETTER = { hostinger: "H", godaddy: "G", cloudflare: "C", digitalocean: "D" };

const Block = ({ icon: Icon, title, sub, action, children, testid }) => (
  <Card className="border-gray-200/80 shadow-sm" data-testid={testid}>
    <CardContent className="p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0 flex-1 basis-60">
          <span className="h-9 w-9 rounded-xl bg-[#FFF7ED] text-[#F26B21] flex items-center justify-center shrink-0"><Icon style={{ height: 17, width: 17 }} /></span>
          <div className="min-w-0"><h2 className="text-sm font-semibold text-gray-900">{title}</h2><p className="text-[13px] text-gray-600 mt-0.5">{sub}</p></div>
        </div>
        {action}
      </div>
      {children && <div className="mt-4">{children}</div>}
    </CardContent>
  </Card>
);

const Account = ({ a, onEdit, onRemove, reload }) => {
  const [busy, setBusy] = useState(false);
  const sync = async () => {
    setBusy(true);
    try { const { data } = await api.post(`/infra/accounts/${a.id}/sync`); (data.error ? toast.error : toast.success)(data.message); reload(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const pause = async () => { try { await api.put(`/infra/accounts/${a.id}`, { paused: !a.paused }); reload(); } catch (e) { toast.error(apiError(e)); } };
  const working = busy || a.syncing;
  return (
    <div className="flex items-start gap-3 py-3.5" data-testid={`infra-account-${a.id}`}>
      <span className="h-9 w-9 rounded-full bg-gray-900 text-white text-sm font-bold flex items-center justify-center shrink-0" aria-hidden>{LETTER[a.provider]}</span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-semibold text-gray-900">{a.name}</span>
          {a.paused ? <Pill>Paused</Pill> : working ? <Pill tone="blue">Reading it now</Pill> : a.error ? <Pill tone="red"><OctagonAlert className="h-3 w-3" />Not syncing</Pill> : <Pill tone="green"><CircleCheck className="h-3 w-3" />Connected</Pill>}</div>
        <p className="text-xs text-gray-600 mt-0.5">{[a.name !== a.label && a.label, `${a.items || 0} item${a.items === 1 ? "" : "s"}`, a.last_ok_at ? `last read ${ago(a.last_ok_at)}` : "", `token ends in ${a.hint}`, a.expires_on && `works until ${fmtDate(a.expires_on)}`].filter(Boolean).join(", ")}</p>
        {a.error && !a.paused && <p className="text-xs text-red-700 mt-1 [overflow-wrap:anywhere]">{a.error}</p>}
      </div>
      <div className="flex items-center gap-1 shrink-0">
        <Button size="sm" variant="outline" onClick={sync} disabled={working || a.paused} data-testid={`account-sync-${a.id}`}><RefreshCw className={`h-3.5 w-3.5 sm:mr-1.5 ${working ? "animate-spin" : ""}`} /><span className="hidden sm:inline">Read now</span></Button>
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="h-9 w-9" aria-label={`More for ${a.name}`} data-testid={`account-more-${a.id}`}><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={onEdit}>Name or new token</DropdownMenuItem>
            <DropdownMenuItem onClick={pause}>{a.paused ? "Start again" : "Pause"}</DropdownMenuItem>
            <DropdownMenuItem onClick={onRemove} className="text-red-600" data-testid={`account-remove-${a.id}`}>Disconnect</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
};

const Hook = ({ h, onEdit, onRemove, reload }) => {
  const [busy, setBusy] = useState(false);
  const test = async () => {
    setBusy(true);
    try { const { data } = await api.post(`/infra/hooks/${h.id}/test`); if (data.ok) toast.success("The test arrived"); else toast.error(data.error); reload(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const toggle = async (v) => { try { await api.put(`/infra/hooks/${h.id}`, { active: v }); reload(); } catch (e) { toast.error(apiError(e)); } };
  return (
    <div className="flex items-start gap-3 py-3.5" data-testid={`infra-hook-${h.id}`}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-semibold text-gray-900">{h.name}</span><Pill>{h.events === "critical" ? "Urgent ones" : "All alerts"}</Pill></div>
        <p className="text-xs text-gray-600 mt-0.5 truncate font-mono">{h.url}</p>
        <p className={`text-xs mt-1 ${h.last_error ? "text-red-700" : "text-gray-500"}`}>{h.last_error ? `${h.last_error} (${ago(h.last_at)})` : h.last_at ? `Last one arrived ${ago(h.last_at)}` : "Nothing sent yet"}</p>
      </div>
      <div className="flex items-center gap-2 shrink-0">
        <Switch checked={h.active} onCheckedChange={toggle} aria-label={`${h.name} on or off`} />
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="h-9 w-9" aria-label={`More for ${h.name}`} data-testid={`hook-more-${h.id}`}><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuItem onClick={test} disabled={busy} data-testid={`hook-test-${h.id}`}>Send a test</DropdownMenuItem>
            <DropdownMenuItem onClick={onEdit}>Edit</DropdownMenuItem>
            <DropdownMenuItem onClick={onRemove} className="text-red-600">Remove</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </div>
  );
};

const HOURS = Array.from({ length: 24 }, (_, h) => [String(h), `${h % 12 || 12} ${h < 12 ? "am" : "pm"}`]);
const DAYS = [60, 45, 30, 21, 14, 7, 3, 1];

const AlertSettings = ({ s, onSaved }) => {
  const [f, setF] = useState(s);
  const [busy, setBusy] = useState(false);
  useEffect(() => setF(s), [s]);
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  const dirty = JSON.stringify(f) !== JSON.stringify(s);
  const day = (n) => set("renew_days", f.renew_days.includes(n) ? f.renew_days.filter((x) => x !== n) : [...f.renew_days, n].sort((a, b) => b - a));
  const save = async () => {
    setBusy(true);
    try { onSaved((await api.put("/infra/settings", { ...f, disk_warn: Number(f.disk_warn), disk_bad: Number(f.disk_bad), hot: Number(f.hot), silent_minutes: Number(f.silent_minutes) })).data); toast.success("Saved"); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-5">
      <Field label="Remind about renewals this many days before">
        <div className="flex flex-wrap gap-2">
          {DAYS.map((n) => {
            const on = f.renew_days.includes(n);
            return <button key={n} type="button" aria-pressed={on} onClick={() => day(n)} data-testid={`renew-day-${n}`} className={`h-9 min-w-[44px] px-3 rounded-full border text-sm font-medium ${on ? "border-[#F26B21] bg-orange-50 text-[#9A3412]" : "border-gray-200 text-gray-600"}`}>{n}</button>;
          })}
        </div>
      </Field>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Field label="Disk: warn at (%)"><Input type="number" min="50" max="98" value={f.disk_warn} onChange={(e) => set("disk_warn", e.target.value)} data-testid="set-disk-warn" /></Field>
        <Field label="Disk: urgent at (%)"><Input type="number" min="60" max="99" value={f.disk_bad} onChange={(e) => set("disk_bad", e.target.value)} data-testid="set-disk-bad" /></Field>
        <Field label="CPU or memory high at (%)"><Input type="number" min="50" max="100" value={f.hot} onChange={(e) => set("hot", e.target.value)} data-testid="set-hot" /></Field>
        <Field label="Server silent after (minutes)"><Input type="number" min="11" max="1440" value={f.silent_minutes} onChange={(e) => set("silent_minutes", e.target.value)} data-testid="set-silent" /></Field>
      </div>
      <div className="grid sm:grid-cols-2 gap-x-8 gap-y-4">
        <div>
          <label className="flex items-start justify-between gap-3 cursor-pointer"><span><span className="block text-sm font-medium text-gray-700">Quiet hours</span><span className="block text-xs text-gray-500">Only urgent alerts come through; the rest wait until morning</span></span>
            <Switch checked={f.quiet} onCheckedChange={(v) => set("quiet", v)} data-testid="set-quiet" /></label>
          {f.quiet && (
            <div className="flex items-center gap-2 mt-2.5 text-sm text-gray-600">
              <ChoiceSelect value={String(f.quiet_from)} onChange={(v) => set("quiet_from", Number(v))} options={HOURS} className="w-[104px]" testid="set-quiet-from" />to
              <ChoiceSelect value={String(f.quiet_to)} onChange={(v) => set("quiet_to", Number(v))} options={HOURS} className="w-[104px]" testid="set-quiet-to" />
            </div>
          )}
        </div>
        <label className="flex items-start justify-between gap-3 cursor-pointer h-fit"><span><span className="block text-sm font-medium text-gray-700">Email the urgent ones too</span><span className="block text-xs text-gray-500">Needs email set up in Messages & payments</span></span>
          <Switch checked={f.email} onCheckedChange={(v) => set("email", v)} data-testid="set-email" /></label>
      </div>
      <p className="text-xs text-gray-600">Everyone chooses for themselves whether alerts reach their phone, in Settings → Alerts.</p>
      {dirty && <Button onClick={save} disabled={busy || !f.renew_days.length} className={GO} data-testid="infra-settings-save">{busy ? "Saving…" : "Save"}</Button>}
    </div>
  );
};

export default function InfraConnections({ onChanged, onSuggest }) {
  const [c, setC] = useState(null);
  const [account, setAccount] = useState(null);              // {} new | {account}
  const [hook, setHook] = useState(null);                    // {} new | {hook}
  const [gone, setGone] = useState(null);                    // {kind, row}
  const load = useCallback(() => api.get("/infra/connections").then((r) => setC(r.data)).catch((e) => toast.error(apiError(e))), []);
  useEffect(() => { load(); }, [load]);
  const syncing = c?.accounts.some((a) => a.syncing);
  useEffect(() => {
    if (!syncing) return undefined;
    const t = setInterval(() => { load(); onChanged(); }, 2500);          // show what arrives
    return () => clearInterval(t);
  }, [syncing, load, onChanged]);
  if (!c) return <Spinner />;
  if (!c.can_connect) return <Card className="border-gray-200/80 shadow-sm"><Empty icon={Plug} title="Someone else looks after connections" sub="Provider accounts, webhooks and alert settings are for people who manage Domains & hosting and can see every location." /></Card>;
  const both = () => { load(); onChanged(); };
  const mcp = `${c.base_url}/api/mcp`;
  const ai = c.agents;
  return (
    <div className="space-y-5">
      <Block icon={Plug} title="Provider accounts" testid="infra-accounts" sub="Domains, servers, prices, usage and backups are read every hour. dotindot never changes anything there."
        action={<Button onClick={() => setAccount({})} className={GO} data-testid="account-add"><Plus className="h-4 w-4 mr-1.5" />Connect</Button>}>
        {c.accounts.length === 0 ? (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-2">
            {c.providers.map((p) => (
              <button key={p.key} type="button" onClick={() => setAccount({ start: p.key })} data-testid={`provider-${p.key}`} className="flex items-center gap-2.5 rounded-xl border border-gray-200 px-3 py-3 text-left text-sm font-medium text-gray-900 hover:border-orange-300">
                <span className="h-7 w-7 rounded-full bg-gray-900 text-white text-xs font-bold flex items-center justify-center shrink-0" aria-hidden>{LETTER[p.key]}</span>{p.label}
              </button>
            ))}
          </div>
        ) : <div className="divide-y divide-gray-100 -my-3.5">{c.accounts.map((a) => <Account key={a.id} a={a} reload={both} onEdit={() => setAccount({ account: a })} onRemove={() => setGone({ kind: "account", row: a })} />)}</div>}
      </Block>

      <Block icon={Server} title="Servers anywhere else" testid="infra-agent-info" sub="AWS, Contabo, an office machine: add the server, open it here and choose Connect. One command installs a small program that reports its health every 5 minutes."
        action={<Button asChild variant="outline"><Link to="/infra?tab=servers">Go to servers</Link></Button>} />

      <Block icon={Bot} title="AI agents" testid="infra-ai" sub="Claude, ChatGPT, n8n or your own agent can ask what needs attention, look into it and, if you allow it, act on alerts here. They connect over MCP."
        action={ai?.can_manage ? <Button asChild variant="outline" data-testid="infra-ai-add"><Link to="/settings/ai?only=infra"><Plus className="h-4 w-4 mr-1.5" />Key for an agent</Link></Button> : null}>
        <div className="space-y-3">
          <div><div className="text-xs font-medium text-gray-600 mb-1">MCP address</div><CopyBox text={mcp} testid="infra-mcp" label="Address copied" /></div>
          {!ai?.enabled && <p className="flex items-start gap-2 text-[13px] text-gray-700"><TriangleAlert className="h-4 w-4 text-amber-600 shrink-0 mt-px" /><span>AI connections are switched off. {ai?.can_manage ? <Link to="/settings/ai" className="font-semibold text-[#C2410C]">Switch them on in Settings → AI</Link> : "Someone with AI settings access can switch them on."}</span></p>}
          {ai?.connections.length > 0 && (
            <div className="rounded-xl border border-gray-200 divide-y divide-gray-100">
              {ai.connections.map((x) => (
                <div key={x.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-sm">
                  <span className="min-w-0"><span className="block font-medium text-gray-900 truncate">{x.name}</span><span className="block text-xs text-gray-500">{x.only_here ? "Only Domains & hosting" : "Everything its login can open"}{x.last_used_at ? `, used ${ago(x.last_used_at)}` : ", not used yet"}</span></span>
                  <Pill tone={x.access === "read" ? "gray" : "orange"}>{{ read: "Can look", write: "Can look and change", full: "Full control" }[x.access] || x.access}</Pill>
                </div>
              ))}
            </div>
          )}
          <p className="text-xs text-gray-600">Whatever an agent may do, it can't open provider tokens, webhooks or server keys.</p>
        </div>
      </Block>

      <Block icon={Webhook} title="Webhooks" testid="infra-hooks" sub="Send each alert to n8n, an AI agent or another tool as signed JSON, the moment it happens."
        action={<Button variant="outline" onClick={() => setHook({})} data-testid="hook-add"><Plus className="h-4 w-4 mr-1.5" />Add</Button>}>
        {c.hooks.length > 0 && <div className="divide-y divide-gray-100 -my-3.5">{c.hooks.map((h) => <Hook key={h.id} h={h} reload={load} onEdit={() => setHook({ hook: h })} onRemove={() => setGone({ kind: "hook", row: h })} />)}</div>}
      </Block>

      <Block icon={BellRing} title="When to alert" testid="infra-alert-settings" sub="Alerts go to the bell, the phone and email: first to whoever looks after the item, and for anything that matters to everyone who manages it.">
        <AlertSettings s={c.settings} onSaved={(s) => { setC({ ...c, settings: s }); onChanged(); }} />
      </Block>

      <button type="button" onClick={onSuggest} className="flex items-center gap-2 text-sm font-semibold text-[#C2410C]" data-testid="infra-suggest"><Lightbulb className="h-4 w-4" />See what dotindot already knows about</button>

      <AccountDialog open={!!account} onOpenChange={(o) => !o && setAccount(null)} providers={c.providers} account={account?.account} start={account?.start} onSaved={both} />
      <HookDialog open={!!hook} onOpenChange={(o) => !o && setHook(null)} hook={hook?.hook} onSaved={load} />
      <Ask open={!!gone} onOpenChange={(o) => !o && setGone(null)} title={gone?.kind === "hook" ? `Remove ${gone?.row.name}?` : `Disconnect ${gone?.row.name || ""}?`} danger testid="infra-gone"
        text={gone?.kind === "hook" ? "Alerts stop going there." : "Its token is erased. What it added stays in the list, and is then kept up to date by hand."} action={gone?.kind === "hook" ? "Remove" : "Disconnect"}
        onSend={async () => { const { data } = await api.delete(gone.kind === "hook" ? `/infra/hooks/${gone.row.id}` : `/infra/accounts/${gone.row.id}`); toast.success(data.message || "Removed"); both(); }} />
    </div>
  );
}
