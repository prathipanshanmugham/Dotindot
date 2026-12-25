// Who can ask Dot on WhatsApp: the contacts of every client, each with a switch.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { useLoad, CouldntLoad, Empty, PillTabs, Spinner } from "@/components/kit";
import { waHref } from "@/lib/native";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Building2, Search } from "lucide-react";
import { many } from "./waKit";

const ORANGE = "bg-[#F26B21] hover:bg-[#E05A10] text-white";

export default function People({ d, onChanged }) {
  const [rows, reload, setRows, error] = useLoad("/whatsapp/people");
  const [q, setQ] = useState("");
  const [only, setOnly] = useState("all");
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const all_ = useMemo(() => rows || [], [rows]);
  const waiting = all_.flatMap((c) => c.people.filter((p) => !p.on));
  const letIn = all_.reduce((n, c) => n + c.people.filter((p) => p.on).length + c.hidden.length, 0);
  const shown = all_.filter((c) => (only === "in" ? c.people.some((p) => p.on) || c.hidden.length : only === "out" ? c.people.some((p) => !p.on) : only === "none" ? !c.people.length && !c.hidden.length : true)
    && (!q.trim() || [c.name, ...c.people.flatMap((p) => [p.name, p.shown])].some((x) => (x || "").toLowerCase().includes(q.trim().toLowerCase()))));
  if (!rows) return error ? <CouldntLoad error={error} onRetry={reload} /> : <Spinner />;
  const invite = (name) => `Hello ${name || ""}`.trim() + `, you can now ask us about your projects and bills on WhatsApp, any time and in your own language. Just write to this number: https://wa.me/${d.number}`;
  const turn = async (c, who, on) => {
    try {
      const { data } = await api.put(`/whatsapp/people/${c.id}`, { phone: who.phone || "", user_id: who.user_id || "", on });
      setRows((x) => x.map((y) => (y.id === c.id ? data : y)));
      onChanged?.();
      const name = who.name || who.shown || "They";
      toast.success(on ? `${name} can ask about ${c.name}` : `${name} gets no more answers about ${c.name}`);
    } catch (e) { toast.error(apiError(e)); }
  };
  const everyone = async () => {
    setBusy(true);
    try { const { data } = await api.put("/whatsapp/people", { client_ids: all_.map((c) => c.id) }); toast.success(`${many(data.added, "person", "people")} can ask now`); setAll(false); await reload(); onChanged?.(); } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  if (!all_.length) return <Empty icon={Building2} title="No clients yet" sub="Add a client with a contact and a mobile number. Then you can let them ask." />;
  return (
    <Card className="border-gray-200/80 shadow-sm">
      <CardContent className="p-4 sm:p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <p className="min-w-0 flex-1 basis-64 text-sm text-gray-700 max-w-prose">Whoever is switched on can ask {d.name} about their own company: projects, bills, results and tickets. WhatsApp vouches for the number. Take a number off the client and the answers stop.</p>
          {d.can_let_in && waiting.length > 0 && <Button variant="outline" onClick={() => setAll(true)} data-testid="wa-everyone">Let all {waiting.length} in</Button>}
        </div>
        <div className="flex flex-col sm:flex-row sm:items-center gap-2.5 sm:gap-3">
          <PillTabs value={only} onChange={setOnly} testid="wa-people-only" tabs={[["all", "Every client", all_.length], ["in", "Can ask", letIn], ["out", "Not yet", waiting.length], ["none", "No number", all_.filter((c) => !c.people.length && !c.hidden.length).length]]} />
          <div className="relative sm:ml-auto sm:w-60"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a client or person" className="pl-9" data-testid="wa-people-search" /></div>
        </div>
        <div className="divide-y divide-gray-100 border-y border-gray-100" data-testid="wa-people">
          {shown.map((c) => (
            <div key={c.id} className="py-3 grid md:grid-cols-[minmax(0,15rem)_1fr] gap-x-6 gap-y-1.5" data-testid={`wa-client-${c.id}`}>
              <div className="min-w-0"><Link to={`/clients/${c.id}`} className="font-semibold text-sm text-gray-900 hover:text-[#C2410C] [overflow-wrap:anywhere]">{c.name}</Link>
                {c.off && <div className="text-xs text-amber-800">{d.name} is off for this client <Link to="/clients/assistant?tab=clients" className="font-semibold underline">Change</Link></div>}</div>
              <div className="min-w-0 space-y-1">
                {[...c.people, ...c.hidden].map((p) => (
                  <div key={p.phone || p.user_id} className="flex items-center gap-3 min-h-11">
                    <div className="min-w-0 flex-1 text-sm"><span className="font-medium text-gray-900">{p.name || p.role || "No name"}</span>{p.name && p.role && <span className="text-gray-500"> · {p.role}</span>}
                      <div className="text-xs text-gray-600">{p.shown || "WhatsApp hides their number"}</div></div>
                    {p.on && d.number && p.phone && <a href={waHref(p.phone, invite(p.name))} target="_blank" rel="noopener noreferrer" className="shrink-0 py-2 text-sm font-semibold text-[#C2410C]" data-testid={`wa-tell-${p.phone}`}>Tell them</a>}
                    <Switch checked={p.on} disabled={!d.can_let_in} onCheckedChange={(v) => turn(c, p, v)} aria-label={`${p.name || p.shown} may ask about ${c.name}`} data-testid={`wa-on-${p.phone || p.user_id}`} />
                  </div>
                ))}
                {!c.people.length && !c.hidden.length && <div className="flex items-center gap-3 min-h-11 text-sm text-gray-600"><span className="flex-1">No mobile number yet</span><Link to={`/clients/${c.id}`} className="font-semibold text-[#C2410C] py-2">Add one</Link></div>}
              </div>
            </div>
          ))}
          {!shown.length && <p className="py-8 text-center text-sm text-gray-500">Nobody here.</p>}
        </div>
      </CardContent>
      <Dialog open={all} onOpenChange={setAll}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader><DialogTitle>Let {many(waiting.length, "person", "people")} ask?</DialogTitle><DialogDescription>Every contact with a mobile number, at every client in your list. Each hears only about their own company: projects, bills, results and tickets. Leave somebody out by switching them off afterwards.</DialogDescription></DialogHeader>
          <DialogFooter><Button variant="outline" onClick={() => setAll(false)}>Cancel</Button><Button className={ORANGE} disabled={busy} onClick={everyone} data-testid="wa-everyone-yes">{busy ? "Switching on…" : "Let them all in"}</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
}
