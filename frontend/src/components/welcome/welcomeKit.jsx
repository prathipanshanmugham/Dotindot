// Welcome forms: how one stands, in words, and the card on the client's page.
import { useState } from "react";
import { Link } from "react-router-dom";
import { Pill, ago, useLoad } from "@/components/kit";
import { Button } from "@/components/ui/button";
import { ChevronRight, ClipboardList } from "lucide-react";
import SendWelcomeDialog from "./SendWelcomeDialog";

export const STATE = { sent: ["Not opened yet", "gray"], opened: ["Opened", "blue"], started: ["Being filled in", "amber"], done: ["Sent back", "green"], closed: ["Closed", "gray"] };
export const WelcomePill = ({ f }) => { const s = f.status === "done" && !f.seen_at ? ["New", "orange"] : STATE[f.status] || [f.status, "gray"]; return <Pill tone={s[1]} data-testid="welcome-state">{s[0]}</Pill>; };

const many = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
/** What happened last, and how far they are. */
export const howFar = (f) => {
  const p = f.progress;
  if (f.status === "sent") return `Link made ${ago(f.asked_at)}`;
  if (f.status === "done") return `${f.done_by || "The client"} sent it back ${ago(f.done_at)}`;
  const far = [p.parts ? `${p.done} of ${many(p.parts, "part")}` : "", p.questions ? `${p.answered} of ${many(p.questions, "question")}` : ""].filter(Boolean).join(", ");
  return f.status === "closed" ? `Closed. ${far} filled in` : f.status === "opened" ? `Opened ${ago(f.opened_at)}, nothing filled in yet` : `${far} filled in, last ${ago(f.last_at)}`;
};

export function WelcomeCard({ client, canSend }) {
  const [d, load] = useLoad("/welcome-forms", { client_id: client.id });
  const [sending, setSending] = useState(false);
  if (!d) return null;
  const f = d.forms.find((x) => x.status !== "closed") || null, open = f && f.status !== "done", fresh = f?.status === "done" && !f.seen_at;
  return (
    <>
      {f && (open || fresh) ? (
        <Link to={`/clients/welcome/${f.id}`} className={`flex items-center gap-3 rounded-xl border px-4 py-3 ${fresh ? "border-orange-200 bg-[#FFF7ED]" : "border-gray-200 bg-white hover:border-orange-200"}`} data-testid="client-welcome-card">
          <ClipboardList className="h-5 w-5 text-[#F26B21] shrink-0" />
          <span className="min-w-0 flex-1"><span className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm font-semibold text-gray-900">{fresh ? "The welcome form is filled in" : "Welcome form"} <WelcomePill f={f} /></span><span className="block text-xs text-gray-600">{howFar(f)}</span></span>
          <ChevronRight className="h-4 w-4 text-gray-400 shrink-0" />
        </Link>
      ) : (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          {canSend && <Button size="sm" variant="outline" className="h-9" onClick={() => setSending(true)} data-testid="client-send-welcome"><ClipboardList className="h-4 w-4 mr-1.5" /> {f ? "Send another form" : "Send the welcome form"}</Button>}
          {f && <Link to={`/clients/welcome/${f.id}`} className="text-sm font-semibold text-[#C2410C]" data-testid="client-welcome-answers">Their answers in the welcome form</Link>}
        </div>
      )}
      <SendWelcomeDialog open={sending} onClose={() => setSending(false)} client={client} onSaved={load} />
    </>
  );
}
