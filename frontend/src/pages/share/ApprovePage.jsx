// /approve/<token>: the client answers without signing in (backend: routes_stages.py).
import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import axios from "axios";
import { apiError } from "@/lib/api";
import { API_ROOT } from "@/lib/base";
import { CouldntLoad, Spinner } from "@/components/kit";
import PublicPage, { usePublicLang } from "@/components/public/PublicPage";
import ApprovalBox from "@/components/stages/ApprovalBox";

const GONE = { en: "This link isn't valid any more. Ask us for a new one.", ta: "இந்த லிங்க் இனி வேலை செய்யாது. புதிய லிங்கை எங்களிடம் கேளுங்கள்." };

export default function ApprovePage() {
  const { token } = useParams();
  const [lang, setLang] = usePublicLang();
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const load = useCallback(() => { setErr(null); return axios.get(`${API_ROOT}/share/approval/${token}`).then((r) => setD(r.data)).catch((e) => setErr({ gone: e.response?.status === 404, text: apiError(e) })); }, [token]);
  useEffect(() => { load(); }, [load]);
  if (err && !d) return err.gone ? <PublicPage lang={lang} onLang={setLang} testid="approve-gone"><div className="rounded-2xl bg-white border border-gray-200 p-8 text-center text-gray-700">{GONE[lang]}</div></PublicPage>
    : <CouldntLoad error={err.text} onRetry={load} className="min-h-screen" />;
  if (!d) return <Spinner className="min-h-screen" />;
  return (
    <PublicPage lang={lang} onLang={setLang} company={d.company} testid="approve-page">
      <div className="rounded-2xl bg-white border border-gray-200 shadow-sm p-5 sm:p-7">
        <ApprovalBox item={d} lang={lang} gst={d.gst} onAnswer={async (body) => { const r = await axios.post(`${API_ROOT}/share/approval/${token}`, body); setD(r.data); }} />
      </div>
    </PublicPage>
  );
}
