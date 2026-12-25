// In the client login: what waits for their answer, and asking for something extra.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import portalApi from "@/lib/portalApi";
import { apiError } from "@/lib/api";
import { rupees } from "@/lib/revenue";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { ChoiceSelect } from "@/components/Combo";
import { Field, fmtDate } from "@/components/kit";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ChevronRight, ClipboardList, Hourglass, Plus } from "lucide-react";
import { appUrl } from "@/lib/base";
import ApprovalBox from "./ApprovalBox";

export default function PortalApprovals({ name, onChanged }) {
  const [d, setD] = useState(null);
  const [open, setOpen] = useState(null);
  const [wish, setWish] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = () => portalApi.get("/portal/approvals").then((r) => setD(r.data)).catch(() => {});
  const [form, setForm] = useState(null);
  useEffect(() => { load(); portalApi.get("/portal/welcome").then((r) => setForm(r.data.path ? r.data : null)).catch(() => {}); }, []);
  if (!d || (!d.waiting.length && !d.projects.length && !form)) return null;
  const send = async () => {
    setBusy(true);
    try { await portalApi.post("/portal/extras", wish); toast.success("Sent. We come back to you with a price."); setWish(null); load(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-3" data-testid="portal-approvals">
      {form && (
        <a href={appUrl(form.path)} className="flex items-center gap-3 rounded-2xl border border-orange-200 bg-[#FFF7ED] hover:border-[#F26B21] p-4" data-testid="portal-welcome">
          <ClipboardList className="h-5 w-5 text-[#F26B21] shrink-0" /><span className="min-w-0 flex-1"><span className="block text-sm font-bold text-gray-900">A few details for us, please</span><span className="block text-xs text-gray-600">{form.progress.done ? `${form.progress.done} of ${form.progress.parts} parts are filled in` : "So that we can start your work. In English or Tamil."}</span></span>
          <span className="text-sm font-semibold text-[#C2410C] shrink-0 inline-flex items-center">{form.progress.done ? "Go on" : "Start"} <ChevronRight className="h-4 w-4" /></span></a>)}
      {d.waiting.length > 0 && (
        <div className="rounded-2xl border border-orange-200 bg-[#FFF7ED] p-4">
          <h2 className="text-sm font-bold text-gray-900 flex items-center gap-2 mb-2"><Hourglass className="h-4 w-4 text-[#F26B21]" /> Waiting for your answer</h2>
          <div className="space-y-2">{d.waiting.map((w) => (
            <button key={w.token} type="button" onClick={() => setOpen(w)} className="w-full text-left rounded-xl bg-white border border-orange-100 hover:border-[#F26B21] px-3.5 py-3 flex items-center gap-3" data-testid={`portal-waiting-${w.token}`}>
              <div className="min-w-0 flex-1"><div className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{w.title}</div><div className="text-xs text-gray-600">{w.kind === "extra" ? "Extra work" : "Ready for your approval"} · {w.project}{w.amount > 0 ? ` · ${rupees(w.amount)}${d.gst ? " + GST" : ""}` : ""}</div></div>
              <span className="text-sm font-semibold text-[#C2410C] shrink-0 inline-flex items-center">Answer <ChevronRight className="h-4 w-4" /></span>
            </button>))}</div>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {d.projects.length > 0 && <Button variant="outline" size="sm" className="bg-white" onClick={() => setWish({ project_id: d.projects[0].id, title: "", details: "" })} data-testid="portal-wish"><Plus className="h-3.5 w-3.5 mr-1" /> Ask for something extra</Button>}
        {d.requested.map((r, i) => <span key={i} className="text-xs text-gray-500">“{r.title}” asked on {fmtDate(r.at, { day: "numeric", month: "short" })}: we'll send a price</span>)}
      </div>
      {open && (
        <Dialog open onOpenChange={(o) => !o && setOpen(null)}>
          <DialogContent className="sm:max-w-lg sm:max-h-[90vh] sm:overflow-y-auto" data-testid="portal-approval-dialog">
            <DialogHeader className="sr-only"><DialogTitle>{open.title}</DialogTitle><DialogDescription>{open.project}</DialogDescription></DialogHeader>
            <ApprovalBox item={open} gst={d.gst} askName={false} defaultName={name || ""} onAnswer={async (body) => { const r = await portalApi.post(`/portal/approvals/${open.token}`, { ...body, name: name || "" }); setOpen({ ...open, ...r.data }); load(); onChanged?.(); }} />
          </DialogContent>
        </Dialog>
      )}
      {wish && (
        <Dialog open onOpenChange={(o) => !o && setWish(null)}>
          <DialogContent className="sm:max-w-md" data-testid="portal-wish-dialog">
            <DialogHeader><DialogTitle>Ask for something extra</DialogTitle><DialogDescription>We come back with a price. Nothing starts before you say yes.</DialogDescription></DialogHeader>
            {d.projects.length > 1 && <Field label="For which project?"><ChoiceSelect value={wish.project_id} onChange={(x) => setWish({ ...wish, project_id: x })} options={d.projects.map((p) => [p.id, p.name])} testid="portal-wish-project" /></Field>}
            <Field label="What would you like?"><Input value={wish.title} maxLength={200} onChange={(e) => setWish({ ...wish, title: e.target.value })} placeholder="e.g. A page for our new branch" data-testid="portal-wish-title" /></Field>
            <Field label="Tell us more (optional)"><Textarea rows={3} maxLength={2000} value={wish.details} onChange={(e) => setWish({ ...wish, details: e.target.value })} data-testid="portal-wish-details" /></Field>
            <DialogFooter><Button variant="outline" onClick={() => setWish(null)}>Cancel</Button><Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" disabled={busy || wish.title.trim().length < 3} onClick={send} data-testid="portal-wish-send">{busy ? "Sending…" : "Send"}</Button></DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
