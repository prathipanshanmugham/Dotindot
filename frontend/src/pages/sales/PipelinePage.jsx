import { useEffect, useState, useCallback, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { useRecordDelete, RowDeleteControls, BulkDeleteBar } from "@/components/RecordDelete";
import api, { formatINR, apiError, daysUntil } from "@/lib/api";
import SalesLayout, { LEAD_STAGES, LEAD_SOURCES, STAGE_STYLES } from "@/components/SalesLayout";
import ExportMenu from "@/components/ExportMenu";
import { labelize } from "@/components/Badges";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Plus, ChevronRight, AlertCircle } from "lucide-react";
import { LocationFields } from "@/components/LocationFields";
import { BranchFilter, LocationSelect } from "@/components/BranchFilter";
import { Combo } from "@/components/Combo";
import { SERVICES } from "@/lib/revenue";
import { toast } from "sonner";
import { TabStrip } from "@/components/kit";

const EMPTY = { name: "", company: "", contact_email: "", contact_phone: "", source: "website", estimated_value: "", service_interest: "", region: "India", state: "", city: "", owner_id: "", follow_up_date: "", notes: "", branch_id: null };
const SERVICE_NAMES = SERVICES.filter(([k]) => k !== "other").map(([, l]) => l);

export default function PipelinePage() {
  const { user, mayChange } = useAuth();
  const navigate = useNavigate();
  const [leads, setLeads] = useState([]);
  const [team, setTeam] = useState([]);
  const [filters, setFilters] = useState({ source: "all", owner: "all", branch: "all" });
  const [dialogOpen, setDialogOpen] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);

  const canWrite = ["super_admin", "admin", "sales"].includes(user.role), mine = (l) => mayChange(l.branch_id, l.owner_id);

  useEffect(() => {
    api.get("/users/team").then((r) => setTeam(r.data)).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    const params = {};
    if (filters.source !== "all") params.source = filters.source;
    if (filters.owner !== "all") params.owner = filters.owner;
    if (filters.branch !== "all") params.branch = filters.branch;
    try {
      const { data } = await api.get("/sales/leads", { params, latest: true });
      setLeads(data);
    } catch { /* the bar at the top says it couldn't be loaded */ }
  }, [filters]);

  useEffect(() => { load(); }, [load]);

  const changeStage = async (leadId, stage) => {
    try {
      await api.post(`/sales/leads/${leadId}/stage`, { stage });
      toast.success(`Moved to ${labelize(stage)}`);
      load();
    } catch (e) { toast.error(apiError(e)); }
  };

  const createLead = async () => {
    if (!form.name.trim()) { toast.error("Lead name required"); return; }
    setBusy(true);
    try {
      await api.post("/sales/leads", {
        ...form,
        estimated_value: Number(form.estimated_value) || 0,
        owner_id: form.owner_id || null,
        follow_up_date: form.follow_up_date || null,
        branch_id: form.branch_id || null,
      });
      toast.success("Lead created");
      setDialogOpen(false);
      setForm(EMPTY);
      load();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };

  const del = useRecordDelete({ coll: "leads", permKey: "sales.delete", rows: leads, allowed: mine, onDeleted: () => load() });
  const board = useRef(null);
  const [seen, setSeen] = useState(LEAD_STAGES[0]);
  const jumpTo = (stage) => {
    const el = board.current?.querySelector(`[data-testid="kanban-column-${stage}"]`);
    if (el) board.current.scrollTo({ left: el.offsetLeft - 16, behavior: "smooth" });
    setSeen(stage);
  };
  const onBoardScroll = (e) => {
    const b = e.currentTarget, cols = [...b.children];
    if (!cols.length || b.scrollWidth <= b.clientWidth + 1) return;
    const i = cols.reduce((best, c, k) => (Math.abs(c.offsetLeft - 16 - b.scrollLeft) < Math.abs(cols[best].offsetLeft - 16 - b.scrollLeft) ? k : best), 0);
    if (LEAD_STAGES[i] && LEAD_STAGES[i] !== seen) setSeen(LEAD_STAGES[i]);
  };
  return (
    <SalesLayout
      title="Pipeline"
      subtitle={`${leads.length} leads in view`}
      actions={
        <div className="flex items-center gap-2">
          <ExportMenu
            dataset="leads"
            params={{
              ...(filters.source !== "all" && { source: filters.source }),
              ...(filters.owner !== "all" && { owner: filters.owner }),
              ...(filters.branch !== "all" && { branch: filters.branch }),
            }}
          />
          {canWrite && (
            <Button onClick={() => setDialogOpen(true)} data-testid="add-lead-btn" className="bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold">
              <Plus className="h-4 w-4 mr-1.5" /> New Lead
            </Button>
          )}
        </div>
      }
    >
      {/* Filters */}
      <Card className="border-gray-200/80">
        <CardContent className="p-3 sm:p-4 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap sm:items-center sm:gap-3 max-sm:[&_button[role=combobox]]:!w-full">
          <Select value={filters.source} onValueChange={(v) => setFilters((p) => ({ ...p, source: v }))}>
            <SelectTrigger className="w-[170px]" data-testid="pipeline-source-filter"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Sources</SelectItem>
              {LEAD_SOURCES.map((s) => <SelectItem key={s} value={s}>{labelize(s)}</SelectItem>)}
            </SelectContent>
          </Select>
          <Select value={filters.owner} onValueChange={(v) => setFilters((p) => ({ ...p, owner: v }))}>
            <SelectTrigger className="w-[180px]" data-testid="pipeline-owner-filter"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Owners</SelectItem>
              {team.map((u) => <SelectItem key={u.id} value={u.id}>{u.name}</SelectItem>)}
            </SelectContent>
          </Select>
          <BranchFilter value={filters.branch} onChange={(v) => setFilters((p) => ({ ...p, branch: v }))} testid="pipeline-branch-filter" />
        </CardContent>
      </Card>

      {/* Kanban: slides sideways, and shows all six stages side by side once each has room for a name (wide screens) */}
      {del.canDelete && leads.length > 0 && <div className="flex justify-end -mb-3">{del.dialog}<BulkDeleteBar kit={del} /></div>}
      {/* Phones: jump to a stage; the board below swipes one column at a time */}
      <TabStrip className="sm:hidden" testid="pipeline-stage-jump">
        {LEAD_STAGES.map((stage) => (
          <button key={stage} type="button" onClick={() => jumpTo(stage)} data-active={stage === seen}
            className={`shrink-0 whitespace-nowrap rounded-full px-3 h-9 text-xs font-semibold border transition-colors ${stage === seen ? "bg-[#F26B21] border-[#F26B21] text-white" : "bg-white border-gray-200 text-gray-600"}`}>
            {labelize(stage)} <span className={stage === seen ? "text-white/80" : "text-gray-400"}>{leads.filter((l) => l.stage === stage).length}</span>
          </button>
        ))}
      </TabStrip>
      <div ref={board} onScroll={onBoardScroll} className="flex gap-3 overflow-x-auto pb-3 2xl:grid 2xl:grid-cols-6 2xl:overflow-visible 2xl:pb-0 max-sm:-mx-4 max-sm:px-4 m-kanban" data-testid="pipeline-board">
        {LEAD_STAGES.map((stage) => {
          const col = leads.filter((l) => l.stage === stage);
          const value = col.reduce((s, l) => s + (l.estimated_value || 0), 0);
          return (
            <div key={stage} className="rounded-xl bg-gray-50/80 border border-gray-200/70 flex flex-col w-[250px] shrink-0 xl:w-[218px] 2xl:w-auto 2xl:shrink" data-testid={`kanban-column-${stage}`}>
              <div className="px-3 py-2.5 border-b border-gray-200/70">
                <div className="flex items-center justify-between">
                  <Badge variant="outline" className={`${STAGE_STYLES[stage]} font-semibold`}>{labelize(stage)}</Badge>
                  <span className="text-xs font-bold text-gray-500">{col.length}</span>
                </div>
                <div className="text-[11px] font-mono text-gray-400 mt-1">{formatINR(value)}</div>
              </div>
              <div className="p-2 space-y-2 flex-1 min-h-[120px]">
                {col.map((l) => {
                  const overdue = l.follow_up_date && daysUntil(l.follow_up_date) < 0 && !["won", "lost"].includes(l.stage);
                  return (
                    <div key={l.id}
                      className="rounded-lg bg-white border border-gray-200 p-2.5 hover:border-orange-300 hover:shadow-sm transition-all cursor-pointer"
                      onClick={() => navigate(`/sales/leads/${l.id}`)} data-testid={`lead-card-${l.id}`}>
                      <div className="text-sm font-semibold text-gray-900 leading-tight flex items-start gap-1">
                        {overdue && <AlertCircle className="h-3.5 w-3.5 text-red-500 shrink-0 mt-0.5" />}
                        <span className="truncate">{l.name}</span>
                      </div>
                      <div className="text-[11px] text-gray-400 truncate">{l.company}</div>
                      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 mt-1.5">
                        <span className="font-mono text-xs font-bold text-[#F26B21]">{formatINR(l.estimated_value)}</span>
                        <span className="text-[10px] text-gray-400">{labelize(l.source)}{!l.owner_id && <span className="ml-1 rounded border border-dashed border-gray-300 px-1 text-gray-500" data-testid={`lead-unassigned-${l.id}`}>Unassigned</span>}</span>
                      </div>
                      {(del.mayDelete(l) || (canWrite && mine(l) && !l.converted_client_id) || l.converted_client_id) && (
                        <div className="mt-2 flex items-center gap-1">
                          {canWrite && mine(l) && !l.converted_client_id && (
                            <div className="min-w-0 flex-1" onClick={(e) => e.stopPropagation()}>
                              <Select value={l.stage} onValueChange={(v) => changeStage(l.id, v)}>
                                <SelectTrigger className="h-7 max-sm:h-9 text-[11px] max-sm:text-xs px-2" data-testid={`stage-select-${l.id}`}>
                                  <SelectValue />
                                </SelectTrigger>
                                <SelectContent>
                                  {LEAD_STAGES.map((s) => <SelectItem key={s} value={s} className="text-xs">{labelize(s)}</SelectItem>)}
                                </SelectContent>
                              </Select>
                            </div>
                          )}
                          {l.converted_client_id && (
                            <Badge variant="outline" className="bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] gap-1">
                              Converted <ChevronRight className="h-2.5 w-2.5" />
                            </Badge>
                          )}
                          <RowDeleteControls kit={del} row={l} className="ml-auto shrink-0" />
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      {/* New lead dialog */}
      <Dialog open={dialogOpen} onOpenChange={setDialogOpen}>
        <DialogContent className="max-w-lg max-h-[85vh] overflow-y-auto">
          <DialogHeader><DialogTitle>New lead</DialogTitle></DialogHeader>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1 col-span-2"><Label>Name *</Label><Input data-testid="lead-form-name" value={form.name} onChange={(e) => setForm((p) => ({ ...p, name: e.target.value }))} /></div>
            <div className="space-y-1"><Label>Company</Label><Input data-testid="lead-form-company" value={form.company} onChange={(e) => setForm((p) => ({ ...p, company: e.target.value }))} /></div>
            <div className="space-y-1"><Label>Estimated value (₹)</Label><Input data-testid="lead-form-value" type="number" value={form.estimated_value} onChange={(e) => setForm((p) => ({ ...p, estimated_value: e.target.value }))} /></div>
            <div className="space-y-1"><Label>Email</Label><Input data-testid="lead-form-email" value={form.contact_email} onChange={(e) => setForm((p) => ({ ...p, contact_email: e.target.value }))} /></div>
            <div className="space-y-1"><Label>Phone</Label><Input data-testid="lead-form-phone" value={form.contact_phone} onChange={(e) => setForm((p) => ({ ...p, contact_phone: e.target.value }))} /></div>
            <div className="space-y-1">
              <Label>Source</Label>
              <Select value={form.source} onValueChange={(v) => setForm((p) => ({ ...p, source: v }))}>
                <SelectTrigger data-testid="lead-form-source"><SelectValue /></SelectTrigger>
                <SelectContent>{LEAD_SOURCES.map((s) => <SelectItem key={s} value={s}>{labelize(s)}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-1">
              <Label>Owner</Label>
              <Select value={form.owner_id || "me"} onValueChange={(v) => setForm((p) => ({ ...p, owner_id: v === "me" ? "" : v }))}>
                <SelectTrigger data-testid="lead-form-owner"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="me">Me</SelectItem>
                  {team.map((u) => <SelectItem key={u.id} value={u.id}>{u.name}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1"><Label>Service interest</Label><Combo value={form.service_interest} onChange={(v) => setForm((p) => ({ ...p, service_interest: v }))} options={SERVICE_NAMES} allowCustom clearable placeholder="Pick a service" testid="lead-form-service" /></div>
            <div className="space-y-1"><Label>Follow-up date</Label><Input data-testid="lead-form-followup" type="date" value={form.follow_up_date} onChange={(e) => setForm((p) => ({ ...p, follow_up_date: e.target.value }))} /></div>
            <div className="space-y-1 col-span-2"><Label>Our location</Label>
              <LocationSelect value={form.branch_id} onChange={(v) => setForm((p) => ({ ...p, branch_id: v }))} none="The owner's location" testid="lead-form-branch" /></div>
            <div className="col-span-2 grid grid-cols-1 sm:grid-cols-3 gap-3">
              <LocationFields country={form.region} state={form.state} city={form.city} prefix="lead-form" compact
                onChange={(v) => setForm((p) => ({ ...p, region: v.country, state: v.state, city: v.city }))} />
            </div>
            <div className="space-y-1 col-span-2"><Label>Notes</Label><Textarea data-testid="lead-form-notes" rows={2} value={form.notes} onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))} /></div>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setDialogOpen(false)}>Cancel</Button>
            <Button onClick={createLead} disabled={busy} data-testid="lead-form-submit" className="bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold">{busy ? "Creating..." : "Create lead"}</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </SalesLayout>
  );
}
