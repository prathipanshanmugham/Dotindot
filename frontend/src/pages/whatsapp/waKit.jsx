// Small parts of the WhatsApp screens.
import { useEffect, useRef, useState } from "react";
import api, { fileError } from "@/lib/api";
import { download } from "@/components/kit";
import { AlertCircle, Check, CheckCheck, Download, FileText, Image as ImageIcon, Loader2, Play } from "lucide-react";

export const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;
export const digitsOf = (p) => (p || "").replace(/\D/g, "");

/** Ask again every few seconds, only while the page is looked at. */
export function usePoll(fn, ms, on = true) {
  const last = useRef(fn);
  last.current = fn;
  useEffect(() => {
    if (!on) return undefined;
    const go = () => { if (!document.hidden) last.current(); };
    const t = setInterval(go, ms);
    document.addEventListener("visibilitychange", go);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", go); };
  }, [ms, on]);
}

/** One tick: sent, two: arrived, two blue ones: read. */
export const Ticks = ({ status }) => {
  if (status === "failed") return <AlertCircle className="h-3.5 w-3.5 text-red-600" aria-label="Not sent" />;
  if (status === "sent") return <Check className="h-3.5 w-3.5 text-gray-400" aria-label="Sent" />;
  if (status === "delivered") return <CheckCheck className="h-3.5 w-3.5 text-gray-400" aria-label="Arrived" />;
  if (status === "read") return <CheckCheck className="h-3.5 w-3.5 text-sky-500" aria-label="Read" />;
  return null;
};

const kb = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((n || 0) / 1024))} KB`);

/** A photo, a voice message or a document. It needs the sign-in, so it is fetched like everything else and not by its address. */
export function FileView({ m }) {
  const f = m.file, picture = ["image", "sticker"].includes(f.kind), sound = f.kind === "audio", film = f.kind === "video";
  const [src, setSrc] = useState("");
  const [state, setState] = useState("");
  const load = async () => {
    setState("busy");
    try {
      const r = await api.get(`/whatsapp/files/${m.id}`, { responseType: "blob" });
      setSrc(URL.createObjectURL(r.data)); setState("");
    } catch (e) { setState(await fileError(e)); }
  };
  useEffect(() => { if (picture && f.there) load(); }, [m.id, f.there]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);
  if (!f.there) return <div className="flex items-center gap-2 text-sm text-gray-600"><FileText className="h-4 w-4 shrink-0" />{f.problem || "The file is still on its way"}</div>;
  if (state && state !== "busy") return <div className="text-sm text-red-700">{state}</div>;
  if (picture) return src
    ? <a href={src} target="_blank" rel="noopener noreferrer"><img src={src} alt={m.text || "Photo they sent"} className={`rounded-xl ${f.kind === "sticker" ? "max-h-28" : "max-h-72"} max-w-full object-contain bg-gray-100`} data-testid="wa-photo" /></a>
    : <div className="h-32 w-48 rounded-xl bg-gray-100 flex items-center justify-center text-gray-400"><ImageIcon className="h-5 w-5" /></div>;
  if (sound || film) {
    if (src) return sound ? <audio controls autoPlay src={src} className="max-w-full h-11" data-testid="wa-sound" /> : <video controls autoPlay src={src} className="max-h-72 max-w-full rounded-xl" />;
    return <button type="button" onClick={load} className="inline-flex items-center gap-2 rounded-full border border-gray-200 bg-white px-3.5 py-2 text-sm font-semibold text-gray-800" data-testid="wa-play">
      {state === "busy" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4 text-[#F26B21]" />}{sound ? "Voice message" : "Video"} <span className="font-normal text-gray-500">{kb(f.size)}</span></button>;
  }
  return <button type="button" onClick={() => download(`/whatsapp/files/${m.id}`, f.name || `file.${f.ext}`)} className="flex items-center gap-2.5 text-left text-sm" data-testid="wa-document">
    <span className="h-9 w-9 shrink-0 rounded-lg bg-white border border-gray-200 flex items-center justify-center"><Download className="h-4 w-4 text-[#F26B21]" /></span>
    <span className="min-w-0"><span className="block font-semibold text-gray-900 [overflow-wrap:anywhere]">{f.name || "Document"}</span><span className="block text-xs text-gray-500">{kb(f.size)}</span></span></button>;
}
