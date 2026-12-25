// Settings → Backups: the password, the two places a copy can go, and opening one to look inside.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { copyText } from "@/lib/native";
import { Field, Trouble, fmtDateTime } from "@/components/kit";
import { ChoiceSelect } from "@/components/Combo";
import { PasswordInput } from "@/components/PasswordInput";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { CheckCircle2, Copy, RefreshCw } from "lucide-react";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const Note = ({ children }) => <p className="text-xs text-gray-600 bg-gray-50 border border-gray-100 rounded-lg px-3 py-2.5 leading-relaxed">{children}</p>;

/** 16 letters and numbers that can't be mistaken for one another: k7mp-x2rd-9hqt-w4fn */
const strong = () => {
  const from = "abcdefghjkmnpqrstuvwxyz23456789", out = [];
  while (out.length < 16) for (const n of crypto.getRandomValues(new Uint8Array(32))) if (n < 248 && out.length < 16) out.push(from[n % 31]);     // 248 = 8 × 31: every letter equally likely
  return out.join("").replace(/(.{4})(?=.)/g, "$1-");
};

export const amount = (bytes) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((bytes || 0) / 1024))} KB`);
export const insideWords = (n) => {
  const one = (k, name) => `${Number(n[k] || 0).toLocaleString("en-IN")} ${n[k] === 1 && name !== "people" ? name.slice(0, -1) : name}`;
  return `${one("clients", "clients")}, ${one("projects", "projects")}, ${one("bills", "bills")}, ${one("people", "people")} and ${one("files", "files")}`;
};

export function PasswordDialog({ open, had, onClose, onSaved }) {
  const [own, setOwn] = useState(false);
  const [made, setMade] = useState("");
  const [mine, setMine] = useState("");
  const [kept, setKept] = useState(false);
  const [login, setLogin] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  useEffect(() => { if (open) { setMade(strong()); setOwn(false); setMine(""); setKept(false); setLogin(""); setProblem(""); setBusy(false); } }, [open]);
  const pw = own ? mine : made;
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setProblem("");
    try {
      const { data } = await api.post("/backups/password", { password: pw, login_password: login });
      onSaved(data);
      toast.success("Backup password set");
      onClose();
    } catch (err) { setProblem(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="backup-password-dialog">
        <DialogHeader><DialogTitle>Backup password</DialogTitle>
          <DialogDescription>Only this opens a backup. dotindot doesn't keep it, so if it's lost, the backups can't be opened by anybody.</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          {own ? (
            <Field label="Your own password" hint="At least 12 characters, and not the one you sign in with">
              <PasswordInput value={mine} onChange={(e) => setMine(e.target.value)} autoComplete="new-password" autoCapitalize="none" autoCorrect="off" data-testid="backup-own" autoFocus />
            </Field>
          ) : (
            <div className="rounded-xl border border-orange-200 bg-[#FFF7ED] p-3.5 text-center">
              <div className="font-mono text-lg sm:text-xl font-bold text-gray-900 tracking-wide select-all" data-testid="backup-made">{made}</div>
              <div className="mt-2 flex justify-center gap-2">
                <Button type="button" size="sm" variant="outline" className="h-10" onClick={() => copyText(made, "Copied. Now keep it somewhere safe.")} data-testid="backup-copy"><Copy className="h-4 w-4 mr-1.5" /> Copy</Button>
                <Button type="button" size="sm" variant="outline" className="h-10" onClick={() => setMade(strong())}><RefreshCw className="h-4 w-4 mr-1.5" /> Another</Button>
              </div>
            </div>
          )}
          <button type="button" className="text-sm font-semibold text-[#C2410C] py-1" onClick={() => setOwn((o) => !o)} data-testid="backup-own-switch">{own ? "Make one for me" : "Use my own instead"}</button>
          <label className="flex items-start gap-3 rounded-lg border border-gray-200 px-3 py-3 cursor-pointer">
            <Checkbox checked={kept} onCheckedChange={(v) => setKept(!!v)} className="mt-0.5 h-5 w-5" data-testid="backup-kept" />
            <span className="text-sm text-gray-700">I've kept it outside dotindot: on paper, or in the password manager on my phone.</span>
          </label>
          <Field label="Your login password" hint="So that nobody else can change this from an open screen">
            <PasswordInput value={login} onChange={(e) => setLogin(e.target.value)} autoComplete="current-password" data-testid="backup-login" />
          </Field>
          {had && <Note>Backups made until now still open with the old password. Keep that one too.</Note>}
          <Trouble testid="backup-problem">{problem}</Trouble>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" className={ORANGE} disabled={busy || !kept || !login || !pw} data-testid="backup-password-save">{busy ? "Saving…" : "Save password"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function EmailDialog({ open, page, me, onClose, onSaved }) {
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  useEffect(() => { if (open) { setTo(page.email.to || me || ""); setProblem(""); setBusy(""); } }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async (on) => {
    setBusy(on ? "on" : "off"); setProblem("");
    try {
      onSaved((await api.put("/backups/settings", { email: { on, to } })).data);
      toast.success(on ? "Every backup goes there now" : "No more backups by email");
      onClose();
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(""); }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="backup-email-dialog">
        <DialogHeader><DialogTitle>Send it by email</DialogTitle><DialogDescription>Every night, as a file only your backup password opens.</DialogDescription></DialogHeader>
        {!page.email.works ? (
          <>
            <Note>dotindot can't send email yet. Add your mailbox in Messages & payments first, then come back here.</Note>
            <DialogFooter><Button variant="outline" onClick={onClose}>Close</Button><Button asChild className={ORANGE}><Link to="/settings/messaging" data-testid="backup-email-setup">Set up email</Link></Button></DialogFooter>
          </>
        ) : (
          <form onSubmit={(e) => { e.preventDefault(); save(true); }} className="space-y-4">
            <Field label="Send it to" hint="Best is a mailbox somewhere else, like Gmail, that only you can open"><Input type="email" inputMode="email" autoCapitalize="none" value={to} onChange={(e) => setTo(e.target.value)} data-testid="backup-email-to" /></Field>
            <Note>An email holds up to 18 MB. When the uploaded files make a backup bigger than that, the email has the data without the files. Online storage has no such limit.</Note>
            <Trouble testid="backup-problem">{problem}</Trouble>
            <DialogFooter>
              {page.email.on ? <Button type="button" variant="outline" disabled={!!busy} onClick={() => save(false)} data-testid="backup-email-off">Switch off</Button> : <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>}
              <Button type="submit" className={ORANGE} disabled={!!busy || !to.trim()} data-testid="backup-email-save">{busy === "on" ? "Saving…" : "Save"}</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

const HELP = {
  r2: { how: "In Cloudflare open R2, create a bucket, and copy the S3 API address from its settings. Then create an API token for that bucket with Object Read & Write.", address: "S3 API address", example: "https://1a2b3c.r2.cloudflarestorage.com/backups", id: "Access Key ID", secret: "Secret Access Key" },
  b2: { how: "In Backblaze create a private bucket and copy its Endpoint. Then add an Application Key for that bucket.", address: "Endpoint", example: "s3.eu-central-003.backblazeb2.com", id: "keyID", secret: "applicationKey" },
  s3: { how: "In AWS create a private bucket, and an IAM user that may only read and write in it. Then make an access key for that user.", id: "Access key ID", secret: "Secret access key" },
  other: { how: "Any storage that says it works like Amazon S3. Its settings show these five things.", address: "Address (endpoint)", example: "https://s3.example.com", id: "Access key", secret: "Secret key" },
};
const PLACES = [["r2", "Cloudflare R2"], ["b2", "Backblaze B2"], ["s3", "Amazon S3"], ["other", "Another S3 storage"]];
const REGIONS = [["ap-south-1", "Mumbai (ap-south-1)"], ["ap-south-2", "Hyderabad (ap-south-2)"], ["ap-southeast-1", "Singapore (ap-southeast-1)"], ["eu-central-1", "Frankfurt (eu-central-1)"], ["us-east-1", "Virginia (us-east-1)"]];

export function StoreDialog({ open, page, onClose, onSaved }) {
  const [v, setV] = useState({});
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    if (!open) return;
    const s = page.store;
    setV({ provider: s.provider || "r2", endpoint: s.endpoint || "", region: s.region || "", bucket: s.bucket || "", key_id: s.key_id || "", secret: "" });
    setProblem(""); setBusy("");
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (e) => setV((o) => ({ ...o, [k]: e?.target ? e.target.value : e }));
  const h = HELP[v.provider] || HELP.r2;
  const save = async (on) => {
    setBusy(on ? "on" : "off"); setProblem("");
    const body = { ...v, on, endpoint: v.provider === "s3" ? "" : v.endpoint, region: v.provider === "s3" || v.provider === "other" ? v.region : "", secret: v.secret || undefined };
    try {
      const { data } = await api.put("/backups/settings", { store: body });
      onSaved(data);
      toast.success(on ? "It works: a test file went there and back" : "No more backups to online storage");
      onClose();
    } catch (e) { setProblem(apiError(e)); } finally { setBusy(""); }
  };
  const place = (p) => setV((o) => ({ ...o, provider: p, endpoint: "", region: p === "s3" ? "ap-south-1" : "" }));
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-lg sm:max-h-[88vh] sm:overflow-y-auto" data-testid="backup-store-dialog">
        <DialogHeader><DialogTitle>Online storage</DialogTitle><DialogDescription>A private place for the files, at another company. Cloudflare R2 and Backblaze B2 have a free plan that's enough for this.</DialogDescription></DialogHeader>
        <form onSubmit={(e) => { e.preventDefault(); save(true); }} className="space-y-4">
          <Field label="Where"><ChoiceSelect value={v.provider} onChange={place} options={PLACES} testid="backup-provider" /></Field>
          <Note>{h.how}</Note>
          <div className="grid sm:grid-cols-2 gap-3">
            {h.address && <Field label={h.address} className="sm:col-span-2"><Input value={v.endpoint || ""} onChange={set("endpoint")} placeholder={h.example} autoCapitalize="none" autoCorrect="off" spellCheck={false} inputMode="url" data-testid="backup-endpoint" /></Field>}
            {v.provider === "s3" && <Field label="Region"><ChoiceSelect value={v.region} onChange={set("region")} options={REGIONS} testid="backup-region" /></Field>}
            {v.provider === "other" && <Field label="Region (if it has one)"><Input value={v.region || ""} onChange={set("region")} autoCapitalize="none" /></Field>}
            <Field label="Bucket" hint={v.provider === "r2" ? "Empty is fine when the address ends with it" : ""}><Input value={v.bucket || ""} onChange={set("bucket")} autoCapitalize="none" autoCorrect="off" spellCheck={false} data-testid="backup-bucket" /></Field>
            <Field label={h.id}><Input value={v.key_id || ""} onChange={set("key_id")} autoCapitalize="none" autoComplete="off" autoCorrect="off" spellCheck={false} data-testid="backup-key-id" /></Field>
            <Field label={h.secret} hint={page.store.secret_set ? `Saved (${page.store.secret_hint}). Leave empty to keep it` : ""}><PasswordInput value={v.secret || ""} onChange={set("secret")} autoComplete="new-password" data-testid="backup-secret" /></Field>
          </div>
          <Trouble testid="backup-problem">{problem}</Trouble>
          <DialogFooter>
            {page.store.on ? <Button type="button" variant="outline" disabled={!!busy} onClick={() => save(false)} data-testid="backup-store-off">Switch off</Button> : <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>}
            <Button type="submit" className={ORANGE} disabled={!!busy} data-testid="backup-store-save">{busy === "on" ? "Trying it out…" : "Try and save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** Open one with the password, on the server, and see what's in it. */
export function LookDialog({ look, onClose }) {
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [found, setFound] = useState(null);
  useEffect(() => { if (look) { setPw(""); setProblem(""); setFound(null); setBusy(false); } }, [look]);
  if (!look) return null;
  const go = async (e) => {
    e.preventDefault();
    setBusy(true); setProblem("");
    try { setFound((await api.post(`/backups/${look.run.id}/check`, { password: pw, where: look.where }, { timeout: 280000 })).data); } catch (err) { setProblem(apiError(err)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="backup-look-dialog">
        {found ? (
          <>
            <DialogHeader><DialogTitle className="flex items-center gap-2 max-sm:justify-center"><CheckCircle2 className="h-5 w-5 text-emerald-600" /> It opens</DialogTitle>
              <DialogDescription>Made {fmtDateTime(found.made_at)}. Everything that was saved is in it.</DialogDescription></DialogHeader>
            <div className="rounded-xl border border-gray-200 px-3.5 py-3 text-sm text-gray-800" data-testid="backup-found">
              {insideWords(found.inside)}.
              <div className="text-xs text-gray-500 mt-1">{found.inside.records.toLocaleString("en-IN")} records in all, {amount(found.inside.file_bytes)} of files, and the key that opens the saved passwords.</div>
            </div>
            <DialogFooter><Button className={ORANGE} onClick={onClose}>Done</Button></DialogFooter>
          </>
        ) : (
          <form onSubmit={go} className="space-y-4">
            <DialogHeader><DialogTitle>Does it open?</DialogTitle><DialogDescription>{look.where === "store" ? "The copy in online storage" : "The copy on the server"} from {fmtDateTime(look.run.at)} is opened and counted. Nothing is changed.</DialogDescription></DialogHeader>
            <Field label="Backup password"><PasswordInput value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="off" autoCapitalize="none" autoFocus data-testid="backup-look-password" /></Field>
            <Trouble testid="backup-problem">{problem}</Trouble>
            <DialogFooter><Button type="button" variant="outline" onClick={onClose}>Cancel</Button><Button type="submit" className={ORANGE} disabled={busy || !pw} data-testid="backup-look-go">{busy ? "Opening…" : "Open it"}</Button></DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}
