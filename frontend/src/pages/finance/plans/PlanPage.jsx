// One maintenance plan: its price, what it bills next, the bills it made, and pausing or ending it.
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { localISO } from "@/lib/dates";
import { CYCLE_WORD, rupees } from "@/lib/revenue";
import { Field, Missing, PageHead, Pill, Spinner, fmtDateTime, useLoad } from "@/components/kit";
import { useRecordDelete } from "@/components/RecordDelete";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { AlertTriangle, ArrowLeft, CalendarClock, FileText, FolderKanban, History, MoreHorizontal, Pause, Pencil, Play, Receipt, Repeat, Send, Square, Trash2, User } from "lucide-react";
import { STATUS_LABEL, STATUS_TONE } from "@/pages/finance/billing/billingKit";
import PlanForm from "./PlanForm";
import { EARLY, StatePill, billNews, day, shortDay } from "./planKit";

const Fact = ({ label, children }) => <div className="flex items-start justify-between gap-4 py-2 text-sm"><span className="text-gray-500 shrink-0">{label}</span><span className="text-gray-900 text-right [overflow-wrap:anywhere]">{children}</span></div>;

export default function PlanPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [p, reload, , error] = useLoad(`/plans/${id}`);
  const [editing, setEditing] = useState(false);
  const [ask, setAsk] = useState(null);          // {what: "resume" | "end" | "bill", …}
  const [busy, setBusy] = useState(false);
  const kit = useRecordDelete({ coll: "plans", permKey: "billing.delete", rows: p ? [p] : [], onDeleted: () => navigate("/finance/plans"), labelOf: (x) => x.name });
  if (!p) return error ? <Missing error={error} back="/finance/plans" backLabel="Back to plans" /> : <Spinner />;

  const act = async (path, body, said) => {
    setBusy(true);
    try {
      const { data } = await api.post(`/plans/${id}/${path}`, body || {});
      const news = billNews(data.first_bill || data.bill);
      const bill = data.first_bill || data.bill;
      (bill?.problem || bill?.why ? toast.warning : toast.success)([said, news].filter(Boolean).join(". "));
      if (data.made_ahead?.length) toast.warning(`${data.made_ahead.map((b) => b.number).join(", ")} is already made for a later period. Cancel it in Billing if the client shouldn't pay it.`, { duration: 9000 });
      setAsk(null); reload();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const running = ["active", "upcoming"].includes(p.state);
  const orange = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
  return (
    <div className="space-y-5 max-w-5xl" data-testid="plan-page">
      <Link to="/finance/plans" className="inline-flex items-center gap-1.5 text-sm text-gray-500 hover:text-[#F26B21]"><ArrowLeft className="h-4 w-4" /> Maintenance plans</Link>
      <PageHead title={p.name} sub={<span className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Link to={`/clients/${p.client_id}`} className="inline-flex items-center gap-1 text-[#F26B21] font-medium"><User className="h-3.5 w-3.5" />{p.client_name}</Link>
        {p.project_name && <Link to={`/projects/${p.project_id}`} className="inline-flex items-center gap-1 hover:text-[#F26B21]"><FolderKanban className="h-3.5 w-3.5" />{p.project_name}</Link>}
        <StatePill state={p.state} /></span>}
        actions={p.can_manage && p.state !== "ended" ? <>
          {p.state === "paused" ? <Button size="sm" className={orange} onClick={() => setAsk({ what: "resume", date: p.next_bill_date > localISO() ? p.next_bill_date : localISO() })} data-testid="plan-resume"><Play className="h-4 w-4 mr-1.5" /> Go on</Button>
            : <Button size="sm" variant="outline" onClick={() => setEditing(true)} data-testid="plan-edit"><Pencil className="h-4 w-4 mr-1.5" /> Change</Button>}
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button size="icon" variant="outline" className="h-9 w-9" aria-label="More" data-testid="plan-menu"><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-60">
              {p.state === "paused" && <DropdownMenuItem className="cursor-pointer" onClick={() => setEditing(true)}><Pencil className="h-4 w-4 mr-2" /> Change</DropdownMenuItem>}
              {p.next && <DropdownMenuItem className="cursor-pointer" onClick={() => setAsk({ what: "bill" })} data-testid="plan-bill-now"><Receipt className="h-4 w-4 mr-2" /> Make the next bill now</DropdownMenuItem>}
              {running && <DropdownMenuItem className="cursor-pointer" onClick={() => setAsk({ what: "pause" })} data-testid="plan-pause"><Pause className="h-4 w-4 mr-2" /> Pause</DropdownMenuItem>}
              <DropdownMenuItem className="cursor-pointer" onClick={() => setAsk({ what: "end", date: localISO(), reason: "" })} data-testid="plan-end-open"><Square className="h-4 w-4 mr-2" /> End this plan</DropdownMenuItem>
              {kit.canDelete && <DropdownMenuItem className="cursor-pointer text-red-600" onClick={() => kit.requestDelete(p)}><Trash2 className="h-4 w-4 mr-2" /> Delete</DropdownMenuItem>}
            </DropdownMenuContent>
          </DropdownMenu>
        </> : kit.canDelete && <Button size="sm" variant="outline" className="text-red-600" onClick={() => kit.requestDelete(p)}><Trash2 className="h-4 w-4 mr-1.5" /> Delete</Button>} />

      {p.problem && p.state !== "ended" && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900 flex items-start gap-2" data-testid="plan-trouble"><AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" /><span>{p.problem.text}</span></div>
      )}

      <div className="grid gap-4 lg:grid-cols-[1.1fr_1fr]">
        <div className="space-y-4">
          <Card className="border-orange-200 bg-[#FFF7ED]/50"><CardContent className="p-5">
            <div className="flex items-center gap-2 text-sm text-gray-600"><Repeat className="h-4 w-4 text-[#F26B21]" />Every {CYCLE_WORD[p.cycle]}</div>
            <div className="text-3xl font-bold font-mono text-gray-900 mt-1" data-testid="plan-price">{rupees(p.amount)}</div>
            <div className="text-xs text-gray-600 mt-1">{rupees(p.worth_a_month)} MRR, {rupees(p.worth_a_month * 12)} a year, before GST</div>
            {p.new_price && <div className="mt-3 rounded-lg bg-white border border-orange-200 px-3 py-2 text-sm text-gray-800" data-testid="plan-new-price">{p.new_price.label} from {day(p.new_price.from)}</div>}
          </CardContent></Card>

          <Card className="border-gray-200/80 shadow-sm">
            <CardHeader className="pb-1"><CardTitle className="text-sm font-semibold text-gray-700 flex items-center gap-2"><CalendarClock className="h-4 w-4 text-[#F26B21]" />Next bills</CardTitle></CardHeader>
            <CardContent className="pt-1" data-testid="plan-coming">
              {p.coming.length === 0 ? <p className="text-sm text-gray-500 py-2">{p.state === "paused" ? "None while the plan is paused." : "Nothing more to bill."}</p> : (
                <div className="divide-y divide-gray-100">{p.coming.map((b) => (
                  <div key={b.start} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                    <div className="min-w-0"><div className="text-gray-900 font-medium">{b.period}</div><div className="text-xs text-gray-500">Made on {shortDay(b.made_on)}</div></div>
                    <span className="font-mono text-gray-900 shrink-0">{rupees(b.amount)}</span>
                  </div>))}</div>
              )}
            </CardContent>
          </Card>
        </div>

        <Card className="border-gray-200/80 shadow-sm">
          <CardHeader className="pb-1"><CardTitle className="text-sm font-semibold text-gray-700 flex items-center gap-2"><Send className="h-4 w-4 text-[#F26B21]" />How it bills</CardTitle></CardHeader>
          <CardContent className="pt-1 divide-y divide-gray-100">
            <Fact label="Each bill">{p.auto === "send" ? "Goes to the client by itself" : "Waits as a draft to check"}</Fact>
            <Fact label="Made">{EARLY.find(([k]) => k === p.days_before)?.[1] || "On the day the period starts"}</Fact>
            <Fact label="Days to pay">{p.due_days == null ? "The usual" : p.due_days}</Fact>
            <Fact label="Goes to">{p.sends_to.email || p.sends_to.phone || <Link to={`/clients/${p.client_id}`} className="text-[#F26B21] font-semibold">Add an email address</Link>}</Fact>
            <Fact label="Running since">{day(p.start_date)}</Fact>
            <Fact label="Last day">{p.end_date ? day(p.end_date) : "Until somebody ends it"}</Fact>
            {p.service_label && <Fact label="Service">{p.service_label}</Fact>}
            {p.branch_name && <Fact label="Location">{p.branch_name}</Fact>}
            {p.bill_note && <Fact label="On the bill">{p.bill_note}</Fact>}
            {p.note && <Fact label="Note for us">{p.note}</Fact>}
            {p.end_reason && <Fact label="Why it ended">{p.end_reason}</Fact>}
          </CardContent>
        </Card>
      </div>

      <Card className="border-gray-200/80 shadow-sm">
        <CardHeader className="pb-1"><CardTitle className="text-sm font-semibold text-gray-700 flex flex-wrap items-center gap-x-3 gap-y-1"><span className="inline-flex items-center gap-2"><FileText className="h-4 w-4 text-[#F26B21]" />Bills</span>
          {p.bills.length > 0 && <span className="text-xs font-normal text-gray-500">{rupees(p.billed)} billed, {rupees(p.paid)} paid</span>}</CardTitle></CardHeader>
        <CardContent className="pt-1" data-testid="plan-bills">
          {p.bills.length === 0 ? <p className="text-sm text-gray-500 py-2">No bills yet.</p> : (
            <div className="divide-y divide-gray-100">{p.bills.map((b) => (
              <Link key={b.id} to={`/finance/billing/${b.id}`} className="flex items-center justify-between gap-3 py-2.5 text-sm hover:text-[#F26B21]">
                <div className="min-w-0"><div className="font-mono font-semibold text-gray-900">{b.number}</div><div className="text-xs text-gray-500 [overflow-wrap:anywhere]">{b.title?.split(" — ").pop()} · due {shortDay(b.due_date)}</div></div>
                <div className="flex flex-col items-end gap-1 shrink-0 sm:flex-row sm:items-center sm:gap-3"><span className="font-mono text-gray-900">{rupees(b.total)}</span><Pill tone={STATUS_TONE[b.status]}>{STATUS_LABEL[b.status]}</Pill></div>
              </Link>))}</div>
          )}
        </CardContent>
      </Card>

      <Card className="border-gray-200/80 shadow-sm">
        <CardHeader className="pb-1"><CardTitle className="text-sm font-semibold text-gray-700 flex items-center gap-2"><History className="h-4 w-4 text-gray-400" />History</CardTitle></CardHeader>
        <CardContent className="pt-1 space-y-1.5 text-xs text-gray-600" data-testid="plan-history">{p.history.map((h, i) => <div key={i}><span className="text-gray-400">{fmtDateTime(h.at)}</span> {h.by}: {h.event}</div>)}</CardContent>
      </Card>

      {kit.dialog}
      <PlanForm open={editing} onOpenChange={setEditing} plan={p} onSaved={reload} />
      {ask && (
        <Dialog open onOpenChange={(o) => !o && setAsk(null)}>
          <DialogContent className="sm:max-w-md" data-testid="plan-ask">
            {ask.what === "bill" && <DialogHeader><DialogTitle>Make the next bill now?</DialogTitle><DialogDescription>{rupees(p.next.amount)} for {p.next.period}. {p.auto === "send" ? "It goes to the client straight away." : "It waits as a draft until you send it."}</DialogDescription></DialogHeader>}
            {ask.what === "pause" && <DialogHeader><DialogTitle>Pause this plan?</DialogTitle><DialogDescription>No bills are made until you let it go on, and it doesn't count in MRR meanwhile. Bills already made stay.</DialogDescription></DialogHeader>}
            {ask.what === "resume" && <><DialogHeader><DialogTitle>Go on with this plan</DialogTitle><DialogDescription>Billing starts again with the period from this day.</DialogDescription></DialogHeader>
              <Field label="Next bill is for the period from"><Input type="date" min={localISO()} value={ask.date} onChange={(e) => setAsk({ ...ask, date: e.target.value })} data-testid="plan-resume-date" /></Field></>}
            {ask.what === "end" && <><DialogHeader><DialogTitle>End this plan</DialogTitle><DialogDescription>No period after its last day is billed. Bills already made stay.</DialogDescription></DialogHeader>
              <Field label="Last day"><Input type="date" value={ask.date} onChange={(e) => setAsk({ ...ask, date: e.target.value })} data-testid="plan-end-date" /></Field>
              <Field label="Why? (for us)"><Input value={ask.reason} maxLength={300} onChange={(e) => setAsk({ ...ask, reason: e.target.value })} placeholder="e.g. Client moves the work in house" data-testid="plan-end-reason" /></Field></>}
            <DialogFooter><Button variant="outline" onClick={() => setAsk(null)}>Cancel</Button>
              <Button className={orange} disabled={busy || (["resume", "end"].includes(ask.what) && !ask.date)} data-testid="plan-ask-go"
                onClick={() => ({ bill: () => act("bill-now", { start: p.next.start }), pause: () => act("pause", null, "Paused"), resume: () => act("resume", { next_bill_date: ask.date }, "The plan goes on"),
                  end: () => act("end", { end_date: ask.date, reason: ask.reason }, ask.date > localISO() ? `Ends on ${day(ask.date)}` : "Plan ended") }[ask.what]())}>
                {{ bill: "Make the bill", pause: "Pause", resume: "Go on", end: "End plan" }[ask.what]}</Button></DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
