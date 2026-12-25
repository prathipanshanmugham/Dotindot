// Our own questions of a welcome form: ready-made sets, a pasted list, and each one to change.
import { useState } from "react";
import { toast } from "sonner";
import api, { apiError } from "@/lib/api";
import { ChoiceSelect } from "@/components/Combo";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ArrowDown, ArrowUp, ChevronDown, ClipboardPaste, Languages, Plus, Trash2 } from "lucide-react";

const KINDS = [["long", "A few sentences"], ["short", "A short answer"], ["number", "A number"], ["date", "A date"], ["yesno", "Yes or no"], ["choice", "Pick one"]];
const KIND = Object.fromEntries(KINDS);
/** "3. What do you sell?" and "- What do you sell?" → "What do you sell?" */
const bare = (s) => s.replace(/^\s*(?:q?\d{1,3}\s*[.):-]|[-•*])\s*/i, "").trim();
let n = 0;
export const withKeys = (rows) => (rows || []).map((q) => ({ ...q, key: q.key || q.id || `n${++n}` }));

export default function QuestionsEditor({ value, onChange, sets, canTranslate }) {
  const [open, setOpen] = useState("");
  const [pasting, setPasting] = useState(null);
  const [busy, setBusy] = useState(false);
  const has = (s) => s.questions.every((q) => value.some((v) => v.text === q.text));
  const put = (key, change) => onChange(value.map((q) => (q.key === key ? { ...q, ...change } : q)));
  const add = (rows) => onChange([...value, ...withKeys(rows.filter((q) => !value.some((v) => v.text === q.text)))]);
  const move = (i, by) => { const out = [...value]; [out[i], out[i + by]] = [out[i + by], out[i]]; onChange(out); };
  const paste = () => { const rows = pasting.split(/\n+/).map(bare).filter((x) => x.length > 1).map((text) => ({ text, text_ta: "", type: "long", options: [] })); add(rows); setPasting(null); toast.success(`${rows.length} question${rows.length === 1 ? "" : "s"} added`); };
  const tamil = async () => {
    const need = value.filter((q) => q.text && !q.text_ta);
    setBusy(true);
    try {
      const { data } = await api.post("/welcome-forms/translate", { texts: need.map((q) => q.text) }, { timeout: 180000 });
      onChange(value.map((q) => { const i = need.indexOf(q); return i < 0 ? q : { ...q, text_ta: data.texts[i] }; }));
      toast.success("Translated. Read them before you send the form.");
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const missing = value.filter((q) => !q.text_ta).length;
  return (
    <div className="space-y-3" data-testid="questions-editor">
      <div>
        <div className="text-xs text-gray-600 mb-1.5">Ready-made, in English and Tamil:</div>
        <div className="flex flex-wrap gap-1.5">{sets.map((s) => (
          <button key={s.key} type="button" disabled={has(s)} onClick={() => add(s.questions)} data-testid={`question-set-${s.key}`} className="rounded-full border border-gray-300 bg-white px-3 h-9 !min-h-0 text-xs font-semibold text-gray-700 hover:border-[#F26B21] disabled:opacity-40 inline-flex items-center gap-1"><Plus className="h-3 w-3" />{s.name}</button>))}</div>
      </div>
      {value.length > 0 && (
        <ol className="rounded-xl border border-gray-200 divide-y divide-gray-100 bg-white">
          {value.map((q, i) => {
            const on = open === q.key;
            return (
              <li key={q.key} data-testid="question-row">
                <div className="flex items-center">
                  <button type="button" onClick={() => setOpen(on ? "" : q.key)} aria-expanded={on} className="flex-1 min-w-0 text-left flex items-center gap-2.5 pl-3 py-2.5 min-h-[48px]">
                    <span className="text-xs font-semibold text-gray-500 w-5 shrink-0 text-right">{i + 1}</span>
                    <span className="min-w-0 flex-1"><span className={`block text-sm text-gray-900 ${on ? "" : "line-clamp-2"}`}>{q.text || "New question"}</span><span className="text-[11px] text-gray-500">{KIND[q.type] || KIND.long}{q.text_ta ? " · with Tamil" : ""}</span></span>
                    <ChevronDown className={`h-4 w-4 text-gray-400 shrink-0 transition-transform ${on ? "rotate-180" : ""}`} />
                  </button>
                  <button type="button" onClick={() => onChange(value.filter((x) => x.key !== q.key))} aria-label={`Remove question ${i + 1}`} className="h-11 w-11 flex items-center justify-center text-gray-400 hover:text-red-600 shrink-0"><Trash2 className="h-4 w-4" /></button>
                </div>
                {on && (
                  <div className="px-3 pb-3 space-y-2">
                    <Textarea rows={2} value={q.text} maxLength={600} onChange={(e) => put(q.key, { text: e.target.value })} placeholder="The question" aria-label="Question" data-testid="question-text" autoFocus={!q.text} />
                    <Textarea rows={2} lang="ta" value={q.text_ta || ""} maxLength={600} onChange={(e) => put(q.key, { text_ta: e.target.value })} placeholder="In Tamil (optional)" aria-label="Question in Tamil" />
                    <div className="flex gap-2 items-center"><div className="flex-1"><ChoiceSelect value={q.type || "long"} onChange={(type) => put(q.key, { type })} options={KINDS} testid="question-type" /></div>
                      <Button type="button" variant="outline" size="icon" className="h-10 w-10" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move up"><ArrowUp className="h-4 w-4" /></Button>
                      <Button type="button" variant="outline" size="icon" className="h-10 w-10" disabled={i === value.length - 1} onClick={() => move(i, 1)} aria-label="Move down"><ArrowDown className="h-4 w-4" /></Button></div>
                    {q.type === "choice" && (
                      <div className="grid sm:grid-cols-2 gap-2">
                        <Textarea rows={3} value={(q.options || []).join("\n")} onChange={(e) => put(q.key, { options: e.target.value.split("\n") })} placeholder={"The answers,\none on each line"} aria-label="Answers to pick from, one on each line" data-testid="question-options" />
                        <Textarea rows={3} lang="ta" value={(q.options_ta || []).join("\n")} onChange={(e) => put(q.key, { options_ta: e.target.value.split("\n") })} placeholder={"The same in Tamil,\nin the same order"} aria-label="The same answers in Tamil" />
                      </div>)}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      )}
      {pasting !== null && (
        <div className="rounded-xl border border-orange-200 bg-[#FFF7ED] p-3 space-y-2">
          <Textarea rows={6} value={pasting} onChange={(e) => setPasting(e.target.value)} placeholder={"One question on each line.\nNumbers in front are taken away."} aria-label="Questions, one on each line" autoFocus data-testid="questions-paste" className="bg-white" />
          <div className="flex gap-2 justify-end"><Button type="button" variant="outline" size="sm" className="h-10" onClick={() => setPasting(null)}>Cancel</Button><Button type="button" size="sm" className="h-10 bg-[#F26B21] hover:bg-[#E05A10] text-white" disabled={!pasting.trim()} onClick={paste} data-testid="questions-paste-add">Add them</Button></div>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" className="h-10" onClick={() => { const [q] = withKeys([{ text: "", text_ta: "", type: "long", options: [] }]); onChange([...value, q]); setOpen(q.key); }} data-testid="question-add"><Plus className="h-4 w-4 mr-1" /> Add a question</Button>
        {pasting === null && <Button type="button" variant="outline" size="sm" className="h-10" onClick={() => setPasting("")} data-testid="questions-paste-open"><ClipboardPaste className="h-4 w-4 mr-1" /> Paste a list</Button>}
        {canTranslate && missing > 0 && <Button type="button" variant="outline" size="sm" className="h-10" disabled={busy} onClick={tamil}><Languages className="h-4 w-4 mr-1" /> {busy ? "Translating…" : `Translate ${missing} to Tamil`}</Button>}
      </div>
      {!canTranslate && missing > 0 && <p className="text-xs text-gray-500">A question without Tamil is shown in English, also when the client picks Tamil. With an AI key in Settings → AI, dotindot can translate them.</p>}
    </div>
  );
}
