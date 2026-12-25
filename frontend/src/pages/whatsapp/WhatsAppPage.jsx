// v4.8 WhatsApp: clients ask Dot here without signing in, new people become leads, and the team answers what Dot can't.
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useLoad, CouldntLoad, Empty, PageHead, PillTabs, Spinner } from "@/components/kit";
import { Avatar, shortWhen } from "@/pages/chat/ChatParts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AlertTriangle, MessageCircle, Search } from "lucide-react";
import ChatView from "./ChatView";
import People from "./People";
import Setup from "./Setup";
import { many, usePoll } from "./waKit";

function Row({ c, active, dot, onOpen }) {
  const from = c.last_role === "assistant" ? `${dot}: ` : c.last_role === "team" ? "You: " : "";
  return (
    <button type="button" onClick={() => onOpen(c.id)} data-testid={`wa-row-${c.id}`} className={`w-full flex items-start gap-3 px-3.5 py-3 text-left ${active ? "bg-[#FFF1E6]" : "hover:bg-gray-50"}`}>
      <Avatar person={{ id: c.id, name: c.name }} size={42} />
      <span className="min-w-0 flex-1">
        <span className="flex items-baseline gap-2"><span className="min-w-0 flex-1 truncate font-semibold text-[15px] text-gray-900">{c.name}</span><span className="shrink-0 text-xs text-gray-500">{shortWhen(c.last_at)}</span></span>
        <span className="block truncate text-xs text-gray-600">{c.client_name || (c.kind === "team" ? "One of us" : "New person")}</span>
        <span className="flex items-center gap-2"><span className={`min-w-0 flex-1 truncate text-sm ${c.unread ? "text-gray-900 font-medium" : "text-gray-600"}`} dir="auto">{from}{c.last_text}</span>
          {c.unread > 0 && <span className="shrink-0 min-w-5 rounded-full bg-[#F26B21] px-1.5 text-center text-xs font-bold leading-5 text-white">{c.unread}</span>}</span>
        {c.waiting && <span className="mt-1 inline-block rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">{c.why || "Your turn"}</span>}
      </span>
    </button>
  );
}

function Chats({ d, chat, open, close, reload, toPeople, toSetup }) {
  const [only, setOnly] = useState("all");
  const [q, setQ] = useState("");
  const [asked, setAsked] = useState("");
  useEffect(() => { const t = setTimeout(() => setAsked(q.trim()), 300); return () => clearTimeout(t); }, [q]);
  const [rows, again, , error] = useLoad("/whatsapp/chats", { only: only === "all" ? "" : only, q: asked }, [only, asked]);
  const changed = () => { again(); reload(); };
  usePoll(changed, 9000);
  const n = d.counts;
  return (
    <div className="md:grid md:grid-cols-[21rem_1fr] md:h-[calc(100dvh-15rem)] md:min-h-[30rem] md:rounded-2xl md:border md:border-gray-200 md:bg-white md:shadow-sm md:overflow-hidden" data-testid="wa-chats">
      <aside className={`${chat ? "hidden md:flex" : "flex"} flex-col min-h-0 md:border-r md:border-gray-200`}>
        <div className="space-y-2.5 pb-3 md:p-3 md:border-b md:border-gray-100">
          <PillTabs value={only} onChange={setOnly} testid="wa-only" tabs={[["all", "All", n.all], ["waiting", "Your turn", n.waiting], ["clients", "Clients", n.clients], ["new", "New", n.new], ["blocked", "Blocked"]]} />
          <div className="relative"><Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" /><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a person, client or number" className="pl-9 bg-white" data-testid="wa-search" /></div>
        </div>
        <div className="flex-1 min-h-0 md:overflow-y-auto divide-y divide-gray-100 max-md:rounded-2xl max-md:border max-md:border-gray-200 max-md:bg-white max-md:overflow-hidden" data-testid="wa-list">
          {!rows ? (error ? <CouldntLoad error={error} onRetry={again} className="h-64" /> : <Spinner className="h-40" />) : rows.map((c) => <Row key={c.id} c={c} active={c.id === chat} dot={d.name} onOpen={open} />)}
          {rows && !rows.length && (
            <Empty icon={MessageCircle} title={asked || only !== "all" ? "Nothing here" : "No chats yet"}
              sub={asked || only !== "all" ? "No chat fits this." : !d.connected ? "Connect our number first. Then every message people write to it appears here." : `Let your clients ask and tell them the number, ${d.display?.number || ""}. Their messages appear here.`}
              action={asked || only !== "all" ? null : !d.connected ? (d.can_set_up && <Button size="sm" variant="outline" onClick={toSetup}>Set it up</Button>) : d.can_let_in && <Button size="sm" variant="outline" onClick={toPeople}>Who can ask</Button>} />
          )}
        </div>
      </aside>
      <section className={`${chat ? "block" : "hidden md:flex md:items-center md:justify-center"} min-w-0 min-h-0 max-md:h-[calc(100dvh-4rem-env(safe-area-inset-top))]`}>
        {chat ? <ChatView key={chat} id={chat} d={d} onBack={close} onChanged={changed} /> : <p className="text-sm text-gray-500">Pick a chat to read it</p>}
      </section>
    </div>
  );
}

function Status({ d, toSetup }) {
  if (d.connected && d.ready && d.enabled) return null;
  const text = !d.ready ? "Our WhatsApp number isn't set up yet." : !d.connected ? "The number can send, but messages people write don't come here yet." : `${d.name} is switched off: messages arrive, and you answer them yourself.`;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900" data-testid="wa-status">
      <AlertTriangle className="h-4 w-4 shrink-0" /><span className="min-w-0 flex-1 basis-52">{text}</span>{d.can_set_up && <Button size="sm" variant="outline" onClick={toSetup} data-testid="wa-to-setup">Set it up</Button>}
    </div>
  );
}

export default function WhatsAppPage() {
  const [d, reload, , error] = useLoad("/whatsapp");
  const [sp, setSp] = useSearchParams();
  const chat = sp.get("chat") || "";
  const tabs = useMemo(() => (d ? [["chats", "Chats", d.counts.waiting || null], ["people", "Who can ask"], ["setup", "Set up"]].filter(([k]) => (k === "chats" ? d.can_read : k === "people" ? d.can_let_in : d.can_set_up)) : []), [d]);
  if (!d) return error ? <CouldntLoad error={error} onRetry={reload} /> : <Spinner />;
  const wanted = chat ? "chats" : sp.get("tab");
  const tab = tabs.some(([k]) => k === wanted) ? wanted : tabs[0]?.[0];
  const go = (k) => setSp({ tab: k }, { replace: true });
  const setUp = () => go("setup");
  return (
    <div className={`max-w-7xl ${chat ? "md:space-y-4" : "space-y-4"}`} data-testid="whatsapp-page">
      <div className={`space-y-4 ${chat ? "max-md:hidden" : ""}`}>
        <PageHead title="WhatsApp" sub={d.display?.number ? `${d.display.number} · ${many(d.counts.all, "chat")}` : `Clients ask ${d.name} about their projects and bills, without signing in.`} />
        {tabs.length > 1 && <PillTabs value={tab} onChange={go} testid="wa-tabs" tabs={tabs} />}
        {tab !== "setup" && <Status d={d} toSetup={setUp} />}
      </div>
      {tab === "chats" && <Chats d={d} chat={chat} open={(id) => setSp({ chat: id })} close={() => setSp({ tab: "chats" }, { replace: true })} reload={reload} toPeople={() => go("people")} toSetup={setUp} />}
      {tab === "people" && <People d={d} onChanged={reload} />}
      {tab === "setup" && <Setup d={d} onChanged={reload} />}
    </div>
  );
}
