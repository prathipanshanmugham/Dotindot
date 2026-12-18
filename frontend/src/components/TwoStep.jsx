import { InputOTP, InputOTPGroup, InputOTPSlot } from "@/components/ui/input-otp";
import { Button } from "@/components/ui/button";
import { Copy, Download, Smartphone } from "lucide-react";
import { toast } from "sonner";

/** Six boxes for the authenticator code. Phones offer the code from SMS/keychain autofill and a number keypad. */
export const CodeInput = ({ value, onChange, onComplete, testid = "two-step-code", autoFocus = true }) => (
  <InputOTP maxLength={6} value={value} onChange={onChange} onComplete={onComplete} inputMode="numeric" pattern="^[0-9]*$"
    autoComplete="one-time-code" autoFocus={autoFocus} data-testid={testid} containerClassName="justify-center">
    <InputOTPGroup>
      {[0, 1, 2, 3, 4, 5].map((i) => <InputOTPSlot key={i} index={i} className="h-12 w-11 text-lg font-semibold" />)}
    </InputOTPGroup>
  </InputOTP>
);

/** QR to scan, the key to type, and on phones a button that opens the authenticator app directly. */
export const QrSetup = ({ qr_svg, secret, otpauth }) => {
  const copy = () => { navigator.clipboard?.writeText(secret.replace(/\s/g, "")); toast.success("Key copied"); };
  return (
    <div className="space-y-3" data-testid="two-step-qr">
      <div className="mx-auto w-48 h-48 rounded-xl border border-gray-200 bg-white p-2 [&>svg]:w-full [&>svg]:h-full" dangerouslySetInnerHTML={{ __html: qr_svg }} />
      <a href={otpauth} className="md:hidden flex items-center justify-center gap-2 h-11 rounded-lg border border-gray-200 text-sm font-semibold text-gray-800">
        <Smartphone className="h-4 w-4" /> Add to the authenticator app on this phone
      </a>
      <div className="text-center">
        <div className="text-xs text-gray-500">Or type this key</div>
        <button type="button" onClick={copy} className="mt-1 inline-flex items-center gap-2 font-mono text-sm text-gray-900 bg-gray-50 border border-gray-200 rounded-lg px-3 py-2">
          {secret} <Copy className="h-3.5 w-3.5 text-gray-400" />
        </button>
      </div>
    </div>
  );
};

/** The 10 one-time backup codes, shown once. */
export const BackupCodes = ({ codes }) => {
  const text = `dotindot backup codes (each works once)\n\n${codes.join("\n")}\n`;
  const save = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    a.download = "dotindot-backup-codes.txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  return (
    <div className="space-y-3" data-testid="backup-codes">
      <p className="text-sm text-gray-600">If you lose your phone, each of these codes signs you in once. Keep them somewhere safe — they won't be shown again.</p>
      <div className="grid grid-cols-2 gap-2 font-mono text-sm">
        {codes.map((c) => <div key={c} className="rounded-lg bg-gray-50 border border-gray-200 px-3 py-2 text-center">{c}</div>)}
      </div>
      <div className="flex gap-2">
        <Button type="button" variant="outline" className="flex-1" onClick={() => { navigator.clipboard?.writeText(text); toast.success("Codes copied"); }}><Copy className="h-4 w-4 mr-1.5" /> Copy</Button>
        <Button type="button" variant="outline" className="flex-1" onClick={save}><Download className="h-4 w-4 mr-1.5" /> Save as file</Button>
      </div>
    </div>
  );
};
