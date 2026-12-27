import { useState, useEffect, useLayoutEffect, useRef } from "react";
import { NavLink, useNavigate, useLocation, useNavigationType } from "react-router-dom";
import ErrorBoundary from "@/components/ErrorBoundary";
import {
  LayoutDashboard, Users, FolderKanban, IndianRupee, TrendingUp, UserCheck,
  Handshake, BarChart3, ScrollText, Settings, ShieldCheck, LogOut, Search, ChevronDown,
  PieChart, ReceiptText, MapPin, Megaphone, CalendarDays, Sparkles, Boxes, MonitorPlay, KeyRound, Menu, Lock, Bot, Network, CalendarCheck,
  LifeBuoy, Workflow, Contact, IdCard, Landmark, BrainCircuit, Rocket, Globe, UserPlus, GraduationCap, Download, Plane, Send, MessageSquare, MessageCircle, Server,
} from "lucide-react";
import { useChatUnread } from "@/lib/chatUnread";
import { toast } from "sonner";
import { OfflineBar, useInstall } from "@/components/AppInstall";
import { useAuth } from "@/context/AuthContext";
import api from "@/lib/api";
import { DotindotWordmark } from "@/components/DotindotLogo";
import NotificationsBell from "@/components/NotificationsBell";
import { RoleBadge, ROLE_LABELS, labelize } from "@/components/Badges";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel,
  DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";

const NAV = [
  {
    section: "Core",
    items: [
      { name: "Dashboard", path: "/dashboard", icon: LayoutDashboard },
      { name: "Team chat", path: "/chat", icon: MessageSquare, perm: ["chat"] },
      { name: "Clients", path: "/clients", icon: Users, perm: ["clients"] },
      { name: "WhatsApp", path: "/whatsapp", icon: MessageCircle, perm: ["client_portal", "support", "sales.pipeline", "integrations"] },
      { name: "Projects", path: "/projects", icon: FolderKanban, perm: ["projects"] },
      { name: "Daily Reporting", path: "/daily", icon: CalendarCheck, perm: ["daily_reports"] },
      { name: "Support", path: "/support", icon: LifeBuoy },
      { name: "Tutorial", path: "/learn", icon: GraduationCap },
    ],
  },
  {
    section: "Growth",
    items: [
      { name: "Sales", path: "/sales", icon: TrendingUp, perm: ["sales.pipeline", "sales.quotes", "sales.targets"] },
      { name: "Lead Flow", path: "/lead-flow", icon: Workflow, perm: ["lead_flow", "sales.pipeline"] },
      { name: "Digital Growth", path: "/growth", icon: Rocket, perm: ["growth"] },
      { name: "Sales View", path: "/hud", icon: MonitorPlay, perm: ["sales.hud"] },
      { name: "Ads", path: "/ads", icon: Megaphone, perm: ["ads"] },
      { name: "Social Media", path: "/social", icon: CalendarDays, perm: ["social"] },
      { name: "Influencers", path: "/influencers", icon: Sparkles, perm: ["influencers"] },
      { name: "Website", path: "/website", icon: Globe, perm: ["website"] },
    ],
  },
  {
    section: "Operations",
    items: [
      {
        name: "Finance", path: "/finance", icon: IndianRupee,
        perm: ["finance.ledger", "finance.expenses", "finance.subscriptions", "finance.budgets", "finance.ai_spend", "finance.api_credits", "finance.marketing", "finance.employee_revenue", "finance.loans", "finance.revenue", "finance.gst"],
      },
      { name: "Investors", path: "/investors", icon: Landmark, perm: ["investors"] },
      { name: "Project Profit", path: "/finance/profit", icon: PieChart, perm: ["finance.project_profit"], when: (u, hasPerm) => !hasPerm("finance.ledger") },
      { name: "My Expenses", path: "/my-expenses", icon: ReceiptText, when: (u) => !["super_admin", "admin", "finance"].includes(u?.role) },
      { name: "Domains & hosting", path: "/infra", icon: Server, perm: ["infra"] },
      { name: "AI Agents", path: "/agents", icon: Bot, perm: ["ai_agents"] },
      { name: "Assets", path: "/assets", icon: Boxes, perm: ["assets"] },
      { name: "Partnerships", path: "/partnerships", icon: Handshake, perm: ["partnerships"] },
      { name: "Locations", path: "/locations", icon: MapPin, perm: ["locations"] },
    ],
  },
  {
    section: "People",
    items: [
      { name: "HR", path: "/hr", icon: Contact, perm: ["hr"] },
      { name: "Hiring", path: "/hr/jobs", icon: UserPlus, perm: ["hiring"], when: (u, hasPerm) => !hasPerm("hr") },
      { name: "Payroll", path: "/hr/payroll", icon: Contact, perm: ["payroll"], when: (u, hasPerm) => !hasPerm("hr") },
      { name: "My HR & Payslips", path: "/my-hr", icon: IdCard },
      { name: "Leave", path: "/leave", icon: Plane },
      { name: "Employees", path: "/employees", icon: UserCheck, perm: ["employees"] },
      { name: "Org Structure", path: "/org", icon: Network, perm: ["org_structure"] },
    ],
  },
  {
    section: "System",
    items: [
      { name: "Reports", path: "/reports", icon: BarChart3, perm: ["reports"] },
      { name: "Logs", path: "/logs", icon: ScrollText, perm: ["logs"] },
      { name: "Access Control", path: "/access", icon: KeyRound, perm: ["access_control"] },
      { name: "Password Manager", path: "/passwords", icon: Lock, perm: ["password_manager"] },
      // Location CEOs approve password views for their location even without the vault itself
      { name: "Password requests", path: "/password-requests", icon: Lock, when: (u, hasPerm) => !hasPerm("password_manager") && !!u?.ceo_of?.length },
      { name: "User Management", path: "/admin/users", icon: ShieldCheck, perm: ["user_management"] },
      { name: "AI", path: "/settings/ai", icon: BrainCircuit, perm: ["ai_settings"] },
      { name: "Messages & payments", path: "/settings/messaging", icon: Send, perm: ["integrations"] },
      { name: "Settings", path: "/settings", icon: Settings, end: true },
    ],
  },
];

const GlobalSearch = ({ autoFocus = false }) => {
  const [q, setQ] = useState("");
  const [results, setResults] = useState(null);
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const boxRef = useRef(null);

  useEffect(() => {
    if (!q.trim()) {
      setResults(null);
      setOpen(false);
      return;
    }
    let current = true;                                // an answer for what was typed before doesn't open over this
    const t = setTimeout(async () => {
      try {
        const { data } = await api.get("/search", { params: { q: q.trim() } });
        if (!current) return;
        setResults(data);
        setOpen(true);
      } catch (e) {
        if (current) setResults(null);
      }
    }, 250);
    return () => { current = false; clearTimeout(t); };
  }, [q]);

  useEffect(() => {
    const onClick = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  const go = (path) => {
    setOpen(false);
    setQ("");
    navigate(path);
  };

  const hasResults = results && (results.clients?.length || results.projects?.length);

  return (
    <div className="relative w-full max-w-md" ref={boxRef}>
      <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
      <Input
        data-testid="global-search-input"
        autoFocus={autoFocus}
        enterKeyHint="search"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onFocus={() => q.trim() && results && setOpen(true)}
        placeholder="Search clients & projects..."
        className="pl-9 bg-gray-50 border-gray-200 focus-visible:ring-[#F26B21]"
      />
      {open && (
        <div
          className="absolute top-11 left-0 right-0 bg-white border border-gray-200 rounded-xl shadow-lg z-50 overflow-hidden"
          data-testid="global-search-results"
        >
          {!hasResults && <div className="px-4 py-3 text-sm text-gray-500">No results for "{q}"</div>}
          {results?.clients?.length > 0 && (
            <div>
              <div className="px-4 pt-3 pb-1 text-[10px] font-bold uppercase tracking-widest text-gray-400">Clients</div>
              {results.clients.map((c) => (
                <button
                  key={c.id}
                  data-testid={`search-result-client-${c.id}`}
                  onClick={() => go(`/clients/${c.id}`)}
                  className="w-full text-left px-4 py-2 hover:bg-orange-50 flex items-center justify-between transition-colors"
                >
                  <span className="text-sm font-medium text-gray-800">{c.name}</span>
                  <span className="text-xs text-gray-400">{[c.contact_name, c.city].filter(Boolean).join(" · ")}</span>
                </button>
              ))}
            </div>
          )}
          {results?.projects?.length > 0 && (
            <div className="pb-2">
              <div className="px-4 pt-3 pb-1 text-[10px] font-bold uppercase tracking-widest text-gray-400">Projects</div>
              {results.projects.map((p) => (
                <button
                  key={p.id}
                  data-testid={`search-result-project-${p.id}`}
                  onClick={() => go(`/projects/${p.id}`)}
                  className="w-full text-left px-4 py-2 hover:bg-orange-50 flex items-center justify-between transition-colors"
                >
                  <span className="text-sm font-medium text-gray-800">{p.name}</span>
                  <span className="text-xs text-gray-400">{p.client_name} · {labelize(p.status)}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

const SidebarInner = ({ user, hasPerm, onNavigate }) => {
  const initials = (user?.name || "?").split(" ").map((w) => w[0]).slice(0, 2).join("").toUpperCase();
  const navRef = useRef(null);
  const chat = useChatUnread(hasPerm("chat"));
  // phones: the menu opens with the current page in view, not at the top of a long list
  useLayoutEffect(() => {
    const nav = navRef.current, a = nav && nav.querySelector('[aria-current="page"]');
    if (onNavigate && a && a.offsetTop + a.offsetHeight > nav.clientHeight - 24) nav.scrollTop = a.offsetTop - nav.clientHeight / 2 + a.offsetHeight / 2;
  }, [onNavigate]);
  return (
    <>
      <div className={`flex items-center px-5 border-b border-gray-100 shrink-0 ${onNavigate ? "h-[calc(4rem+env(safe-area-inset-top))] pt-[env(safe-area-inset-top)]" : "h-16"}`}>
        <NavLink to="/dashboard" onClick={onNavigate} aria-label="dotindot home" className="flex items-center"><DotindotWordmark height={24} /></NavLink>
        <Badge variant="outline" className="ml-2.5 text-[9px] px-1.5 border-gray-200 text-gray-400">Ops</Badge>
      </div>
      <nav ref={navRef} className="relative flex-1 overflow-y-auto overscroll-contain py-4 px-3 space-y-5">
        {NAV.map((section) => {
          const visible = section.items.filter(
            (i) => (!i.perm || hasPerm(...i.perm)) && (!i.when || i.when(user, hasPerm))
          );
          if (!visible.length) return null;
          return (
            <div key={section.section}>
              <div className="px-3 mb-1.5 text-[10px] font-bold uppercase tracking-widest text-gray-400">
                {section.section}
              </div>
              {visible.map((item) => (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.end}
                  onClick={onNavigate}
                  data-testid={`nav-${item.name.toLowerCase().replace(/\s+/g, "-")}`}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2 ${onNavigate ? "max-lg:py-2.5" : ""} rounded-lg text-sm font-medium mb-0.5 transition-colors ${
                      isActive
                        ? "bg-[#FFF7ED] text-[#F26B21]"
                        : "text-gray-600 hover:bg-gray-50 hover:text-gray-900"
                    }`
                  }
                >
                  <item.icon className="h-4 w-4" />
                  <span className="flex-1">{item.name}</span>
                  {item.path === "/chat" && chat.unread > 0 && <CountPill n={chat.unread} strong={chat.mentions > 0} testid="nav-chat-count" />}
                </NavLink>
              ))}
            </div>
          );
        })}
      </nav>
      <div className={`p-3 border-t border-gray-100 shrink-0 ${onNavigate ? "pb-[max(0.75rem,env(safe-area-inset-bottom))]" : ""}`}>
        <div className="flex items-center gap-2.5 px-2 py-1.5">
          <div className="h-8 w-8 rounded-full bg-gradient-to-br from-[#FE7A18] to-[#FFAD42] text-white text-xs font-bold flex items-center justify-center">
            {initials}
          </div>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold text-gray-800 truncate">{user?.name}</div>
            <div className="text-[10px] text-gray-400 uppercase tracking-wide">{ROLE_LABELS[user?.role]}</div>
          </div>
        </div>
      </div>
    </>
  );
};

/** Unread count on a nav item (orange when someone @mentioned you). */
const CountPill = ({ n, strong, testid }) => (
  <span className={`min-w-[18px] h-[18px] px-1 rounded-full text-[10px] font-bold leading-none flex items-center justify-center ${strong ? "bg-[#F26B21] text-white" : "bg-gray-900 text-white"}`}
    data-testid={testid}>{n > 99 ? "99+" : n}</span>
);

/** Top bar: Team chat with its unread count. */
const ChatButton = () => {
  const { hasPerm } = useAuth();
  const navigate = useNavigate();
  const on = hasPerm("chat");
  const chat = useChatUnread(on);
  if (!on) return null;
  return (
    <button type="button" onClick={() => navigate("/chat")} aria-label={chat.unread ? `Team chat, ${chat.unread} unread` : "Team chat"}
      className="relative p-2 rounded-full hover:bg-gray-50 transition-colors hidden md:inline-flex" data-testid="chat-top-button">
      <MessageSquare className="text-gray-500" style={{ height: 18, width: 18 }} />
      {chat.unread > 0 && <span className="absolute -top-0.5 -right-0.5"><CountPill n={chat.unread} strong={chat.mentions > 0} testid="chat-top-count" /></span>}
    </button>
  );
};

/** Phones: the four places this person uses most, plus the full menu, within reach of a thumb. */
const BOTTOM_PICK = ["/dashboard", "/chat", "/projects", "/sales", "/clients", "/daily", "/support", "/my-hr", "/finance"];
const BottomNav = ({ user, hasPerm, menuOpen, onMenu }) => {
  const location = useLocation();
  const chat = useChatUnread(hasPerm("chat"));
  const all = NAV.flatMap((s) => s.items).filter((i) => (!i.perm || hasPerm(...i.perm)) && (!i.when || i.when(user, hasPerm)));
  const items = BOTTOM_PICK.map((p) => all.find((i) => i.path === p)).filter(Boolean).slice(0, 4);
  const short = { "Daily Reporting": "Daily", "My HR & Payslips": "My HR", "Team chat": "Chat" };
  const onOne = items.some((i) => location.pathname === i.path || location.pathname.startsWith(i.path + "/"));
  return (
    <nav className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-white/95 backdrop-blur-md border-t border-gray-200 pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]" data-testid="bottom-nav" aria-label="Main">
      <div className="flex h-[3.75rem]">
        {items.map((item) => (
          <NavLink key={item.path} to={item.path} data-testid={`bottom-nav-${item.name.toLowerCase().replace(/\s+/g, "-")}`}
            className={({ isActive }) => `flex-1 min-w-0 flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors ${isActive ? "text-[#F26B21]" : "text-gray-500 active:text-gray-800"}`}>
            {({ isActive }) => (<>
              <span className={`relative flex items-center justify-center h-7 w-12 rounded-full transition-colors ${isActive ? "bg-[#FFF1E6]" : ""}`}><item.icon className="h-[19px] w-[19px]" />
                {item.path === "/chat" && chat.unread > 0 && <span className="absolute -top-1 right-0.5"><CountPill n={chat.unread} strong={chat.mentions > 0} testid="bottom-chat-count" /></span>}
              </span>
              <span className="truncate max-w-full px-1 leading-none">{short[item.name] || item.name}</span>
            </>)}
          </NavLink>
        ))}
        <button type="button" onClick={onMenu} aria-label="All sections" data-testid="bottom-nav-menu"
          className={`!min-h-0 flex-1 min-w-0 flex flex-col items-center justify-center gap-1 text-[11px] font-medium transition-colors ${menuOpen || !onOne ? "text-[#F26B21]" : "text-gray-500 active:text-gray-800"}`}>
          <span className={`flex items-center justify-center h-7 w-12 rounded-full transition-colors ${menuOpen || !onOne ? "bg-[#FFF1E6]" : ""}`}><Menu className="h-[19px] w-[19px]" /></span>
          <span className="leading-none">More</span>
        </button>
      </div>
    </nav>
  );
};

export default function AppLayout({ children }) {
  const { user, hasPerm, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [mobileSearch, setMobileSearch] = useState(false);
  const install = useInstall();
  const fullBleed = location.pathname === "/chat";   // Team chat fills the screen below the top bar
  const waOpen = location.pathname === "/whatsapp" && new URLSearchParams(location.search).has("chat");
  const chatOpen = waOpen || (fullBleed && new URLSearchParams(location.search).has("c"));   // a conversation on a phone: the tab bar steps aside

  useEffect(() => {
    setMobileOpen(false);
    setMobileSearch(false);
  }, [location.pathname]);
  // v4.6.2 a page opens at its top, however far down the one before it was (Back is left to the browser)
  const how = useNavigationType();
  useLayoutEffect(() => { if (how !== "POP") window.scrollTo(0, 0); }, [location.pathname]);      // eslint-disable-line react-hooks/exhaustive-deps

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const initials = (user?.name || "?")
    .split(" ")
    .map((w) => w[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  return (
    <div className="min-h-screen bg-[#F9FAFB] flex">
      {/* Desktop sidebar */}
      <aside className="w-64 shrink-0 bg-white border-r border-gray-200/80 hidden lg:flex flex-col fixed inset-y-0 left-0 z-40">
        <SidebarInner user={user} hasPerm={hasPerm} />
      </aside>

      {/* Mobile slide-over sidebar */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent side="left" className="w-72 max-w-[85vw] p-0 flex flex-col" data-testid="mobile-sidebar" onOpenAutoFocus={(e) => e.preventDefault()}>
          <SidebarInner user={user} hasPerm={hasPerm} onNavigate={() => setMobileOpen(false)} />
        </SheetContent>
      </Sheet>

      {/* Main */}
      <div className="flex-1 lg:ml-64 flex flex-col min-h-screen min-w-0">
        <header className="h-[calc(4rem+env(safe-area-inset-top))] pt-[env(safe-area-inset-top)] sticky top-0 z-30 bg-white/95 backdrop-blur-md border-b border-gray-200 flex items-center gap-2 sm:gap-6 px-3 sm:px-6">
          <button
            onClick={() => setMobileOpen(true)}
            className="lg:hidden !min-h-0 h-11 w-11 -ml-1 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-50 transition-colors shrink-0"
            data-testid="mobile-menu-btn"
            aria-label="Open menu"
          >
            <Menu className="h-5 w-5" />
          </button>
          <NavLink to="/dashboard" className="sm:hidden flex items-center" aria-label="dotindot home" data-testid="mobile-brand"><DotindotWordmark height={20} /></NavLink>
          <div className="hidden sm:block flex-1 max-w-md">
            <GlobalSearch />
          </div>
          <div className="ml-auto flex items-center gap-1 sm:gap-3">
            <button
              onClick={() => setMobileSearch((s) => !s)}
              className="sm:hidden !min-h-0 h-11 w-11 flex items-center justify-center rounded-lg text-gray-500 hover:bg-gray-50 transition-colors"
              data-testid="mobile-search-btn"
              aria-label="Toggle search"
            >
              <Search className="h-5 w-5" />
            </button>
            <ChatButton />
            <NotificationsBell />
            <span className="hidden md:inline-flex"><RoleBadge role={user?.role} /></span>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  data-testid="user-menu-trigger"
                  className="flex items-center gap-2 rounded-full pl-1 pr-2 py-1 hover:bg-gray-50 transition-colors"
                >
                  <div className="h-8 w-8 rounded-full bg-gradient-to-br from-[#FE7A18] to-[#FFAD42] text-white text-xs font-bold flex items-center justify-center">
                    {initials}
                  </div>
                  <ChevronDown className="h-3.5 w-3.5 text-gray-400 max-[340px]:hidden" />
                </button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel>
                  <div className="text-sm font-semibold">{user?.name}</div>
                  <div className="text-xs text-gray-400 font-normal">{user?.email}</div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem onClick={() => navigate("/learn")} data-testid="menu-tutorial" className="cursor-pointer">
                  <GraduationCap className="h-4 w-4 mr-2" /> Tutorial
                </DropdownMenuItem>
                {(install.canPrompt || install.ios) && (
                  <DropdownMenuItem data-testid="menu-install" className="cursor-pointer"
                    onClick={() => (install.canPrompt ? install.prompt() : toast("On iPhone: tap Share in Safari, then Add to Home Screen.", { duration: 8000 }))}>
                    <Download className="h-4 w-4 mr-2" /> Install the app
                  </DropdownMenuItem>
                )}
                <DropdownMenuItem onClick={handleLogout} data-testid="logout-btn" className="text-red-600 focus:text-red-600 cursor-pointer">
                  <LogOut className="h-4 w-4 mr-2" /> Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        {mobileSearch && (
          <div className="sm:hidden sticky top-[calc(4rem+env(safe-area-inset-top))] z-30 bg-white border-b border-gray-200 px-3 py-2.5" data-testid="mobile-search-bar">
            <GlobalSearch autoFocus />
          </div>
        )}
        <main className={fullBleed ? "flex-1 min-w-0 flex flex-col" : `flex-1 p-4 sm:p-6 lg:p-8 ${waOpen ? "max-md:p-0 max-md:sm:p-0" : "max-md:pb-[calc(5.5rem+env(safe-area-inset-bottom))]"} animate-fadein min-w-0`} key={location.pathname}>
          <OfflineBar />
          <ErrorBoundary>{children}</ErrorBoundary>
        </main>
      </div>
      {!chatOpen && <BottomNav user={user} hasPerm={hasPerm} menuOpen={mobileOpen} onMenu={() => setMobileOpen(true)} />}
    </div>
  );
}
