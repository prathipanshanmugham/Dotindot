import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Award, Check, ChevronRight, RotateCcw, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PhoneActionBar, Spinner } from "@/components/kit";
import { LESSONS, PASS_MARK } from "@/pages/learn/lessons";
import useTutorial, { LoadError, shuffled } from "@/pages/learn/useTutorial";

/** A level check: a few questions on the level's lessons. 80% passes; the best score is kept. */
export default function CheckPage() {
  const { level: key } = useParams();
  const { progress, error, reload, levels, saveCheck } = useTutorial();
  const [answers, setAnswers] = useState({});
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [round, setRound] = useState(0);

  const level = levels.find((lv) => lv.key === key);
  const questions = useMemo(() => (level?.check || []).map((q) => ({ ...q, rows: shuffled(q) })), [level]);

  useEffect(() => { window.scrollTo(0, 0); }, [key, round, result]);

  if (error && !progress) return <LoadError error={error} retry={reload} />;
  if (!progress) return <Spinner />;
  if (!level || !questions.length) {
    return (
      <div className="max-w-md mx-auto py-16 px-4 text-center" data-testid="check-missing">
        <div className="text-lg font-semibold text-gray-900">There's no check here for your role</div>
        <p className="text-sm text-gray-500 mt-1">Pick a level on the Tutorial page.</p>
        <Link to="/learn" className="inline-block mt-4 text-sm font-semibold text-[#F26B21]">Go to the Tutorial</Link>
      </div>
    );
  }

  const total = questions.length;
  const need = Math.ceil(total * PASS_MARK);
  const answered = questions.filter((q) => answers[q.id] != null).length;
  const submitted = !!result;
  const nextLevel = levels[levels.findIndex((lv) => lv.key === key) + 1];
  const best = level.result;

  const submit = async () => {
    const score = questions.filter((q) => answers[q.id] === q.answer).length;
    setBusy(true);
    const saved = await saveCheck(key, score, total);
    setBusy(false);
    setResult(saved || { score, total, passed: score / total >= PASS_MARK, unsaved: true });
  };
  const retry = () => { setAnswers({}); setResult(null); setRound((r) => r + 1); };

  return (
    <div className="max-w-3xl space-y-6" data-testid="check-page">
      <Link to={`/learn?tab=${key}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-500 hover:text-gray-900">
        <ArrowLeft className="h-4 w-4" /> {level.name} lessons
      </Link>

      <header>
        <div className="text-xs font-semibold text-[#C2410C]">{level.name} check</div>
        <h1 className="mt-1 text-2xl sm:text-3xl font-bold tracking-tight text-gray-900">Check what you've learned</h1>
        <p className="mt-2 text-[15px] leading-7 text-gray-600">
          {total} questions. Pick one answer for each. You pass with {need} of {total}.
          {best ? ` Your best so far is ${best.best} of ${best.total}.` : " Your best score is kept."}
        </p>
      </header>

      {submitted && (
        <div className={`rounded-xl border px-4 py-4 sm:px-5 flex flex-wrap items-center gap-3 ${result.passed ? "border-emerald-200 bg-emerald-50" : "border-amber-200 bg-amber-50"}`} data-testid="check-result">
          <span className={`h-11 w-11 rounded-full flex items-center justify-center shrink-0 ${result.passed ? "bg-emerald-500 text-white" : "bg-amber-100 text-amber-800"}`}>
            {result.passed ? <Award className="h-5 w-5" /> : <RotateCcw className="h-5 w-5" />}
          </span>
          <div className="min-w-0 flex-1">
            <div className={`font-semibold ${result.passed ? "text-emerald-900" : "text-amber-900"}`} data-testid="check-score">
              {result.passed ? `Passed: ${result.score} of ${result.total}` : `${result.score} of ${result.total}. Not yet.`}
            </div>
            <div className={`text-sm ${result.passed ? "text-emerald-800" : "text-amber-900/80"}`}>
              {result.passed ? `You've passed ${level.name}.` : `You need ${need}. Read the explanations below, review those lessons, and try again.`}
              {result.unsaved && " (Your score couldn't be saved.)"}
            </div>
          </div>
          <div className="flex gap-2 w-full sm:w-auto">
            {!result.passed && <Button onClick={retry} className="flex-1 sm:flex-none bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="check-retry">Try again</Button>}
            {result.passed && nextLevel && (
              <Button asChild className="flex-1 sm:flex-none bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="check-next-level">
                <Link to={`/learn?tab=${nextLevel.key}`}>Start {nextLevel.name}<ChevronRight className="h-4 w-4 ml-1" /></Link>
              </Button>
            )}
            {result.passed && !nextLevel && <Button asChild variant="outline" className="flex-1 sm:flex-none"><Link to="/learn">Back to the Tutorial</Link></Button>}
          </div>
        </div>
      )}

      <ol className="space-y-4" key={round}>
        {questions.map((q, i) => {
          const chosen = answers[q.id];
          const right = chosen === q.answer;
          const lesson = LESSONS.find((l) => l.id === q.lesson);
          return (
            <li key={q.id} className="rounded-xl border border-gray-200 bg-white p-4 sm:p-5" data-testid={`question-${q.id}`}>
              <div className="text-[11px] font-semibold text-gray-400">Question {i + 1} of {total}</div>
              <div id={`q-${q.id}`} className="mt-1 font-semibold text-gray-900 leading-snug">{q.q}</div>
              <div role="radiogroup" aria-labelledby={`q-${q.id}`} className="mt-3 grid gap-2">
                {q.rows.map((o) => {
                  const picked = chosen === o.i;
                  const isAnswer = o.i === q.answer;
                  const tone = submitted
                    ? isAnswer ? "border-emerald-300 bg-emerald-50 text-emerald-900"
                      : picked ? "border-red-200 bg-red-50 text-red-800" : "border-gray-200 text-gray-500"
                    : picked ? "border-[#F26B21] bg-[#FFF7ED] text-gray-900 ring-1 ring-[#F26B21]" : "border-gray-200 text-gray-700 hover:border-gray-300 hover:bg-gray-50";
                  return (
                    <button key={o.i} type="button" role="radio" aria-checked={picked} disabled={submitted}
                      onClick={() => setAnswers((a) => ({ ...a, [q.id]: o.i }))} data-testid={`option-${q.id}-${o.i}`}
                      className={`text-left rounded-lg border px-3.5 py-2.5 text-sm transition-colors flex items-center gap-2.5 disabled:cursor-default ${tone}`}>
                      <span className={`h-4 w-4 rounded-full border-2 shrink-0 flex items-center justify-center ${picked ? (submitted && !isAnswer ? "border-red-400" : "border-[#F26B21]") : "border-gray-300"} ${submitted && isAnswer ? "!border-emerald-500 bg-emerald-500" : ""}`}>
                        {submitted && isAnswer ? <Check className="h-3 w-3 text-white" /> : submitted && picked ? <X className="h-3 w-3 text-red-500" /> : picked ? <span className="h-1.5 w-1.5 rounded-full bg-[#F26B21]" /> : null}
                      </span>
                      <span className="min-w-0">{o.text}</span>
                    </button>
                  );
                })}
              </div>
              {submitted && (
                <p className={`mt-3 text-sm leading-6 ${right ? "text-emerald-800" : "text-gray-700"}`}>
                  <span className="font-semibold">{right ? "Right. " : "Not quite. "}</span>{q.why}
                  {!right && lesson && <> <Link to={`/learn/${lesson.id}`} className="font-semibold text-[#F26B21] hover:underline whitespace-nowrap">Review: {lesson.title}</Link></>}
                </p>
              )}
            </li>
          );
        })}
      </ol>

      {!submitted && (
        <div className="hidden md:flex items-center gap-3">
          <Button onClick={submit} disabled={busy || answered < total} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="check-submit">Check my answers</Button>
          <span className="text-sm text-gray-500">{answered} of {total} answered</span>
        </div>
      )}
      {!submitted && (
        <PhoneActionBar testid="check-phone-bar">
          <Button onClick={submit} disabled={busy || answered < total} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="check-submit-phone">
            {answered < total ? `${answered} of ${total} answered` : "Check my answers"}
          </Button>
        </PhoneActionBar>
      )}
    </div>
  );
}
