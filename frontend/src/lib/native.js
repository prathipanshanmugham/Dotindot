// v4.0 phone helpers: the share sheet, tap-to-call / WhatsApp links, and "is this the installed app?".
import { toast } from "sonner";

export const isTouch = () => typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches;
export const isIOS = () => /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
export const isStandalone = () => window.matchMedia?.("(display-mode: standalone)").matches || window.navigator.standalone === true;

/** Phone share sheet (WhatsApp, Mail, Messages…) where there is one; otherwise copy the link. */
export const shareOrCopy = async ({ title, text, url, copied = "Link copied" }) => {
  if (navigator.share && isTouch()) {
    try { await navigator.share({ title, text, url }); return "shared"; } catch (e) { if (e?.name === "AbortError") return "cancelled"; }
  }
  try { await navigator.clipboard.writeText(url); toast.success(copied); return "copied"; } catch { toast(url); return "shown"; }
};

const digits = (p) => String(p || "").replace(/[^\d+]/g, "");
export const telHref = (p) => (digits(p) ? `tel:${digits(p)}` : null);
/** WhatsApp chat link; a 10-digit Indian mobile gets +91. */
export const waHref = (p, text) => {
  let d = digits(p).replace(/^\+/, "");
  if (d.length === 10) d = `91${d}`;
  if (d.length === 11 && d.startsWith("0")) d = `91${d.slice(1)}`;
  if (d.length < 11) return null;
  return `https://wa.me/${d}${text ? `?text=${encodeURIComponent(text)}` : ""}`;
};
