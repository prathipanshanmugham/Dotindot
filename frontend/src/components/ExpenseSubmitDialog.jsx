import { useEffect, useState } from "react";
import { useAuth } from "@/context/AuthContext";
import api, { apiError } from "@/lib/api";
import { labelize } from "@/components/Badges";
import { EXPENSE_CATEGORIES } from "@/components/FinanceLayout";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { toast } from "sonner";
import { Camera, Loader2, Sparkles } from "lucide-react";
import { localISO } from "@/lib/dates";

const blank = () => ({ category: "operational", amount: "", date: localISO(), description: "", client_id: "none", project_id: "none", ai_tool: "", receipt_link: "",
                vendor: "", vendor_gstin: "", gst_amount: "", invoice_no: "" });   // made when it opens: the app can stay open for days

export default function ExpenseSubmitDialog({ open, onOpenChange, onSaved }) {
  const { hasPerm } = useAuth();
  const [hasClients, hasProjects] = [hasPerm("clients"), hasPerm("projects")];
  const [form, setForm] = useState(blank);
  const [file, setFile] = useState(null);
  const [clients, setClients] = useState([]);
  const [projects, setProjects] = useState([]);
  const [busy, setBusy] = useState(false);
  // v4.1 "Scan a receipt": the photo is saved and read by the company's AI; the form fills itself
  const [scanned, setScanned] = useState(null);   // { receipt_path, message, read }
  const [scanning, setScanning] = useState(false);
  const scan = async (f) => {
    if (!f) return;
    setScanning(true);
    try {
      const fd = new FormData();
      fd.append("file", f);
      const { data } = await api.post("/finance/expenses/scan-receipt", fd, { headers: { "Content-Type": "multipart/form-data" } });
      const x = data.fields || {};
      setForm((p) => ({ ...p, ...(x.amount ? { amount: String(x.amount) } : {}), ...(x.date ? { date: x.date } : {}), ...(x.category ? { category: x.category } : {}),
        description: x.description || [x.vendor, x.invoice_no].filter(Boolean).join(" · ") || p.description,
        vendor: x.vendor || p.vendor, vendor_gstin: x.vendor_gstin || p.vendor_gstin, gst_amount: x.gst_amount ? String(x.gst_amount) : p.gst_amount, invoice_no: x.invoice_no || p.invoice_no }));
      setScanned({ receipt_path: data.receipt_path, message: data.message, read: data.read });
      setFile(null);
      data.read ? toast.success("Receipt read — check the details") : toast.message(data.message);
    } catch (e) { toast.error(apiError(e)); } finally { setScanning(false); }
  };

  useEffect(() => {
    if (!open) return;
    setForm(blank());
    setFile(null);
    setScanned(null);
    if (hasClients) api.get("/clients").then((r) => setClients(r.data)).catch(() => {});
    if (hasProjects) api.get("/projects").then((r) => setProjects(r.data)).catch(() => {});
  }, [open, hasClients, hasProjects]);

  const set = (k, v) => setForm((p) => ({ ...p, [k]: v }));

  const submit = async () => {
    if (!form.amount || Number(form.amount) <= 0) {
      toast.error("Enter a valid amount");
      return;
    }
    setBusy(true);
    try {
      let receipt_path = scanned?.receipt_path || null;
      if (file) {
        const fd = new FormData();
        fd.append("file", file);
        const { data } = await api.post("/finance/expenses/upload-receipt", fd, { headers: { "Content-Type": "multipart/form-data" } });
        receipt_path = data.receipt_path;
      }
      await api.post("/finance/expenses", {
        category: form.category,
        amount: Number(form.amount),
        date: form.date,
        description: form.description,
        client_id: form.client_id === "none" ? null : form.client_id,
        project_id: form.project_id === "none" ? null : form.project_id,
        ai_tool: form.category === "ai" ? form.ai_tool || null : null,
        receipt_path,
        receipt_link: form.receipt_link,
        vendor: form.vendor, vendor_gstin: form.vendor_gstin.trim().toUpperCase(), gst_amount: Number(form.gst_amount) || 0, invoice_no: form.invoice_no,
      });
      toast.success("Expense submitted for approval");
      onOpenChange(false);
      onSaved && onSaved();
    } catch (e) {
      toast.error(apiError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg max-h-[85vh] overflow-y-auto">
        <DialogHeader><DialogTitle>Submit expense</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <label className={`flex items-center gap-3 rounded-xl border-2 border-dashed px-4 py-3 cursor-pointer ${scanned?.read ? "border-emerald-300 bg-emerald-50" : "border-orange-200 bg-[#FFF7ED] hover:border-[#F26B21]"}`} data-testid="expense-scan">
            {scanning ? <Loader2 className="h-5 w-5 text-[#F26B21] animate-spin" /> : scanned?.read ? <Sparkles className="h-5 w-5 text-emerald-600" /> : <Camera className="h-5 w-5 text-[#F26B21]" />}
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-gray-900">{scanning ? "Reading the receipt…" : scanned ? (scanned.read ? "Receipt read and attached" : "Receipt attached") : "Scan a receipt"}</span>
              <span className="block text-xs text-gray-500">{scanned?.message || "Take a photo — amount, date, shop and GST fill in by themselves."}</span>
            </span>
            <input type="file" accept="image/*,.pdf" capture="environment" className="sr-only" disabled={scanning} onChange={(e) => scan(e.target.files?.[0])} data-testid="expense-scan-input" />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1">
              <Label>Category</Label>
              <Select value={form.category} onValueChange={(v) => set("category", v)}>
                <SelectTrigger data-testid="expense-form-category"><SelectValue /></SelectTrigger>
                <SelectContent>{EXPENSE_CATEGORIES.map((c) => <SelectItem key={c} value={c}>{labelize(c)}</SelectItem>)}</SelectContent>
              </Select>
            </div>
            <div className="space-y-1"><Label>Amount (₹)</Label><Input data-testid="expense-form-amount" type="number" min="0" value={form.amount} onChange={(e) => set("amount", e.target.value)} /></div>
            <div className="space-y-1"><Label>Date</Label><Input data-testid="expense-form-date" type="date" value={form.date} onChange={(e) => set("date", e.target.value)} /></div>
            {form.category === "ai" && (
              <div className="space-y-1"><Label>AI tool</Label><Input data-testid="expense-form-ai-tool" value={form.ai_tool} onChange={(e) => set("ai_tool", e.target.value)} placeholder="OpenAI, Midjourney..." /></div>
            )}
          </div>
          <div className="space-y-1"><Label>Description</Label><Textarea data-testid="expense-form-description" rows={2} value={form.description} onChange={(e) => set("description", e.target.value)} /></div>
          <div className="grid grid-cols-2 gap-3">
            {clients.length > 0 && (
              <div className="space-y-1">
                <Label>Client (optional)</Label>
                <Select value={form.client_id} onValueChange={(v) => set("client_id", v)}>
                  <SelectTrigger data-testid="expense-form-client"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">None</SelectItem>
                    {clients.map((c) => <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            )}
            {projects.length > 0 && (
              <div className="space-y-1">
                <Label>Project (optional)</Label>
                <Select value={form.project_id} onValueChange={(v) => set("project_id", v)}>
                  <SelectTrigger data-testid="expense-form-project"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">None</SelectItem>
                    {projects.map((p) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
                  </SelectContent>
                </Select>
              </div>
            )}
          </div>
          <details className="rounded-lg border border-gray-200 px-3 py-2" open={!!(form.vendor_gstin || form.gst_amount)}>
            <summary className="text-sm font-medium text-gray-700 cursor-pointer py-1">GST details (for input credit)</summary>
            <div className="grid grid-cols-2 gap-3 pt-2">
              <div className="space-y-1"><Label>Shop / vendor</Label><Input value={form.vendor} onChange={(e) => set("vendor", e.target.value)} data-testid="expense-form-vendor" /></div>
              <div className="space-y-1"><Label>Bill number</Label><Input value={form.invoice_no} onChange={(e) => set("invoice_no", e.target.value)} /></div>
              <div className="space-y-1"><Label>Vendor GSTIN</Label><Input value={form.vendor_gstin} onChange={(e) => set("vendor_gstin", e.target.value)} autoCapitalize="characters" placeholder="33AAACC1234F1Z5" data-testid="expense-form-gstin" /></div>
              <div className="space-y-1"><Label>GST in the bill (₹)</Label><Input type="number" inputMode="decimal" min="0" value={form.gst_amount} onChange={(e) => set("gst_amount", e.target.value)} data-testid="expense-form-gst" /></div>
            </div>
          </details>
          {!scanned?.receipt_path && <div className="space-y-1">
            <Label>Receipt (jpg/png/pdf, max 5MB)</Label>
            <Input data-testid="expense-form-receipt-file" type="file" accept=".jpg,.jpeg,.png,.webp,.pdf" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </div>}
          <div className="space-y-1"><Label>Or receipt link</Label><Input data-testid="expense-form-receipt-link" value={form.receipt_link} onChange={(e) => set("receipt_link", e.target.value)} placeholder="https://..." /></div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={submit} disabled={busy} data-testid="expense-form-submit" className="bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold">
            {busy ? "Submitting..." : "Submit expense"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
