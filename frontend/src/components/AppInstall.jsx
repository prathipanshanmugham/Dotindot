import { useEffect, useState } from "react";
import { Download, Share, SquarePlus, AlertTriangle, WifiOff, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { isIOS, isStandalone } from "@/lib/native";

const KEY = "dot_install_hidden_until";
const hiddenNow = () => { try { return Number(localStorage.getItem(KEY) || 0) > Date.now(); } catch { return false; } };
const hideFor = (days) => { try { localStorage.setItem(KEY, String(Date.now() + days * 864e5)); } catch { /* private mode */ } };

/** Can this browser install the app? Android/Chrome: a real "Install" button. iPhone Safari: Add to Home Screen steps. */
export function useInstall() {
  const [evt, setEvt] = useState(() => window.__dotInstall || null);
  const [installed, setInstalled] = useState(isStandalone());
  useEffect(() => {
    const ready = () => setEvt(window.__dotInstall || null);
    const done = () => { setInstalled(true); setEvt(null); window.__dotInstall = null; };
    window.addEventListener("dot-install-ready", ready);
    window.addEventListener("appinstalled", done);
    return () => { window.removeEventListener("dot-install-ready", ready); window.removeEventListener("appinstalled", done); };
  }, []);
  const ios = isIOS() && !installed && /Safari/.test(navigator.userAgent) && !/CriOS|FxiOS|EdgiOS/.test(navigator.userAgent);
  const prompt = async () => {
    if (!evt) return false;
    evt.prompt();
    const choice = await evt.userChoice.catch(() => null);
    window.__dotInstall = null; setEvt(null);
    return choice?.outcome === "accepted";
  };
  return { canPrompt: !!evt && !installed, ios, installed, prompt };
}

/** Phones only: a one-time nudge to put dotindot on the home screen. Hidden for a month when closed. */
export function InstallBanner() {
  const { canPrompt, ios, prompt } = useInstall();
  const [hidden, setHidden] = useState(hiddenNow());
  const [steps, setSteps] = useState(false);
  if (hidden || (!canPrompt && !ios)) return null;
  const close = () => { hideFor(30); setHidden(true); };
  return (
    <div className="md:hidden mb-4 rounded-xl border border-orange-200 bg-[#FFF7ED] p-3.5" data-testid="install-banner">
      <div className="flex items-start gap-3">
        <img src={`${process.env.PUBLIC_URL}/icon-192.png`} alt="" className="h-10 w-10 rounded-xl border border-orange-100 bg-white shrink-0" />
        <div className="min-w-0 flex-1">
          <div className="font-semibold text-gray-900 text-[15px]">Put dotindot on your home screen</div>
          <div className="text-sm text-gray-600">It opens full screen like an app, and stays signed in.</div>
        </div>
        <button type="button" onClick={close} aria-label="Not now" className="!min-h-0 h-9 w-9 -mr-1.5 -mt-1.5 flex items-center justify-center rounded-lg text-gray-400 hover:text-gray-700" data-testid="install-banner-close"><X className="h-4 w-4" /></button>
      </div>
      {steps ? (
        <ol className="mt-3 space-y-2 text-sm text-gray-700" data-testid="install-ios-steps">
          <li className="flex items-start gap-2"><span className="h-6 w-6 rounded-full bg-white border border-orange-200 text-[#C2410C] text-xs font-bold flex items-center justify-center shrink-0">1</span><span className="pt-0.5">Tap <Share className="h-4 w-4 text-blue-600 inline -mt-1" /> <b>Share</b> at the bottom of Safari</span></li>
          <li className="flex items-start gap-2"><span className="h-6 w-6 rounded-full bg-white border border-orange-200 text-[#C2410C] text-xs font-bold flex items-center justify-center shrink-0">2</span><span className="pt-0.5">Choose <SquarePlus className="h-4 w-4 inline -mt-1" /> <b>Add to Home Screen</b>, then <b>Add</b></span></li>
        </ol>
      ) : (
        <div className="mt-3 flex gap-2">
          <Button onClick={async () => { if (canPrompt) { if (await prompt()) close(); } else setSteps(true); }} className="flex-1 bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="install-banner-go">
            <Download className="h-4 w-4 mr-1.5" />{canPrompt ? "Install app" : "Show me how"}
          </Button>
          <Button variant="outline" onClick={close} className="flex-1 bg-white">Not now</Button>
        </div>
      )}
    </div>
  );
}

/** A slim bar when the phone has no connection, or when a page's information couldn't be loaded (lib/api.js says so),
    so nobody waits for a page that won't come or wonders why a save didn't go through. */
export function OfflineBar() {
  const [offline, setOffline] = useState(typeof navigator !== "undefined" && navigator.onLine === false);
  const [trouble, setTrouble] = useState("");
  useEffect(() => {
    const on = () => setOffline(false);
    const off = () => setOffline(true);
    const bad = (e) => setTrouble(String(e.detail || "Some of this page couldn't be loaded."));
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    window.addEventListener("app-trouble", bad);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); window.removeEventListener("app-trouble", bad); };
  }, []);
  useEffect(() => {                                     // App.css stops the page's loading circles
    if (offline || !trouble) return undefined;
    document.body.dataset.trouble = "1";
    return () => { delete document.body.dataset.trouble; };
  }, [offline, trouble]);
  if (!offline && !trouble) return null;
  return (
    <div role="status" data-testid={offline ? "offline-bar" : "trouble-bar"}
      className={`sticky top-[calc(4rem+env(safe-area-inset-top))] z-20 -mx-4 sm:-mx-6 lg:-mx-8 -mt-4 sm:-mt-6 lg:-mt-8 mb-4 text-sm px-4 py-2 flex items-center gap-2 ${offline ? "bg-gray-900 text-white" : "bg-amber-50 text-amber-900 border-b border-amber-200"}`}>
      {offline ? <><WifiOff className="h-4 w-4 shrink-0" />You're offline. Changes won't save until you're back online.</>
        : <><AlertTriangle className="h-4 w-4 shrink-0" /><span className="min-w-0 flex-1">{trouble}</span>
          <button type="button" onClick={() => window.location.reload()} className="shrink-0 rounded-md border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold hover:bg-amber-100">Try again</button></>}
    </div>
  );
}
