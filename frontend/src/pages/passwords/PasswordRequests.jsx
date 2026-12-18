import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Check, Clock, KeyRound, MapPin, X } from "lucide-react";
import api, { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Empty, Spinner, ago } from "@/components/kit";

export const REQUEST_STATUS = {
  pending: { label: "Waiting", cls: "bg-amber-50 text-amber-800 border-amber-200" },
  approved: { label: "Approved, not yet viewed", cls: "bg-emerald-50 text-emerald-700 border-emerald-200" },
  used: { label: "Viewed once", cls: "bg-gray-100 text-gray-600 border-gray-200" },
  declined: { label: "Declined", cls: "bg-red-50 text-red-700 border-red-200" },
  expired: { label: "Expired unused", cls: "bg-gray-100 text-gray-500 border-gray-200" },
  cancelled: { label: "Cancelled", cls: "bg-gray-100 text-gray-500 border-gray-200" },
};

const StatusChip = ({ status }) => {
  const s = REQUEST_STATUS[status] || REQUEST_STATUS.pending;
  return <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${s.cls}`}>{s.label}</span>;
};

/** For CEOs: password view requests waiting for a decision, then the last 30 days. */
export default function PasswordRequests({ onChanged }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const [declining, setDeclining] = useState(null);
  const [note, setNote] = useState("");

  const load = useCallback(() => {
    api.get("/password-requests", { params: { view: "approve" } }).then((r) => setData(r.data)).catch((e) => { setData({ requests: [], waiting: 0 }); toast.error(apiError(e)); });
  }, []);
  useEffect(() => { load(); }, [load]);

  const decide = async (r, approve, n = "") => {
    setBusy(r.id);
    try {
      await api.post(`/password-requests/${r.id}/${approve ? "approve" : "decline"}`, { note: n });
      toast.success(approve ? `Approved. ${r.requester_name || "They"} can see ${r.entry_name} once.` : "Declined");
      setDeclining(null); setNote("");
      load(); onChanged?.();
    } catch (e) { toast.error(apiError(e)); load(); } finally { setBusy(""); }
  };

  if (!data) return <Spinner className="h-40" />;
  const waiting = data.requests.filter((r) => r.can_decide);
  const rest = data.requests.filter((r) => !r.can_decide);

  return (
    <div className="space-y-6" data-testid="password-requests">
      <section className="space-y-2.5">
        <h2 className="text-sm font-semibold text-gray-500">Waiting for you <span className="text-gray-400 font-normal">{waiting.length}</span></h2>
        {waiting.length === 0 ? (
          <Empty icon={KeyRound} title="Nothing to approve" sub="When someone asks to see a password, it appears here and in your bell." />
        ) : waiting.map((r) => (
          <div key={r.id} className="rounded-xl border border-amber-200 bg-white p-4 flex flex-col sm:flex-row sm:items-center gap-3" data-testid={`pw-req-${r.id}`}>
            <div className="min-w-0 flex-1">
              <div className="font-semibold text-gray-900">{r.requester_name || "A teammate"} <span className="font-normal text-gray-500">wants to see</span> {r.entry_name}</div>
              <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-gray-500">
                <span className="inline-flex items-center gap-1"><Clock className="h-3.5 w-3.5" />{ago(r.created_at)}</span>
                {r.branch_name && <span className="inline-flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{r.branch_name}</span>}
              </div>
              {r.reason && <p className="mt-2 text-sm text-gray-700 bg-gray-50 rounded-lg px-3 py-2">“{r.reason}”</p>}
            </div>
            <div className="flex gap-2 sm:flex-col sm:w-36">
              <Button onClick={() => decide(r, true)} disabled={busy === r.id} className="flex-1 bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid={`pw-req-approve-${r.id}`}>
                <Check className="h-4 w-4 mr-1.5" />Approve once
              </Button>
              <Button variant="outline" onClick={() => { setDeclining(r); setNote(""); }} disabled={busy === r.id} className="flex-1" data-testid={`pw-req-decline-${r.id}`}>
                <X className="h-4 w-4 mr-1.5" />Decline
              </Button>
            </div>
          </div>
        ))}
      </section>

      {rest.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-sm font-semibold text-gray-500">Last 30 days</h2>
          <div className="rounded-xl border border-gray-200 bg-white divide-y divide-gray-100">
            {rest.map((r) => (
              <div key={r.id} className="px-4 py-3 flex flex-wrap items-center gap-x-3 gap-y-1">
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-gray-800"><span className="font-semibold">{r.requester_name}</span> · {r.entry_name}</div>
                  <div className="text-xs text-gray-400">{ago(r.created_at)}{r.decided_by_name ? ` · decided by ${r.decided_by_name}` : ""}{r.status === "pending" ? " · their own request" : ""}</div>
                </div>
                <StatusChip status={r.status} />
              </div>
            ))}
          </div>
        </section>
      )}

      {declining && (
        <Dialog open onOpenChange={(o) => !o && setDeclining(null)}>
          <DialogContent className="max-w-sm">
            <DialogHeader>
              <DialogTitle>Decline this request?</DialogTitle>
              <DialogDescription>{declining.requester_name} won't be able to see {declining.entry_name}. They'll see your note in their bell.</DialogDescription>
            </DialogHeader>
            <div className="space-y-1.5">
              <Label htmlFor="pw-decline-note">Note (optional)</Label>
              <Textarea id="pw-decline-note" value={note} onChange={(e) => setNote(e.target.value)} rows={3} placeholder="e.g. Use the shared team login instead" />
            </div>
            <DialogFooter className="gap-2">
              <Button variant="outline" onClick={() => setDeclining(null)}>Keep waiting</Button>
              <Button onClick={() => decide(declining, false, note)} disabled={busy === declining.id} className="bg-red-600 hover:bg-red-700 text-white" data-testid="pw-req-decline-confirm">Decline</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}

/** Ask a CEO for one look at a password. */
export const AskDialog = ({ entry, onClose, onSent }) => {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      await api.post(`/passwords/${entry.id}/request`, { reason });
      toast.success("Sent. You'll see it in your bell when a CEO approves.");
      onSent();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-sm" data-testid="pw-ask-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2"><KeyRound className="h-4 w-4 text-[#F26B21]" />Ask to see {entry.name}</DialogTitle>
          <DialogDescription>A CEO approves it: a super admin, an Admin / CEO, or this location's CEO. Then you can see it once, within 24 hours.</DialogDescription>
        </DialogHeader>
        <div className="space-y-1.5">
          <Label htmlFor="pw-ask-reason">Why do you need it? (optional)</Label>
          <Textarea id="pw-ask-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={300}
            placeholder="e.g. Updating the client's Instagram bio" data-testid="pw-ask-reason" />
        </div>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={send} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="pw-ask-send">{busy ? "Sending…" : "Send request"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
