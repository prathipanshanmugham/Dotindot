import { useCallback, useEffect, useState } from "react";
import api, { apiError } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { PasswordInput } from "@/components/PasswordInput";
import { Pill, fmtDateTime } from "@/components/kit";
import { CodeInput, QrSetup, BackupCodes } from "@/components/TwoStep";
import { isIOS, isStandalone } from "@/lib/native";
import { ShieldCheck, BellRing, CalendarDays, Copy, Users } from "lucide-react";
import { toast } from "sonner";

const Head = ({ icon: Icon, title, right }) => (
  <CardHeader className="pb-3 flex-row items-center justify-between space-y-0 gap-2">
    <CardTitle className="text-base font-semibold flex items-center gap-2"><Icon className="h-4 w-4 text-[#F26B21]" /> {title}</CardTitle>
    {right}
  </CardHeader>
);

// ───────────────────────── two-step login (your own) ─────────────────────────
export const TwoStepCard = () => {
  const [st, setSt] = useState(null);
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState(null);
  const [off, setOff] = useState(null);
  const [newCodes, setNewCodes] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get("/auth/2fa").then((r) => setSt(r.data)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  const start = async () => {
    try { setSetup((await api.post("/auth/2fa/setup")).data); setCode(""); } catch (e) { toast.error(apiError(e)); }
  };
  const enable = async (v) => {
    setBusy(true);
    try {
      const { data } = await api.post("/auth/2fa/enable", { code: v || code });
      if (data.refresh_token) localStorage.setItem("dot_refresh", data.refresh_token);
      setSetup(null); setCodes(data.backup_codes); load();
      toast.success("Two-step login is on");
    } catch (e) { toast.error(apiError(e)); setCode(""); } finally { setBusy(false); }
  };
  const makeCodes = async (v) => {
    setBusy(true);
    try { setCodes((await api.post("/auth/2fa/backup-codes", { code: v || code })).data.backup_codes); setNewCodes(false); load(); }
    catch (e) { toast.error(apiError(e)); setCode(""); } finally { setBusy(false); }
  };
  const turnOff = async () => {
    setBusy(true);
    try { await api.post("/auth/2fa/disable", { password: off.password, code: off.code }); setOff(null); load(); toast.success("Two-step login is off"); }
    catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  if (!st) return null;
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="two-step-card">
      <Head icon={ShieldCheck} title="Two-step login" right={<Pill tone={st.enabled ? "green" : st.required ? "amber" : "gray"}>{st.enabled ? "On" : st.required ? "Required" : "Off"}</Pill>} />
      <CardContent className="space-y-3">
        <p className="text-sm text-gray-600">
          {st.enabled ? `On since ${fmtDateTime(st.enabled_at)}. ${st.backup_left} backup code${st.backup_left === 1 ? "" : "s"} left. Trusted devices: ${st.trusted_devices}.`
            : "After your password, enter a 6-digit code from an authenticator app on your phone. Someone who learns your password still can't get in."}
        </p>
        <div className="flex flex-wrap gap-2">
          {!st.enabled && <Button onClick={start} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="two-step-start">Set up two-step login</Button>}
          {st.enabled && <Button variant="outline" onClick={() => { setNewCodes(true); setCode(""); }}>New backup codes</Button>}
          {st.enabled && st.trusted_devices > 0 && (
            <Button variant="outline" onClick={async () => { await api.post("/auth/2fa/forget-devices"); load(); toast.success("Every device will ask for a code next time"); }}>Forget trusted devices</Button>
          )}
          {st.enabled && !st.required && <Button variant="ghost" className="text-red-600" onClick={() => setOff({ password: "", code: "" })}>Turn off</Button>}
        </div>
      </CardContent>

      <Dialog open={!!setup} onOpenChange={(o) => !o && setSetup(null)}>
        <DialogContent className="max-w-sm" data-testid="two-step-setup-dialog">
          <DialogHeader><DialogTitle>Set up two-step login</DialogTitle>
            <DialogDescription>Scan the code with Google Authenticator, Microsoft Authenticator, Authy or 1Password, then type the 6-digit code it shows.</DialogDescription></DialogHeader>
          {setup && <QrSetup qr_svg={setup.qr_svg} secret={setup.secret} otpauth={setup.otpauth} />}
          <CodeInput value={code} onChange={setCode} onComplete={enable} autoFocus={false} />
          <DialogFooter><Button variant="outline" onClick={() => setSetup(null)}>Cancel</Button>
            <Button disabled={busy || code.length < 6} onClick={() => enable()} className="bg-[#F26B21] hover:bg-[#E05A10] text-white">Turn on</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={newCodes} onOpenChange={setNewCodes}>
        <DialogContent className="max-w-sm">
          <DialogHeader><DialogTitle>New backup codes</DialogTitle><DialogDescription>Type the code from your authenticator app. Your old backup codes stop working.</DialogDescription></DialogHeader>
          <CodeInput value={code} onChange={setCode} onComplete={makeCodes} />
          <DialogFooter><Button variant="outline" onClick={() => setNewCodes(false)}>Cancel</Button>
            <Button disabled={busy || code.length < 6} onClick={() => makeCodes()} className="bg-[#F26B21] hover:bg-[#E05A10] text-white">Make new codes</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!codes} onOpenChange={(o) => !o && setCodes(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader><DialogTitle>Your backup codes</DialogTitle><DialogDescription>Each one signs you in once if you don't have your phone.</DialogDescription></DialogHeader>
          {codes && <BackupCodes codes={codes} />}
          <DialogFooter><Button onClick={() => setCodes(null)} className="bg-[#F26B21] hover:bg-[#E05A10] text-white">I've saved them</Button></DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!off} onOpenChange={(o) => !o && setOff(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader><DialogTitle>Turn off two-step login</DialogTitle><DialogDescription>Your password and a code from your app.</DialogDescription></DialogHeader>
          {off && <div className="space-y-3">
            <PasswordInput value={off.password} onChange={(e) => setOff({ ...off, password: e.target.value })} placeholder="Your password" autoComplete="current-password" />
            <Input value={off.code} onChange={(e) => setOff({ ...off, code: e.target.value })} placeholder="6-digit code" inputMode="numeric" autoComplete="one-time-code" />
          </div>}
          <DialogFooter><Button variant="outline" onClick={() => setOff(null)}>Cancel</Button>
            <Button disabled={busy} onClick={turnOff} className="bg-red-600 hover:bg-red-700 text-white">Turn off</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </Card>
  );
};

// ───────────────────────── who must use two-step (super admin) ─────────────────────────
const ROLE_LABEL = { super_admin: "Super admins", admin: "Admin / CEOs", finance: "Finance", hr: "HR", sales: "Sales", pm: "Project managers",
                     employee: "Employees", ads_manager: "Ads managers", social_manager: "Social media managers" };

export const TwoStepPolicyCard = () => {
  const [s, setS] = useState(null);
  useEffect(() => { api.get("/security/settings").then((r) => setS(r.data)).catch(() => {}); }, []);
  if (!s) return null;
  const toggle = async (role, on) => {
    const roles = on ? [...s.require_2fa_roles, role] : s.require_2fa_roles.filter((r) => r !== role);
    try { const { data } = await api.put("/security/settings", { require_2fa_roles: roles }); setS({ ...s, ...data }); toast.success("Saved — they'll set it up at their next sign-in"); }
    catch (e) { toast.error(apiError(e)); }
  };
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="two-step-policy">
      <Head icon={Users} title="Who must use two-step login" />
      <CardContent>
        <p className="text-sm text-gray-600 mb-3">People in these roles set it up the next time they sign in. Lost phone? Reset it from User Management.</p>
        <ul className="divide-y divide-gray-100">
          {Object.keys(ROLE_LABEL).map((r) => (
            <li key={r} className="flex items-center justify-between gap-3 py-2">
              <span className="text-sm text-gray-800">{ROLE_LABEL[r]} <span className="text-xs text-gray-400">· {s.people?.[r]?.on || 0} of {s.people?.[r]?.total || 0} have it on</span></span>
              <Switch checked={s.require_2fa_roles.includes(r)} onCheckedChange={(v) => toggle(r, v)} data-testid={`require-2fa-${r}`} />
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
};

// ───────────────────────── phone alerts ─────────────────────────
const keyBytes = (b64) => {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
};
const pushSupported = () => "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export const PhoneAlertsCard = () => {
  const [me, setMe] = useState(null);
  const [here, setHere] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/push/me");
      setMe(data);
      if (pushSupported()) {
        const reg = await navigator.serviceWorker.getRegistration();
        const sub = reg && (await reg.pushManager.getSubscription());
        setHere(!!(sub && data.devices.some((d) => sub.endpoint.endsWith(d.endpoint_id))));
      }
    } catch { /* ignore */ }
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!me) return null;

  const iosNeedsInstall = isIOS() && !isStandalone();
  const turnOn = async () => {
    setBusy(true);
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") { toast.error("Alerts are blocked for this app — allow notifications in the phone's settings"); return; }
      const reg = await navigator.serviceWorker.getRegistration() || await navigator.serviceWorker.ready;
      if (!reg) { toast.error("Open the installed app (or reload) and try again"); return; }
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(me.public_key) });
      const j = sub.toJSON();
      await api.post("/push/subscriptions", { endpoint: j.endpoint, keys: j.keys, device: navigator.userAgent });
      toast.success("Phone alerts are on for this device");
      load();
    } catch (e) { toast.error(apiError(e) || "This browser didn't allow alerts"); } finally { setBusy(false); }
  };
  const turnOff = async () => {
    setBusy(true);
    try {
      const reg = await navigator.serviceWorker.getRegistration();
      const sub = reg && (await reg.pushManager.getSubscription());
      if (sub) { await api.post("/push/subscriptions/remove", { endpoint: sub.endpoint, keys: {} }); await sub.unsubscribe(); }
      load();
    } catch (e) { toast.error(apiError(e)); } finally { setBusy(false); }
  };
  const setPref = async (k, v) => {
    const prefs = { ...me.prefs, [k]: v };
    setMe({ ...me, prefs });
    try { await api.put("/push/prefs", { prefs }); } catch (e) { toast.error(apiError(e)); }
  };
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="phone-alerts-card">
      <Head icon={BellRing} title="Phone alerts" right={<Pill tone={here ? "green" : "gray"}>{here ? "On for this device" : `${me.devices.length} device${me.devices.length === 1 ? "" : "s"}`}</Pill>} />
      <CardContent className="space-y-3">
        {!pushSupported() || iosNeedsInstall ? (
          <p className="text-sm text-gray-600">{iosNeedsInstall ? "On iPhone, alerts work in the installed app: tap Share → Add to Home Screen, open dotindot from the home screen, then turn alerts on here." : "This browser can't show alerts. Use Chrome or the installed app."}</p>
        ) : (
          <div className="flex flex-wrap gap-2">
            {!here ? <Button onClick={turnOn} disabled={busy} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="alerts-on">Turn on for this device</Button>
              : <Button variant="outline" onClick={turnOff} disabled={busy}>Turn off for this device</Button>}
            {me.devices.length > 0 && <Button variant="outline" onClick={async () => { try { await api.post("/push/test"); toast.success("Sent — check your phone"); } catch (e) { toast.error(apiError(e)); } }}>Send a test</Button>}
          </div>
        )}
        <div className="divide-y divide-gray-100 border-t border-gray-100 pt-1">
          {me.kinds.map((k) => (
            <label key={k.key} className="flex items-center justify-between gap-3 py-2 cursor-pointer">
              <span className="text-sm text-gray-700">{k.label}</span>
              <Switch checked={me.prefs[k.key]} onCheckedChange={(v) => setPref(k.key, v)} data-testid={`alert-pref-${k.key}`} />
            </label>
          ))}
        </div>
      </CardContent>
    </Card>
  );
};

// ───────────────────────── calendar link ─────────────────────────
export const CalendarCard = () => {
  const [st, setSt] = useState(null);
  const [links, setLinks] = useState(null);
  const [ok, setOk] = useState(false);
  const load = useCallback(() => api.get("/calendar/feed").then((r) => setSt(r.data)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  if (!st) return null;
  const make = async () => {
    if (st.active && !ok) { setOk(true); return; }
    try { setLinks((await api.post("/calendar/feed")).data); setOk(false); load(); } catch (e) { toast.error(apiError(e)); }
  };
  const copy = (t) => { navigator.clipboard?.writeText(t); toast.success("Link copied"); };
  return (
    <Card className="border-gray-200/80 shadow-sm" data-testid="calendar-card">
      <Head icon={CalendarDays} title="Google Calendar" right={<Pill tone={st.active ? "green" : "gray"}>{st.active ? "Linked" : "Not linked"}</Pill>} />
      <CardContent className="space-y-3">
        <p className="text-sm text-gray-600">Your follow-ups, project milestones, leave, holidays{" "}and invoice due dates in Google Calendar (or Apple / Outlook). Google refreshes it every few hours.</p>
        {st.active && !links && <p className="text-xs text-gray-500">Last read by your calendar: {st.last_fetch ? fmtDateTime(st.last_fetch) : "not yet"}.</p>}
        {links ? (
          <div className="space-y-2" data-testid="calendar-links">
            <a href={links.google} target="_blank" rel="noreferrer" className="flex items-center justify-center h-11 rounded-lg bg-[#F26B21] text-white font-semibold text-sm">Add to Google Calendar</a>
            <a href={links.webcal} className="flex items-center justify-center h-11 rounded-lg border border-gray-200 text-sm font-semibold text-gray-800">Add to Apple Calendar</a>
            <div className="flex gap-2"><Input readOnly value={links.url} className="font-mono text-xs" /><Button variant="outline" size="icon" aria-label="Copy link" onClick={() => copy(links.url)}><Copy className="h-4 w-4" /></Button></div>
            <p className="text-[11px] text-gray-500">This private link is shown once. Anyone with it can see these dates — don't share it.</p>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2 items-center">
            <Button onClick={make} className="bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="calendar-make">{st.active ? (ok ? "Yes, make a new link" : "Make a new link") : "Link my calendar"}</Button>
            {ok && <span className="text-xs text-gray-500">The old link will stop working.</span>}
            {st.active && <Button variant="ghost" className="text-red-600" onClick={async () => { await api.delete("/calendar/feed"); setLinks(null); load(); }}>Unlink</Button>}
          </div>
        )}
      </CardContent>
    </Card>
  );
};

