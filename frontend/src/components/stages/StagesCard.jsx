// A project's stages: what is billed for each, what the client said, and extra work. The team's card on the project page.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { rupees } from "@/lib/revenue";
import { Pill } from "@/components/kit";
import { billNews } from "@/pages/finance/plans/planKit";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { AlertTriangle, CheckCircle2, Circle, ExternalLink, Flag, Hourglass, MessageSquareWarning, MoreHorizontal, Pencil, Phone, Plus, Receipt, Send, Share2, Trash2, Undo2 } from "lucide-react";
import { appUrl } from "@/lib/base";
import { shareOrCopy } from "@/lib/native";
import StagePlanDialog from "./StagePlanDialog";
import { AnswerDialog, AskDialog, ExtraDialog } from "./StageDialogs";
import { BillPill, EXTRA_STATE, STATE, day } from "./stageKit";

const Dot = ({ s }) => {
  if (s.done) return <CheckCircle2 className="h-5 w-5 text-emerald-500" />;
  if (s.state === "asked") return <Hourglass className="h-5 w-5 text-amber-500" />;
  if (s.state === "changes") return <MessageSquareWarning className="h-5 w-5 text-red-500" />;
  return <Circle className="h-5 w-5 text-gray-300" />;
};

const Money = ({ d }) => {
  const of = Math.max(d.value, d.planned, 1), pct = (v) => `${Math.min(100, (v / of) * 100)}%`;
  const net = (s) => (s.bill && s.bill.status !== "draft" ? s.amount : 0);                         // before GST, like the project's value
  const billed = d.stages.reduce((a, s) => a + net(s), 0), paid = d.stages.reduce((a, s) => a + (s.bill?.status === "paid" ? s.amount : 0), 0);
  return (
    <div className="space-y-2" data-testid="stages-money">
      <div className="h-2.5 rounded-full bg-gray-100 overflow-hidden flex" aria-hidden="true"><div className="bg-emerald-500" style={{ width: pct(paid) }} /><div className="bg-[#F26B21]" style={{ width: pct(billed - paid) }} /></div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-gray-600">
        <span><span className="inline-block h-2 w-2 rounded-full bg-emerald-500 mr-1.5" />Paid <b className="font-mono text-gray-900">{rupees(paid)}</b></span>
        <span><span className="inline-block h-2 w-2 rounded-full bg-[#F26B21] mr-1.5" />Billed, not paid <b className="font-mono text-gray-900">{rupees(billed - paid)}</b></span>
        <span><span className="inline-block h-2 w-2 rounded-full bg-gray-300 mr-1.5" />Still to bill <b className="font-mono text-gray-900">{rupees(Math.max(0, d.planned - billed))}</b></span>
      </div>
    </div>
  );
};

export default function StagesCard({ project, canToggle, onChanged }) {
  const [d, setD] = useState(null);
  const [plan, setPlan] = useState(false);
  const [ask, setAsk] = useState(null);
  const [answer, setAnswer] = useState(null);
  const [extra, setExtra] = useState(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => api.get(`/projects/${project.id}/stages`).then((r) => setD(r.data)).catch(() => setD(null)), [project.id]);
  useEffect(() => { load(); }, [load, project.updated_at]);
  const saved = (data) => { setD(data); onChanged?.(); };

  const act = async (path, said, method = "post") => {
    setBusy(path);
    try {
      const { data } = await api[method](`/projects/${project.id}/${path}`);
      const news = (data.made || []).map(billNews).join(". ");
      (data.made?.some((b) => b.problem || b.why) ? toast.warning : toast.success)([said, news].filter(Boolean).join(". "));
      saved(data);
    } catch (e) { toast.error(apiError(e)); load(); } finally { setBusy(""); }
  };
  const toggle = async (s) => {
    try { await api.patch(`/projects/${project.id}/toggle`, { kind: "milestone", item_id: s.id }); await load(); onChanged?.(); } catch (e) { toast.error(apiError(e)); }
  };
  const share = (title, path) => shareOrCopy({ title, text: `${title}: please have a look`, url: appUrl(path), copied: "Link copied. Send it to the client." });
  // until the rest arrives: only the names, dates and ticks the project already has
  const stages = d?.stages || (project.milestones || []).map((m) => ({ id: m.id, title: m.title, due_date: m.due_date, done: !!m.done, state: m.done ? "done" : "planned", amount: 0 }));
  const edit = !!d?.can_edit;
  const gap = d?.money ? Math.round(d.value - d.planned) : 0, priced = stages.some((s) => s.amount > 0);
  const outside = (d?.other_bills || []).filter((b) => b.status !== "draft");

  return (
    <Card className="border-gray-200/80" data-testid="stages-card">
      <CardHeader className="pb-2 flex flex-row flex-wrap items-center justify-between gap-2 space-y-0">
        <CardTitle className="text-base font-semibold flex items-center gap-2"><Flag className="h-4 w-4 text-[#F26B21]" />{project.kind === "internal" ? "Stages" : "Stages and payments"}</CardTitle>
        {edit && <div className="flex items-center gap-2">
          {stages.length > 0 && <Button size="sm" variant="outline" onClick={() => setExtra({})} data-testid="stages-extra"><Plus className="h-3.5 w-3.5 mr-1" /> Extra work</Button>}
          {stages.length > 0 && <Button size="sm" variant="outline" onClick={() => setPlan(true)} data-testid="stages-change"><Pencil className="h-3.5 w-3.5 mr-1" /> Change</Button>}
        </div>}
      </CardHeader>
      <CardContent className="space-y-4">
        {stages.length === 0 && (edit ? (
          <div className="rounded-xl border border-dashed border-gray-300 px-4 py-6 text-center">
            <p className="text-sm text-gray-700">Split the project into stages. The client approves each one, and its bill is made with their yes.</p>
            <div className="mt-3 flex flex-wrap justify-center gap-2"><Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setPlan(true)} data-testid="stages-plan">Plan the stages</Button>
              <Button variant="outline" onClick={() => setExtra({})}>Add extra work</Button></div>
          </div>
        ) : <p className="text-sm text-gray-400">No stages yet.</p>)}
        {d?.money && priced && <Money d={d} />}
        {d?.money && edit && priced && gap !== 0 && <p className="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" data-testid="stages-gap">{gap > 0 ? `${rupees(gap)} of the project's value isn't in a stage yet.` : `The stages add up to ${rupees(-gap)} more than the project's value.`}</p>}
        {outside.length > 0 && edit && priced && <p className="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 flex items-start gap-1.5" data-testid="stages-outside"><AlertTriangle className="h-3.5 w-3.5 shrink-0 mt-px" />
          <span>{outside.map((b, i) => <span key={b.id}>{i > 0 && ", "}<Link to={`/finance/billing/${b.id}`} className="font-semibold underline underline-offset-2">{b.number}</Link> ({rupees(b.subtotal)})</span>)} {outside.length === 1 ? "was" : "were"} made for this project outside the stages. Make sure the same work isn't billed twice.</span></p>}

        <ol className="relative" data-testid="stages-list">
          {stages.map((s, i) => {
            const [label, tone] = STATE[s.state] || STATE.planned;
            const tick = canToggle && !s.needs_ok && s.state !== "approved" && s.state !== "asked" && !s.bill;
            const wants = edit && s.needs_ok && ["planned", "changes", "done"].includes(s.state);
            const bill = edit && d.can_bill && s.amount > 0 && !s.bill && (s.state === "approved" || s.state === "done" || (!s.needs_ok && s.state === "planned"));
            return (
              <li key={s.id} className="flex gap-3 pb-5 last:pb-0 relative" data-testid={`milestone-${s.id}`}>
                {i < stages.length - 1 && <span className="absolute left-[9px] top-6 bottom-0 w-px bg-gray-200" aria-hidden="true" />}
                <button type="button" onClick={() => toggle(s)} disabled={!tick} className="shrink-0 mt-0.5 h-5 w-5" aria-label={s.done ? `${s.title} is done` : `Mark ${s.title} done`} data-testid={`milestone-toggle-${s.id}`}><Dot s={s} /></button>
                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0"><div className={`text-sm font-medium [overflow-wrap:anywhere] ${s.done ? "text-gray-500" : "text-gray-900"}`}>{s.title}{s.extra && <Pill tone="violet" className="ml-1.5">Extra</Pill>}</div>
                      {s.due_date && <div className="text-xs text-gray-500">{s.done ? "Planned for" : "By"} {day(s.due_date)}</div>}</div>
                    {s.amount > 0 && <span className="font-mono text-sm font-semibold text-gray-900 shrink-0">{rupees(s.amount)}</span>}
                  </div>
                  {(s.state !== "planned" || s.needs_ok || s.bill) && (
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      {(s.state !== "done" || !s.bill) && !(s.state === "planned" && !s.needs_ok) && <Pill tone={tone} data-testid={`stage-state-${i}`}>{label}</Pill>}
                      {s.bill && <Link to={`/finance/billing/${s.bill.id}`} data-testid={`stage-bill-${i}`}><BillPill bill={s.bill} /></Link>}
                      {s.link && <a href={s.link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-xs font-semibold text-[#F26B21] min-h-[24px]"><ExternalLink className="h-3 w-3" /> Open</a>}
                    </div>
                  )}
                  {s.state === "asked" && <p className="text-xs text-gray-500 mt-1">Asked {day(s.approval?.asked_at)}{s.approval?.asked_by ? ` by ${s.approval.asked_by}` : ""}</p>}
                  {s.state === "approved" && s.approval?.name && <p className="text-xs text-gray-500 mt-1">{s.approval.name} said yes on {day(s.approval.answered_at)}{s.approval.via === "team" ? ", written down by us" : ""}{s.approval.comment ? `: “${s.approval.comment}”` : ""}</p>}
                  {s.state === "changes" && <blockquote className="mt-1.5 rounded-lg bg-red-50 border border-red-100 px-3 py-2 text-sm text-red-900 whitespace-pre-wrap [overflow-wrap:anywhere]" data-testid={`stage-comment-${i}`}><b>{s.approval?.name}:</b> {s.approval?.comment}</blockquote>}
                  {s.bill?.why && s.bill.status === "draft" && <p className="text-xs text-amber-800 mt-1">Not sent: {s.bill.why}.</p>}
                  {s.problem && <p className="text-xs text-red-700 mt-1">No bill yet: {s.problem}</p>}
                  {edit && (wants || bill || s.state === "asked" || (s.state === "approved" && s.approval?.via === "team" && !s.bill)) && (
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      {wants && <Button size="sm" variant={i === stages.findIndex((x) => !x.done) ? "default" : "outline"} className={i === stages.findIndex((x) => !x.done) ? "bg-[#F26B21] hover:bg-[#E05A10] text-white" : ""} onClick={() => setAsk({ kind: "stage", ...s })} data-testid={`stage-ask-${i}`}><Send className="h-3.5 w-3.5 mr-1.5" /> {s.state === "changes" ? "Ask again" : "Ask for approval"}</Button>}
                      {s.state === "asked" && s.approval?.path && <Button size="sm" variant="outline" onClick={() => share(s.title, s.approval.path)} data-testid={`stage-share-${i}`}><Share2 className="h-3.5 w-3.5 mr-1.5" /> Share the link</Button>}
                      {bill && <Button size="sm" variant="outline" disabled={!!busy} onClick={() => act(`stages/${s.id}/bill`, "")} data-testid={`stage-make-bill-${i}`}><Receipt className="h-3.5 w-3.5 mr-1.5" /> Make the bill</Button>}
                      {(wants || s.state === "asked" || (s.state === "approved" && s.approval?.via === "team" && !s.bill)) && (
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="h-9 w-9" aria-label="More" data-testid={`stage-menu-${i}`}><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
                          <DropdownMenuContent align="end" className="w-60">
                            {s.state !== "approved" && <DropdownMenuItem className="cursor-pointer" onClick={() => setAnswer({ kind: "stage", ...s })} data-testid={`stage-said-yes-${i}`}><Phone className="h-4 w-4 mr-2" /> The client said yes</DropdownMenuItem>}
                            {s.state === "asked" && <DropdownMenuItem className="cursor-pointer" onClick={() => setAsk({ kind: "stage", ...s })}><Send className="h-4 w-4 mr-2" /> Send it once more</DropdownMenuItem>}
                            {s.state === "asked" && <DropdownMenuItem className="cursor-pointer" onClick={() => act(`stages/${s.id}/withdraw`, "The question is taken back")} data-testid={`stage-withdraw-${i}`}><Undo2 className="h-4 w-4 mr-2" /> Take the question back</DropdownMenuItem>}
                            {s.state === "approved" && <DropdownMenuItem className="cursor-pointer" onClick={() => act(`stages/${s.id}/reopen`, "The stage is open again")}><Undo2 className="h-4 w-4 mr-2" /> Not approved after all</DropdownMenuItem>}
                          </DropdownMenuContent>
                        </DropdownMenu>
                      )}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>

        {(d?.extras || []).length > 0 && (
          <div className="pt-1" data-testid="extras-list">
            <div className="text-sm font-semibold text-gray-900 mb-2">Extra work</div>
            <div className="space-y-2">{d.extras.map((x) => {
              const [label, tone] = EXTRA_STATE[x.status] || EXTRA_STATE.draft;
              const open = ["requested", "draft", "declined", "withdrawn"].includes(x.status);
              return (
                <div key={x.id} className="rounded-xl border border-gray-200 p-3" data-testid={`extra-${x.id}`}>
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0"><div className="text-sm font-medium text-gray-900 [overflow-wrap:anywhere]">{x.title}</div>
                      {x.details && <div className="text-xs text-gray-500 [overflow-wrap:anywhere] line-clamp-3">{x.details}</div>}</div>
                    {x.price != null && <div className="text-right shrink-0"><div className="font-mono text-sm font-semibold text-gray-900">{x.price > 0 ? rupees(x.price) : x.status === "requested" ? "No price yet" : "Included"}</div>{x.days > 0 && <div className="text-xs text-gray-500">{x.days} more day{x.days === 1 ? "" : "s"}</div>}</div>}
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1"><Pill tone={tone}>{label}</Pill>
                    <span className="text-xs text-gray-500">{x.status === "requested" ? `${x.requested_by || "The client"} asked on ${day(x.created_at)}` : x.status === "asked" ? `Asked ${day(x.asked_at)}` : x.answered_at ? `${x.name}, ${day(x.answered_at)}${x.comment ? `: “${x.comment}”` : ""}` : ""}</span></div>
                  {edit && x.status !== "approved" && (
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      {x.status === "requested" && <Button size="sm" className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setExtra(x)} data-testid={`extra-price-${x.id}`}>Give it a price</Button>}
                      {x.status === "draft" && <Button size="sm" className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setAsk({ kind: "extra", ...x })} data-testid={`extra-ask-${x.id}`}><Send className="h-3.5 w-3.5 mr-1.5" /> Send for a yes</Button>}
                      {x.status === "asked" && x.path && <Button size="sm" variant="outline" onClick={() => share(x.title, x.path)}><Share2 className="h-3.5 w-3.5 mr-1.5" /> Share the link</Button>}
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild><Button size="icon" variant="ghost" className="h-9 w-9" aria-label="More" data-testid={`extra-menu-${x.id}`}><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-60">
                          {open && x.status !== "requested" && <DropdownMenuItem className="cursor-pointer" onClick={() => setExtra(x)}><Pencil className="h-4 w-4 mr-2" /> Change</DropdownMenuItem>}
                          {x.status !== "withdrawn" && x.status !== "requested" && <DropdownMenuItem className="cursor-pointer" onClick={() => setAnswer({ kind: "extra", ...x })}><Phone className="h-4 w-4 mr-2" /> Write down the answer</DropdownMenuItem>}
                          {["asked", "requested"].includes(x.status) && <DropdownMenuItem className="cursor-pointer" onClick={() => act(`extras/${x.id}/withdraw`, x.status === "asked" ? "The question is taken back" : "Closed without a price")}><Undo2 className="h-4 w-4 mr-2" /> {x.status === "asked" ? "Take the question back" : "Close without a price"}</DropdownMenuItem>}
                          <DropdownMenuItem className="cursor-pointer text-red-600" onClick={() => act(`extras/${x.id}`, "Extra deleted", "delete")}><Trash2 className="h-4 w-4 mr-2" /> Delete</DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </div>
                  )}
                </div>
              );
            })}</div>
          </div>
        )}
      </CardContent>
      {edit && <>
        <StagePlanDialog open={plan} onOpenChange={setPlan} project={project} data={d} onSaved={saved} />
        <AskDialog item={ask} data={d} project={project} onClose={() => setAsk(null)} onSaved={saved} />
        <AnswerDialog item={answer} data={d} project={project} onClose={() => setAnswer(null)} onSaved={saved} />
        <ExtraDialog item={extra} project={project} onClose={() => setExtra(null)} onSaved={saved} onAsk={setAsk} />
      </>}
    </Card>
  );
}
