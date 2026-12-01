import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { AlertTriangle, ArrowLeft, ArrowRight, ArrowUpRight, Check, Clock, Lightbulb, Lock, MapPin } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import { Button } from "@/components/ui/button";
import { PhoneActionBar, Spinner } from "@/components/kit";
import { LESSONS, canTry, levelOf } from "@/pages/learn/lessons";
import useTutorial, { LoadError, Rich } from "@/pages/learn/useTutorial";

/** One lesson: why it matters, where it is, the steps with the real labels, tips, and a button into the real screen. */
export default function LessonPage() {
  const { lessonId } = useParams();
  const navigate = useNavigate();
  const { user, hasPerm, views } = useAuth();
  const { progress, error, reload, lessons, levels, mark, canOpen } = useTutorial();
  const [busy, setBusy] = useState(false);

  useEffect(() => { window.scrollTo(0, 0); }, [lessonId]);

  if (error && !progress) return <LoadError error={error} retry={reload} />;
  if (!progress) return <Spinner />;

  const lesson = LESSONS.find((l) => l.id === lessonId);
  if (!lesson) {
    return (
      <div className="max-w-md mx-auto py-16 px-4 text-center" data-testid="lesson-missing">
        <div className="text-lg font-semibold text-gray-900">There's no lesson here</div>
        <p className="text-sm text-gray-500 mt-1">The link may be old. Pick a lesson from the Tutorial page.</p>
        <Link to="/learn" className="inline-block mt-4 text-sm font-semibold text-[#F26B21]">Go to the Tutorial</Link>
      </div>
    );
  }

  // A lesson for another role (opened by link or with "other roles" on) is still readable; it just can't open the screen.
  const open = canOpen(lesson);
  const course = lessons.some((l) => l.id === lesson.id) ? lessons : LESSONS;
  const inLevel = course.filter((l) => l.level === lesson.level);
  const level = levels.find((lv) => lv.key === lesson.level && course === lessons)
    || { ...levelOf(lesson.level), check: [] };   // read from outside your course: no level check from here
  const n = inLevel.findIndex((l) => l.id === lesson.id);
  const at = course.findIndex((l) => l.id === lesson.id);
  const prev = course[at - 1];
  const next = course[at + 1];
  const done = !!progress.done[lesson.id];
  const tryIt = open && canTry(lesson, { user, hasPerm, views });
  const lastOfLevel = n === inLevel.length - 1;

  const finish = async () => {
    setBusy(true);
    const ok = done || (await mark(lesson.id, true));
    setBusy(false);
    if (!ok) return;
    const levelDone = inLevel.every((l) => l.id === lesson.id || progress.done[l.id]);
    if (lastOfLevel && levelDone && level.check?.length) {
      toast.success(`${level.name} lessons done. Ready for the check?`);
      navigate(`/learn/check/${level.key}`);
    } else if (next) {
      navigate(`/learn/${next.id}`);
    } else {
      toast.success("That's every lesson for your role.");
      navigate("/learn");
    }
  };

  const undo = async () => { setBusy(true); await mark(lesson.id, false); setBusy(false); };
  const doneLabel = lastOfLevel && level.check?.length ? "Done — take the check" : next ? "Done — next lesson" : "Done — finish";

  return (
    <article className="max-w-3xl space-y-6" data-testid="lesson-page">
      <Link to={`/learn?tab=${lesson.level}`} className="inline-flex items-center gap-1.5 text-sm font-medium text-gray-500 hover:text-gray-900" data-testid="lesson-back">
        <ArrowLeft className="h-4 w-4" /> {level.name} lessons
      </Link>

      <header>
        <div className="text-xs font-semibold text-[#C2410C] flex flex-wrap items-center gap-x-2 gap-y-1">
          <span>{level.name}</span><span className="text-orange-300">/</span>
          <span>Lesson {n + 1} of {inLevel.length}</span><span className="text-orange-300">/</span>
          <span className="inline-flex items-center gap-1"><Clock className="h-3.5 w-3.5" />{lesson.minutes} min</span>
          {done && <span className="ml-1 inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-emerald-700"><Check className="h-3 w-3" />Done</span>}
        </div>
        <h1 className="mt-2 text-2xl sm:text-3xl font-bold tracking-tight text-gray-900 [overflow-wrap:anywhere]" data-testid="lesson-title">{lesson.title}</h1>
        <p className="mt-3 text-[15px] leading-7 text-gray-600 max-w-[65ch]">{lesson.why}</p>
      </header>

      <div className="rounded-xl border border-gray-200 bg-white px-4 py-3.5 flex flex-wrap items-center gap-3" data-testid="lesson-where">
        <span className="h-9 w-9 rounded-lg bg-gray-100 text-gray-600 flex items-center justify-center shrink-0"><MapPin className="h-4 w-4" /></span>
        <div className="min-w-0 flex-1">
          <div className="text-[11px] font-semibold text-gray-400">Where it is</div>
          <div className="text-sm font-medium text-gray-800">{lesson.where}</div>
        </div>
        {!open && (
          <div className="w-full flex items-start gap-2 rounded-lg bg-gray-50 px-3 py-2 text-xs text-gray-600" data-testid="lesson-other-role">
            <Lock className="h-3.5 w-3.5 mt-0.5 shrink-0 text-gray-400" />
            This lesson is for another role, so your login can't open this screen. Read it to learn how it works, and ask an admin if your work needs it.
          </div>
        )}
        {tryIt && (
          <Button asChild variant="outline" className="border-[#F26B21]/40 text-[#C2410C] hover:bg-[#FFF7ED] hover:text-[#C2410C] w-full sm:w-auto" data-testid="lesson-try">
            <Link to={lesson.try.to}>{lesson.try.label}<ArrowUpRight className="h-4 w-4 ml-1.5" /></Link>
          </Button>
        )}
      </div>

      <section aria-labelledby="steps-h">
        <h2 id="steps-h" className="text-sm font-semibold text-gray-500 mb-3">Step by step</h2>
        <ol className="space-y-4" data-testid="lesson-steps">
          {lesson.steps.map(([title, text], i) => (
            <li key={title} className="flex gap-3.5">
              <span className="h-8 w-8 rounded-full bg-[#FFF7ED] text-[#C2410C] text-sm font-bold flex items-center justify-center shrink-0 mt-0.5" aria-hidden="true">{i + 1}</span>
              <div className="min-w-0">
                <div className="font-semibold text-gray-900">{title}</div>
                <p className="text-[15px] leading-7 text-gray-600 max-w-[65ch]"><Rich text={text} /></p>
              </div>
            </li>
          ))}
        </ol>
      </section>

      {(lesson.tips?.length > 0 || lesson.watch?.length > 0) && (
        <div className="grid gap-3 sm:grid-cols-2">
          {lesson.tips?.length > 0 && (
            <aside className="rounded-xl border border-emerald-200 bg-emerald-50/60 px-4 py-3.5" data-testid="lesson-tips">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-emerald-800"><Lightbulb className="h-4 w-4" />Tip</div>
              {lesson.tips.map((t) => <p key={t} className="mt-1.5 text-sm leading-6 text-emerald-900/90"><Rich text={t} /></p>)}
            </aside>
          )}
          {lesson.watch?.length > 0 && (
            <aside className="rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3.5" data-testid="lesson-watch">
              <div className="flex items-center gap-1.5 text-sm font-semibold text-amber-900"><AlertTriangle className="h-4 w-4" />Watch out</div>
              {lesson.watch.map((t) => <p key={t} className="mt-1.5 text-sm leading-6 text-amber-950/80"><Rich text={t} /></p>)}
            </aside>
          )}
        </div>
      )}

      <footer className="border-t border-gray-200 pt-5 space-y-4">
        <div className="hidden md:flex items-center gap-3">
          <Button onClick={finish} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="lesson-done">
            <Check className="h-4 w-4 mr-1.5" />{doneLabel}
          </Button>
          {done && <button type="button" onClick={undo} disabled={busy} className="text-sm text-gray-400 hover:text-gray-700" data-testid="lesson-undo">Mark as not done</button>}
        </div>
        <nav className="flex items-stretch gap-3" aria-label="Lessons">
          {prev ? (
            <Link to={`/learn/${prev.id}`} className="flex-1 min-w-0 rounded-xl border border-gray-200 bg-white px-4 py-3 hover:border-gray-300" data-testid="lesson-prev">
              <div className="text-[11px] text-gray-400 flex items-center gap-1"><ArrowLeft className="h-3 w-3" />Previous</div>
              <div className="text-sm font-semibold text-gray-800 truncate">{prev.title}</div>
            </Link>
          ) : <span className="flex-1" />}
          {next ? (
            <Link to={`/learn/${next.id}`} className="flex-1 min-w-0 rounded-xl border border-gray-200 bg-white px-4 py-3 text-right hover:border-gray-300" data-testid="lesson-next">
              <div className="text-[11px] text-gray-400 flex items-center justify-end gap-1">Next<ArrowRight className="h-3 w-3" /></div>
              <div className="text-sm font-semibold text-gray-800 truncate">{next.title}</div>
            </Link>
          ) : <span className="flex-1" />}
        </nav>
        {done && <div className="md:hidden text-center"><button type="button" onClick={undo} disabled={busy} className="text-xs text-gray-400">Mark as not done</button></div>}
      </footer>

      <PhoneActionBar testid="lesson-phone-bar">
        <Button onClick={finish} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="lesson-done-phone">
          <Check className="h-4 w-4 mr-1.5" />{doneLabel}
        </Button>
      </PhoneActionBar>
    </article>
  );
}
