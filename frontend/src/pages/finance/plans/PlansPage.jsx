// Finance → Maintenance plans: what clients pay again and again. Each plan makes its own bills (backend: routes_plans.py).
import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import FinanceLayout from "@/components/FinanceLayout";
import ExportMenu from "@/components/ExportMenu";
import { BranchFilter } from "@/components/BranchFilter";
import { Empty, FilterBar, PillTabs, Spinner, Stat, useLoad } from "@/components/kit";
import { rupees } from "@/lib/revenue";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { AlertTriangle, CalendarClock, PauseCircle, Plus, Repeat, Search, Wallet } from "lucide-react";
import FinishedProjects, { FinishedNudge } from "./FinishedProjects";
import PlanForm from "./PlanForm";
import { StatePill, whatsNext } from "./planKit";

const TABS = [["running", "Running", ["active", "upcoming"]], ["paused", "Paused", ["paused"]], ["ended", "Ended", ["ended"]], ["all", "All", null]];

export default function PlansPage() {
  const navigate = useNavigate();
  const [sp, setSp] = useSearchParams();
  const [d, reload] = useLoad("/plans");
  const [hint, reloadHint] = useLoad("/plans/suggestions");
  const [adding, setAdding] = useState(false);
  const [checking, setChecking] = useState(false);
  const [q, setQ] = useState("");
  const [branch, setBranch] = useState("all");
  const tab = sp.get("show") || "running";
  const setTab = (t) => setSp((p) => { const n = new URLSearchParams(p); t === "running" ? n.delete("show") : n.set("show", t); return n; }, { replace: true });
  const rows = useMemo(() => {
    const states = TABS.find(([k]) => k === tab)?.[2];
    const s = q.trim().toLowerCase();
    return (d?.plans || []).filter((p) => (!states || states.includes(p.state)) && (branch === "all" || (p.branch_id || "none") === branch) && (!s || `${p.name} ${p.client_name}`.toLowerCase().includes(s)));
  }, [d, tab, q, branch]);

  const actions = (
    <div className="flex flex-wrap items-center gap-2">
      {d && d.plans.length > 0 && <ExportMenu dataset="plans" params={{ ...(tab === "all" ? {} : { state: tab === "running" ? "active" : tab }), ...(q.trim() ? { search: q.trim() } : {}) }} />}
      {d?.can_manage && <Button size="sm" className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setAdding(true)} data-testid="plan-new"><Plus className="h-4 w-4 mr-1.5" /> Start a plan</Button>}
    </div>
  );
  const t = d?.totals;
  const count = (states) => (d?.plans || []).filter((p) => !states || states.includes(p.state)).length;
  return (
    <FinanceLayout title="Maintenance plans" subtitle="What clients pay again and again: maintenance, hosting, retainers. Each plan makes its own bills." actions={actions}>
      {!d ? <Spinner /> : (
        <div className="space-y-4" data-testid="plans-page">
          {d.can_manage && hint?.finished > 0 && <FinishedNudge count={hint.finished} worth={hint.worth_a_year} onOpen={() => setChecking(true)} />}
          {d.plans.length === 0 ? (
            <Card className="border-gray-200/80 shadow-sm">
              <Empty icon={Repeat} title="No plans yet" sub="When a project goes live, start a plan for its maintenance or hosting. Its bills then make themselves, every month or every year."
                action={d.can_manage && <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setAdding(true)}>Start a plan</Button>} />
            </Card>
          ) : (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3" data-testid="plans-kpis">
                <Stat icon={Repeat} label="MRR from plans" value={rupees(t.mrr)} sub={`${rupees(t.mrr * 12)} a year`} testid="plans-mrr" />
                <Stat icon={CalendarClock} tone="blue" label="Bills in the next 30 days" value={rupees(t.next_30_days)} sub={`${t.next_30_bills} bill${t.next_30_bills === 1 ? "" : "s"}`} />
                <Stat icon={Wallet} tone="green" label="Plans running" value={t.active} />
                <Stat icon={t.problems ? AlertTriangle : PauseCircle} tone={t.problems ? "amber" : "gray"} label={t.problems ? "Need a look" : "Paused"} value={t.problems || t.paused} />
              </div>
              <FilterBar active={branch !== "all" ? 1 : 0} search={<><Search className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" /><Input className="pl-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a client or plan" data-testid="plans-search" /></>}>
                <BranchFilter value={branch} onChange={setBranch} testid="plans-branch" />
              </FilterBar>
              <PillTabs tabs={TABS.map(([k, l, states]) => [k, l, count(states)])} value={tab} onChange={setTab} testid="plans-tab" />
              <Card className="border-gray-200/80 shadow-sm overflow-hidden">
                {rows.length === 0 ? <Empty icon={Repeat} title="Nothing here" sub={q ? "No plan matches your search." : "No plan is in this list."} /> : (
                  <Table>
                    <TableHeader><TableRow className="bg-gray-50/70"><TableHead>Client</TableHead><TableHead>Plan</TableHead><TableHead className="text-right">Price</TableHead><TableHead>Next</TableHead><TableHead>Bills</TableHead><TableHead>Status</TableHead></TableRow></TableHeader>
                    <TableBody>
                      {rows.map((p) => (
                        <TableRow key={p.id} className="cursor-pointer hover:bg-orange-50/40" onClick={() => navigate(`/finance/plans/${p.id}`)} data-testid={`plan-row-${p.id}`}>
                          <TableCell className="font-semibold text-gray-900">{p.client_name}</TableCell>
                          <TableCell className="text-gray-700">{p.name}</TableCell>
                          <TableCell className="text-right font-mono whitespace-nowrap">{p.label}</TableCell>
                          <TableCell className="text-sm text-gray-600">{whatsNext(p)}{p.new_price && <div className="text-xs text-gray-400">Then {p.new_price.label}</div>}</TableCell>
                          <TableCell className="text-sm text-gray-600">{p.auto === "send" ? "Sent by itself" : "Draft to check"}</TableCell>
                          <TableCell><span className="inline-flex items-center gap-1.5"><StatePill state={p.state} />{p.problem && p.state !== "ended" && <AlertTriangle className="h-4 w-4 text-amber-500" aria-label="Needs a look" />}</span></TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                )}
              </Card>
            </>
          )}
          <p className="text-xs text-gray-400">Bills are made every morning at 9:30, India time. Amounts are before GST.</p>
        </div>
      )}
      <PlanForm open={adding} onOpenChange={setAdding} onSaved={(p) => { reload(); reloadHint(); navigate(`/finance/plans/${p.id}`); }} />
      <FinishedProjects open={checking} onOpenChange={setChecking} onStarted={() => { reload(); reloadHint(); }} />
    </FinanceLayout>
  );
}
