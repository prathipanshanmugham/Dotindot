// On a client's page: what AI cost for them this month, and what it was for.
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { Card, CardContent } from "@/components/ui/card";
import { Pill, useLoad } from "@/components/kit";
import { rs } from "@/pages/finance/credits/parts";

export default function ClientAiCard({ client }) {
  const { hasPerm } = useAuth();
  const [d] = useLoad(hasPerm("finance.api_credits") ? `/finance/api-credits/clients/${client.id}` : null);
  if (!d || !(d.inr || d.last_inr || d.limit)) return null;
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="client-ai-use">
      <CardContent className="p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h3 className="text-sm font-semibold text-gray-900">AI used this month</h3>
            <div className="mt-1 flex flex-wrap items-baseline gap-x-2.5 gap-y-1"><span className="text-2xl font-bold font-mono text-gray-900">{rs(d.inr)}</span>{d.last_inr > 0 && <span className="text-sm text-gray-500">{rs(d.last_inr)} last month</span>}
              {d.limit ? <Pill tone={d.limit_state === "over" ? "red" : d.limit_state === "near" ? "amber" : "gray"}>{d.limit_pct}% of {rs(d.limit)}</Pill> : null}</div></div>
          <Link to={`/finance/api-credits?client=${client.id}`} className="text-sm font-semibold text-[#C2410C] inline-flex items-center gap-1 py-1" data-testid="client-ai-more">All of it<ArrowRight className="h-3.5 w-3.5" /></Link>
        </div>
        {d.uses.length > 0 && <ul className="mt-3 divide-y divide-gray-100 border-t border-gray-100">{d.uses.slice(0, 4).map((u) => <li key={`${u.what}-${u.account}`} className="py-2 flex items-baseline gap-3 text-sm"><span className="min-w-0 text-gray-700 [overflow-wrap:anywhere]">{u.what}</span><span className="ml-auto shrink-0 font-mono text-gray-900">{rs(u.inr)}</span></li>)}</ul>}
      </CardContent>
    </Card>
  );
}
