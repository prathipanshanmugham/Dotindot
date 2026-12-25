// Setting up WhatsApp: our number, our app at Meta, connecting the two, and what happens with new people.
import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useLoad, ago, CouldntLoad, Field, fmtDateTime, Spinner, Trouble } from "@/components/kit";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { CopyLine, MetaAppForm, More, ORANGE, Step, TakeOver } from "@/components/meta/MetaApp";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Loader2 } from "lucide-react";

export default function Setup({ d, onChanged }) {
  const [s, reload, setS, error] = useLoad("/whatsapp/setup");
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [taken, setTaken] = useState("");
  if (!s) return error ? <CouldntLoad error={error} onRetry={reload} /> : <Spinner />;
  const cfg = s.settings, n = s.number;
  const numberOk = n.id && n.token && n.business && n.on, appOk = s.meta.app_id && s.meta.secret_set, connected = !!s.connected_at && !!s.meta.listening?.whatsapp_business_account;
  const last = s.meta.last_news_at?.whatsapp_business_account;
  const missing = [!n.id && "the phone number ID", !n.token && "the access token", !n.business && "the WhatsApp Business Account ID"].filter(Boolean);
  const save = async (patch, said = "Saved") => {
    const before = s;
    setS({ ...s, settings: { ...cfg, ...patch } });
    try { setS((await api.put("/whatsapp/settings", patch)).data); if (said) toast.success(said); onChanged(); } catch (e) { setS(before); toast.error(apiError(e)); }
  };
  const connect = async (replace) => {
    setBusy("connect"); setProblem(""); setTaken("");
    try { setS((await api.post("/whatsapp/connect", { replace })).data); toast.success("Connected. Write a message to the number to try it."); onChanged(); } catch (e) { if (e.response?.status === 409) setTaken(apiError(e)); else setProblem(apiError(e)); } finally { setBusy(""); }
  };
  return (
    <div className="grid lg:grid-cols-[1.25fr_1fr] gap-4 lg:gap-6 items-start">
      <Card className="border-gray-200/80 shadow-sm">
        <CardContent className="p-4 sm:p-6">
          <ol className="space-y-6">
            <Step n={1} done={numberOk} title="Our WhatsApp number" testid="wa-step-number">
              {numberOk ? <p className="text-sm text-gray-700">{s.display?.number ? `${s.display.number} (${s.display.name})` : "Saved."} <Link to="/settings/messaging" className="font-semibold text-[#C2410C]">Change</Link></p> : (
                <><p className="text-sm text-gray-700">The number needs Meta's WhatsApp Cloud API. {missing.length ? `Still missing: ${missing.join(", ")}.` : "It's saved, but sending is switched off."} All of it is on Meta's page <b>WhatsApp → API Setup</b>.</p>
                  <p className="text-sm text-gray-700">Take a number that isn't used in the WhatsApp app: a number works in the app or here, not in both.</p>
                  <Button asChild variant="outline"><Link to="/settings/messaging" data-testid="wa-to-number">Add it in Messages & payments</Link></Button></>
              )}
            </Step>
            <Step n={2} done={appOk} title="Our app at Meta" testid="wa-step-app"><MetaAppForm meta={s.meta} onSaved={(meta) => setS({ ...s, meta })} /></Step>
            <Step n={3} done={connected} title="Connect the two" testid="wa-step-connect">
              <p className="text-sm text-gray-700">{connected ? <>Messages to {s.display?.number || "the number"} come here since {fmtDateTime(s.connected_at)}. {last ? `The last news from WhatsApp came ${ago(last)}.` : "Nothing has come in yet: write to the number to try it."}</> : "One tap: Meta is told to send the messages people write to this app."}</p>
              {taken && <TakeOver text={taken} busy={!!busy} onYes={() => connect(true)} onNo={() => setTaken("")} />}
              <Trouble testid="wa-connect-problem">{problem}</Trouble>
              {!taken && <Button onClick={() => connect(false)} disabled={!numberOk || !appOk || !!busy} variant={connected ? "outline" : "default"} className={connected ? "" : ORANGE} data-testid="wa-connect-meta">{busy && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />}{connected ? "Connect again" : "Connect"}</Button>}
              <More title="Do it by hand at Meta instead" testid="wa-by-hand">
                <p>In your app at Meta, open <b>WhatsApp → Configuration</b>, paste these two, press <b>Verify and save</b>, and switch on <b>messages</b> under Webhook fields.</p>
                <CopyLine label="Callback URL" value={s.meta.address} testid="wa-address" />
                <CopyLine label="Verify token" value={s.meta.verify} testid="wa-verify" />
              </More>
            </Step>
            <Step n={4} done={cfg.enabled} title={`Switch ${d.name} on`} testid="wa-step-on">
              <label className="flex items-start gap-3 text-sm cursor-pointer"><Switch checked={cfg.enabled} disabled={!s.ready} onCheckedChange={(v) => save({ enabled: v }, v ? `${d.name} answers on WhatsApp` : `${d.name} is quiet. Messages still arrive here.`)} data-testid="wa-enabled" />
                <span><span className="font-medium text-gray-900">{d.name} answers on WhatsApp</span><span className="block text-gray-600">When it's off, messages still arrive under Chats and you answer yourself.</span></span></label>
              {!s.ai && <p className="text-sm text-gray-700">No AI key is connected yet, so {d.name} answers the common questions (bills, projects, results, tickets) and passes the rest to you. <Link to="/settings/ai?tab=providers" className="font-semibold text-[#C2410C]">Add a key</Link></p>}
            </Step>
          </ol>
          {s.last_error && <p className="mt-5 rounded-lg border border-red-100 bg-red-50 px-3 py-2 text-sm text-red-700" data-testid="wa-last-error">Last problem, {ago(s.last_error.at)}: {s.last_error.text}</p>}
        </CardContent>
      </Card>
      <Card className="border-gray-200/80 shadow-sm">
        <CardContent className="p-4 sm:p-6 space-y-5">
          <h2 className="font-semibold text-gray-900">How it works for you</h2>
          <Field label="Numbers we don't know"><ChoiceSelect value={cfg.new_people} onChange={(v) => save({ new_people: v })} options={[["answer", s.ai ? "Become a lead, and get answers about what we do" : "Become a lead, and get a greeting"], ...(s.ai ? [["greet", "Become a lead, and get only a greeting"]] : []), ["off", "Only show up under Chats"]]} testid="wa-new-people" /></Field>
          {cfg.new_people !== "off" && <>
            <Field label="Who gets these leads"><PickCombo value={cfg.lead_owner || ""} onChange={(v) => save({ lead_owner: v })} options={s.owners} none="Everyone in Sales is told" testid="wa-lead-owner" /></Field>
            <Field label="Location of these leads"><PickCombo value={cfg.lead_branch || ""} onChange={(v) => save({ lead_branch: v })} options={s.branches} none="No location (people who see every location)" testid="wa-lead-branch" /></Field>
          </>}
          <Field label={`After you answer in a chat, ${d.name} stays quiet there`}><ChoiceSelect value={String(cfg.quiet_hours)} onChange={(v) => save({ quiet_hours: Number(v) })} options={[["1", "for 1 hour"], ["4", "for 4 hours"], ["12", "for 12 hours"], ["24", "for a day"], ["0", "until I hand the chat back"]]} testid="wa-quiet" /></Field>
          <label className="flex items-start gap-3 text-sm cursor-pointer"><Switch checked={cfg.voice} onCheckedChange={(v) => save({ voice: v })} data-testid="wa-voice" />
            <span><span className="font-medium text-gray-900">Understand voice messages</span><span className="block text-gray-600">{s.hears ? "AI writes them down, then they are answered like text." : "Needs an OpenAI or Google Gemini key in Settings → AI. Until then you get to listen to them."}</span></span></label>
          <div className="rounded-xl bg-gray-50 px-3.5 py-3 text-sm text-gray-700"><b className="text-gray-900 tabular-nums">{s.sent_this_month.toLocaleString("en-IN")}</b> answers sent this month. Meta counts them for each number: in India the first 1,000 of a month are free, then about ₹0.12 each (as of December 2026). Without a payment method in your Meta account, the answers stop after the free ones.</div>
        </CardContent>
      </Card>
    </div>
  );
}
