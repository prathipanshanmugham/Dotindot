import { useState } from "react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import { useAuth } from "@/context/AuthContext";
import { apiError } from "@/lib/api";
import { DotindotMark, DotindotWordmark } from "@/components/DotindotLogo";
import { PasswordInput } from "@/components/PasswordInput";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { CodeInput, QrSetup, BackupCodes } from "@/components/TwoStep";
import { ShieldCheck } from "lucide-react";
import { toast } from "sonner";

export default function LoginPage() {
  const { login, loginSecondStep } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  // sent here from a page that needs signing in (e.g. approving an AI connection) → go back there afterwards
  const from = location.state?.from;
  const back = from && typeof from.pathname === "string" && from.pathname.startsWith("/") && !from.pathname.startsWith("//") && from.pathname !== "/login"
    ? `${from.pathname}${from.search || ""}` : "/dashboard";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // v4.1 two-step login: verify (code) · setup (scan + code) · codes (backup codes after setup)
  const [step, setStep] = useState(null);
  const [code, setCode] = useState("");
  const [useBackup, setUseBackup] = useState(false);
  const [trust, setTrust] = useState(true);
  const [codes, setCodes] = useState(null);
  const [who, setWho] = useState(null);

  const doLogin = async (em, pw) => {
    setBusy(true);
    setError("");
    try {
      const res = await login(em, pw);
      if (res?.twoFactor) {
        setStep(res.twoFactor);
        setCode("");
        setUseBackup(false);
        return;
      }
      toast.success(`Welcome back, ${res.name.split(" ")[0]}!`);
      navigate(back, { replace: true });
    } catch (e) {
      setError(apiError(e));
    } finally {
      setBusy(false);
    }
  };

  const sendCode = async (value) => {
    const c = (value ?? code).trim();
    if (!c || busy) return;
    setBusy(true);
    setError("");
    try {
      const r = await loginSecondStep({ challenge: step.challenge, code: c, trust, email });
      if (r.backupCodes) { setCodes(r.backupCodes); setWho(r.user); return; }
      if (r.backupLeft != null && r.backupLeft < 4) toast.warning(`${r.backupLeft} backup codes left — make new ones in Settings`);
      toast.success(`Welcome back, ${r.user.name.split(" ")[0]}!`);
      navigate(back, { replace: true });
    } catch (e) {
      setError(apiError(e));
      setCode("");
      if (e.response?.status === 401) { setStep(null); setPassword(""); }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex bg-white">
      {/* Brand panel */}
      <div className="hidden lg:flex w-[45%] flex-col justify-between p-12 bg-gradient-to-br from-[#FE7A18] to-[#FFAD42] relative overflow-hidden">
        <div className="absolute -right-20 -bottom-24 opacity-[0.13] pointer-events-none" aria-hidden="true"><DotindotMark size={460} light title="" /></div>
        <div className="relative" data-testid="login-brand">
          <DotindotWordmark height={38} light />
        </div>
        <div className="relative">
          <h1 className="text-4xl sm:text-5xl font-extrabold text-white leading-tight tracking-tight">
            One platform.<br />Every operation.
          </h1>
          <p className="mt-4 text-white/85 text-base md:text-lg max-w-md">
            Internal Operations & Growth Platform for Dotindot Creative — clients, projects, finance and growth, unified.
          </p>
        </div>
        <div className="text-white/60 text-xs relative">v2 · Ops, Growth & Granular Access</div>
      </div>

      {/* Form panel */}
      <div className="flex-1 flex items-center justify-center p-8">
        <div className="w-full max-w-sm">
          <div className="lg:hidden mb-8">
            <DotindotWordmark height={32} />
          </div>
          {codes ? (
            <div className="space-y-5" data-testid="two-step-done">
              <div>
                <h2 className="text-xl sm:text-2xl font-bold text-gray-900 tracking-tight flex items-center gap-2"><ShieldCheck className="h-6 w-6 text-emerald-600" /> Two-step login is on</h2>
                <p className="text-sm text-gray-500 mt-1">From now on you'll enter a code from your authenticator app when you sign in on a new device.</p>
              </div>
              <BackupCodes codes={codes} />
              <Button className="w-full bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold" data-testid="two-step-continue"
                onClick={() => { toast.success(`Welcome, ${who?.name?.split(" ")[0] || ""}!`); navigate(back, { replace: true }); }}>
                I've saved them — continue
              </Button>
            </div>
          ) : step ? (
            <form onSubmit={(e) => { e.preventDefault(); sendCode(); }} className="space-y-5" data-testid={`two-step-${step.two_factor}`}>
              <div>
                <h2 className="text-xl sm:text-2xl font-bold text-gray-900 tracking-tight">{step.two_factor === "setup" ? "Set up two-step login" : "Enter your code"}</h2>
                <p className="text-sm text-gray-500 mt-1">
                  {step.two_factor === "setup"
                    ? "Your role signs in with a password and a code from an authenticator app (Google Authenticator, Microsoft Authenticator, Authy or 1Password)."
                    : useBackup ? "Type one of your backup codes (like abcd-1234)." : "Open your authenticator app and type the 6-digit code for dotindot."}
                </p>
              </div>
              {step.two_factor === "setup" && (
                <ol className="space-y-3 text-sm text-gray-700">
                  <li><b>1.</b> Install an authenticator app on your phone if you don't have one.</li>
                  <li><b>2.</b> Scan this code with it (or add it with the key):<QrSetup qr_svg={step.qr_svg} secret={step.secret} otpauth={step.otpauth} /></li>
                  <li><b>3.</b> Type the 6-digit code it shows:</li>
                </ol>
              )}
              {useBackup ? (
                <Input value={code} onChange={(e) => setCode(e.target.value)} placeholder="abcd-1234" autoCapitalize="none" autoCorrect="off" spellCheck={false}
                  autoComplete="one-time-code" className="text-center font-mono text-lg h-12" autoFocus data-testid="backup-code-input" />
              ) : (
                <CodeInput value={code} onChange={setCode} onComplete={(v) => sendCode(v)} />
              )}
              <label className="flex items-center gap-2 text-sm text-gray-600 cursor-pointer">
                <Checkbox checked={trust} onCheckedChange={(v) => setTrust(!!v)} data-testid="trust-device" /> Don't ask again on this device for 30 days
              </label>
              {error && <p className="text-sm text-red-600 bg-red-50 border border-red-100 rounded-lg px-3 py-2" data-testid="login-error">{error}</p>}
              <Button type="submit" disabled={busy || code.length < 6} className="w-full bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold" data-testid="two-step-submit">
                {busy ? "Checking..." : step.two_factor === "setup" ? "Turn on and sign in" : "Sign in"}
              </Button>
              <div className="flex justify-between text-sm">
                <button type="button" className="text-gray-500 hover:text-gray-800 py-2" onClick={() => { setStep(null); setError(""); }}>Back</button>
                {step.two_factor === "verify" && (
                  <button type="button" className="font-semibold text-[#F26B21] py-2" onClick={() => { setUseBackup(!useBackup); setCode(""); }} data-testid="use-backup">
                    {useBackup ? "Use the app code" : "Use a backup code"}
                  </button>
                )}
              </div>
            </form>
          ) : (<>
          <h2 className="text-xl sm:text-2xl font-bold text-gray-900 tracking-tight">Sign in to your workspace</h2>
          <p className="text-sm text-gray-500 mt-1 mb-8">Use your dotindot team credentials.</p>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              doLogin(email, password);
            }}
            className="space-y-4"
          >
            <div className="space-y-1.5">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                data-testid="login-email-input"
                type="email"
                autoComplete="username"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                inputMode="email"
                enterKeyHint="next"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@dotindot.in"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="password">Password</Label>
              <PasswordInput
                id="password"
                data-testid="login-password-input"
                autoComplete="current-password"
                enterKeyHint="go"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••"
                required
              />
            </div>
            {error && (
              <p className="text-sm text-red-600 bg-red-50 border border-red-100 rounded-lg px-3 py-2" data-testid="login-error">
                {error}
              </p>
            )}
            <Button
              type="submit"
              data-testid="login-submit-button"
              disabled={busy}
              className="w-full bg-[#F26B21] hover:bg-[#E05A10] text-white font-semibold"
            >
              {busy ? "Signing in..." : "Sign in"}
            </Button>
          </form>
          <p className="text-sm text-gray-500 mt-6 text-center">
            Client of dotindot? <Link to="/portal/login" className="font-semibold text-[#F26B21] hover:underline" data-testid="portal-login-link">Sign in to your portal</Link>
          </p>
          </>)}
        </div>
      </div>
    </div>
  );
}
