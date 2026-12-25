// Asking the client, writing down what they said, and extra work with a price.
import { useEffect, useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { appUrl } from "@/lib/base";
import { shareOrCopy } from "@/lib/native";
import { rupees } from "@/lib/revenue";
import { Field } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { CheckCircle2, Link2, MessageCircle } from "lucide-react";
import { Choices } from "@/pages/finance/plans/PlanForm";
import { billNews } from "@/pages/finance/plans/planKit";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const Trouble = ({ children }) => (children ? <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-lg px-3 py-2" role="alert" data-testid="stage-dialog-problem">{children}</p> : null);

/** The client's private link: send it on WhatsApp, or share it any other way. */
export const ShareAsk = ({ title, path, wa, className = "" }) => (
  <div className={`grid grid-cols-2 gap-2 ${className}`}>
    {wa && <Button asChild variant="outline" className="h-11"><a href={wa} target="_blank" rel="noopener noreferrer" data-testid="ask-whatsapp"><MessageCircle className="h-4 w-4 mr-1.5 text-emerald-600" /> WhatsApp</a></Button>}
    <Button variant="outline" className="h-11" onClick={() => shareOrCopy({ title, text: title, url: appUrl(path), copied: "Link copied. Send it to the client." })} data-testid="ask-link"><Link2 className="h-4 w-4 mr-1.5" /> Share the link</Button>
  </div>
);

/** Ask the client: about a stage ({kind: "stage", …}) or extra work ({kind: "extra", …}). */
export function AskDialog({ item, data, project, onClose, onSaved }) {
  const [message, setMessage] = useState("");
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [asked, setAsked] = useState(null);
  useEffect(() => { if (item) { setMessage(item.approval?.message || item.message || ""); setLink(item.link || ""); setProblem(""); setAsked(null); setBusy(false); } }, [item]);
  if (!item) return null;
  const extra = item.kind === "extra", cost = extra ? item.price : item.amount;
  const send = async () => {
    setBusy(true); setProblem("");
    try {
      const { data: d } = await api.post(`/projects/${project.id}/${extra ? "extras" : "stages"}/${item.id}/ask`, { message, ...(extra ? {} : { link }) });
      onSaved(d);
      const path = extra ? d.extras.find((x) => x.id === item.id)?.path : d.stages.find((x) => x.id === item.id)?.approval?.path;
      setAsked({ ...d.ask, path });
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="ask-dialog">
        {asked ? (
          <>
            <DialogHeader><DialogTitle className="flex items-center gap-2"><CheckCircle2 className="h-5 w-5 text-emerald-600" /> {asked.sent ? "The client has been asked" : "The link is ready"}</DialogTitle>
              <DialogDescription>{asked.sent ? `Sent to ${asked.to.join(" and ")}. They answer on their private link or in their login.` : `${asked.why}. Send them the link yourself; they don't need a login to answer.`}</DialogDescription></DialogHeader>
            <ShareAsk title={item.title} path={asked.path} wa={asked.wa_link} />
            <DialogFooter><Button className={ORANGE} onClick={onClose} data-testid="ask-done">Done</Button></DialogFooter>
          </>
        ) : (
          <>
            <DialogHeader><DialogTitle>{extra ? "Send this for a yes" : "Ask for approval"}</DialogTitle>
              <DialogDescription>{extra ? `${data.client.name} sees “${item.title}”${cost > 0 ? ` for ${rupees(cost)}` : ""}${item.days ? `, ${item.days} more day${item.days === 1 ? "" : "s"}` : ""}. Work starts only after their yes.`
                : `${data.client.name} is asked to approve “${item.title}”.${cost > 0 ? ` With their yes, the bill for ${rupees(cost)} is made${data.bills === "send" ? " and sent" : " as a draft"}.` : ""}`}</DialogDescription></DialogHeader>
            {!extra && <Field label="Where they can see it (optional)"><Input inputMode="url" autoCapitalize="none" value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://preview…" data-testid="ask-see" /></Field>}
            <Field label="Message (optional)"><Textarea rows={3} maxLength={1500} value={message} onChange={(e) => setMessage(e.target.value)} placeholder={extra ? "e.g. As discussed on the phone" : "e.g. Please check the colours and the phone numbers"} data-testid="ask-message" /></Field>
            <Trouble>{problem}</Trouble>
            <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button className={ORANGE} disabled={busy} onClick={send} data-testid="ask-send">{busy ? "Asking…" : extra ? "Send for a yes" : "Ask for approval"}</Button></DialogFooter>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

/** The client answered by phone, on WhatsApp or in a meeting. */
export function AnswerDialog({ item, data, project, onClose, onSaved }) {
  const [name, setName] = useState("");
  const [comment, setComment] = useState("");
  const [yes, setYes] = useState("yes");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => { if (item) { setName(data?.client?.contact || ""); setComment(""); setYes("yes"); setProblem(""); setBusy(false); } }, [item]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!item) return null;
  const extra = item.kind === "extra", cost = extra ? item.price : item.amount;
  const save = async () => {
    if (name.trim().length < 2) return setProblem("Who said so? Add their name.");
    setBusy(true); setProblem("");
    try {
      const { data: d } = await api.post(`/projects/${project.id}/${extra ? "extras" : "stages"}/${item.id}/${extra ? "answer" : "approve"}`, { name, comment, ...(extra ? { yes: yes === "yes" } : {}) });
      const news = (d.made || []).map(billNews).join(". ");
      (d.made?.some((b) => b.problem || b.why) ? toast.warning : toast.success)(`Written down.${news ? ` ${news}` : ""}`);
      onSaved(d); onClose();
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(false); }
    return undefined;
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="answer-dialog">
        <DialogHeader><DialogTitle>What did the client say?</DialogTitle><DialogDescription>For a yes by phone, on WhatsApp or in a meeting. It counts like their own answer{!extra && cost > 0 ? `, so the bill for ${rupees(cost)} is made` : ""}.</DialogDescription></DialogHeader>
        {extra && <Choices value={yes} onChange={setYes} testid="answer-yes" options={[["yes", "Yes, go ahead", "It becomes a stage of the project"], ["no", "No, thanks", "Nothing changes"]]} />}
        <Field label="Who said so?"><Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} data-testid="answer-name" /></Field>
        <Field label="Note (optional)"><Input value={comment} maxLength={500} onChange={(e) => setComment(e.target.value)} placeholder="e.g. On the phone, this morning" data-testid="answer-note" /></Field>
        <Trouble>{problem}</Trouble>
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button className={ORANGE} disabled={busy} onClick={save} data-testid="answer-save">{busy ? "Saving…" : "Write it down"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Work that wasn't agreed at the start. */
export function ExtraDialog({ item, project, onClose, onSaved, onAsk }) {
  const [v, setV] = useState({});
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    if (item) { setV({ title: item.title || "", details: item.details || "", price: item.price ? String(item.price) : "", days: item.days ? String(item.days) : "", bill_when: item.bill_when || "approval" }); setProblem(""); setBusy(""); }
  }, [item]);
  if (!item) return null;
  const set = (patch) => { setProblem(""); setV((x) => ({ ...x, ...patch })); };
  const save = async (ask) => {
    if (v.title.trim().length < 2) return setProblem("Say in a few words what the extra work is");
    setBusy(ask ? "ask" : "save");
    try {
      const body = { title: v.title, details: v.details, link: item.link || "", price: Number(v.price) || 0, days: Number(v.days) || 0, bill_when: v.bill_when };
      const { data: d } = item.id ? await api.put(`/projects/${project.id}/extras/${item.id}`, body) : await api.post(`/projects/${project.id}/extras`, body);
      onSaved(d); onClose();
      if (ask) onAsk({ kind: "extra", ...d.extras.find((x) => x.id === (item.id || d.extra_id)) });
      else toast.success("Extra saved");
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(""); }
    return undefined;
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="extra-dialog">
        <DialogHeader><DialogTitle>{item.id ? "Extra work" : "Add extra work"}</DialogTitle><DialogDescription>{item.status === "requested" ? `${item.requested_by || "The client"} asked for this. Give it a price, then send it for a yes.` : "The client sees the price and says yes before anything starts."}</DialogDescription></DialogHeader>
        <Field label="What is it? *"><Input value={v.title || ""} maxLength={200} onChange={(e) => set({ title: e.target.value })} placeholder="e.g. Tamil version of the website" data-testid="extra-title" /></Field>
        <Field label="What it includes"><Textarea rows={2} maxLength={2000} value={v.details || ""} onChange={(e) => set({ details: e.target.value })} data-testid="extra-details" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Price (₹, before GST)"><Input type="number" min="0" inputMode="decimal" className="font-mono" value={v.price || ""} onChange={(e) => set({ price: e.target.value })} placeholder="0 = included" data-testid="extra-price" /></Field>
          <Field label="More days needed"><Input type="number" min="0" max="365" inputMode="numeric" value={v.days || ""} onChange={(e) => set({ days: e.target.value })} placeholder="0" data-testid="extra-days" /></Field>
        </div>
        {Number(v.price) > 0 && <Field label="When is it billed?"><Choices value={v.bill_when} onChange={(x) => set({ bill_when: x })} testid="extra-when" options={[["approval", "When it's finished", "After the client approves the work"], ["yes", "Right after their yes", "Before we start"]]} /></Field>}
        <Trouble>{problem}</Trouble>
        <DialogFooter><Button variant="outline" disabled={!!busy} onClick={() => save(false)} data-testid="extra-save">{busy === "save" ? "Saving…" : "Save for later"}</Button>
          <Button className={ORANGE} disabled={!!busy} onClick={() => save(true)} data-testid="extra-ask">{busy === "ask" ? "Saving…" : "Save and ask"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
