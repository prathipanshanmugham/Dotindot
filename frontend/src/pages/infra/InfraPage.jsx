// Domains & hosting (/infra) — every domain, website, hosting plan and server: renewals, health, usage, backups and security.
// Backend: routes_infra.py. Tabs: Overview, one per kind, Alerts, Connections (provider accounts, AI agents, webhooks, settings).
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { Plus, Search, Plug, Globe, Download, ChevronDown, FileText, FileSpreadsheet, Lightbulb, BellRing } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ChoiceSelect } from "@/components/Combo";
import { BranchFilter, useBranchOptions } from "@/components/BranchFilter";
import { Empty, FilterBar, PageHead, PillTabs, Spinner, download, localISO } from "@/components/kit";
import InfraOverview, { Board } from "@/pages/infra/InfraOverview";
import InfraConnections from "@/pages/infra/InfraConnections";
import { AccountDialog, ItemDialog, SuggestDialog } from "@/pages/infra/InfraDialogs";
import { AlertRow, KINDS } from "@/pages/infra/InfraParts";

const GO = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const KIND_OF = Object.fromEntries(Object.entries(KINDS).map(([k, m]) => [m.tab, k]));

/** Reload every minute while the page is on screen. */
const useEveryMinute = (fn) => {
  useEffect(() => {
    const t = setInterval(() => { if (document.visibilityState === "visible") fn(); }, 60000);
    return () => clearInterval(t);
  }, [fn]);
};

const Start = ({ canManage, canConnect, suggestions, onAdd, onConnect, onSuggest }) => (
  <Card className="border-gray-200/80 shadow-sm" data-testid="infra-start">
    <CardContent className="p-5 sm:p-7">
      <h2 className="text-lg font-semibold text-gray-900">Never miss a renewal or an outage</h2>
      <p className="text-sm text-gray-600 mt-1 max-w-xl">Add a domain and its expiry, SSL, DNS and website are watched from then on. Connect your provider and servers, backups and prices arrive by themselves.</p>
      {canManage ? (
        <div className="grid sm:grid-cols-3 gap-3 mt-5">
          {canConnect && <button type="button" onClick={onConnect} className="text-left rounded-xl border border-gray-200 p-4 hover:border-orange-300" data-testid="start-connect"><Plug className="h-5 w-5 text-[#F26B21]" /><span className="block text-sm font-semibold text-gray-900 mt-2">Connect a provider</span><span className="block text-xs text-gray-600 mt-0.5">Hostinger, GoDaddy, Cloudflare or DigitalOcean</span></button>}
          <button type="button" onClick={onAdd} className="text-left rounded-xl border border-gray-200 p-4 hover:border-orange-300" data-testid="start-add"><Globe className="h-5 w-5 text-[#F26B21]" /><span className="block text-sm font-semibold text-gray-900 mt-2">Add a domain or server</span><span className="block text-xs text-gray-600 mt-0.5">One name is enough to start</span></button>
          {suggestions > 0 && <button type="button" onClick={onSuggest} className="text-left rounded-xl border border-orange-200 bg-[#FFF7ED] p-4" data-testid="start-suggest"><Lightbulb className="h-5 w-5 text-[#F26B21]" /><span className="block text-sm font-semibold text-gray-900 mt-2">Use what we know</span><span className="block text-xs text-gray-600 mt-0.5">{suggestions} found in client records and Finance</span></button>}
        </div>
      ) : <p className="text-sm text-gray-600 mt-4">Nothing is tracked yet. Someone who manages Domains & hosting can add the first one.</p>}
    </CardContent>
  </Card>
);

const SORTS = [["attention", "Problems first"], ["renewal", "Renews soonest"], ["name", "Name"], ["cost", "Costs most"]];

/** One kind of thing: search, filter, the board with its own columns. */
function KindList({ kind, version, onAdd, canManage, branch }) {
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("active");
  const [whose, setWhose] = useState("all");
  const [sort, setSort] = useState("attention");
  const load = useCallback(() => api.get("/infra/items", { params: { kind, status }, latest: true }).then((r) => setRows(r.data.items)).catch((e) => { toast.error(apiError(e)); setRows([]); }), [kind, status]);
  useEffect(() => { setRows(null); load(); }, [load]);
  useEffect(() => { if (version) load(); }, [version, load]);
  useEveryMinute(load);
  const clients = useMemo(() => [...new Map((rows || []).filter((r) => r.client_id).map((r) => [r.client_id, r.client_name])).entries()].sort((a, b) => a[1].localeCompare(b[1])), [rows]);
  const list = useMemo(() => {
    const t = q.trim().toLowerCase();
    let l = (rows || []).filter((r) => (whose === "all" || (whose === "ours" ? !r.client_id : r.client_id === whose)) && (branch === "all" || r.location_id === branch)
      && (!t || [r.name, r.client_name, r.provider_name, r.ip, r.plan].some((x) => (x || "").toLowerCase().includes(t))));
    if (sort === "renewal") l = [...l].sort((a, b) => (a.days_left ?? 1e6) - (b.days_left ?? 1e6));
    if (sort === "name") l = [...l].sort((a, b) => a.name.localeCompare(b.name));
    if (sort === "cost") l = [...l].sort((a, b) => (b.yearly || 0) - (a.yearly || 0));
    return l;
  }, [rows, q, whose, sort, branch]);
  const m = KINDS[kind];
  if (!rows) return <Spinner />;
  return (
    <div className="space-y-4">
      <FilterBar testid="infra-filters" active={(status !== "active") + (whose !== "all") + (sort !== "attention")}
        search={<><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search ${m.plural.toLowerCase()}`} className="pl-9 h-11 sm:h-10" data-testid="infra-search" /></>}>
        <ChoiceSelect value={whose} onChange={(v) => setWhose(v || "all")} options={[["all", "Everyone's"], ["ours", "Ours"], ...clients]} className="w-[180px]" testid="infra-whose" />
        <ChoiceSelect value={status} onChange={(v) => setStatus(v || "active")} options={[["active", "In use"], ["paused", "Paused"], ["ended", "Ended"], ["all", "All"]]} className="w-[130px]" testid="infra-status" />
        <ChoiceSelect value={sort} onChange={(v) => setSort(v || "attention")} options={SORTS} className="w-[160px]" testid="infra-sort" />
      </FilterBar>
      <Card className="border-gray-200/80 shadow-sm">
        {list.length === 0 ? (
          <Empty icon={m.icon} title={rows.length ? "Nothing matches" : `No ${m.plural.toLowerCase()} here yet`} sub={rows.length ? "Try another word or filter." : kind === "domain" ? "Add one and its expiry, SSL, DNS and website are watched from then on." : "Add one by hand, or connect its provider."}
            action={!rows.length && canManage ? <Button onClick={onAdd} className={GO} data-testid="infra-empty-add"><Plus className="h-4 w-4 mr-1.5" />Add</Button> : null} />
        ) : <Board rows={list} first={50} price testid={`infra-list-${kind}`} />}
      </Card>
    </div>
  );
}

function Alerts({ canManage, version, reload }) {
  const [state, setState] = useState("open");
  const [rows, setRows] = useState(null);
  const load = useCallback(() => api.get("/infra/alerts", { params: { state }, latest: true }).then((r) => setRows(r.data.alerts)).catch((e) => { toast.error(apiError(e)); setRows([]); }), [state]);
  useEffect(() => { setRows(null); load(); }, [load]);
  useEffect(() => { if (version) load(); }, [version, load]);
  useEveryMinute(load);
  return (
    <div className="space-y-4">
      <PillTabs tabs={[["open", "Open"], ["resolved", "Solved"]]} value={state} onChange={setState} testid="infra-alert-state" />
      <Card className="border-gray-200/80 shadow-sm">
        {!rows ? <Spinner /> : rows.length === 0 ? <Empty icon={BellRing} title={state === "open" ? "Nothing needs attention" : "No solved alerts yet"} sub={state === "open" ? "You'll get an alert in the bell and on your phone the moment something is wrong." : ""} />
          : <div className="divide-y divide-gray-100">{rows.map((a) => <AlertRow key={a.id} a={a} canManage={canManage} onChanged={() => { load(); reload(); }} />)}</div>}
      </Card>
    </div>
  );
}

export default function InfraPage() {
  const { hasPerm } = useAuth();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const tab = sp.get("tab") || "overview";
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);                 // goes up after a change, so the open tab reloads too
  const [branch, setBranch] = useState("all");
  const [add, setAdd] = useState(null);                      // {kind}
  const [suggest, setSuggest] = useState(false);
  const [connect, setConnect] = useState(null);              // the provider list for the connect dialog
  const branches = useBranchOptions();
  const load = useCallback(() => api.get("/infra/overview", { params: branch === "all" ? {} : { branch }, latest: true }).then((r) => { setD(r.data); setError(""); }).catch((e) => setError(apiError(e))), [branch]);
  useEffect(() => { load(); }, [load]);
  useEveryMinute(load);
  const reload = useCallback(() => { load(); setVersion((v) => v + 1); }, [load]);
  const go = (t) => setSp(t === "overview" ? {} : { tab: t });
  const openConnect = async () => {
    try { setConnect((await api.get("/infra/connections")).data.providers); } catch (e) { toast.error(apiError(e)); }
  };
  const added = (ids) => { reload(); if (ids.length === 1) nav(`/infra/${ids[0]}`); };

  if (!d) return error ? <Empty icon={Globe} title="Domains & hosting couldn't load" sub={error} action={<Button variant="outline" onClick={load}>Try again</Button>} /> : <Spinner />;
  const total = Object.values(d.counts).reduce((a, b) => a + b, 0) + d.paused;
  const open = d.alerts.filter((a) => !a.snoozed).length;
  const kind = KIND_OF[tab];
  const tabs = [["overview", "Overview"], ...Object.entries(KINDS).map(([k, m]) => [m.tab, m.plural, d.counts[k] || null]), ["alerts", "Alerts", open || null], ["connections", "Connections"]];
  return (
    <div className="space-y-5 max-w-7xl" data-testid="infra-page">
      <PageHead kicker="Operations" title="Domains & hosting" sub="Renewals, health, usage, backups and security of everything you run"
        actions={<>
          {branches.length > 1 && !["alerts", "connections"].includes(tab) && <BranchFilter value={branch} onChange={setBranch} testid="infra-branch-filter" className="w-[150px] sm:w-[180px]" />}
          {hasPerm("reports") && total > 0 && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild><Button variant="outline" className="px-3 sm:px-4" aria-label="Export" data-testid="infra-export"><Download className="h-4 w-4 sm:mr-1.5" /><span className="hidden sm:inline">Export</span><ChevronDown className="h-3 w-3 sm:ml-1 text-gray-400" /></Button></DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onClick={() => download("/reports/template/hosting/export", `domains-hosting-${localISO()}.pdf`, { format: "pdf" })}><FileText className="h-3.5 w-3.5 mr-2 text-[#F26B21]" />PDF</DropdownMenuItem>
                <DropdownMenuItem onClick={() => download("/reports/template/hosting/export", `domains-hosting-${localISO()}.xlsx`, { format: "xlsx" })}><FileSpreadsheet className="h-3.5 w-3.5 mr-2 text-emerald-600" />Excel</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          {d.can_manage && <Button onClick={() => setAdd({ kind: kind || "domain" })} className={GO} data-testid="infra-add"><Plus className="h-4 w-4 mr-1.5" />Add</Button>}
        </>} />
      <PillTabs tabs={tabs} value={tab} onChange={go} testid="infra-tab" />

      {tab === "overview" && (total === 0 ? <Start canManage={d.can_manage} canConnect={d.can_connect} suggestions={d.suggestions} onAdd={() => setAdd({ kind: "domain" })} onConnect={openConnect} onSuggest={() => setSuggest(true)} />
        : <InfraOverview d={d} reload={reload} onTab={go} onSuggest={() => setSuggest(true)} />)}
      {kind && <KindList key={kind} kind={kind} version={version} onAdd={() => setAdd({ kind })} canManage={d.can_manage} branch={branch} />}
      {tab === "alerts" && <Alerts canManage={d.can_manage} version={version} reload={load} />}
      {tab === "connections" && <InfraConnections onChanged={reload} onSuggest={() => setSuggest(true)} />}

      <ItemDialog open={!!add} onOpenChange={(o) => !o && setAdd(null)} kind={add?.kind} onSaved={added} />
      <SuggestDialog open={suggest} onOpenChange={setSuggest} onSaved={reload} canHide={d.can_connect} />
      <AccountDialog open={!!connect} onOpenChange={(o) => !o && setConnect(null)} providers={connect || []} onSaved={() => { reload(); go("connections"); }} />
    </div>
  );
}
