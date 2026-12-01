import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Award, BookOpen, Check, ChevronRight, Clock, RotateCcw, Search, Users, X } from "lucide-react";
import { useAuth } from "@/context/AuthContext";
import api, { apiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { PageHead, PillTabs, Spinner, Empty, ago } from "@/components/kit";
import { ROLE_LABELS } from "@/components/Badges";
import { GLOSSARY, LESSONS, PASS_MARK } from "@/pages/learn/lessons";
import useTutorial, { LoadError, Rich } from "@/pages/learn/useTutorial";

const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);

/** Learn dotindot — the course home: progress, the four levels as a path, the glossary and (for managers) the team. */
export default function LearnPage() {
  const { hasPerm } = useAuth();
  const { progress, error, reload, lessons, mine, levels, doneCount, next, startOver, canOpen, allRoles, setAllRoles } = useTutorial();
  const [params, setParams] = useSearchParams();
  const [resetOpen, setResetOpen] = useState(false);
  const q = params.get("q") || "";
  const canTeam = hasPerm("hr", "user_management");
  const firstOpen = (next && next.level) || levels[0]?.key || "glossary";
  const tab = params.get("tab") || firstOpen;

  const setTab = (t) => setParams((p) => { const n = new URLSearchParams(p); n.set("tab", t); n.delete("q"); return n; }, { replace: true });
  const setQ = (v) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set("q", v); else n.delete("q"); return n; }, { replace: true });

  if (error && !progress) return <LoadError error={error} retry={reload} />;
  if (!progress) return <Spinner />;

  const tabs = [
    ...levels.map((lv) => [lv.key, lv.name, `${lv.done}/${lv.lessons.length}`]),
    ["glossary", "Glossary"],
    ...(canTeam ? [["team", "Team progress"]] : []),
  ];
  const level = levels.find((lv) => lv.key === tab);

  return (
    <div className="space-y-5 max-w-5xl" data-testid="learn-page">
      <PageHead kicker="Tutorial" title="Learn dotindot"
        sub="From your first login to running a location. Short lessons, matched to what you can open." />

      <ProgressHero levels={levels} total={lessons.length} done={doneCount} next={next} />

      <div className="relative">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search lessons and terms — e.g. invoice, MRR, check in"
          className="pl-9 pr-9 bg-white h-11" data-testid="learn-search" enterKeyHint="search" />
        {q && (
          <button type="button" onClick={() => setQ("")} aria-label="Clear search"
            className="!min-h-0 absolute right-1.5 top-1/2 -translate-y-1/2 h-8 w-8 flex items-center justify-center rounded-md text-gray-400 hover:text-gray-700">
            <X className="h-4 w-4" />
          </button>
        )}
      </div>

      {LESSONS.length > mine.length && (
        <label className="flex items-start gap-3 rounded-xl border border-gray-200 bg-white px-4 py-3 cursor-pointer" data-testid="learn-all-roles">
          <Switch checked={allRoles} onCheckedChange={setAllRoles} className="mt-0.5 data-[state=checked]:bg-[#F26B21]" data-testid="learn-all-roles-switch" />
          <span className="min-w-0">
            <span className="block text-sm font-semibold text-gray-900">Include lessons for other roles</span>
            <span className="block text-xs text-gray-500">Read ahead for a role you're growing into. {LESSONS.length - mine.length} more lessons teach screens your login can't open; you can still learn how they work.</span>
          </span>
        </label>
      )}

      {q ? (
        <SearchResults q={q} lessons={lessons} progress={progress} />
      ) : (
        <>
          <PillTabs tabs={tabs} value={tab} onChange={setTab} testid="learn-tabs" />
          {level && <LevelPath level={level} progress={progress} next={next} canOpen={canOpen} />}
          {tab === "glossary" && <Glossary />}
          {tab === "team" && canTeam && <TeamProgress />}
          {!level && !["glossary", "team"].includes(tab) && <Empty icon={BookOpen} title="Nothing here" sub="Pick a level above." />}
        </>
      )}

      {doneCount > 0 && (
        <div className="pt-2 flex justify-end">
          <button type="button" onClick={() => setResetOpen(true)} className="text-xs text-gray-400 hover:text-gray-700 inline-flex items-center gap-1.5" data-testid="learn-reset">
            <RotateCcw className="h-3.5 w-3.5" /> Start over
          </button>
        </div>
      )}
      <Dialog open={resetOpen} onOpenChange={setResetOpen}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Start the tutorial over?</DialogTitle>
            <DialogDescription>This clears your finished lessons and level-check scores. Nobody else's progress changes.</DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setResetOpen(false)}>Keep my progress</Button>
            <Button className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="learn-reset-confirm"
              onClick={async () => { if (await startOver()) { setResetOpen(false); setTab(levels[0]?.key || "glossary"); } }}>
              Start over
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

/** Overall progress, one segment per level, and the next lesson to take. */
function ProgressHero({ levels, total, done, next }) {
  const passed = levels.filter((lv) => lv.result?.passed);
  const pendingCheck = levels.find((lv) => lv.check.length && lv.done === lv.lessons.length && !lv.result?.passed);
  return (
    <Card className="border-gray-200/80 shadow-sm overflow-hidden" data-testid="learn-progress">
      <CardContent className="p-0 grid md:grid-cols-[1fr_300px]">
        <div className="p-5 sm:p-6 min-w-0">
          <div className="flex items-baseline gap-2 flex-wrap">
            <span className="text-3xl font-bold tracking-tight text-gray-900 font-mono" data-testid="learn-done-count">{done}</span>
            <span className="text-sm text-gray-500">of {total} lessons done</span>
            <span className="ml-auto text-sm font-semibold text-[#F26B21]">{pct(done, total)}%</span>
          </div>
          <div className="mt-4 flex gap-1.5" aria-hidden="true">
            {levels.map((lv) => (
              <div key={lv.key} style={{ flexGrow: lv.lessons.length, flexBasis: 0, minWidth: 64 }}>
                <div className="h-2 rounded-full bg-gray-100 overflow-hidden">
                  <div className={`h-full rounded-full transition-all ${lv.done === lv.lessons.length ? "bg-emerald-500" : "bg-[#F26B21]"}`}
                    style={{ width: `${pct(lv.done, lv.lessons.length)}%` }} />
                </div>
                <div className="mt-1.5 text-[11px] text-gray-500 truncate">{lv.name} <span className="text-gray-400">{lv.done}/{lv.lessons.length}</span></div>
              </div>
            ))}
          </div>
          {passed.length > 0 && (
            <div className="mt-4 flex flex-wrap gap-1.5" data-testid="learn-badges">
              {passed.map((lv) => (
                <span key={lv.key} className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                  <Award className="h-3.5 w-3.5" /> {lv.name} passed
                </span>
              ))}
            </div>
          )}
        </div>
        <div className="border-t md:border-t-0 md:border-l border-gray-100 bg-[#FFF7ED]/60 p-5 sm:p-6 flex flex-col justify-center" data-testid="learn-next">
          {next ? (
            <>
              <div className="text-xs font-semibold text-[#C2410C]">{done ? "Up next" : "Start here"}</div>
              <div className="mt-1 font-semibold text-gray-900 leading-snug">{next.title}</div>
              <div className="mt-1 text-xs text-gray-500 flex items-center gap-1.5"><Clock className="h-3.5 w-3.5" />{next.minutes} min · {levels.find((l) => l.key === next.level)?.name}</div>
              <Button asChild className="mt-4 bg-[#F26B21] hover:bg-[#E05A10] text-white self-start" data-testid="learn-continue">
                <Link to={`/learn/${next.id}`}>{done ? "Continue" : "Start the first lesson"}<ChevronRight className="h-4 w-4 ml-1" /></Link>
              </Button>
            </>
          ) : (
            <>
              <div className="text-xs font-semibold text-emerald-700">All lessons done</div>
              <div className="mt-1 font-semibold text-gray-900 leading-snug">You've finished every lesson for your role.</div>
              {pendingCheck ? (
                <Button asChild className="mt-4 bg-[#F26B21] hover:bg-[#E05A10] text-white self-start">
                  <Link to={`/learn/check/${pendingCheck.key}`}>Take the {pendingCheck.name} check<ChevronRight className="h-4 w-4 ml-1" /></Link>
                </Button>
              ) : <p className="mt-1 text-xs text-gray-500">Keep the glossary handy, and come back when your role changes.</p>}
            </>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

/** A level's lessons as a path of numbered stops, ending with the level check. */
function LevelPath({ level, progress, next, canOpen }) {
  const allDone = level.done === level.lessons.length;
  return (
    <section className="space-y-4" data-testid={`level-${level.key}`}>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-lg font-bold text-gray-900">{level.name} <span className="font-normal text-gray-400">· {level.tagline}</span></h2>
          <p className="text-sm text-gray-500 max-w-2xl">{level.about}</p>
        </div>
        <div className="text-xs text-gray-500 whitespace-nowrap">{level.done} of {level.lessons.length} done · about {level.minutes} min</div>
      </div>

      <ol className="relative">
        {level.lessons.map((l, i) => {
          const done = !!progress.done[l.id];
          const isNext = next?.id === l.id;
          return (
            <li key={l.id} className="relative pl-14 pb-3">
              <span aria-hidden="true" className="absolute left-[19px] top-0 bottom-0 w-0.5 bg-gray-200" style={i === 0 ? { top: 20 } : undefined} />
              <span aria-hidden="true"
                className={`absolute left-0 top-2.5 h-10 w-10 rounded-full flex items-center justify-center text-sm font-bold border-2 ${done ? "bg-emerald-500 border-emerald-500 text-white" : isNext ? "bg-white border-[#F26B21] text-[#F26B21] ring-4 ring-orange-100" : "bg-white border-gray-200 text-gray-400"}`}>
                {done ? <Check className="h-5 w-5" /> : i + 1}
              </span>
              <Link to={`/learn/${l.id}`} data-testid={`lesson-link-${l.id}`}
                className={`block rounded-xl border bg-white px-4 py-3 transition-colors hover:border-[#F26B21]/50 ${isNext ? "border-[#F26B21]/40 shadow-sm" : "border-gray-200"}`}>
                <div className="flex items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <div className={`font-semibold leading-snug ${done ? "text-gray-600" : "text-gray-900"}`}>{l.title}</div>
                    <div className="text-sm text-gray-500 mt-0.5">{l.summary}</div>
                    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-gray-400">
                      <span className="inline-flex items-center gap-1"><Clock className="h-3 w-3" />{l.minutes} min</span>
                      <span className="truncate">{l.where}</span>
                      {!canOpen(l) && <span className="text-gray-500 font-semibold">Another role</span>}
                      {done && <span className="text-emerald-600 font-semibold">Done</span>}
                    </div>
                  </div>
                  <ChevronRight className="h-4 w-4 text-gray-300 mt-1 shrink-0" />
                </div>
              </Link>
            </li>
          );
        })}
        {level.check.length > 0 && (
          <li className="relative pl-14">
            <span aria-hidden="true" className="absolute left-[19px] top-0 h-5 w-0.5 bg-gray-200" />
            <span aria-hidden="true" className={`absolute left-0 top-2.5 h-10 w-10 rounded-full flex items-center justify-center border-2 ${level.result?.passed ? "bg-emerald-500 border-emerald-500 text-white" : "bg-[#FFF7ED] border-[#F26B21]/40 text-[#F26B21]"}`}>
              <Award className="h-5 w-5" />
            </span>
            <CheckCard level={level} allDone={allDone} />
          </li>
        )}
      </ol>
    </section>
  );
}

function CheckCard({ level, allDone }) {
  const r = level.result;
  return (
    <div className="rounded-xl border border-dashed border-gray-300 bg-gray-50/60 px-4 py-3.5 flex flex-wrap items-center gap-3" data-testid={`check-card-${level.key}`}>
      <div className="min-w-0 flex-1">
        <div className="font-semibold text-gray-900">{level.name} check</div>
        <div className="text-sm text-gray-500">
          {level.check.length} questions · pass with {Math.round(PASS_MARK * 100)}%.
          {r ? <> Best so far: <span className="font-semibold text-gray-700">{r.best} of {r.total}</span>{r.passed && <span className="text-emerald-600 font-semibold"> · passed</span>}</>
            : !allDone && " Best taken after the lessons, but you can try it any time."}
        </div>
      </div>
      <Button asChild size="sm" variant={r?.passed ? "outline" : "default"} className={r?.passed ? "" : "bg-[#F26B21] hover:bg-[#E05A10] text-white"} data-testid={`check-start-${level.key}`}>
        <Link to={`/learn/check/${level.key}`}>{r ? "Take it again" : "Take the check"}</Link>
      </Button>
    </div>
  );
}

const lessonText = (l) => [l.title, l.summary, l.why, l.where, ...(l.steps || []).flat(), ...(l.tips || []), ...(l.watch || [])].join(" ").toLowerCase();

function SearchResults({ q, lessons, progress }) {
  const words = q.toLowerCase().split(/\s+/).filter(Boolean);
  const hit = (txt) => words.every((w) => txt.includes(w));
  const found = lessons.filter((l) => hit(lessonText(l)));
  const terms = GLOSSARY.filter((g) => hit(`${g.term} ${g.means}`.toLowerCase()));
  if (!found.length && !terms.length)
    return <Empty icon={Search} title={`Nothing matches "${q}"`} sub="Try a shorter word, like invoice, lead or payslip." />;
  return (
    <div className="space-y-6" data-testid="learn-search-results">
      {found.length > 0 && (
        <div className="space-y-2">
          <h2 className="text-sm font-semibold text-gray-500">Lessons <span className="text-gray-400 font-normal">{found.length}</span></h2>
          {found.map((l) => (
            <Link key={l.id} to={`/learn/${l.id}`} className="flex items-center gap-3 rounded-xl border border-gray-200 bg-white px-4 py-3 hover:border-[#F26B21]/50">
              <span className={`h-7 w-7 rounded-full flex items-center justify-center shrink-0 ${progress.done[l.id] ? "bg-emerald-500 text-white" : "bg-gray-100 text-gray-500"}`}>
                {progress.done[l.id] ? <Check className="h-4 w-4" /> : <BookOpen className="h-3.5 w-3.5" />}
              </span>
              <div className="min-w-0 flex-1">
                <div className="font-semibold text-gray-900 truncate">{l.title}</div>
                <div className="text-xs text-gray-500 truncate">{l.summary}</div>
              </div>
              <ChevronRight className="h-4 w-4 text-gray-300 shrink-0" />
            </Link>
          ))}
        </div>
      )}
      {terms.length > 0 && (
        <div className="space-y-2">
          <h2 className="text-sm font-semibold text-gray-500">Glossary <span className="text-gray-400 font-normal">{terms.length}</span></h2>
          <TermList terms={terms} />
        </div>
      )}
    </div>
  );
}

function Glossary() {
  return (
    <section className="space-y-3" data-testid="learn-glossary">
      <p className="text-sm text-gray-500">The words you'll meet in dotindot, in plain English.</p>
      <TermList terms={GLOSSARY} />
    </section>
  );
}

function TermList({ terms }) {
  return (
    <dl className="grid gap-2 md:grid-cols-2">
      {terms.map((g) => (
        <div key={g.term} className="rounded-xl border border-gray-200 bg-white px-4 py-3">
          <dt className="font-semibold text-gray-900">{g.term}</dt>
          <dd className="text-sm text-gray-600 mt-0.5">
            <Rich text={g.means} />
            {g.lesson && (
              <Link to={`/learn/${g.lesson}`} className="ml-1.5 text-[#F26B21] font-semibold whitespace-nowrap hover:underline">Lesson</Link>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Managers: how far each teammate has got. */
function TeamProgress() {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [find, setFind] = useState("");
  const load = useCallback(() => { setErr(""); api.get("/tutorial/team").then((r) => setData(r.data)).catch((e) => setErr(apiError(e))); }, []);
  useEffect(() => { load(); }, [load]);
  const rows = useMemo(() => (data?.people || []).filter((p) => !find || `${p.name} ${p.location || ""} ${ROLE_LABELS[p.role] || ""}`.toLowerCase().includes(find.toLowerCase())), [data, find]);
  if (err) return <LoadError error={err} retry={load} />;
  if (!data) return <Spinner className="h-40" />;
  const started = data.people.filter((p) => p.done > 0).length;
  return (
    <section className="space-y-3" data-testid="learn-team">
      <div className="flex flex-wrap items-center gap-3 justify-between">
        <p className="text-sm text-gray-500"><span className="font-semibold text-gray-800">{started}</span> of {data.people.length} people have started. Lessons differ by role, so compare levels passed rather than counts.</p>
        <Input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a person" className="h-9 w-full sm:w-56 bg-white" />
      </div>
      {rows.length === 0 ? <Empty icon={Users} title="Nobody matches" /> : (
        <div className="rounded-xl border border-gray-200 bg-white divide-y divide-gray-100">
          {rows.map((p) => (
            <div key={p.id} className="px-4 py-3 grid gap-2 sm:grid-cols-[1fr_120px_1fr_110px] sm:items-center" data-testid={`team-row-${p.id}`}>
              <div className="min-w-0">
                <div className="font-semibold text-gray-900 truncate">{p.name}</div>
                <div className="text-xs text-gray-500 truncate">{[ROLE_LABELS[p.role] || p.role, p.location].filter(Boolean).join(" · ")}</div>
              </div>
              <div className="text-sm"><span className="font-mono font-semibold text-gray-900">{p.done}</span> <span className="text-gray-500">lessons</span></div>
              <div className="flex flex-wrap gap-1">
                {p.levels_passed.length ? p.levels_passed.map((lv) => (
                  <span key={lv} className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 capitalize"><Award className="h-3 w-3" />{lv}</span>
                )) : <span className="text-xs text-gray-400">No level passed yet</span>}
              </div>
              <div className="text-xs text-gray-400 sm:text-right">{p.last_active ? ago(p.last_active) : "Not started"}</div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
