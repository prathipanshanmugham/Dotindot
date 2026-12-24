// v4.1 "Today's summary" on the CEO dashboard — the same numbers the 9:00 phone alert and email carry.
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import api from "@/lib/api";
import { inr, fmtDate } from "@/components/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Sunrise, ChevronDown, Wallet, AlertTriangle, UserPlus, PhoneCall, Users, Plane, CheckSquare, FolderClock, PenLine } from "lucide-react";

const Item = ({ icon: Icon, label, value, sub, to, tone = "text-gray-900" }) => {
  const body = (
    <div className="flex items-start gap-3 rounded-xl border border-gray-100 bg-white p-3 h-full">
      <Icon className="h-4 w-4 text-[#F26B21] mt-0.5 shrink-0" />
      <div className="min-w-0"><div className={`text-base font-bold font-mono ${tone}`}>{value}</div><div className="text-xs text-gray-500">{label}{sub ? <span className="text-gray-400"> · {sub}</span> : null}</div></div>
    </div>
  );
  return to ? <Link to={to} className="block hover:opacity-90">{body}</Link> : body;
};

export default function MorningSummary({ branch }) {
  const [s, setS] = useState(null);
  const asked = useSearchParams()[0].get("summary") === "1";      // from the morning alert
  const [open, setOpen] = useState(asked);
  const ref = useRef(null);
  useEffect(() => { api.get("/ceo/daily-summary", { params: branch && branch !== "all" ? { branch } : {}, latest: true }).then((r) => setS(r.data)).catch(() => setS(null)); }, [branch]);
  useEffect(() => { if (asked) setOpen(true); }, [asked]);
  const ready = !!s;
  useEffect(() => { if (asked && ready) ref.current?.scrollIntoView({ block: "start" }); }, [asked, ready]);
  if (!s) return null;
  const m = s.money, sa = s.sales, p = s.people, w = s.waiting || {};
  const waiting = Object.entries(w).filter(([, v]) => v).map(([k, v]) => `${v} ${k}`).join(", ");
  return (
    <Card ref={ref} className="scroll-mt-20 border-orange-200 bg-gradient-to-br from-[#FFF7ED] to-white shadow-sm" data-testid="morning-summary">
      <CardContent className="p-4 space-y-3">
        <button type="button" onClick={() => setOpen(!open)} className="w-full flex items-start justify-between gap-3 text-left" data-testid="morning-summary-toggle">
          <div className="min-w-0">
            <div className="text-sm font-bold text-gray-900 flex items-center gap-2"><Sunrise className="h-4 w-4 text-[#F26B21]" /> Today's summary · {fmtDate(s.date)}</div>
            <div className="text-xs text-gray-600 mt-0.5">{s.headline}</div>
          </div>
          <ChevronDown className={`h-4 w-4 text-gray-400 shrink-0 mt-0.5 transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
        {open && (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-2" data-testid="morning-summary-items">
            <Item icon={Wallet} label="Came in yesterday" value={inr(m.came_in)} sub={`${m.payments} payment${m.payments === 1 ? "" : "s"}`} to="/finance/billing" tone="text-emerald-700" />
            <Item icon={AlertTriangle} label="Overdue" value={inr(m.overdue)} sub={`${m.overdue_invoices} invoice${m.overdue_invoices === 1 ? "" : "s"} · owed ${inr(m.owed)}`} to="/finance/billing?status=overdue" tone={m.overdue ? "text-red-600" : "text-gray-900"} />
            <Item icon={UserPlus} label="New leads yesterday" value={sa.new_leads} sub={sa.new_lead_names.slice(0, 2).join(", ")} to="/sales" />
            <Item icon={PhoneCall} label="Follow-ups due" value={sa.followups_today + sa.followups_overdue} sub={`${sa.followups_overdue} overdue`} to="/sales?tab=followups" />
            <Item icon={Users} label="Present yesterday" value={`${p.present_yesterday}/${p.team}`} sub={`${p.late_yesterday} late · ${p.absent_yesterday} absent`} to="/daily" />
            <Item icon={Plane} label="On leave today" value={p.on_leave_today.length} sub={p.on_leave_today.slice(0, 3).join(", ")} to="/leave?tab=all" />
            <Item icon={CheckSquare} label="Waiting for you" value={Object.values(w).reduce((a, b) => a + (b || 0), 0)} sub={waiting || "nothing"} to="/leave?tab=approve" />
            <Item icon={FolderClock} label="Projects past end date" value={s.projects.late} sub={s.projects.late_names.slice(0, 2).join(", ")} to="/projects" tone={s.projects.late ? "text-amber-700" : "text-gray-900"} />
            {m.signed_quotes.length > 0 && <div className="col-span-2 lg:col-span-4"><Item icon={PenLine} label="Quotations signed yesterday" value={m.signed_quotes.length} sub={m.signed_quotes.map((q) => `${q.number} ${q.client}`).join(" · ")} to="/finance/billing?type=quotation" tone="text-emerald-700" /></div>}
          </div>
        )}
        {open && <p className="text-[11px] text-gray-500">For {s.for}. This also comes to your phone at 9:00 when phone alerts are on (Settings).</p>}
      </CardContent>
    </Card>
  );
}
