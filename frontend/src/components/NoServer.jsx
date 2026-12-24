import { useState } from "react";
import { RefreshCw, WifiOff } from "lucide-react";
import { Button } from "@/components/ui/button";

/** The app was opened, but the server couldn't be reached to say who this is. They're still signed in; AuthContext keeps trying. */
export function NoServer({ message, onRetry }) {
  const [busy, setBusy] = useState(false);
  const again = async () => {
    setBusy(true);
    await onRetry();
    setBusy(false);
  };
  return (
    <div className="min-h-screen flex items-center justify-center bg-[#F9FAFB] p-6" role="status" data-testid="no-server">
      <div className="max-w-sm text-center">
        <div className="mx-auto mb-4 h-12 w-12 rounded-full bg-orange-50 text-[#F26B21] flex items-center justify-center"><WifiOff className="h-6 w-6" /></div>
        <h1 className="text-lg font-bold text-gray-900">This page can't load right now</h1>
        <p className="mt-2 text-sm text-gray-600">{message}</p>
        <p className="mt-1 text-sm text-gray-500">You're still signed in. The page opens by itself once the connection is back.</p>
        <Button onClick={again} disabled={busy} className="mt-5 bg-[#F26B21] hover:bg-[#E05A10] text-white" data-testid="no-server-retry">
          <RefreshCw className={`h-4 w-4 mr-2 ${busy ? "animate-spin" : ""}`} /> Try again
        </Button>
      </div>
    </div>
  );
}
