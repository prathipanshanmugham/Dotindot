// Clients → Welcome forms → one: what the client wrote, what differs from our record, their files and logins.
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { appUrl } from "@/lib/base";
import { copyText } from "@/lib/native";
import { Missing, PageHead, Pill, Spinner, download, fmtDate, fmtDateTime, useLoad } from "@/components/kit";
import { ShareAsk } from "@/components/stages/StageDialogs";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ArrowLeft, Check, Copy, Download, ExternalLink, FileText, KeyRound, Lock, MoreHorizontal, Pencil, RotateCcw, Send, Share2, Unlink } from "lucide-react";
import SendWelcomeDialog from "@/components/welcome/SendWelcomeDialog";
import { WelcomePill, howFar } from "@/components/welcome/welcomeKit";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";
const Line = ({ label, children }) => (children ? <div className="py-2.5 sm:grid sm:grid-cols-[11rem_1fr] sm:gap-3"><dt className="text-xs sm:text-sm text-gray-500">{label}</dt><dd className="text-sm text-gray-900 whitespace-pre-line [overflow-wrap:anywhere]">{children}</dd></div> : null);
const Part = ({ title, done, children, testid }) => (
  <Card className="border-gray-200/80 shadow-sm" data-testid={testid}>
    <CardHeader className="pb-1"><CardTitle className="text-base font-semibold flex items-center gap-2">{title}{!done && <Pill tone="gray">Not filled in yet</Pill>}</CardTitle></CardHeader>
    <CardContent><dl className="divide-y divide-gray-100">{children}</dl></CardContent>
  </Card>
);
const WEB = /^https?:\/\/\S+$/i;
const Linked = ({ url }) => (WEB.test(url || "") ? <a href={url} target="_blank" rel="noopener noreferrer" className="text-[#C2410C] hover:underline">{url}</a> : url || null);
const size = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const said = (q, a) => (a == null || a === "" ? "" : q.type === "yesno" ? (a === "yes" ? "Yes" : "No") : q.type === "date" ? fmtDate(a) : q.type === "number" ? Number(a).toLocaleString("en-IN") : a);

function Picture({ fid, file }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let url = "";
    api.get(`/welcome-forms/${fid}/files/${file.id}`, { responseType: "blob" }).then((r) => { url = URL.createObjectURL(r.data); setSrc(url); }).catch(() => {});
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [fid, file.id]);
  return src ? <img src={src} alt={file.name} className="h-12 w-12 rounded-lg border border-gray-200 object-contain bg-white shrink-0" /> : <span className="h-12 w-12 rounded-lg bg-gray-100 shrink-0" />;
}

/** All of it as plain text, to paste into a brief or a message. No logins in it. */
const asText = (d) => {
  const a = d.answers, out = [`${d.client_name}: welcome form`];
  const add = (title, rows) => { const lines = rows.filter(([, x]) => x).map(([l, x]) => (l ? `${l}: ${x}` : x)); if (lines.length) out.push("", title, ...lines); };
  const p = (x) => [x?.name, x?.role, x?.phone, x?.email].filter(Boolean).join(", ");
  add(d.part_names.business, [["Company", a.business?.name], ["What they do", a.business?.about], ["City", a.business?.city], ["Website", a.business?.website]]);
  add(d.part_names.people, [["Contact", p(a.people?.main)], ["Second person", p(a.people?.second)]]);
  add(d.part_names.billing, [["GSTIN", a.billing?.gstin || (a.billing?.registered === "no" ? "not registered" : "")], ["Name on bills", a.billing?.legal_name], ["Address", [a.billing?.address, a.billing?.city, a.billing?.pin].filter(Boolean).join(", ")], ["Email", a.billing?.email]]);
  add(d.part_names.brand, [["Colours", a.brand?.colours], ["They like", a.brand?.likes], ["Notes", a.brand?.notes], ["Files", d.files.map((f) => f.name).join(", ")]]);
  add(d.part_names.questions, (d.questions || []).map((q, i) => [`${i + 1}. ${q.text}`, said(q, a.questions?.[q.id])]));
  return out.join("\n");
};

export default function WelcomeFormPage() {
  const { id } = useParams();
  const { hasPerm } = useAuth();
  const [d, load, setD, error] = useLoad(`/welcome-forms/${id}`);
  const [busy, setBusy] = useState("");
  const [changing, setChanging] = useState(false);
  const [share, setShare] = useState(null);
  const unseen = d?.status === "done" && !d.seen_at;
  useEffect(() => { if (unseen) api.post(`/welcome-forms/${id}/seen`).catch(() => {}); }, [id, unseen]);
  if (!d) return error ? <Missing error={error} back="/clients/welcome" backLabel="Back to the welcome forms" /> : <Spinner />;

  const act = async (key, path, body, said_) => { setBusy(key); try { const { data } = await api.post(`/welcome-forms/${id}/${path}`, body || {}); if (data.id) setD(data); if (said_) toast.success(said_); return data; } catch (e) { toast.error(apiError(e)); return null; } finally { setBusy(""); } };
  const again = async () => { const r = await act("send", "send", { channels: ["email", "whatsapp"] }); if (r) { if (r.sent) toast.success(`Sent again to ${r.to.join(" and ")}`); else setShare(r); load(); } };
  const open = ["sent", "opened", "started"].includes(d.status), a = d.answers, parts = d.parts, has = (p) => parts.includes(p), done = (p) => !!a[p];
  const differ = d.compare.filter((r) => r.state === "differs"), missing = d.compare.filter((r) => r.state === "empty");
  const person = (x) => (x?.name ? [x.name, x.role].filter(Boolean).join(", ") : "");
  const Decide = ({ r }) => (
    <li className="py-3" data-testid={`differs-${r.key}`}>
      <div className="text-xs font-semibold text-gray-500">{r.label}</div>
      <div className="grid grid-cols-2 gap-3 mt-1 text-sm"><div className="min-w-0"><div className="text-[11px] text-gray-500">They wrote</div><div className="text-gray-900 font-medium [overflow-wrap:anywhere]">{r.theirs}</div></div><div className="min-w-0"><div className="text-[11px] text-gray-500">We have</div><div className="text-gray-900 [overflow-wrap:anywhere]">{r.ours}</div></div></div>
      {d.can_change && <div className="flex gap-2 mt-2"><Button size="sm" className={`h-9 ${ORANGE}`} disabled={!!busy} onClick={() => act(r.key, "use", { use: [r.key] }, `${r.label} changed`)} data-testid={`use-${r.key}`}>Use theirs</Button><Button size="sm" variant="outline" className="h-9" disabled={!!busy} onClick={() => act(r.key, "use", { keep: [r.key] })} data-testid={`keep-${r.key}`}>Keep ours</Button></div>}
    </li>
  );
  return (
    <div className="space-y-5 max-w-3xl" data-testid="welcome-form-page">
      <Link to={`/clients/${d.client_id}`} className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-[#F26B21]"><ArrowLeft className="h-4 w-4" /> {d.client_name}</Link>
      <PageHead title={<span className="inline-flex flex-wrap items-center gap-2">Welcome form <WelcomePill f={d} /></span>} sub={`${howFar(d)}${d.name !== "Welcome form" ? `. ${d.name}` : ""}`}
        actions={<div className="flex items-center gap-2">
          {open && d.can_change && <Button className={ORANGE} disabled={!!busy} onClick={again} data-testid="welcome-again"><Send className="h-4 w-4 mr-1.5" /> {busy === "send" ? "Sending…" : d.status === "sent" ? "Send the link" : "Remind them"}</Button>}
          {d.done_at && <Button variant="outline" onClick={() => copyText(asText(d), "All answers copied, without the logins")} data-testid="welcome-copy"><Copy className="h-4 w-4 mr-1.5" /> Copy the answers</Button>}
          <DropdownMenu>
            <DropdownMenuTrigger asChild><Button variant="outline" size="icon" className="h-9 w-9" aria-label="More" data-testid="welcome-menu"><MoreHorizontal className="h-4 w-4" /></Button></DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-56">
              {d.path && d.status !== "closed" && <DropdownMenuItem asChild><a href={appUrl(d.path)} target="_blank" rel="noopener noreferrer"><ExternalLink className="h-4 w-4 mr-2" /> See it the way they do</a></DropdownMenuItem>}
              {d.path && open && <DropdownMenuItem onClick={() => setShare({ path: d.path })}><Share2 className="h-4 w-4 mr-2" /> Share the link</DropdownMenuItem>}
              {d.can_change && open && <DropdownMenuItem onClick={() => setChanging(true)} data-testid="welcome-edit"><Pencil className="h-4 w-4 mr-2" /> Change the form</DropdownMenuItem>}
              {!d.done_at && <DropdownMenuItem onClick={() => copyText(asText(d), "All answers copied, without the logins")}><Copy className="h-4 w-4 mr-2" /> Copy the answers</DropdownMenuItem>}
              {d.can_change && d.status !== "closed" && <DropdownMenuItem onClick={() => act("close", "close", null, "The link doesn't work any more")} data-testid="welcome-close"><Unlink className="h-4 w-4 mr-2" /> Close the link</DropdownMenuItem>}
              {d.can_change && !open && <DropdownMenuItem onClick={() => act("reopen", "reopen", null, "They can go on with the same link")} data-testid="welcome-reopen"><RotateCcw className="h-4 w-4 mr-2" /> Open it again</DropdownMenuItem>}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>} />

      {differ.length > 0 && (
        <Card className="border-amber-200 bg-amber-50/40 shadow-sm" data-testid="welcome-differs"><CardHeader className="pb-1"><CardTitle className="text-base font-semibold">Different from what we have</CardTitle></CardHeader><CardContent><ul className="divide-y divide-amber-100">{differ.map((r) => <Decide key={r.key} r={r} />)}</ul></CardContent></Card>
      )}
      {d.filled?.length > 0 && <p className="flex items-start gap-2 text-sm text-gray-700 rounded-xl bg-emerald-50 border border-emerald-100 px-3.5 py-3" data-testid="welcome-filled"><Check className="h-4 w-4 text-emerald-600 mt-0.5 shrink-0" /><span>Added to the client's record: {d.filled.join(", ")}.</span></p>}
      {d.can_change && d.status !== "done" && missing.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-gray-200 bg-white px-3.5 py-3 text-sm text-gray-700"><span className="flex-1 min-w-[12rem]">{missing.map((r) => r.label).join(", ")} {missing.length === 1 ? "isn't" : "aren't"} in the client's record yet. They're added when the client sends the form.</span><Button size="sm" variant="outline" className="h-9" disabled={!!busy} onClick={() => act("fill", "use", { use: missing.map((r) => r.key) }, "Added to the client")}>Add now</Button></div>
      )}

      {has("business") && <Part title={d.part_names.business} done={done("business")}><Line label="Company">{a.business?.name}</Line><Line label="What they do">{a.business?.about}</Line><Line label="City">{a.business?.city}</Line><Line label="Website">{a.business?.website && <Linked url={a.business.website} />}</Line></Part>}
      {has("people") && (
        <Part title={d.part_names.people} done={done("people")}>{["main", "second"].map((k) => a.people?.[k]?.name && (
          <Line key={k} label={k === "main" ? "Contact" : "Second person"}>{person(a.people[k])}{a.people[k].phone && <><br /><a className="text-[#C2410C]" href={`tel:${a.people[k].phone.replace(/\s+/g, "")}`}>{a.people[k].phone}</a></>}{a.people[k].email && <><br /><a className="text-[#C2410C]" href={`mailto:${a.people[k].email}`}>{a.people[k].email}</a></>}</Line>))}</Part>
      )}
      {has("billing") && <Part title={d.part_names.billing} done={done("billing")}><Line label="GST">{a.billing?.gstin ? <span className="font-mono">{a.billing.gstin}</span> : a.billing?.registered === "no" ? "Not registered" : ""}</Line><Line label="Name on bills">{a.billing?.legal_name}</Line><Line label="Address">{[a.billing?.address, a.billing?.city, a.billing?.pin].filter(Boolean).join(", ")}</Line><Line label="Email for bills">{a.billing?.email}</Line></Part>}
      {has("brand") && (
        <Part title={d.part_names.brand} done={done("brand") || d.files.length > 0}><Line label="Colours">{a.brand?.colours}</Line><Line label="They like">{a.brand?.likes}</Line><Line label="Notes">{a.brand?.notes}</Line>
          {d.files.length > 0 && <div className="py-2.5"><ul className="space-y-2">{d.files.map((f) => (
            <li key={f.id} className="flex items-center gap-3 rounded-lg border border-gray-200 p-2" data-testid="welcome-team-file">{f.picture && f.size < 3e6 ? <Picture fid={id} file={f} /> : <span className="h-12 w-12 rounded-lg bg-gray-50 border border-gray-100 flex items-center justify-center shrink-0"><FileText className="h-5 w-5 text-gray-400" /></span>}
              <span className="min-w-0 flex-1"><span className="block text-sm text-gray-900 truncate">{f.name}</span><span className="block text-xs text-gray-500">{f.kind === "logo" ? "Logo, " : ""}{size(f.size)}</span></span>
              <Button variant="ghost" size="icon" className="h-11 w-11 shrink-0" aria-label={`Download ${f.name}`} onClick={() => download(`/welcome-forms/${id}/files/${f.id}`, f.name)}><Download className="h-4 w-4" /></Button></li>))}</ul></div>}</Part>
      )}
      {has("accounts") && (
        <Part title={d.part_names.accounts} done={d.accounts.length > 0} testid="welcome-logins">{d.accounts.filter((x) => x.have).map((x) => (
          <Line key={x.key} label={x.name}><span className="flex flex-wrap items-center gap-2">{x.have === "yes" ? <>{x.username || "They have it"}{x.locked ? <Pill tone="green"><Lock className="h-3 w-3" />Password saved</Pill> : <Pill tone="amber">No password</Pill>}</> : x.have === "no" ? <span className="text-gray-500">They don't have one</span> : <span className="text-gray-500">They'll send it later</span>}</span>{(x.link || x.note) && <span className="block text-xs text-gray-500 mt-1">{[x.link, x.note].filter(Boolean).join(". ")}</span>}</Line>))}
          {d.accounts.some((x) => x.entry_id) && <div className="py-3">{hasPerm("password_manager") ? <Button asChild size="sm" variant="outline" className="h-9"><Link to={`/passwords?client=${d.client_id}`} data-testid="welcome-to-passwords"><KeyRound className="h-4 w-4 mr-1.5" /> Open them in the password manager</Link></Button> : <p className="text-xs text-gray-500">The logins are in the password manager. Ask your admin for access.</p>}</div>}</Part>
      )}
      {has("questions") && <Part title={`${d.part_names.questions}: ${d.progress.answered} of ${d.progress.questions}`} done={d.progress.answered > 0} testid="welcome-answers">{d.questions.map((q, i) => (
        <div key={q.id} className="py-3"><dt className="text-xs text-gray-500">{i + 1}. {q.text}</dt><dd className={`text-sm mt-0.5 whitespace-pre-line [overflow-wrap:anywhere] ${said(q, a.questions?.[q.id]) ? "text-gray-900" : "text-gray-400"}`}>{said(q, a.questions?.[q.id]) || "No answer"}</dd></div>))}</Part>}
      <p className="text-xs text-gray-500">Made by {d.created_by_name} on {fmtDateTime(d.created_at)}{d.opened_at ? `, opened ${fmtDateTime(d.opened_at)}` : ""}{d.done_at ? `, sent back ${fmtDateTime(d.done_at)}` : ""}.</p>

      <SendWelcomeDialog open={changing} form={d} onClose={() => setChanging(false)} onSaved={setD} />
      {share && (
        <Dialog open onOpenChange={(o) => !o && setShare(null)}>
          <DialogContent className="sm:max-w-md"><DialogHeader><DialogTitle>Share the link</DialogTitle><DialogDescription>{share.why ? `${share.why}. ` : ""}Send it to {d.client_name} only: whoever has it can fill in the form.</DialogDescription></DialogHeader>
            <ShareAsk title={`Welcome form for ${d.client_name}`} path={d.path} wa={share.wa_link} /><DialogFooter><Button variant="outline" onClick={() => setShare(null)}>Close</Button></DialogFooter></DialogContent>
        </Dialog>
      )}
    </div>
  );
}
