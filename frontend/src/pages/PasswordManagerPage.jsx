import { useEffect, useState, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { useRecordDelete, RowDeleteControls, BulkDeleteBar } from "@/components/RecordDelete";
import api, { apiError } from "@/lib/api";
import { copyText } from "@/lib/native";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { KeyRound, Plus, Pencil, Trash2, Eye, ShieldCheck, ShieldAlert, Clock, Search, RefreshCw, Copy, Crown, EyeOff, Hourglass, Lock, Unlock } from "lucide-react";
import { PillTabs } from "@/components/kit";
import { PasswordEntryDialog } from "@/pages/passwords/PasswordEntryDialog";
import { RevealDialog } from "@/pages/passwords/RevealDialog";
import PasswordRequests, { AskDialog } from "@/pages/passwords/PasswordRequests";
import { PlanLine, PlanPill, seesPlans, shortDay } from "@/pages/passwords/plans";

const STATUS = {
  ok: { label: "Healthy", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  due_soon: { label: "Due soon", cls: "bg-amber-50 text-amber-700 border-amber-200" },
  overdue: { label: "Overdue", cls: "bg-red-50 text-red-700 border-red-200" },
  unknown: { label: "Never set", cls: "bg-gray-100 text-gray-500 border-gray-200" },
};

const ALL = { twofa: "all", status: "all", plan: "all" };

/** A figure that is a shortcut too: tap it to see just those logins, tap it again to see all. */
const Stat = ({ label, value, tone, icon: Icon, testid, on, onClick }) => (
  <button type="button" onClick={onClick} aria-pressed={!!on} data-testid={testid}
    className={`min-w-0 text-left rounded-xl border bg-white shadow-sm p-3.5 sm:p-4 flex items-start gap-3 transition-colors ${on ? "border-[#F26B21] ring-1 ring-[#F26B21]" : "border-gray-200/80 hover:border-orange-200"}`}>
    <span className={`h-9 w-9 rounded-lg flex items-center justify-center shrink-0 ${tone}`}><Icon className="h-4 w-4" /></span>
    <span className="min-w-0"><span className="block text-2xl font-bold text-gray-900 font-mono leading-none">{value}</span><span className="block text-[11px] text-gray-500 mt-1 leading-tight">{label}</span></span>
  </button>
);

const TwoFA = ({ e }) => (e.twofa_enabled
  ? <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 gap-1 whitespace-nowrap"><ShieldCheck className="h-3 w-3" />{(e.twofa_method || "on").toUpperCase()}</Badge>
  : <Badge variant="outline" className="bg-red-50 text-red-700 border-red-200 gap-1 whitespace-nowrap" data-testid={`pw-no2fa-${e.id}`}><ShieldAlert className="h-3 w-3" /> 2FA off</Badge>);

export default function PasswordManagerPage() {
  const { hasPerm, user } = useAuth();
  const canReveal = hasPerm("password_manager.reveal");
  const approver = ["super_admin", "admin"].includes(user?.role) || !!user?.ceo_of?.length;
  const plans = seesPlans(user);                             // which apps are premium, on which plan: admins only
  const [params, setParams] = useSearchParams();
  const tab = approver && params.get("tab") === "requests" ? "requests" : "vault";
  const client = params.get("client") || "";                 // only one client's logins (from their page or their welcome form)
  const [rows, setRows] = useState([]);
  const [summary, setSummary] = useState(null);
  const [filters, setFilters] = useState({ ...ALL, search: "" });
  const [editing, setEditing] = useState(undefined); // undefined closed, null new, obj edit
  const [editAt, setEditAt] = useState(null);        // "plan": open the form at that part
  const [revealTarget, setRevealTarget] = useState(null); // {entry, mode, once, requestId}
  const [asking, setAsking] = useState(null);
  const [revealed, setRevealed] = useState({}); // id -> {password, until}
  const [, tick] = useState(0);
  const direct = !!summary?.direct_view;

  const del = useRecordDelete({ coll: "password_entries", permKey: "password_manager.delete", rows, onDeleted: () => load(),
    oneByOne: (e) => (e.owner_id === user.id ? `/passwords/${e.id}` : null) });          // your own entries, always
  const load = useCallback(() => {
    const p = {};
    if (filters.twofa !== "all") p.twofa = filters.twofa;
    if (filters.status !== "all") p.status = filters.status;
    if (filters.plan !== "all") p.plan = filters.plan;
    if (filters.search.trim()) p.search = filters.search.trim();
    if (client) p.client = client;
    api.get("/passwords", { params: p, latest: true }).then((r) => setRows(r.data)).catch((e) => toast.error(apiError(e)));
    api.get("/passwords/summary").then((r) => setSummary(r.data)).catch(() => {});
  }, [filters, client]);

  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);

  // revealed passwords hide again after 30s (the countdown re-renders each second)
  useEffect(() => {
    if (!Object.keys(revealed).length) return undefined;
    const t = setInterval(() => {
      const now = Date.now();
      setRevealed((r) => Object.fromEntries(Object.entries(r).filter(([, v]) => v.until > now)));
      tick((n) => n + 1);
    }, 1000);
    return () => clearInterval(t);
  }, [revealed]);

  const clearClipboardLater = () => setTimeout(() => navigator.clipboard?.writeText("").catch(() => {}), 30000);
  const copy = async (pw) => { if (await copyText(pw, "Copied. The clipboard clears in 30 seconds.", "The browser blocked the clipboard. Use Show instead.")) clearClipboardLater(); };
  const onRevealed = (id, password, mode) => {
    if (mode === "copy") {
      copy(password);
    } else {
      setRevealed((r) => ({ ...r, [id]: { password, until: Date.now() + 30000 } }));
    }
    setRevealTarget(null);
    if (!direct) load();   // the approval is used up
  };
  const setPlan = async (e, plan) => {
    try { await api.put(`/passwords/${e.id}`, { plan }); toast.success(plan ? `${e.name}: ${plan}` : `${e.name}: no plan set`); load(); } catch (err) { toast.error(apiError(err)); }
  };
  const openForm = (e, at = null) => { setEditAt(at); setEditing(e); };
  const only = (f) => setFilters((x) => ({ ...ALL, search: x.search, ...(Object.entries(f).every(([k, v]) => x[k] === v) ? {} : f) }));
  const cancelAsk = async (e) => {
    try { await api.post(`/password-requests/${e.my_request.id}/cancel`); toast.success("Request cancelled"); load(); } catch (err) { toast.error(apiError(err)); }
  };

  /** What the password spot shows: the password (30s), or the way to get it for this person. */
  const PwCell = ({ e }) => {
    const rv = revealed[e.id];
    if (rv) {
      return (
        <div className="flex items-center gap-1.5 min-w-0" data-testid={`pw-revealed-${e.id}`}>
          <code className="text-xs bg-gray-900 text-emerald-300 rounded px-2 py-1 truncate max-w-[180px] select-all">{rv.password}</code>
          <button type="button" onClick={() => copy(rv.password)} className="p-2 -m-1 text-gray-400 hover:text-gray-700" aria-label="Copy" data-testid={`pw-copy-${e.id}`}><Copy className="h-4 w-4" /></button>
          <button type="button" onClick={() => setRevealed((r) => { const n = { ...r }; delete n[e.id]; return n; })} className="p-2 -m-1 text-gray-400 hover:text-gray-700" aria-label="Hide"><EyeOff className="h-4 w-4" /></button>
          <span className="text-[11px] text-gray-400 font-mono">{Math.max(0, Math.ceil((rv.until - Date.now()) / 1000))}s</span>
        </div>
      );
    }
    if (!e.has_password) return <span className="text-xs text-gray-400">No password saved</span>;
    if (!canReveal) return <span className="text-gray-400 tracking-widest">••••••••</span>;
    if (direct) {
      return (
        <div className="flex items-center gap-1"><span className="text-gray-400 tracking-widest mr-1">••••••••</span>
          <button type="button" onClick={() => setRevealTarget({ entry: e, mode: "reveal" })} className="p-2 rounded-lg text-gray-400 hover:text-[#F26B21] hover:bg-orange-50" aria-label={`Show ${e.name} password`} data-testid={`pw-reveal-${e.id}`}><Eye className="h-4 w-4" /></button>
          <button type="button" onClick={() => setRevealTarget({ entry: e, mode: "copy" })} className="p-2 rounded-lg text-gray-400 hover:text-[#F26B21] hover:bg-orange-50" aria-label={`Copy ${e.name} password`} data-testid={`pw-copy-hidden-${e.id}`}><Copy className="h-4 w-4" /></button>
        </div>
      );
    }
    const req = e.my_request;
    if (req?.status === "approved") {
      return (
        <div className="flex flex-wrap items-center gap-1.5">
          <Button size="sm" onClick={() => setRevealTarget({ entry: e, mode: "reveal", once: true, requestId: req.id })} className="h-8 bg-emerald-600 hover:bg-emerald-700 text-white" data-testid={`pw-view-once-${e.id}`}>
            <Unlock className="h-3.5 w-3.5" />See once
          </Button>
          <button type="button" onClick={() => setRevealTarget({ entry: e, mode: "copy", once: true, requestId: req.id })} className="p-2 rounded-lg text-gray-400 hover:text-emerald-700 hover:bg-emerald-50" aria-label="Copy once instead" data-testid={`pw-copy-once-${e.id}`}><Copy className="h-4 w-4" /></button>
          <span className="w-full text-[11px] text-emerald-700">Approved by {req.decided_by_name || "a CEO"}</span>
        </div>
      );
    }
    if (req?.status === "pending") {
      return (
        <div className="flex flex-wrap items-center gap-2" data-testid={`pw-waiting-${e.id}`}>
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-200 px-2 py-0.5 text-[11px] font-semibold text-amber-800"><Hourglass className="h-3 w-3" />Waiting for a CEO</span>
          <button type="button" onClick={() => cancelAsk(e)} className="tap-pad text-[11px] text-gray-400 hover:text-gray-700 underline-offset-2 hover:underline">Cancel</button>
        </div>
      );
    }
    return (
      <Button size="sm" variant="outline" onClick={() => setAsking(e)} className="h-8 border-[#F26B21]/40 text-[#C2410C] hover:bg-orange-50 hover:text-[#C2410C]" data-testid={`pw-ask-${e.id}`}>
        <KeyRound className="h-3.5 w-3.5" />Ask to see
      </Button>
    );
  };

  const Actions = ({ e, table }) => (                                     // in the table the bin stands in front of the row, beside its box
    <>
      <Button variant="ghost" size="icon" className="h-9 w-9" onClick={() => openForm(e)} aria-label={`Edit ${e.name}`} data-testid={`pw-edit-${e.id}`}><Pencil className="h-4 w-4 text-gray-500" /></Button>
      {!table && del.mayDelete(e) && <Button variant="ghost" size="icon" className="h-9 w-9" onClick={() => del.requestDelete(e)} aria-label={`Delete ${e.name}`} data-testid={`pw-delete-${e.id}`}><Trash2 className="h-4 w-4 text-gray-400 hover:text-red-600" /></Button>}
    </>
  );

  return (
    <div className="space-y-5 max-w-7xl" data-testid="password-manager-page">
      {del.dialog}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2"><KeyRound className="h-6 w-6 text-[#F26B21]" /><h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-gray-900">Password Manager</h1></div>
          <p className="text-sm text-gray-500 mt-1 max-w-2xl">
            {direct ? "Encrypted logins for our tools. Showing a password asks for your login password and hides it after 30 seconds. Only admins see plans and costs."
              : "Encrypted logins for our tools. To see one, ask: a CEO approves, and you can see it once."}
          </p>
        </div>
        {tab === "vault" && <Button onClick={() => openForm(null)} className="bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold" data-testid="add-password-btn"><Plus className="h-4 w-4" />Add entry</Button>}
      </div>

      {approver && (
        <PillTabs value={tab} onChange={(t) => setParams(t === "requests" ? { tab: "requests" } : {}, { replace: true })} testid="pw-tabs"
          tabs={[["vault", "Vault"], ["requests", "Requests", summary?.to_approve || undefined]]} />
      )}

      {tab === "requests" ? <PasswordRequests onChanged={load} /> : (
        <>
          {client && (
            <div className="flex flex-wrap items-center gap-2 text-sm text-gray-700" data-testid="pw-client"><span>Only the logins of <span className="font-semibold">{rows[0]?.name.includes(": ") ? rows[0].name.split(": ")[0] : "one client"}</span></span>
              <Button size="sm" variant="outline" className="h-9" onClick={() => setParams({}, { replace: true })}>Show all</Button></div>
          )}
          {summary && (
            <div className={`grid grid-cols-2 gap-2.5 sm:gap-3 ${plans ? "sm:grid-cols-3 xl:grid-cols-6" : "lg:grid-cols-4"}`} data-testid="password-summary">
              <Stat label="Entries" value={summary.total} tone="bg-gray-100 text-gray-700" icon={KeyRound} testid="pw-stat-total" onClick={() => only({})} />
              {plans && <Stat label="Premium apps" value={summary.premium} tone="bg-[#FFF7ED] text-[#F26B21]" icon={Crown} testid="pw-stat-premium" on={filters.plan === "premium"} onClick={() => only({ plan: "premium" })} />}
              <Stat label="Without 2FA" value={summary.without_2fa} tone="bg-red-50 text-red-600" icon={ShieldAlert} testid="pw-stat-2fa" on={filters.twofa === "off"} onClick={() => only({ twofa: "off" })} />
              <Stat label="Overdue change" value={summary.overdue} tone="bg-red-50 text-red-600" icon={Clock} testid="pw-stat-overdue" on={filters.status === "overdue"} onClick={() => only({ status: "overdue" })} />
              <Stat label="Due in 7 days" value={summary.due_soon} tone="bg-amber-50 text-amber-600" icon={Clock} testid="pw-stat-due" on={filters.status === "due_soon"} onClick={() => only({ status: "due_soon" })} />
              {plans && <Stat label="Renewals in 30 days" value={summary.renewals_30d} tone="bg-blue-50 text-blue-600" icon={RefreshCw} testid="pw-stat-renewals" on={filters.plan === "renewing"} onClick={() => only({ plan: "renewing" })} />}
            </div>
          )}

          <div className={`flex flex-col gap-2.5 ${plans ? "lg:flex-row" : "sm:flex-row"}`}>
            <div className="relative flex-1"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
              <Input type="search" value={filters.search} onChange={(e) => setFilters((f) => ({ ...f, search: e.target.value }))} placeholder={plans ? "Search tools or plans" : "Search tools"} className="pl-9 bg-white" enterKeyHint="search" data-testid="pw-search-input" /></div>
            <div className="grid grid-cols-2 gap-2.5 sm:flex">
              {plans && (
                <Select value={filters.plan} onValueChange={(v) => setFilters((f) => ({ ...f, plan: v }))}>
                  <SelectTrigger className="col-span-2 sm:w-[190px] bg-white" data-testid="pw-filter-plan"><SelectValue /></SelectTrigger>
                  <SelectContent><SelectItem value="all">Any plan</SelectItem><SelectItem value="premium">Premium</SelectItem><SelectItem value="free">Free</SelectItem><SelectItem value="none">No plan set</SelectItem><SelectItem value="renewing">Renews in 30 days</SelectItem></SelectContent>
                </Select>
              )}
              <Select value={filters.twofa} onValueChange={(v) => setFilters((f) => ({ ...f, twofa: v }))}>
                <SelectTrigger className="sm:w-[150px] bg-white" data-testid="pw-filter-2fa"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="all">2FA: any</SelectItem><SelectItem value="on">2FA on</SelectItem><SelectItem value="off">2FA missing</SelectItem></SelectContent>
              </Select>
              <Select value={filters.status} onValueChange={(v) => setFilters((f) => ({ ...f, status: v }))}>
                <SelectTrigger className="sm:w-[160px] bg-white" data-testid="pw-filter-status"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="all">Any status</SelectItem><SelectItem value="ok">Healthy</SelectItem><SelectItem value="due_soon">Due soon</SelectItem><SelectItem value="overdue">Overdue</SelectItem></SelectContent>
              </Select>
            </div>
          </div>

          {/* phones and tablets: one card per login */}
          <div className="xl:hidden grid grid-cols-1 md:grid-cols-2 gap-2.5" data-testid="pw-cards">
            {rows.length === 0 && <p className="md:col-span-2 text-center py-10 text-sm text-gray-500">No entries match.</p>}
            {rows.map((e) => {
              const st = STATUS[e.change_status] || STATUS.unknown;
              return (
                <div key={e.id} className="min-w-0 rounded-xl border border-gray-200 bg-white p-4 space-y-3" data-testid={`pw-card-${e.id}`}>
                  <div className="flex items-start gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="font-semibold text-gray-900">{e.name}</div>
                      <div className="text-sm text-gray-600 font-mono truncate">{e.username}</div>
                      {e.login_url && <a href={e.login_url} target="_blank" rel="noreferrer" className="tap-pad inline-block py-1 text-xs text-[#C2410C] break-all">{e.login_url.replace(/^https?:\/\//, "")}</a>}
                    </div>
                    <div className="flex -mr-2 -mt-1"><Actions e={e} /></div>
                  </div>
                  {plans && (
                    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
                      <PlanPill e={e} onPick={(v) => setPlan(e, v)} onMore={() => openForm(e, "plan")} testid={`pw-card-plan-${e.id}`} /><PlanLine e={e} />
                    </div>
                  )}
                  <PwCell e={e} />
                  <div className="flex flex-wrap items-center gap-1.5 text-xs text-gray-500">
                    <TwoFA e={e} />
                    <Badge variant="outline" className={st.cls}>{st.label}</Badge>
                    {(e.owner_name || e.branch_name) && <span className="w-full text-gray-400">{[e.owner_name, e.branch_name].filter(Boolean).join(" · ")}</span>}
                  </div>
                </div>
              );
            })}
          </div>

          {/* computers: a table */}
          <Card className="hidden xl:block border-gray-200/80 shadow-sm overflow-hidden"><div className="overflow-x-auto"><Table>
            <TableHeader><TableRow className="bg-gray-50/70">
              <TableHead className="w-20"><BulkDeleteBar kit={del} /></TableHead><TableHead>Tool</TableHead>{plans && <TableHead><span className="inline-flex items-center gap-1" title="Only admins see this">Plan<Lock className="h-3 w-3 text-gray-400" aria-label="Only admins see this" /></span></TableHead>}<TableHead>Username</TableHead><TableHead>Password</TableHead><TableHead>Security</TableHead><TableHead>Owner</TableHead><TableHead className="text-right">Edit</TableHead>
            </TableRow></TableHeader>
            <TableBody>
              {rows.length === 0 && <TableRow><TableCell colSpan={plans ? 8 : 7} className="text-center py-10 text-sm text-gray-400">No entries match.</TableCell></TableRow>}
              {rows.map((e) => {
                const st = STATUS[e.change_status] || STATUS.unknown;
                return (
                  <TableRow key={e.id} data-testid={`pw-row-${e.id}`}><TableCell className="w-20"><RowDeleteControls kit={del} row={e} /></TableCell>
                    <TableCell><div className="font-semibold text-gray-900">{e.name}</div>{e.login_url && <a href={e.login_url} target="_blank" rel="noreferrer" className="text-xs text-[#C2410C] hover:underline">{e.login_url.replace(/^https?:\/\//, "")}</a>}</TableCell>
                    {plans && <TableCell className="min-w-[150px] max-w-[210px] 2xl:max-w-none"><PlanPill e={e} onPick={(v) => setPlan(e, v)} onMore={() => openForm(e, "plan")} testid={`pw-plan-${e.id}`} /><PlanLine e={e} className="block mt-1" /></TableCell>}
                    <TableCell className="text-[13px] text-gray-700 font-mono"><div className="max-w-[150px] min-[1360px]:max-w-[190px] 2xl:max-w-none truncate" title={e.username}>{e.username}</div></TableCell>
                    <TableCell className="min-w-[150px]"><PwCell e={e} /></TableCell>
                    <TableCell><div className="flex flex-wrap items-center gap-1"><TwoFA e={e} /><Badge variant="outline" className={`whitespace-nowrap ${st.cls}`} data-testid={`pw-status-${e.id}`}>{st.label}</Badge></div>{e.change_due_date && <div className="text-[11px] text-gray-500 mt-1 whitespace-nowrap" title="When this password should be changed">Change by {shortDay(e.change_due_date)}</div>}</TableCell>
                    <TableCell className="text-sm text-gray-600">{e.owner_name || <Badge variant="outline" className="bg-gray-50 text-gray-500 border-dashed text-[10px]" data-testid={`pw-unassigned-${e.id}`}>Unassigned</Badge>}{e.branch_name && <div className="text-[11px] text-gray-400">{e.branch_name}</div>}</TableCell>
                    <TableCell className="text-right whitespace-nowrap"><Actions e={e} table /></TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table></div></Card>
        </>
      )}

      {editing !== undefined && <PasswordEntryDialog entry={editing} admin={plans} at={editAt} onClose={() => setEditing(undefined)} onSaved={() => { setEditing(undefined); load(); }} />}
      {revealTarget && <RevealDialog {...revealTarget} onClose={() => setRevealTarget(null)} onRevealed={onRevealed} />}
      {asking && <AskDialog entry={asking} onClose={() => setAsking(null)} onSent={() => { setAsking(null); load(); }} />}
    </div>
  );
}
