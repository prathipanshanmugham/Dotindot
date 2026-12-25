import "@/App.css";
import { lazy, Suspense, useEffect, useRef } from "react";
import { BrowserRouter, Routes, Route, Navigate, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { Toaster } from "@/components/ui/sonner";
import AppLayout from "@/components/AppLayout";
import { NoServer } from "@/components/NoServer";
import LoginPage from "@/pages/LoginPage";
import StaffDashboard from "@/pages/StaffDashboard";
import ManagerDashboard from "@/pages/ManagerDashboard";
import ClientsPage from "@/pages/ClientsPage";
import ClientDetailPage from "@/pages/ClientDetailPage";
import ProjectsPage from "@/pages/ProjectsPage";
import NewProjectWizard from "@/pages/NewProjectWizard";
import ProjectDetailPage from "@/pages/ProjectDetailPage";
import UsersPage from "@/pages/UsersPage";
import MyExpensesPage from "@/pages/MyExpensesPage";
import FinanceOverview from "@/pages/finance/FinanceOverview";
import { FINANCE_TABS } from "@/components/FinanceLayout";
import LedgerPage from "@/pages/finance/LedgerPage";
import ExpensesPage from "@/pages/finance/ExpensesPage";
import SubscriptionsPage from "@/pages/finance/SubscriptionsPage";
import BudgetsPage from "@/pages/finance/BudgetsPage";
import AiSpendPage from "@/pages/finance/AiSpendPage";
import ApiCreditsPage from "@/pages/finance/ApiCreditsPage";
import MarketingPage from "@/pages/finance/MarketingPage";
import ProjectProfitPage from "@/pages/finance/ProjectProfitPage";
import EmployeeRevenuePage from "@/pages/finance/EmployeeRevenuePage";
import RevenuePage from "@/pages/finance/RevenuePage";
import CeoDashboard from "@/pages/CeoDashboard";
import SalesOverview from "@/pages/sales/SalesOverview";
import PipelinePage from "@/pages/sales/PipelinePage";
import LeadDetailPage from "@/pages/sales/LeadDetailPage";
import TargetsPage from "@/pages/sales/TargetsPage";
import EmployeesPage from "@/pages/EmployeesPage";
import EmployeeProfilePage from "@/pages/EmployeeProfilePage";
import LogsPage from "@/pages/LogsPage";
import PartnershipsPage from "@/pages/PartnershipsPage";
import LocationsPage from "@/pages/LocationsPage";
import ReportsPage from "@/pages/ReportsPage";
import SettingsPage from "@/pages/SettingsPage";
import AccessControlPage from "@/pages/AccessControlPage";
import WebsitePage from "@/pages/website/WebsitePage";
import AssetsPage from "@/pages/AssetsPage";
import AdsPage from "@/pages/ads/AdsPage";
import AdCampaignDetailPage from "@/pages/ads/AdCampaignDetailPage";
import SocialPage from "@/pages/SocialPage";
import InfluencersPage from "@/pages/InfluencersPage";
import InfluencerDetailPage from "@/pages/InfluencerDetailPage";
import SalesHudPage from "@/pages/SalesHudPage";
import PasswordManagerPage from "@/pages/PasswordManagerPage";
import AgentsPage from "@/pages/agents/AgentsPage";
import AgentDetailPage from "@/pages/agents/AgentDetailPage";
import OrgStructurePage from "@/pages/org/OrgStructurePage";
import DailyPage from "@/pages/daily/DailyPage";
import ClientDashboardPage from "@/pages/ClientDashboardPage";
import { PortalLoginPage, PortalDashboardPage } from "@/pages/portal/PortalPages";
import SupportPage from "@/pages/support/SupportPage";
import LeadFlowPage from "@/pages/sales/LeadFlowPage";
import GrowthPage from "@/pages/growth/GrowthPage";
import BillingPage from "@/pages/finance/billing/BillingPage";
import BillingEditorPage from "@/pages/finance/billing/BillingEditorPage";
import BillingDocPage from "@/pages/finance/billing/BillingDocPage";
import SharePage from "@/pages/finance/billing/SharePage";
import CompanyPage from "@/pages/settings/CompanyPage";
import { HROverviewPage, HRPeoplePage, OnboardingPage, OffboardingPage, SkillsPage, KTPage } from "@/pages/hr/HRPages";
import { PayrollPage, IncentivesPage } from "@/pages/hr/PayrollPages";
import MyHRPage from "@/pages/hr/MyHRPage";
import HiringPage from "@/pages/hr/HiringPage";
import LoansPage from "@/pages/finance/LoansPage";
import InvestorsPage from "@/pages/investors/InvestorsPage";
import { InvestorLoginPage, InvestorDashboardPage } from "@/pages/investors/InvestorPortalPages";
import AiSettingsPage from "@/pages/settings/AiSettingsPage";
import ConnectAiPage from "@/pages/ConnectAiPage";
import { BASE } from "@/lib/base";
import TutorialNudge from "@/components/TutorialNudge";
import { InstallBanner } from "@/components/AppInstall";
import PasswordRequestsPage from "@/pages/passwords/PasswordRequestsPage";

// The Tutorial is a lot of text — load it only when someone opens it.
// After an update, a tab that was already open can ask for a page file that isn't there any more: load the new version, once, by itself.
const page = (get) => lazy(() => get().catch((e) => {
  try {
    if (navigator.onLine !== false && Date.now() - Number(sessionStorage.getItem("dot_reloaded") || 0) > 60000) {
      sessionStorage.setItem("dot_reloaded", String(Date.now()));
      window.location.reload();
      return new Promise(() => {});                     // the loading circle stays until the new version opens
    }
  } catch { /* no storage: say what happened instead */ }
  throw e;
}));
const LearnPage = page(() => import("@/pages/learn/LearnPage"));
const ClientAssistantPage = page(() => import("@/pages/clients/ClientAssistantPage"));
const AdLeadsPage = page(() => import("@/pages/sales/AdLeadsPage"));
const WhatsAppPage = page(() => import("@/pages/whatsapp/WhatsAppPage"));
const WelcomeFormsPage = page(() => import("@/pages/clients/WelcomeFormsPage"));
const WelcomeFormPage = page(() => import("@/pages/clients/WelcomeFormPage"));
const LeavePage = page(() => import("@/pages/leave/LeavePage"));
const ApprovePage = page(() => import("@/pages/share/ApprovePage"));
const WelcomePage = page(() => import("@/pages/share/WelcomePage"));
const PlansPage = page(() => import("@/pages/finance/plans/PlansPage"));
const PlanPage = page(() => import("@/pages/finance/plans/PlanPage"));
const GstReturnsPage = page(() => import("@/pages/finance/GstReturnsPage"));
const MessagingSettingsPage = page(() => import("@/pages/settings/MessagingSettingsPage"));
const BackupsPage = page(() => import("@/pages/settings/backups/BackupsPage"));
const TeamChatPage = page(() => import("@/pages/chat/TeamChatPage"));
const InfraPage = page(() => import("@/pages/infra/InfraPage"));
const InfraItemPage = page(() => import("@/pages/infra/InfraItemPage"));
const LessonPage = page(() => import("@/pages/learn/LessonPage"));
const CheckPage = page(() => import("@/pages/learn/CheckPage"));
const Lazy = ({ children }) => (
  <Suspense fallback={<div className="h-64 flex items-center justify-center" data-testid="loading"><div className="h-7 w-7 rounded-full border-2 border-[#F26B21] border-t-transparent animate-spin" /></div>}>{children}</Suspense>
);

const FIN_ANY = [
  "finance.ledger", "finance.expenses", "finance.subscriptions", "finance.budgets",
  "finance.ai_spend", "finance.api_credits", "finance.marketing", "finance.project_profit", "finance.employee_revenue", "finance.loans", "finance.revenue", "finance.gst",
];
const SALES_ANY = ["sales.pipeline", "sales.quotes", "sales.targets"];

const HomeDashboard = () => {
  const { landing } = useAuth();
  const Board = landing === "ceo" ? CeoDashboard : landing === "manager" ? ManagerDashboard : StaffDashboard;
  return <><InstallBanner /><TutorialNudge /><Board /></>;
};

// The founder may view any dashboard, a location CEO the CEO and manager ones; everyone else is sent to their own.
const DashboardRoute = ({ kind }) => {
  const { views = [] } = useAuth();
  if (!views.includes(kind)) return <Navigate to="/dashboard" replace />;
  if (kind === "ceo") return <CeoDashboard />;
  if (kind === "manager") return <ManagerDashboard />;
  return <StaffDashboard />;
};

// Finance opens on the overview for people who may see the ledger, and on their first finance page for everyone else.
const FinanceHome = () => {
  const { hasPerm } = useAuth();
  if (hasPerm("finance.ledger")) return <FinanceOverview />;
  return <Navigate to={FINANCE_TABS.find((t) => hasPerm(...[].concat(t.perm)))?.path || "/dashboard"} replace />;
};
const mayApprovePasswords = (user) => ["super_admin", "admin"].includes(user.role) || !!user.ceo_of?.length;

// The API said no to a module: look up this person's access again. If the page they're on was taken away, Protected sends them to their
// dashboard. If it was only a pick-list from another module (clients for a dropdown), the page stays open.
const ForbiddenGuard = () => {
  const { perms, refreshPerms } = useAuth();
  const now = useRef({ perms, refreshPerms, at: 0 });
  now.current.perms = perms;
  now.current.refreshPerms = refreshPerms;
  useEffect(() => {
    const onForbidden = async () => {
      if (Date.now() - now.current.at < 10000) return;       // a page can ask for several lists at once
      now.current.at = Date.now();
      const had = now.current.perms;
      try {
        const has = await now.current.refreshPerms();
        if (had.some((k) => !has.includes(k))) toast.error("Your access has changed. Ask an admin if you still need that page.");
      } catch { /* signed out or offline: handled elsewhere */ }
    };
    window.addEventListener("app-forbidden", onForbidden);
    return () => window.removeEventListener("app-forbidden", onForbidden);
  }, []);
  return null;
};

const Protected = ({ children, perm, roles, only, bare }) => {
  const { user, ready, trouble, retry, hasPerm } = useAuth();
  const location = useLocation();
  if (!user && trouble) return <NoServer message={trouble} onRetry={retry} />;
  if (!ready)
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#F9FAFB]" data-testid="app-loader">
        <div className="h-8 w-8 rounded-full border-2 border-[#F26B21] border-t-transparent animate-spin" />
      </div>
    );
  if (!user) return <Navigate to="/login" replace state={{ from: { pathname: location.pathname, search: location.search } }} />;
  const permOk = !perm || hasPerm(...(Array.isArray(perm) ? perm : [perm]));
  const roleOk = !roles || user.role === "super_admin" || roles.includes(user.role);
  if (!permOk || !roleOk || (only && !only(user))) return <Navigate to="/dashboard" replace />;
  return bare ? children : <AppLayout>{children}</AppLayout>;
};

function App() {
  return (
    <AuthProvider>
      <BrowserRouter basename={BASE}>
        <ForbiddenGuard />
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/portal/login" element={<PortalLoginPage />} />
          <Route path="/portal" element={<PortalDashboardPage />} />
          <Route path="/share/:token" element={<SharePage />} />
          <Route path="/approve/:token" element={<Lazy><ApprovePage /></Lazy>} />
          <Route path="/welcome/:token" element={<Lazy><WelcomePage /></Lazy>} />
          <Route path="/investor/login" element={<InvestorLoginPage />} />
          <Route path="/investor" element={<InvestorDashboardPage />} />
          <Route path="/" element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<Protected><HomeDashboard /></Protected>} />
          <Route path="/dashboard/ceo" element={<Protected perm="ceo_dashboard"><DashboardRoute kind="ceo" /></Protected>} />
          <Route path="/dashboard/manager" element={<Protected><DashboardRoute kind="manager" /></Protected>} />
          <Route path="/dashboard/staff" element={<Protected><DashboardRoute kind="staff" /></Protected>} />
          <Route path="/clients" element={<Protected perm="clients"><ClientsPage /></Protected>} />
          <Route path="/whatsapp" element={<Protected perm={["client_portal", "support", "sales.pipeline", "integrations"]}><Lazy><WhatsAppPage /></Lazy></Protected>} />
          <Route path="/clients/welcome" element={<Protected perm="clients"><Lazy><WelcomeFormsPage /></Lazy></Protected>} />
          <Route path="/clients/welcome/:id" element={<Protected perm="clients"><Lazy><WelcomeFormPage /></Lazy></Protected>} />
          <Route path="/clients/assistant" element={<Protected perm={["client_portal", "support", "ai_settings"]}><Lazy><ClientAssistantPage /></Lazy></Protected>} />
          <Route path="/clients/:id" element={<Protected perm="clients"><ClientDetailPage /></Protected>} />
          <Route path="/clients/:id/dashboard" element={<Protected perm="clients"><ClientDashboardPage /></Protected>} />
          <Route path="/projects" element={<Protected perm="projects"><ProjectsPage /></Protected>} />
          <Route path="/projects/new" element={<Protected perm="projects" roles={["admin", "pm", "sales"]}><NewProjectWizard /></Protected>} />
          <Route path="/projects/:id" element={<Protected perm="projects"><ProjectDetailPage /></Protected>} />
          <Route path="/admin/users" element={<Protected perm="user_management"><UsersPage /></Protected>} />
          <Route path="/access" element={<Protected perm="access_control"><AccessControlPage /></Protected>} />
          <Route path="/passwords" element={<Protected perm="password_manager"><PasswordManagerPage /></Protected>} />
          <Route path="/password-requests" element={<Protected only={mayApprovePasswords}><PasswordRequestsPage /></Protected>} />
          <Route path="/leave" element={<Protected><Lazy><LeavePage /></Lazy></Protected>} />
          <Route path="/chat" element={<Protected perm="chat"><Lazy><TeamChatPage /></Lazy></Protected>} />
          <Route path="/finance/gst" element={<Protected perm="finance.gst"><Lazy><GstReturnsPage /></Lazy></Protected>} />
          <Route path="/settings/backups" element={<Protected only={(u) => u.role === "super_admin"}><Lazy><BackupsPage /></Lazy></Protected>} />
          <Route path="/settings/messaging" element={<Protected perm="integrations"><Lazy><MessagingSettingsPage /></Lazy></Protected>} />
          <Route path="/finance" element={<Protected perm={FIN_ANY}><FinanceHome /></Protected>} />
          <Route path="/finance/revenue" element={<Protected perm="finance.revenue"><RevenuePage /></Protected>} />
          <Route path="/finance/plans" element={<Protected perm={["billing", "finance.revenue"]}><Lazy><PlansPage /></Lazy></Protected>} />
          <Route path="/finance/plans/:id" element={<Protected perm={["billing", "finance.revenue"]}><Lazy><PlanPage /></Lazy></Protected>} />
          <Route path="/finance/ledger" element={<Protected perm="finance.ledger"><LedgerPage /></Protected>} />
          <Route path="/finance/expenses" element={<Protected perm="finance.expenses"><ExpensesPage /></Protected>} />
          <Route path="/finance/subscriptions" element={<Protected perm="finance.subscriptions"><SubscriptionsPage /></Protected>} />
          <Route path="/finance/budgets" element={<Protected perm="finance.budgets"><BudgetsPage /></Protected>} />
          <Route path="/finance/ai" element={<Protected perm="finance.ai_spend"><AiSpendPage /></Protected>} />
          <Route path="/finance/api-credits" element={<Protected perm="finance.api_credits"><ApiCreditsPage /></Protected>} />
          <Route path="/finance/marketing" element={<Protected perm="finance.marketing"><MarketingPage /></Protected>} />
          <Route path="/finance/profit" element={<Protected perm="finance.project_profit"><ProjectProfitPage /></Protected>} />
          <Route path="/finance/employees" element={<Protected perm="finance.employee_revenue"><EmployeeRevenuePage /></Protected>} />
          <Route path="/finance/loans" element={<Protected perm="finance.loans"><LoansPage /></Protected>} />
          <Route path="/finance/billing" element={<Protected perm="billing"><BillingPage /></Protected>} />
          <Route path="/finance/billing/new" element={<Protected perm="billing.manage"><BillingEditorPage /></Protected>} />
          <Route path="/finance/billing/:id" element={<Protected perm="billing"><BillingDocPage /></Protected>} />
          <Route path="/finance/billing/:id/edit" element={<Protected perm="billing.manage"><BillingEditorPage /></Protected>} />
          <Route path="/settings/company" element={<Protected perm="billing"><CompanyPage /></Protected>} />
          <Route path="/investors" element={<Protected perm="investors"><InvestorsPage /></Protected>} />
          <Route path="/website" element={<Protected perm="website"><WebsitePage /></Protected>} />
          <Route path="/my-expenses" element={<Protected><MyExpensesPage /></Protected>} />
          <Route path="/sales" element={<Protected perm={SALES_ANY}><SalesOverview /></Protected>} />
          <Route path="/sales/pipeline" element={<Protected perm="sales.pipeline"><PipelinePage /></Protected>} />
          <Route path="/sales/leads/:id" element={<Protected perm="sales.pipeline"><LeadDetailPage /></Protected>} />
          <Route path="/sales/quotes" element={<Navigate to="/finance/billing?type=quotation" replace />} />
          <Route path="/sales/quotes/new" element={<Navigate to="/finance/billing/new?type=quotation" replace />} />
          <Route path="/sales/quotes/:id" element={<Navigate to="/finance/billing?type=quotation" replace />} />
          <Route path="/sales/quotes/:id/edit" element={<Navigate to="/finance/billing?type=quotation" replace />} />
          <Route path="/sales/targets" element={<Protected perm="sales.targets"><TargetsPage /></Protected>} />
          <Route path="/sales/ad-leads" element={<Protected perm={["integrations", "sales.pipeline", "lead_flow"]}><Lazy><AdLeadsPage /></Lazy></Protected>} />
          <Route path="/lead-flow" element={<Protected perm={["lead_flow", "sales.pipeline"]}><LeadFlowPage /></Protected>} />
          <Route path="/growth" element={<Protected perm={["growth"]}><GrowthPage /></Protected>} />
          <Route path="/hud" element={<Protected perm="sales.hud" bare><SalesHudPage /></Protected>} />
          <Route path="/ads" element={<Protected perm="ads"><AdsPage /></Protected>} />
          <Route path="/ads/:id" element={<Protected perm="ads"><AdCampaignDetailPage /></Protected>} />
          <Route path="/social" element={<Protected perm="social"><SocialPage /></Protected>} />
          <Route path="/influencers" element={<Protected perm="influencers"><InfluencersPage /></Protected>} />
          <Route path="/influencers/:id" element={<Protected perm="influencers"><InfluencerDetailPage /></Protected>} />
          <Route path="/infra" element={<Protected perm="infra"><Lazy><InfraPage /></Lazy></Protected>} />
          <Route path="/infra/:id" element={<Protected perm="infra"><Lazy><InfraItemPage /></Lazy></Protected>} />
          <Route path="/assets" element={<Protected perm="assets"><AssetsPage /></Protected>} />
          <Route path="/employees" element={<Protected perm="employees"><EmployeesPage /></Protected>} />
          <Route path="/employees/:id" element={<Protected perm="employees"><EmployeeProfilePage /></Protected>} />
          <Route path="/hr" element={<Protected perm="hr"><HROverviewPage /></Protected>} />
          <Route path="/hr/people" element={<Protected perm="hr"><HRPeoplePage /></Protected>} />
          <Route path="/hr/payroll" element={<Protected perm="payroll"><PayrollPage /></Protected>} />
          <Route path="/hr/incentives" element={<Protected perm="payroll"><IncentivesPage /></Protected>} />
          <Route path="/hr/jobs" element={<Protected perm="hiring"><HiringPage /></Protected>} />
          <Route path="/hr/onboarding" element={<Protected><OnboardingPage /></Protected>} />
          <Route path="/hr/offboarding" element={<Protected><OffboardingPage /></Protected>} />
          <Route path="/hr/skills" element={<Protected perm="hr"><SkillsPage /></Protected>} />
          <Route path="/hr/kt" element={<Protected><KTPage /></Protected>} />
          <Route path="/my-hr" element={<Protected><MyHRPage /></Protected>} />
          <Route path="/support" element={<Protected><SupportPage /></Protected>} />
          <Route path="/learn" element={<Protected><Lazy><LearnPage /></Lazy></Protected>} />
          <Route path="/learn/check/:level" element={<Protected><Lazy><CheckPage /></Lazy></Protected>} />
          <Route path="/learn/:lessonId" element={<Protected><Lazy><LessonPage /></Lazy></Protected>} />
          <Route path="/partnerships" element={<Protected perm="partnerships"><PartnershipsPage /></Protected>} />
          <Route path="/agents" element={<Protected perm="ai_agents"><AgentsPage /></Protected>} />
          <Route path="/agents/:id" element={<Protected perm="ai_agents"><AgentDetailPage /></Protected>} />
          <Route path="/org" element={<Protected perm="org_structure"><OrgStructurePage /></Protected>} />
          <Route path="/daily" element={<Protected perm="daily_reports"><DailyPage /></Protected>} />
          <Route path="/locations" element={<Protected perm="locations"><LocationsPage /></Protected>} />
          <Route path="/logs" element={<Protected perm="logs"><LogsPage /></Protected>} />
          <Route path="/reports" element={<Protected perm="reports"><ReportsPage /></Protected>} />
          <Route path="/settings" element={<Protected><SettingsPage /></Protected>} />
          <Route path="/settings/ai" element={<Protected perm="ai_settings"><AiSettingsPage /></Protected>} />
          <Route path="/connect-ai" element={<Protected bare><ConnectAiPage /></Protected>} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </BrowserRouter>
      <Toaster position="top-right" richColors />
    </AuthProvider>
  );
}

export default App;
