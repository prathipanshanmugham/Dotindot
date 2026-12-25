// What the client sees and answers: a stage that is ready, or extra work with a price. On the private link and in the client login.
import { useState } from "react";
import { Link } from "react-router-dom";
import { apiError } from "@/lib/api";
import { rupees } from "@/lib/revenue";
import { dayIn, speak } from "@/components/public/PublicPage";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { CheckCircle2, ExternalLink, MessageSquareText } from "lucide-react";

export const WORDS = {
  en: {
    stage: "Ready for your approval", extra: "Extra work", project: "Project", get: "What you get", see: "Open and see it", message: "Message from us", price: "Price", gst: "+ GST", free: "No extra cost",
    bill_stage: "When you approve, we send the bill for {amount}.", bill_yes: "The bill follows right after your yes.", bill_approval: "The bill follows when the work is finished and you approve it.",
    days: "The project ends {n} days later.", day1: "The project ends 1 day later.", name: "Your name", approve: "Approve", changes: "Ask for changes", yes: "Yes, go ahead", no: "No, thanks",
    what: "What should change?", why: "Anything to add? (optional)", send: "Send", back: "Back", sending: "Sending…", need_name: "Please type your name", need_what: "Please tell us what should change",
    thanks_approved: "Thank you! We have your approval.", thanks_changes: "Thank you. We make the changes and ask you again.", thanks_yes: "Thank you! We start with it.", thanks_no: "Thank you for telling us. We leave it out.",
    by: "Answered by {name} on {date}", pay: "See and pay the bill", closed: "We aren't asking about this at the moment.",
  },
  ta: {
    stage: "உங்கள் ஒப்புதலுக்குத் தயார்", extra: "கூடுதல் வேலை", project: "ப்ராஜெக்ட்", get: "உங்களுக்குக் கிடைப்பது", see: "திறந்து பாருங்கள்", message: "எங்கள் செய்தி", price: "விலை", gst: "+ GST", free: "கூடுதல் கட்டணம் இல்லை",
    bill_stage: "நீங்கள் ஒப்புதல் கொடுத்ததும் {amount} பில்லை அனுப்புவோம்.", bill_yes: "நீங்கள் சம்மதம் சொன்னதும் பில் வரும்.", bill_approval: "வேலை முடிந்து நீங்கள் ஒப்புதல் கொடுத்த பிறகு பில் வரும்.",
    days: "ப்ராஜெக்ட் {n} நாட்கள் தாமதமாக முடியும்.", day1: "ப்ராஜெக்ட் ஒரு நாள் தாமதமாக முடியும்.", name: "உங்கள் பெயர்", approve: "ஒப்புதல் கொடுக்கிறேன்", changes: "மாற்றம் வேண்டும்", yes: "சரி, தொடங்குங்கள்", no: "வேண்டாம், நன்றி",
    what: "எதை மாற்ற வேண்டும்?", why: "வேறு ஏதாவது சொல்ல வேண்டுமா? (விருப்பம் இருந்தால்)", send: "அனுப்பு", back: "பின்செல்", sending: "அனுப்புகிறது…", need_name: "உங்கள் பெயரை எழுதுங்கள்", need_what: "எதை மாற்ற வேண்டும் என்று எழுதுங்கள்",
    thanks_approved: "நன்றி! உங்கள் ஒப்புதல் கிடைத்தது.", thanks_changes: "நன்றி. மாற்றங்களைச் செய்து மீண்டும் கேட்போம்.", thanks_yes: "நன்றி! வேலையைத் தொடங்குகிறோம்.", thanks_no: "சொன்னதற்கு நன்றி. இதைச் செய்ய மாட்டோம்.",
    by: "{name}, {date} அன்று பதில் கொடுத்தார்", pay: "பில்லைப் பார்த்துப் பணம் செலுத்த", closed: "இதைப் பற்றி இப்போது எதுவும் கேட்கவில்லை.",
  },
};

/** item: what the server says about it (public_stage / public_extra). onAnswer(body) sends the answer and resolves with the new state. */
export default function ApprovalBox({ item, lang = "en", gst = false, askName = true, defaultName = "", onAnswer }) {
  const t = speak(WORDS, lang);
  const [mode, setMode] = useState("");          // "" | "changes" | "no"
  const [name, setName] = useState(defaultName);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const extra = item.kind === "extra", cost = item.amount > 0 ? `${rupees(item.amount)}${gst ? ` ${t("gst")}` : ""}` : "";
  const answer = async (a) => {
    if (askName && name.trim().length < 2) return setProblem(t("need_name"));
    if (a === "changes" && !comment.trim()) return setProblem(t("need_what"));
    setBusy(true); setProblem("");
    try { await onAnswer({ answer: a, name: name.trim(), comment: comment.trim() }); setMode(""); } catch (e) { setProblem(apiError(e)); } finally { setBusy(false); }
    return undefined;
  };
  const done = { approved: extra ? "thanks_yes" : "thanks_approved", changes: "thanks_changes", declined: "thanks_no" }[item.status];
  return (
    <div className="space-y-4" data-testid="approval-box">
      <div>
        <div className="text-sm font-semibold text-[#C2410C]">{t(extra ? "extra" : "stage")}</div>
        <h1 className="text-2xl font-bold text-gray-900 leading-snug [overflow-wrap:anywhere]" data-testid="approval-title">{item.title}</h1>
        <p className="text-sm text-gray-600 mt-0.5">{t("project")}: {item.project}</p>
      </div>
      {item.message && item.status === "asked" && <div className="rounded-xl bg-gray-50 border border-gray-200 p-3.5"><div className="text-xs font-semibold text-gray-500 flex items-center gap-1.5 mb-1"><MessageSquareText className="h-3.5 w-3.5" />{t("message")}</div><p className="text-sm text-gray-800 whitespace-pre-wrap [overflow-wrap:anywhere]">{item.message}</p></div>}
      {item.details && <div><div className="text-xs font-semibold text-gray-500 mb-1">{t("get")}</div><p className="text-sm text-gray-800 whitespace-pre-wrap [overflow-wrap:anywhere]">{item.details}</p></div>}
      {item.link && <Button asChild variant="outline" className="w-full sm:w-auto h-11"><a href={item.link} target="_blank" rel="noopener noreferrer" data-testid="approval-see"><ExternalLink className="h-4 w-4 mr-2 text-[#F26B21]" /> {t("see")}</a></Button>}
      {(extra || item.amount > 0) && item.status === "asked" && (
        <div className="rounded-xl border border-orange-200 bg-[#FFF7ED] p-3.5 text-sm text-gray-800">
          {extra ? <><div className="flex items-baseline justify-between gap-3"><span>{t("price")}</span><span className="text-xl font-bold font-mono text-gray-900" data-testid="approval-price">{cost || t("free")}</span></div>
            {item.amount > 0 && <p className="text-xs text-gray-600 mt-1">{t(item.bill_when === "yes" ? "bill_yes" : "bill_approval")}</p>}
            {item.days > 0 && <p className="text-xs text-gray-600 mt-1">{item.days === 1 ? t("day1") : t("days", { n: item.days })}</p>}</> : t("bill_stage", { amount: cost })}
        </div>
      )}

      {item.status === "asked" ? (
        <div className="space-y-3">
          {askName && <div className="space-y-1.5"><Label htmlFor="approval-name">{t("name")}</Label><Input id="approval-name" value={name} maxLength={80} autoComplete="name" onChange={(e) => { setName(e.target.value); setProblem(""); }} className="h-11" data-testid="approval-name" /></div>}
          {mode && <div className="space-y-1.5"><Label htmlFor="approval-comment">{t(mode === "changes" ? "what" : "why")}</Label><Textarea id="approval-comment" rows={4} maxLength={1500} autoFocus value={comment} onChange={(e) => { setComment(e.target.value); setProblem(""); }} data-testid="approval-comment" /></div>}
          {problem && <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-lg px-3 py-2" role="alert" data-testid="approval-problem">{problem}</p>}
          <div className="flex flex-col sm:flex-row gap-2">
            {mode ? <>
              <Button className="h-12 bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold sm:flex-1 text-base" disabled={busy} onClick={() => answer(mode)} data-testid="approval-send">{busy ? t("sending") : t("send")}</Button>
              <Button variant="outline" className="h-12 sm:flex-1" disabled={busy} onClick={() => { setMode(""); setProblem(""); }}>{t("back")}</Button>
            </> : <>
              <Button className="h-12 bg-emerald-600 hover:bg-emerald-700 text-white font-semibold sm:flex-1 text-base" disabled={busy} onClick={() => answer("yes")} data-testid="approval-yes"><CheckCircle2 className="h-5 w-5 mr-2" /> {busy ? t("sending") : t(extra ? "yes" : "approve")}</Button>
              <Button variant="outline" className="h-12 sm:flex-1" disabled={busy} onClick={() => setMode(extra ? "no" : "changes")} data-testid="approval-no">{t(extra ? "no" : "changes")}</Button>
            </>}
          </div>
        </div>
      ) : (
        <div className={`rounded-xl border p-4 text-sm space-y-2 ${item.status === "approved" ? "bg-emerald-50 border-emerald-200 text-emerald-900" : "bg-gray-50 border-gray-200 text-gray-800"}`} role="status" data-testid="approval-done">
          <p className="font-semibold">{done ? t(done) : t("closed")}</p>
          {done && item.name && <p className="text-xs">{t("by", { name: item.name, date: dayIn(lang, item.answered_at) })}</p>}
          {item.comment && <p className="text-xs whitespace-pre-wrap [overflow-wrap:anywhere]">“{item.comment}”</p>}
          {item.bill && <Button asChild className="bg-[#F26B21] hover:bg-[#E05A10] text-white h-11"><Link to={item.bill.path} data-testid="approval-bill">{t("pay")}</Link></Button>}
        </div>
      )}
    </div>
  );
}
