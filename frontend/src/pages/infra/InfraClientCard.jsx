// A client's domains, hosting and servers on their page. Falls back to the old typed-in fields while nothing is tracked yet.
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus, Server } from "lucide-react";
import api from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Board } from "@/pages/infra/InfraOverview";
import { ItemDialog } from "@/pages/infra/InfraDialogs";

export default function InfraClientCard({ client, children }) {
  const { hasPerm } = useAuth();
  const nav = useNavigate();
  const see = hasPerm("infra"), manage = hasPerm("infra.manage");
  const [rows, setRows] = useState(null);
  const [add, setAdd] = useState(false);
  const load = useCallback(() => (see ? api.get("/infra/items", { params: { client_id: client.id } }).then((r) => setRows(r.data.items)).catch(() => setRows([])) : Promise.resolve(setRows([]))), [see, client.id]);
  useEffect(() => { load(); }, [load]);
  if (rows === null) return null;
  return (
    <>
      {rows.length > 0 ? (
        <Card className="border-gray-200/80 shadow-sm" data-testid="client-infra">
          <div className="flex items-center justify-between gap-3 px-4 pt-4 pb-2">
            <h3 className="text-sm font-semibold text-gray-900">Domains & hosting</h3>
            {manage && <Button size="sm" variant="outline" onClick={() => setAdd(true)} data-testid="client-infra-add"><Plus className="h-3.5 w-3.5 mr-1.5" />Add</Button>}
          </div>
          <Board rows={rows} price testid="client-infra-board" />
        </Card>
      ) : (
        <Card className="border-gray-200/80 shadow-sm">
          <CardContent className="p-5">
            {children}
            {manage && (
              <div className="mt-5 pt-4 border-t border-gray-100 flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-gray-600 flex items-start gap-2 flex-1 basis-60"><Server className="h-4 w-4 text-[#F26B21] shrink-0 mt-0.5" />Track their domain here and its expiry, SSL and website are watched for you.</p>
                <Button size="sm" variant="outline" onClick={() => setAdd(true)} data-testid="client-infra-add"><Plus className="h-3.5 w-3.5 mr-1.5" />Add a domain</Button>
              </div>
            )}
          </CardContent>
        </Card>
      )}
      <ItemDialog open={add} onOpenChange={setAdd} kind="domain" preset={{ client_id: client.id }} onSaved={(ids) => (ids.length === 1 ? nav(`/infra/${ids[0]}`) : load())} />
    </>
  );
}
