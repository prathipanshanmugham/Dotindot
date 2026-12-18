import { Mail, MessageCircle, Phone } from "lucide-react";
import { telHref, waHref } from "@/lib/native";

/** Big, thumb-friendly Call / WhatsApp / Email buttons for a person. Renders nothing when there's nothing to reach. */
export default function ContactActions({ phone, email, name, className = "", testid = "contact-actions" }) {
  const tel = telHref(phone);
  const wa = waHref(phone);
  if (!tel && !email) return null;
  const chip = "inline-flex items-center gap-1.5 rounded-full border px-3 h-9 text-sm font-medium transition-colors";
  return (
    <div className={`flex flex-wrap gap-2 ${className}`} data-testid={testid}>
      {tel && <a href={tel} className={`${chip} border-gray-200 bg-white text-gray-700 hover:border-[#F26B21]/50`} aria-label={`Call ${name || phone}`}><Phone className="h-4 w-4 text-gray-500" />Call</a>}
      {wa && <a href={wa} target="_blank" rel="noopener noreferrer" className={`${chip} border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100`} aria-label={`WhatsApp ${name || phone}`}><MessageCircle className="h-4 w-4" />WhatsApp</a>}
      {email && <a href={`mailto:${email}`} className={`${chip} border-gray-200 bg-white text-gray-700 hover:border-[#F26B21]/50`} aria-label={`Email ${name || email}`}><Mail className="h-4 w-4 text-gray-500" />Email</a>}
    </div>
  );
}
