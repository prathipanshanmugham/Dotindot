import { useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { PasswordInput } from "@/components/PasswordInput";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Eye, Copy } from "lucide-react";

/** Show or copy a saved password after re-entering your own login password.
 *  once: the view comes from a CEO's approval and uses it up (super admins and Admin / CEOs open passwords directly). */
export const RevealDialog = ({ entry, mode = "reveal", once = false, requestId, onClose, onRevealed }) => {
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const isCopy = mode === "copy";

  const submit = async () => {
    if (!pw) return toast.error("Enter your login password");
    setBusy(true);
    try {
      const { data } = await api.post(`/passwords/${entry.id}/${isCopy ? "copy" : "reveal"}`, { login_password: pw, ...(requestId ? { request_id: requestId } : {}) });
      onRevealed(entry.id, data.password, mode);
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-sm" data-testid="pw-reveal-dialog">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">{isCopy ? <Copy className="h-4 w-4 text-[#F26B21]" /> : <Eye className="h-4 w-4 text-[#F26B21]" />} {isCopy ? "Copy" : "See"} {entry.name}</DialogTitle>
          <DialogDescription>
            {isCopy ? "It goes to your clipboard without being shown, and the clipboard clears after 30 seconds." : "It shows for 30 seconds, then hides again."}
            {once ? " This uses your one approved view. To see it again, ask again." : ""} Every view is logged.
          </DialogDescription>
        </DialogHeader>
        <div className="space-y-1.5">
          <Label htmlFor="pw-reveal-login">Your own login password</Label>
          <PasswordInput id="pw-reveal-login" value={pw} onChange={(e) => setPw(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()}
            autoFocus autoComplete="current-password" data-testid="pw-reveal-login-password" />
        </div>
        <DialogFooter className="gap-2">
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button onClick={submit} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold" data-testid="pw-reveal-submit">
            {busy ? "Checking…" : isCopy ? "Copy to clipboard" : once ? "Show it once" : "Show password"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};
