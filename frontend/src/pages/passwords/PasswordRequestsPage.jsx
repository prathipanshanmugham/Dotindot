import { PageHead } from "@/components/kit";
import PasswordRequests from "@/pages/passwords/PasswordRequests";

/** For Location CEOs who approve password views without using the vault themselves. */
export default function PasswordRequestsPage() {
  return (
    <div className="space-y-5 max-w-3xl" data-testid="password-requests-page">
      <PageHead kicker="Approvals" title="Password requests"
        sub="When you approve, that person can see the password once, within 24 hours. Every view is logged." />
      <PasswordRequests />
    </div>
  );
}
