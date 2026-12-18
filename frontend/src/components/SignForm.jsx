// v4.1 Sign a quotation: draw with a finger / mouse or type the signature, tick "I accept", sign.
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Eraser, PenLine, Type } from "lucide-react";

/** Signature box. Calls onChange(dataUrl | "") as the person draws. */
export const SignaturePad = ({ onChange, testid = "signature-pad" }) => {
  const ref = useRef(null);
  const drawing = useRef(false);
  const inked = useRef(false);
  useEffect(() => {
    const c = ref.current;
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    const w = c.clientWidth, h = c.clientHeight;
    c.width = w * dpr;
    c.height = h * dpr;
    const ctx = c.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.strokeStyle = "#111827";
  }, []);
  const pos = (e) => { const r = ref.current.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const down = (e) => {
    e.preventDefault();
    ref.current.setPointerCapture?.(e.pointerId);
    drawing.current = true;
    const ctx = ref.current.getContext("2d");
    const [x, y] = pos(e);
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + 0.1, y + 0.1);
    ctx.stroke();
  };
  const move = (e) => {
    if (!drawing.current) return;
    e.preventDefault();
    const ctx = ref.current.getContext("2d");
    const [x, y] = pos(e);
    ctx.lineTo(x, y);
    ctx.stroke();
    inked.current = true;
  };
  const up = () => {
    if (!drawing.current) return;
    drawing.current = false;
    if (inked.current) onChange(ref.current.toDataURL("image/png"));
  };
  const clear = () => {
    const c = ref.current;
    c.getContext("2d").clearRect(0, 0, c.width, c.height);
    inked.current = false;
    onChange("");
  };
  return (
    <div className="space-y-1.5">
      <div className="relative rounded-xl border-2 border-dashed border-gray-300 bg-white">
        <canvas ref={ref} className="block w-full h-40 touch-none cursor-crosshair rounded-xl" data-testid={testid} aria-label="Sign here"
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerLeave={up} onPointerCancel={up} />
        <span className="pointer-events-none absolute left-4 right-4 bottom-8 border-b border-gray-200" />
        <span className="pointer-events-none absolute left-4 bottom-2 text-[11px] text-gray-400">Sign above the line</span>
      </div>
      <button type="button" onClick={clear} className="inline-flex items-center gap-1 text-xs font-semibold text-gray-500 hover:text-gray-800 py-1"><Eraser className="h-3.5 w-3.5" /> Clear</button>
    </div>
  );
};

/** A typed name drawn as a signature image. */
const typedSignature = (name) => {
  const c = document.createElement("canvas");
  c.width = 600;
  c.height = 160;
  const ctx = c.getContext("2d");
  ctx.fillStyle = "#111827";
  ctx.font = "italic 600 56px 'Segoe Script','Brush Script MT','Apple Chancery','Snell Roundhand',cursive";
  ctx.textBaseline = "middle";
  ctx.fillText(name.slice(0, 40), 20, 85, 560);
  return c.toDataURL("image/png");
};

/** Everything needed to sign: name, (email), designation, signature, consent. onSubmit gets the request body. */
export default function SignForm({ total, askEmail = true, busy, onSubmit, defaultName = "", testid = "sign-form" }) {
  const [f, setF] = useState({ name: defaultName, email: "", designation: "", note: "" });
  const [mode, setMode] = useState("drawn");
  const [drawn, setDrawn] = useState("");
  const [agree, setAgree] = useState(false);
  const sig = mode === "typed" ? (f.name.trim().length > 1 ? "typed" : "") : drawn;
  const ready = f.name.trim().length > 1 && sig && agree;
  const submit = () => onSubmit({ ...f, method: mode, agree, signature: mode === "typed" ? typedSignature(f.name.trim()) : drawn });
  return (
    <div className="space-y-3" data-testid={testid}>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Input placeholder="Your full name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoComplete="name" autoCapitalize="words" data-testid="sign-name" />
        <Input placeholder="Designation (optional)" value={f.designation} onChange={(e) => setF({ ...f, designation: e.target.value })} autoComplete="organization-title" />
        {askEmail && <Input type="email" inputMode="email" placeholder="Email (optional)" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoCapitalize="none" autoComplete="email" className="sm:col-span-2" />}
      </div>
      <div className="flex gap-1.5">
        {[["drawn", "Draw", PenLine], ["typed", "Type", Type]].map(([k, l, Icon]) => (
          <button key={k} type="button" onClick={() => setMode(k)} data-active={mode === k} data-testid={`sign-mode-${k}`}
            className={`inline-flex items-center gap-1.5 px-3.5 h-9 rounded-full text-xs font-semibold ${mode === k ? "bg-gray-900 text-white" : "bg-gray-100 text-gray-600"}`}><Icon className="h-3.5 w-3.5" /> {l}</button>
        ))}
      </div>
      {mode === "drawn" ? <SignaturePad onChange={setDrawn} /> : (
        <div className="h-40 rounded-xl border-2 border-dashed border-gray-300 bg-white flex items-center px-5 text-4xl text-gray-900 overflow-hidden"
          style={{ fontFamily: "'Segoe Script','Brush Script MT','Apple Chancery','Snell Roundhand',cursive", fontStyle: "italic" }} data-testid="sign-typed">
          {f.name.trim() || <span className="text-base text-gray-400 not-italic font-sans">Type your name above</span>}
        </div>
      )}
      <Textarea rows={2} placeholder="Anything to add? (optional)" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      <label className="flex items-start gap-2.5 text-sm text-gray-700 cursor-pointer">
        <Checkbox checked={agree} onCheckedChange={(v) => setAgree(!!v)} className="mt-0.5" data-testid="sign-agree" />
        <span>I accept this quotation{total ? ` for ${total}` : ""}, its scope and its terms, and I'm signing it electronically.</span>
      </label>
      <Button className="w-full sm:w-auto bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold h-11" disabled={busy || !ready} onClick={submit} data-testid="sign-submit">
        <PenLine className="h-4 w-4 mr-1.5" /> {busy ? "Signing…" : "Sign and accept"}
      </Button>
    </div>
  );
}
