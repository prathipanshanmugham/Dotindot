// v4.1 Leave — approvers (HR, Admin / CEOs, Location CEOs, leave.approve) decide requests and see balances.
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { PageHead, PillTabs, Empty, Spinner, thisMonth } from "@/components/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { CalendarCheck } from "lucide-react";
import { RequestRow, TeamBalances, LeaveTypesEditor, MyLeave } from "./LeaveKit";

export default function LeavePage() {
  const { user, hasPerm } = useAuth();
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") || "approve";
  const [month, setMonth] = useState(thisMonth());
  const [data, setData] = useState(null);
  const canSettings = hasPerm("hr.manage") || ["super_admin", "admin"].includes(user?.role);
  const approver = ["super_admin", "admin"].includes(user?.role) || !!user?.ceo_of?.length || hasPerm("leave.approve");
  const load = useCallback(() => {
    if (!["approve", "all"].includes(tab)) return;
    setData(null);
    api.get("/leave/requests", { params: tab === "all" ? { view: "all", month } : { view: "approve" }, latest: true }).then((r) => setData(r.data)).catch(() => setData({ requests: [], waiting: 0 }));
  }, [tab, month]);
  useEffect(() => { if (approver) load(); }, [load, approver]);
  const setTab = (t) => setSp({ tab: t });
  const tabs = [["approve", "Waiting for you", data && tab === "approve" ? data.waiting : null], ["all", "All leave"], ["balances", "Balances"], ["mine", "My leave"]];
  if (canSettings) tabs.push(["types", "Leave types"]);
  if (!approver) return (
    <div className="space-y-5 max-w-5xl" data-testid="leave-page">
      <PageHead kicker="People" title="My leave" sub="Ask for days off and see what's left this year." />
      <MyLeave />
    </div>
  );
  return (
    <div className="space-y-5 max-w-5xl" data-testid="leave-page">
      <PageHead kicker="People" title="Leave" sub="Approve or decline leave. Approved days show in attendance; leave without pay flows into payroll." />
      <PillTabs tabs={tabs} value={tab} onChange={setTab} testid="leave-tab" />
      {tab === "all" && <div className="flex items-center gap-2"><Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} className="w-44" data-testid="leave-month" /></div>}
      {["approve", "all"].includes(tab) && (!data ? <Spinner /> : data.requests.length === 0 ? (
        <Empty icon={CalendarCheck} title={tab === "approve" ? "Nothing waiting" : "No leave this month"} sub={tab === "approve" ? "New requests appear here and in your notifications." : "Pick another month."} />
      ) : (
        <Card className="border-gray-200/80 shadow-sm overflow-hidden"><CardContent className="p-0 divide-y divide-gray-100">
          {data.requests.map((r) => <RequestRow key={r.id} r={r} onDone={load} />)}
        </CardContent></Card>
      ))}
      {tab === "balances" && <TeamBalances />}
      {tab === "mine" && <MyLeave />}
      {tab === "types" && canSettings && <LeaveTypesEditor />}
    </div>
  );
}
