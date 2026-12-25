// v4.8 Sales → Ad leads: people who fill in a form on Facebook or Instagram land in Sales, or in a client's leads, by themselves.
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import SalesLayout from "@/components/SalesLayout";
import { useLoad, ago, CouldntLoad, Empty, Field, fmtDateTime, Pill, Spinner, Trouble } from "@/components/kit";
import { ChoiceSelect, PickCombo } from "@/components/Combo";
import { LocationSelect } from "@/components/BranchFilter";
import { PasswordInput } from "@/components/PasswordInput";
import { MetaAppForm, More, ORANGE, Step, TakeOver } from "@/components/meta/MetaApp";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { AlertTriangle, CheckCircle2, ChevronRight, Loader2, Megaphone, RefreshCw } from "lucide-react";

const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

function KeyForm({ d, onSaved }) {
  const [open, setOpen] = useState(!d.key.saved);
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const save = async (e) => {
    e.preventDefault();
    setBusy(true); setProblem("");
    try { const { data } = await api.put("/ad-leads/key", { token }); setToken(""); setOpen(false); toast.success(data.found ? `The key works: ${many(data.found, "page")} found` : "The key works, but it reaches no page yet"); onSaved(data); } catch (err) { setProblem(apiError(err)); } finally { setBusy(false); }
  };
  if (!open) return <div className="flex flex-wrap items-center gap-x-3 text-sm text-gray-700"><span>Saved ({d.key.hint}){d.key.until ? `, works until ${fmtDateTime(d.key.until)}` : ", doesn't expire"}</span><button type="button" onClick={() => setOpen(true)} className="font-semibold text-[#C2410C] py-1" data-testid="al-key-change">Change</button></div>;
  return (
    <form onSubmit={save} className="space-y-3">
      <p className="text-sm text-gray-600">In <a className="font-semibold text-[#C2410C]" href="https://business.facebook.com/settings/system-users" target="_blank" rel="noopener noreferrer">Meta Business Settings → System users</a>: pick a system user, give it the pages, and press <b>Generate new token</b>. Tick these permissions:</p>
      <div className="flex flex-wrap gap-1.5">{d.needs.map((n) => <code key={n} className="rounded-md bg-gray-100 px-2 py-1 text-[13px] text-gray-800">{n}</code>)}</div>
      <Field label="Access token"><PasswordInput value={token} onChange={(e) => setToken(e.target.value)} autoComplete="off" data-testid="al-token" /></Field>
      <Trouble testid="al-key-problem">{problem}</Trouble>
      <Button type="submit" disabled={busy || !token.trim()} className={ORANGE} data-testid="al-key-save">{busy && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />}{busy ? "Asking Meta…" : "Check and save"}</Button>
    </form>
  );
}

/** Where a page's leads go. p: the page (from the list, or one that is on already). */
function PageDialog({ p, d, onClose, onSaved }) {
  const [clients, setClients] = useState([]);
  const [people, setPeople] = useState([]);
  const was = d.pages.find((x) => x.page_id === p.page_id);
  const [f, setF] = useState({ client_id: was?.client_id || "", owner_id: was?.owner_id || "", branch_id: was?.branch_id || "", tell_email: was?.tell_email || "", days: "7" });
  const [theirs, setTheirs] = useState(!!was?.client_id);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [taken, setTaken] = useState("");
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  useEffect(() => {
    api.get("/clients").then((r) => setClients(Array.isArray(r.data) ? r.data : r.data.items || [])).catch(() => {});
    api.get("/users/team").then((r) => setPeople(r.data)).catch(() => {});
  }, []);
  const pick = (id) => {
    const c = clients.find((x) => x.id === id);
    setF((x) => ({ ...x, client_id: id, tell_email: x.tell_email || c?.contacts?.find((y) => y.email)?.email || "" }));
  };
  const save = async (replace) => {
    setBusy(true); setProblem(""); setTaken("");
    try {
      const { data } = await api.put(`/ad-leads/pages/${p.page_id}`, { on: true, client_id: theirs ? f.client_id : null, owner_id: theirs ? null : f.owner_id || null, branch_id: theirs ? null : f.branch_id || null, tell_email: theirs ? f.tell_email : "", days: was?.on ? 0 : Number(f.days), replace: !!replace });
      toast.success(was?.on ? "Saved" : data.found ? `${p.name} is on. ${many(data.found, "lead")} came in already.` : `${p.name} is on. New leads come in by themselves.`);
      onSaved(data);
    } catch (e) { if (e.response?.status === 409) setTaken(apiError(e)); else setProblem(apiError(e)); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-md" data-testid="al-page-dialog">
        <DialogHeader><DialogTitle>{p.name}</DialogTitle><DialogDescription>Where do the leads of this page go?</DialogDescription></DialogHeader>
        <div className="space-y-4">
          <div className="grid gap-2" role="radiogroup" aria-label="Where the leads go">
            {[[false, "Into our own sales", "New enquiries for us"], [true, "To a client", "Leads we bring in for them"]].map(([v, title, sub]) => (
              <button key={title} type="button" role="radio" aria-checked={theirs === v} onClick={() => setTheirs(v)} data-testid={`al-to-${v ? "client" : "sales"}`} className={`rounded-xl border px-3.5 py-2.5 text-left ${theirs === v ? "border-[#F26B21] bg-[#FFF7ED]" : "border-gray-200 bg-white"}`}>
                <span className="block text-sm font-semibold text-gray-900">{title}</span><span className="block text-sm text-gray-600">{sub}</span></button>))}
          </div>
          {theirs ? <>
            <Field label="Client"><PickCombo value={f.client_id} onChange={pick} options={clients} testid="al-client" /></Field>
            <Field label="Email each lead to the client (optional)" hint={d.email_ready ? "They get the name, number and answers at once." : "Works once email is set up in Settings → Messages & payments."}><Input type="email" inputMode="email" autoCapitalize="none" value={f.tell_email} onChange={(e) => set("tell_email", e.target.value)} placeholder="owner@client.in" data-testid="al-email" /></Field>
          </> : <>
            <Field label="Who gets them"><PickCombo value={f.owner_id} onChange={(v) => set("owner_id", v)} options={people} none="Everyone in Sales is told" testid="al-owner" /></Field>
            <Field label="Location"><LocationSelect value={f.branch_id || null} onChange={(v) => set("branch_id", v || "")} none="No location" testid="al-branch" /></Field>
          </>}
          {!was?.on && <Field label="Leads that are at Meta already"><ChoiceSelect value={f.days} onChange={(v) => set("days", v)} options={[["0", "Only new ones from now on"], ["7", "Also those of the last 7 days"], ["30", "Also those of the last 30 days"], ["90", "All of them (Meta keeps 90 days)"]]} testid="al-days" /></Field>}
          {taken && <TakeOver text={taken} busy={busy} onYes={() => save(true)} onNo={() => setTaken("")} />}
          <Trouble testid="al-page-problem">{problem}</Trouble>
        </div>
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button className={ORANGE} disabled={busy || (theirs && !f.client_id) || !!taken} onClick={() => save(false)} data-testid="al-page-save">{busy && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" />}{was?.on ? "Save" : "Switch on"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Pages({ d, setD }) {
  const [found, setFound] = useState(null);
  const [problem, setProblem] = useState("");
  const [dlg, setDlg] = useState(null);
  const [busy, setBusy] = useState("");
  useEffect(() => { if (d.can_set_up && d.key?.saved) api.get("/ad-leads/pages").then((r) => { setFound(r.data); setProblem(""); }).catch((e) => setProblem(apiError(e))); }, [d.can_set_up, d.key?.saved, d.key?.saved_at]);
  const rows = [...d.pages, ...(found || []).filter((f) => !d.pages.some((p) => p.page_id === f.page_id))].sort((a, b) => !!b.on - !!a.on || a.name.localeCompare(b.name));
  const off = async (p) => { setBusy(p.page_id); try { setD((await api.put(`/ad-leads/pages/${p.page_id}`, { on: false })).data); toast.success(`${p.name} is off. The leads that came in stay.`); } catch (e) { toast.error(apiError(e)); } finally { setBusy(""); } };
  const look = async (p) => { setBusy(p.page_id); try { const { data } = await api.post(`/ad-leads/pages/${p.page_id}/look`); setD(data); toast.success(data.found ? `${many(data.found, "lead")} found` : "Nothing new at Meta"); } catch (e) { toast.error(apiError(e)); } finally { setBusy(""); } };
  return (
    <div className="space-y-3">
      <Trouble testid="al-pages-problem">{problem}</Trouble>
      {d.can_set_up && d.key?.saved && !found && !problem && <Spinner className="h-16" />}
      {!rows.length && found && <p className="text-sm text-gray-700">This key reaches no page. In Meta Business Settings, give the system user your pages (Assign assets → Pages), then change the key here.</p>}
      <div className="divide-y divide-gray-100" data-testid="al-pages">
        {rows.map((p) => (
          <div key={p.page_id} className="py-3 first:pt-0" data-testid={`al-page-${p.page_id}`}>
            <div className="flex items-start gap-3">
              <div className="min-w-0 flex-1">
                <div className="font-semibold text-gray-900 [overflow-wrap:anywhere]">{p.name}</div>
                {p.elsewhere ? <div className="text-sm text-gray-600">On, for another location</div> : p.on ? (
                  <div className="text-sm text-gray-700">Leads go to {p.client_id ? <b className="font-semibold">{p.client_name}</b> : <><b className="font-semibold">our own sales</b>{p.owner_name ? `, to ${p.owner_name}` : ""}</>}{p.tell_email ? `, and by email to ${p.tell_email}` : ""}.</div>
                ) : <div className="text-sm text-gray-600">Off</div>}
                {p.on && !p.elsewhere && <div className="text-sm text-gray-600">{many(p.this_month, "lead")} this month{p.last_lead_at ? ` · last one ${ago(p.last_lead_at)}` : ""}{p.forms?.length ? ` · ${p.forms.length === 1 ? `form “${p.forms[0]}”` : `${p.forms.length} forms`}` : ""}</div>}
                {p.on && p.tested_at && !p.count && <div className="mt-0.5 flex items-center gap-1 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> The test lead arrived {ago(p.tested_at)}</div>}
                {p.on && p.last_error && <div className="mt-1 flex gap-1.5 text-sm text-red-700" role="alert"><AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" /><span>{p.last_error.text}</span></div>}
                {d.can_set_up && p.on && !p.elsewhere && <div className="mt-1 flex flex-wrap gap-x-4 text-sm font-semibold text-[#C2410C]"><button type="button" className="py-1.5" onClick={() => setDlg(p)} data-testid={`al-edit-${p.page_id}`}>Change</button><button type="button" className="py-1.5 inline-flex items-center gap-1.5 disabled:opacity-60" disabled={busy === p.page_id} onClick={() => look(p)} data-testid={`al-look-${p.page_id}`}><RefreshCw className={`h-3.5 w-3.5 ${busy === p.page_id ? "animate-spin" : ""}`} /> Look for leads now</button></div>}
              </div>
              {d.can_set_up && !p.elsewhere && <Switch checked={!!p.on} disabled={busy === p.page_id} onCheckedChange={(v) => (v ? setDlg(p) : off(p))} aria-label={`Leads of ${p.name}`} data-testid={`al-on-${p.page_id}`} />}
            </div>
          </div>
        ))}
      </div>
      {dlg && <PageDialog p={dlg} d={d} onClose={() => setDlg(null)} onSaved={(x) => { setDlg(null); setD(x); }} />}
    </div>
  );
}

const STATE = { failed: ["red", "Not in yet"], test: ["blue", "Test"], new: ["gray", "Coming in"] };

function Arrivals({ d, setD }) {
  const again = async (r) => { try { setD((await api.post(`/ad-leads/${r.id}/again`)).data); toast.success("It's in now"); } catch (e) { toast.error(apiError(e)); } };
  return (
    <Card className="border-gray-200/80 shadow-sm">
      <CardContent className="p-4 sm:p-6">
        <h2 className="font-semibold text-gray-900">What came in</h2>
        {!d.recent.length ? <Empty icon={Megaphone} title="No leads yet" sub="As soon as somebody fills in a form on one of these pages, it shows up here." className="!py-8" /> : (
          <div className="mt-2 divide-y divide-gray-100" data-testid="al-recent">
            {d.recent.map((r) => {
              const inner = (<>
                <span className="min-w-0 flex-1"><span className="flex items-center gap-2"><span className="truncate font-semibold text-sm text-gray-900">{r.name || "A lead"}</span>{STATE[r.state] && <Pill tone={STATE[r.state][0]}>{STATE[r.state][1]}</Pill>}{r.state === "done" && !r.is_new && <Pill tone="gray">Known already</Pill>}</span>
                  <span className="block truncate text-sm text-gray-600">{r.client_name || r.page}{r.ad ? ` · ${r.ad}` : r.form ? ` · ${r.form}` : ""}{r.platform ? ` · ${r.platform}` : ""}</span>
                  {r.error && <span className="block text-sm text-red-700">{r.error}</span>}</span>
                <span className="shrink-0 text-xs text-gray-500">{ago(r.at)}</span>{r.link && <ChevronRight className="h-4 w-4 shrink-0 text-gray-400" />}</>);
              return r.link ? <Link key={r.id} to={r.link} className="flex items-center gap-3 py-2.5 hover:bg-gray-50">{inner}</Link>
                : <div key={r.id} className="flex items-center gap-3 py-2.5">{inner}{r.state === "failed" && d.can_set_up && <Button size="sm" variant="outline" onClick={() => again(r)}>Try again</Button>}</div>;
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function AdLeadsPage() {
  const [d, reload, setD, error] = useLoad("/ad-leads");
  const appOk = d?.meta?.app_id && d?.meta?.secret_set, on = (d?.pages || []).filter((p) => p.on);
  return (
    <SalesLayout title="Ad leads" subtitle="Whoever fills in a form on Facebook or Instagram is in Sales within seconds, and you're told at once.">
      {!d ? (error ? <CouldntLoad error={error} onRetry={reload} /> : <Spinner />) : (
        <div className="grid lg:grid-cols-[1.25fr_1fr] gap-4 lg:gap-6 items-start" data-testid="ad-leads-page">
          <Card className="border-gray-200/80 shadow-sm">
            <CardContent className="p-4 sm:p-6">
              {d.can_set_up ? (
                <ol className="space-y-6">
                  <Step n={1} done={appOk} title="Our app at Meta" testid="al-step-app"><MetaAppForm meta={d.meta} onSaved={(meta) => setD({ ...d, meta })} /></Step>
                  <Step n={2} done={d.key.saved} title="A key for our pages" testid="al-step-key">{appOk || d.key.saved ? <KeyForm d={d} onSaved={setD} /> : <p className="text-sm text-gray-600">After step 1.</p>}</Step>
                  <Step n={3} done={on.length > 0} title="Pick the pages" testid="al-step-pages">{d.key.saved || d.pages.length ? <Pages d={d} setD={setD} /> : <p className="text-sm text-gray-600">After step 2.</p>}</Step>
                </ol>
              ) : on.length ? <Pages d={d} setD={setD} /> : <Empty icon={Megaphone} title="Not set up yet" sub="Somebody with Messages & payments access connects the Facebook pages here." />}
              {d.can_set_up && on.length > 0 && (
                <div className="mt-5 space-y-3">
                  <More title="Try it with a test lead" testid="al-test"><p>Open Meta's <a className="font-semibold text-[#C2410C]" href="https://developers.facebook.com/tools/lead-ads-testing" target="_blank" rel="noopener noreferrer">testing tool</a>, pick the page and a form, and press <b>Create lead</b>. It shows up under “What came in” as a test, and no lead is made in Sales.</p></More>
                  <More title="Say hello on WhatsApp right away" testid="al-hello"><p>{d.hello ? "On: every new lead of ours gets your WhatsApp template within seconds. What they answer lands under WhatsApp." : "Every new lead of ours can get a WhatsApp within seconds. It needs a template Meta approved, with 2 values: their name and our company. Put its name in Settings → Messages & payments → WhatsApp."}</p>{!d.hello && <Link to="/settings/messaging" className="font-semibold text-[#C2410C]">Messages & payments</Link>}</More>
                </div>
              )}
            </CardContent>
          </Card>
          <Arrivals d={d} setD={setD} />
        </div>
      )}
    </SalesLayout>
  );
}
