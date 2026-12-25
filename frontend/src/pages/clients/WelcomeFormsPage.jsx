// Clients → Welcome forms: which are out, how far each client is, and sending a new one.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { CouldntLoad, Empty, PageHead, PillTabs, Spinner, useLoad } from "@/components/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { ArrowLeft, ChevronRight, ClipboardList, Plus } from "lucide-react";
import SendWelcomeDialog from "@/components/welcome/SendWelcomeDialog";
import { WelcomePill, howFar } from "@/components/welcome/welcomeKit";

export default function WelcomeFormsPage() {
  const { user } = useAuth();
  const [d, load, , error] = useLoad("/welcome-forms");
  const [tab, setTab] = useState("open");
  const [sending, setSending] = useState(false);
  const canSend = ["super_admin", "admin", "pm", "sales"].includes(user.role);
  const rows = useMemo(() => (d?.forms || []).filter((f) => (tab === "open" ? ["sent", "opened", "started"].includes(f.status) : tab === "done" ? f.status === "done" : true)), [d, tab]);
  if (!d) return error ? <CouldntLoad error={error} onRetry={load} /> : <Spinner />;
  const count = (k) => d.forms.filter((f) => f.status === k).length;
  return (
    <div className="space-y-5 max-w-4xl" data-testid="welcome-forms-page">
      <Link to="/clients" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-[#F26B21]"><ArrowLeft className="h-4 w-4" /> Clients</Link>
      <PageHead title="Welcome forms" sub="A new client fills in contact, GST and login details from one link, in English or Tamil."
        actions={canSend && <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" onClick={() => setSending(true)} data-testid="welcome-new"><Plus className="h-4 w-4 mr-1.5" /> Send a form</Button>} />
      <PillTabs value={tab} onChange={setTab} tabs={[["open", `Waiting ${d.waiting}`], ["done", `Sent back ${count("done")}`], ["all", `All ${d.forms.length}`]]} testid="welcome-tabs" />
      <Card className="border-gray-200/80 shadow-sm">
        <CardContent className="p-0">
          {rows.length === 0 ? <Empty icon={ClipboardList} title={tab === "open" ? "No form is waiting" : "Nothing here yet"} sub="Send one to a new client. You get an alert when it comes back." action={canSend && <Button variant="outline" onClick={() => setSending(true)}>Send a form</Button>} /> : (
            <ul className="divide-y divide-gray-100">{rows.map((f) => (
              <li key={f.id}><Link to={`/clients/welcome/${f.id}`} className="flex items-center gap-3 px-4 sm:px-5 py-3.5 hover:bg-gray-50" data-testid={`welcome-row-${f.id}`}>
                <span className="min-w-0 flex-1"><span className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="text-sm font-semibold text-gray-900 [overflow-wrap:anywhere]">{f.client_name}</span><WelcomePill f={f} /></span>
                  <span className="block text-xs text-gray-500 mt-0.5">{howFar(f)}{f.name !== "Welcome form" ? `. ${f.name}` : ""}</span></span>
                <ChevronRight className="h-4 w-4 text-gray-400 shrink-0" /></Link></li>))}</ul>
          )}
        </CardContent>
      </Card>
      <SendWelcomeDialog open={sending} onClose={() => setSending(false)} onSaved={load} />
    </div>
  );
}
