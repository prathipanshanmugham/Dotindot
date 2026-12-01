import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { GraduationCap, X } from "lucide-react";
import api from "@/lib/api";
import { Button } from "@/components/ui/button";

const KEY = "dot_tutorial_nudge_off";
const read = () => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } };

/** Dashboard card for people who haven't really started the tutorial yet. Dismissable; never blocks the dashboard. */
export default function TutorialNudge() {
  const [show, setShow] = useState(false);
  const [done, setDone] = useState(0);

  useEffect(() => {
    if (read()) return undefined;
    let live = true;
    api.get("/tutorial/progress")
      .then(({ data }) => {
        const n = Object.keys(data?.done || {}).length;
        if (live && n < 3) { setDone(n); setShow(true); }
      })
      .catch(() => {});
    return () => { live = false; };
  }, []);

  if (!show) return null;
  const hide = () => { try { localStorage.setItem(KEY, "1"); } catch { /* private mode */ } setShow(false); };

  return (
    <div className="mb-5 max-w-7xl rounded-xl border border-orange-200 bg-[#FFF7ED] px-4 py-3.5 flex flex-wrap items-center gap-3" data-testid="tutorial-nudge">
      <span className="h-10 w-10 rounded-xl bg-white text-[#F26B21] flex items-center justify-center shrink-0 border border-orange-100"><GraduationCap className="h-5 w-5" /></span>
      <div className="min-w-0 flex-1">
        <div className="font-semibold text-gray-900">{done ? "Pick up the tutorial where you left off" : "New to dotindot? Take the tutorial"}</div>
        <div className="text-sm text-gray-600">Short lessons for your role, from your first check-in to expert. Go at your own pace.</div>
      </div>
      <div className="flex items-center gap-1 w-full sm:w-auto">
        <Button asChild size="sm" className="flex-1 sm:flex-none bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="tutorial-nudge-start">
          <Link to="/learn">{done ? "Continue" : "Start learning"}</Link>
        </Button>
        <button type="button" onClick={hide} aria-label="Hide this" data-testid="tutorial-nudge-hide"
          className="!min-h-0 h-9 w-9 flex items-center justify-center rounded-lg text-gray-400 hover:text-gray-700 hover:bg-white/70">
          <X className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
