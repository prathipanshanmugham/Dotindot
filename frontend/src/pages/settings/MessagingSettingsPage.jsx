import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { apiError } from "@/lib/api";
import { copyText } from "@/lib/native";
import { PageHead, Pill, Field, fmtDateTime } from "@/components/kit";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Mail, MessageCircle, IndianRupee, BellRing, Sunrise, FileSignature, ArrowLeft, Copy, Send, ScrollText } from "lucide-react";
import { toast } from "sonner";

const Section = ({ icon: Icon, title, status, children, testid }) => (
  <Card className="border-gray-200/80 shadow-sm" data-testid={testid}>
    <CardHeader className="pb-3 flex-row items-center justify-between space-y-0 gap-2">
      <CardTitle className="text-base font-semibold flex items-center gap-2"><Icon className="h-4 w-4 text-[#F26B21]" /> {title}</CardTitle>
      {status}
    </CardHeader>
    <CardContent className="space-y-4">{children}</CardContent>
  </Card>
);

const Toggle = ({ label, hint, checked, onChange, testid }) => (
  <label className="flex items-start justify-between gap-3 py-1 cursor-pointer">
    <span className="min-w-0"><span className="block text-sm font-medium text-gray-800">{label}</span>{hint && <span className="block text-xs text-gray-500 mt-0.5">{hint}</span>}</span>
    <Switch checked={!!checked} onCheckedChange={onChange} data-testid={testid} />
  </label>
);

const Ready = ({ on, ready }) => <Pill tone={ready ? "green" : on ? "amber" : "gray"}>{ready ? "Working" : on ? "Needs details" : "Off"}</Pill>;

export default function MessagingSettingsPage() {
  const [msg, setMsg] = useState(null);
  const [pay, setPay] = useState(null);
  const [rem, setRem] = useState(null);
  const [dig, setDig] = useState(null);
  const [quotes, setQuotes] = useState(null);
  const [log, setLog] = useState([]);
  const [email, setEmail] = useState(null);
  const [wa, setWa] = useState(null);
  const [rz, setRz] = useState(null);
  const [testTo, setTestTo] = useState({ email: "", wa: "" });
  const [busy, setBusy] = useState("");

  const load = () => Promise.all([
    api.get("/messaging/settings").then((r) => { setMsg(r.data); setEmail({ ...r.data.email, password: "" }); setWa({ ...r.data.whatsapp, token: "" }); }),
    api.get("/payments/settings").then((r) => { setPay(r.data); setRz({ ...r.data.razorpay, key_secret: "", webhook_secret: "", upi_on_share: r.data.upi_on_share }); }),
    api.get("/reminders/settings").then((r) => setRem(r.data)),
    api.get("/ceo/daily-summary/settings").then((r) => setDig(r.data)).catch(() => setDig(null)),
    api.get("/payments/quotes").then((r) => setQuotes(r.data)),
    api.get("/messaging/log", { params: { limit: 30 } }).then((r) => setLog(r.data)),
  ]).catch((e) => toast.error(apiError(e)));
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (key, fn, ok) => {
    setBusy(key);
    try { await fn(); if (ok) toast.success(ok); } catch (e) { toast.error(apiError(e)); } finally { setBusy(""); }
  };
  const saveEmail = () => run("email", async () => {
    const body = { ...email, port: Number(email.port) || 587 };
    if (!email.password) delete body.password;
    const { data } = await api.put("/messaging/settings/email", body);
    setMsg((m) => ({ ...m, email: data.email })); setEmail({ ...data.email, password: "" });
  }, "Email settings saved");
  const saveWa = () => run("wa", async () => {
    const body = { ...wa };
    if (!wa.token) delete body.token;
    const { data } = await api.put("/messaging/settings/whatsapp", body);
    setMsg((m) => ({ ...m, whatsapp: data.whatsapp })); setWa({ ...data.whatsapp, token: "" });
  }, "WhatsApp settings saved");
  const saveRz = () => run("rz", async () => {
    const body = { enabled: rz.enabled, key_id: rz.key_id, upi_on_share: rz.upi_on_share };
    if (rz.key_secret) body.key_secret = rz.key_secret;
    if (rz.webhook_secret) body.webhook_secret = rz.webhook_secret;
    const { data } = await api.put("/payments/settings", body);
    setPay(data); setRz({ ...data.razorpay, key_secret: "", webhook_secret: "", upi_on_share: data.upi_on_share });
  }, "Payment settings saved");
  const copy = (t) => copyText(t);

  if (!msg || !pay || !rem || !quotes) return <div className="h-64 flex items-center justify-center text-sm text-gray-400">Loading…</div>;

  return (
    <div className="space-y-5 max-w-4xl" data-testid="messaging-settings-page">
      <Link to="/settings" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-[#F26B21]"><ArrowLeft className="h-4 w-4" /> Settings</Link>
      <PageHead title="Messages & payments" sub="How dotindot emails and WhatsApps clients, takes payments online, sends reminders and the morning summary. Keys are stored encrypted and never shown again." />

      <Section icon={Mail} title="Email" testid="email-settings" status={<Ready on={email.enabled} ready={msg.email.ready} />}>
        <p className="text-xs text-gray-500">Use your own mailbox's SMTP details (Hostinger, Google Workspace, Zoho…). Reminders, summaries and receipts go out from this address.</p>
        <Toggle label="Send email" checked={email.enabled} onChange={(v) => setEmail({ ...email, enabled: v })} testid="email-enabled" />
        <div className="grid sm:grid-cols-2 gap-3">
          <Field label="Mail server (SMTP)"><Input value={email.host} onChange={(e) => setEmail({ ...email, host: e.target.value })} placeholder="smtp.hostinger.com" data-testid="email-host" autoCapitalize="none" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Port"><Input type="number" inputMode="numeric" value={email.port} onChange={(e) => setEmail({ ...email, port: e.target.value })} data-testid="email-port" /></Field>
            <Field label="Security">
              <Select value={email.security} onValueChange={(v) => setEmail({ ...email, security: v })}>
                <SelectTrigger data-testid="email-security"><SelectValue /></SelectTrigger>
                <SelectContent><SelectItem value="starttls">STARTTLS (587)</SelectItem><SelectItem value="ssl">SSL (465)</SelectItem><SelectItem value="none">None</SelectItem></SelectContent>
              </Select>
            </Field>
          </div>
          <Field label="Login (usually the email address)"><Input value={email.username} onChange={(e) => setEmail({ ...email, username: e.target.value })} autoCapitalize="none" autoComplete="off" data-testid="email-username" /></Field>
          <Field label="Password" hint={msg.email.password_set ? "Saved — leave empty to keep it" : ""}><Input type="password" value={email.password} onChange={(e) => setEmail({ ...email, password: e.target.value })} autoComplete="new-password" data-testid="email-password" placeholder={msg.email.password_set ? "••••••••" : ""} /></Field>
          <Field label="From name"><Input value={email.from_name} onChange={(e) => setEmail({ ...email, from_name: e.target.value })} data-testid="email-from-name" /></Field>
          <Field label="From email"><Input type="email" inputMode="email" value={email.from_email} onChange={(e) => setEmail({ ...email, from_email: e.target.value })} autoCapitalize="none" data-testid="email-from" placeholder="accounts@dotindot.in" /></Field>
          <Field label="Replies go to (optional)"><Input type="email" inputMode="email" value={email.reply_to} onChange={(e) => setEmail({ ...email, reply_to: e.target.value })} autoCapitalize="none" /></Field>
        </div>
        <div className="flex flex-wrap gap-2 items-end">
          <Button onClick={saveEmail} disabled={busy === "email"} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="email-save">Save email</Button>
          <div className="flex gap-2 flex-1 min-w-[220px]">
            <Input type="email" inputMode="email" placeholder="Send a test to…" value={testTo.email} onChange={(e) => setTestTo({ ...testTo, email: e.target.value })} autoCapitalize="none" />
            <Button variant="outline" disabled={!testTo.email || busy === "temail"} onClick={() => run("temail", () => api.post("/messaging/test/email", { to: testTo.email }), "Test email sent")}><Send className="h-4 w-4 mr-1" /> Test</Button>
          </div>
        </div>
      </Section>

      <Section icon={MessageCircle} title="WhatsApp" testid="whatsapp-settings" status={<Ready on={wa.enabled} ready={msg.whatsapp.ready} />}>
        <p className="text-xs text-gray-500">Automatic WhatsApp messages need Meta's WhatsApp Cloud API (WhatsApp Manager → API setup) and an approved message template. Without it, reminders still offer one-tap WhatsApp messages you send yourself.</p>
        <Link to="/whatsapp?tab=setup" className="flex items-center justify-between gap-3 rounded-xl border border-orange-100 bg-[#FFF7ED] px-3.5 py-3 text-sm text-gray-800" data-testid="wa-chat-link"><span><b className="text-gray-900">Clients can write back, too.</b> Dot answers them, and you see every chat.</span><span className="shrink-0 font-semibold text-[#C2410C]">Set up</span></Link>
        <Toggle label="Send WhatsApp messages" checked={wa.enabled} onChange={(v) => setWa({ ...wa, enabled: v })} testid="wa-enabled" />
        <div className="grid sm:grid-cols-2 gap-3">
          <Field label="Phone number ID"><Input inputMode="numeric" value={wa.phone_number_id} onChange={(e) => setWa({ ...wa, phone_number_id: e.target.value })} data-testid="wa-phone-id" /></Field>
          <Field label="WhatsApp Business Account ID" hint="Next to the phone number ID at Meta. Needed so that messages people write to us come in"><Input inputMode="numeric" value={wa.business_id || ""} onChange={(e) => setWa({ ...wa, business_id: e.target.value })} data-testid="wa-business-id" /></Field>
          <Field label="Access token" hint={msg.whatsapp.token_set ? `Saved (${msg.whatsapp.token_hint}) — leave empty to keep it` : "A permanent System User token"}><Input type="password" value={wa.token} onChange={(e) => setWa({ ...wa, token: e.target.value })} autoComplete="new-password" data-testid="wa-token" /></Field>
          <Field label="Payment reminder template" hint="Body with 5 values: {{1}} name, {{2}} invoice, {{3}} amount, {{4}} due date, {{5}} link"><Input value={wa.templates?.invoice_reminder || ""} onChange={(e) => setWa({ ...wa, templates: { ...wa.templates, invoice_reminder: e.target.value } })} placeholder="payment_reminder" autoCapitalize="none" data-testid="wa-template" /></Field>
          <Field label="New bill template (optional)" hint="For bills that go out by themselves. The same 5 values; without it, the reminder template is used"><Input value={wa.templates?.new_invoice || ""} onChange={(e) => setWa({ ...wa, templates: { ...wa.templates, new_invoice: e.target.value } })} placeholder="new_bill" autoCapitalize="none" data-testid="wa-template-new" /></Field>
          <Field label="Approval template (optional)" hint="Asks a client to approve a stage. Body with 4 values: {{1}} name, {{2}} stage, {{3}} project, {{4}} link"><Input value={wa.templates?.approval_request || ""} onChange={(e) => setWa({ ...wa, templates: { ...wa.templates, approval_request: e.target.value } })} placeholder="approval_request" autoCapitalize="none" data-testid="wa-template-approval" /></Field>
          <Field label="Welcome form template (optional)" hint="Sends a new client their form. Body with 3 values: {{1}} name, {{2}} our company, {{3}} link"><Input value={wa.templates?.welcome_form || ""} onChange={(e) => setWa({ ...wa, templates: { ...wa.templates, welcome_form: e.target.value } })} placeholder="welcome_form" autoCapitalize="none" data-testid="wa-template-welcome" /></Field>
          <Field label="Hello to a new ad lead (optional)" hint="Goes out seconds after somebody fills in our form on Facebook or Instagram. Body with 2 values: {{1}} name, {{2}} our company"><Input value={wa.templates?.lead_hello || ""} onChange={(e) => setWa({ ...wa, templates: { ...wa.templates, lead_hello: e.target.value } })} placeholder="lead_hello" autoCapitalize="none" data-testid="wa-template-hello" /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Template language"><Input value={wa.language} onChange={(e) => setWa({ ...wa, language: e.target.value })} autoCapitalize="none" /></Field>
            <Field label="API version"><Input value={wa.api_version} onChange={(e) => setWa({ ...wa, api_version: e.target.value })} autoCapitalize="none" /></Field>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 items-end">
          <Button onClick={saveWa} disabled={busy === "wa"} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="wa-save">Save WhatsApp</Button>
          <div className="flex gap-2 flex-1 min-w-[220px]">
            <Input type="tel" inputMode="tel" placeholder="Test to (mobile number)" value={testTo.wa} onChange={(e) => setTestTo({ ...testTo, wa: e.target.value })} />
            <Button variant="outline" disabled={!testTo.wa || busy === "twa"} onClick={() => run("twa", () => api.post("/messaging/test/whatsapp", { to: testTo.wa }), "Test message sent")}><Send className="h-4 w-4 mr-1" /> Test</Button>
          </div>
        </div>
      </Section>

      <Section icon={IndianRupee} title="Online payments" testid="payment-settings" status={<Ready on={rz.enabled} ready={pay.razorpay.ready} />}>
        <Toggle label="Show UPI on invoice links" hint="Uses the UPI ID in Settings → Company & billing. Clients pay with any UPI app; you record the payment." checked={rz.upi_on_share} onChange={(v) => setRz({ ...rz, upi_on_share: v })} testid="upi-on-share" />
        <Toggle label="Razorpay — pay online and mark paid automatically" hint="UPI, cards, net banking and wallets. The invoice marks itself paid when the money arrives." checked={rz.enabled} onChange={(v) => setRz({ ...rz, enabled: v })} testid="rz-enabled" />
        <div className="grid sm:grid-cols-2 gap-3">
          <Field label="Key ID"><Input value={rz.key_id} onChange={(e) => setRz({ ...rz, key_id: e.target.value })} placeholder="rzp_live_…" autoCapitalize="none" data-testid="rz-key-id" /></Field>
          <Field label="Key secret" hint={pay.razorpay.secret_set ? `Saved (${pay.razorpay.secret_hint}) — leave empty to keep it` : "Razorpay Dashboard → Account & Settings → API keys"}><Input type="password" value={rz.key_secret} onChange={(e) => setRz({ ...rz, key_secret: e.target.value })} autoComplete="new-password" data-testid="rz-secret" /></Field>
          <Field label="Webhook secret" hint={pay.razorpay.webhook_set ? "Saved — leave empty to keep it" : "Optional, but best: payments are recorded even if the client closes the page"}><Input type="password" value={rz.webhook_secret} onChange={(e) => setRz({ ...rz, webhook_secret: e.target.value })} autoComplete="new-password" /></Field>
          <Field label="Webhook URL (event: payment_link.paid)">
            <div className="flex gap-2"><Input readOnly value={pay.webhook_url} className="font-mono text-xs" /><Button variant="outline" size="icon" aria-label="Copy webhook URL" onClick={() => copy(pay.webhook_url)}><Copy className="h-4 w-4" /></Button></div>
          </Field>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button onClick={saveRz} disabled={busy === "rz"} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="rz-save">Save payments</Button>
          <Button variant="outline" disabled={busy === "trz"} onClick={() => run("trz", () => api.post("/payments/test"), "Razorpay accepted the keys")}>Check the keys</Button>
          {pay.razorpay.mode && <Pill tone={pay.razorpay.mode === "live" ? "green" : "amber"}>{pay.razorpay.mode === "live" ? "Live mode" : "Test mode"}</Pill>}
        </div>
      </Section>

      <Section icon={BellRing} title="Reminders" testid="reminder-settings">
        <div className="rounded-xl border border-gray-100 p-3 space-y-3">
          <Toggle label="Remind clients about unpaid invoices" hint="Every morning at 10:00 — by email (with the PDF and a View & pay link) and WhatsApp." checked={rem.invoices.enabled} onChange={(v) => setRem({ ...rem, invoices: { ...rem.invoices, enabled: v } })} testid="rem-invoices" />
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <Field label="Days before due"><Input type="number" inputMode="numeric" min="0" max="30" value={rem.invoices.before_due_days} onChange={(e) => setRem({ ...rem, invoices: { ...rem.invoices, before_due_days: Number(e.target.value) } })} /></Field>
            <Field label="Then every (days)"><Input type="number" inputMode="numeric" min="1" max="60" value={rem.invoices.overdue_every_days} onChange={(e) => setRem({ ...rem, invoices: { ...rem.invoices, overdue_every_days: Number(e.target.value) } })} /></Field>
            <Field label="Overdue reminders, at most"><Input type="number" inputMode="numeric" min="0" max="20" value={rem.invoices.max_overdue} onChange={(e) => setRem({ ...rem, invoices: { ...rem.invoices, max_overdue: Number(e.target.value) } })} /></Field>
            <Field label="On the due date"><div className="h-10 flex items-center"><Switch checked={rem.invoices.on_due} onCheckedChange={(v) => setRem({ ...rem, invoices: { ...rem.invoices, on_due: v } })} /></div></Field>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-1">
            {[["email", "By email"], ["whatsapp", "By WhatsApp"], ["attach_pdf", "Attach the PDF"]].map(([k, l]) => (
              <label key={k} className="flex items-center gap-2 text-sm"><Switch checked={rem.invoices[k]} onCheckedChange={(v) => setRem({ ...rem, invoices: { ...rem.invoices, [k]: v } })} /> {l}</label>
            ))}
          </div>
        </div>
        <div className="rounded-xl border border-gray-100 p-3 space-y-2">
          <Toggle label="Remind our team about follow-ups" hint="Every morning at 9:00, each lead owner gets today's and overdue follow-ups." checked={rem.followups.enabled} onChange={(v) => setRem({ ...rem, followups: { ...rem.followups, enabled: v } })} testid="rem-followups" />
          <div className="flex flex-wrap gap-x-6 gap-y-1">
            {[["push", "Phone alert"], ["email", "Email"]].map(([k, l]) => (
              <label key={k} className="flex items-center gap-2 text-sm"><Switch checked={rem.followups[k]} onCheckedChange={(v) => setRem({ ...rem, followups: { ...rem.followups, [k]: v } })} /> {l}</label>
            ))}
          </div>
        </div>
        <Button onClick={() => run("rem", async () => setRem((await api.put("/reminders/settings", rem)).data), "Reminder settings saved")} disabled={busy === "rem"} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="rem-save">Save reminders</Button>
      </Section>

      {dig && (
        <Section icon={Sunrise} title="Morning summary for CEOs" testid="digest-settings">
          <p className="text-xs text-gray-500">At 9:00 every Location CEO gets their locations' numbers: money in, overdue, leads, follow-ups, attendance, leave, approvals waiting and late projects.</p>
          <Toggle label="Send the morning summary" checked={dig.enabled} onChange={(v) => setDig({ ...dig, enabled: v })} testid="digest-enabled" />
          <div className="flex flex-wrap gap-x-6 gap-y-1">
            {[["push", "Phone alert"], ["email", "Email"], ["super_admins", "Super admins get the company-wide one"]].map(([k, l]) => (
              <label key={k} className="flex items-center gap-2 text-sm"><Switch checked={dig[k]} onCheckedChange={(v) => setDig({ ...dig, [k]: v })} /> {l}</label>
            ))}
          </div>
          <p className="text-xs text-gray-500">Goes to: {dig.recipients?.map((r) => r.name).join(", ") || "nobody yet — make someone a Location CEO in Locations"}</p>
          <Button onClick={() => run("dig", async () => setDig((await api.put("/ceo/daily-summary/settings", { enabled: dig.enabled, push: dig.push, email: dig.email, super_admins: dig.super_admins })).data), "Summary settings saved")} disabled={busy === "dig"} className="bg-[#F26B21] hover:bg-[#E05A10] text-white">Save summary</Button>
        </Section>
      )}

      <Section icon={FileSignature} title="Signed quotations" testid="quote-settings">
        <Toggle label="Ask for a signature" hint="Clients sign with a finger or mouse (or type it) when they accept a quotation." checked={quotes.require_signature} onChange={(v) => setQuotes({ ...quotes, require_signature: v })} testid="quotes-signature" />
        <Toggle label="Turn an accepted quotation into a project" hint="Creates the client (if new) and a project with the quotation's value and lines, and marks the lead won." checked={quotes.auto_project} onChange={(v) => setQuotes({ ...quotes, auto_project: v })} testid="quotes-project" />
        <Button onClick={() => run("q", async () => setQuotes((await api.put("/payments/quotes", quotes)).data), "Saved")} disabled={busy === "q"} className="bg-[#F26B21] hover:bg-[#E05A10] text-white">Save</Button>
      </Section>

      <Section icon={ScrollText} title="Recently sent" testid="message-log">
        {log.length === 0 ? <p className="text-sm text-gray-400">Nothing sent yet.</p> : (
          <ul className="divide-y divide-gray-100 -my-2">
            {log.map((m) => (
              <li key={m.id} className="py-2 flex items-start gap-3 text-sm">
                <Pill tone={m.status === "sent" ? "green" : m.status === "failed" ? "red" : "gray"}>{m.status}</Pill>
                <div className="min-w-0 flex-1">
                  <div className="text-gray-800 truncate">{m.channel === "email" ? "Email" : "WhatsApp"} to {m.to} · {m.subject || m.kind}</div>
                  {m.error && <div className="text-xs text-red-600 [overflow-wrap:anywhere]">{m.error}</div>}
                  <div className="text-xs text-gray-400">{fmtDateTime(m.at)}{m.by ? ` · ${m.by}` : ""}</div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Section>
    </div>
  );
}
