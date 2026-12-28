# PRD — Dotindot Internal Operations & Growth Platform

## Product Description
Internal web app (FARM: FastAPI + React + MongoDB) for Dotindot Creative, an AI-first digital marketing & web dev agency. Replaces spreadsheets with one unified ops platform. Planned modules: Finance, Clients, Sales, CEO Dashboard, Employees, Logs, Partnerships, Reports, AI Agents, Org Structure. Currency: INR (₹), `currency` field stored on money-bearing records for future multi-currency. Branding: "dotindot." orange gradient (#F26B21 → #FBA834), light Notion × ERP aesthetic, chart-first (recharts), Plus Jakarta Sans.

## Architecture
- Backend: FastAPI (`/app/backend`), all routes under `/api`, openapi at `/api/openapi.json`. Files: server.py, database.py, auth.py (bcrypt + PyJWT + Fernet encryption for credential secrets), models.py, routes_auth/users/clients/projects/misc.py, seed.py (idempotent, $setOnInsert).
- DB: MongoDB via motor. Collections: users, clients, projects, activity_logs. String uuid `id` fields, `_id` excluded from responses.
- Frontend: React 19 + shadcn/tailwind + recharts, JWT bearer in localStorage, axios interceptor (`src/lib/api.js`), AuthContext, AppLayout (sidebar + topbar search + user menu).
- Auth: JWT bearer via POST /api/auth/login (12h token). RBAC via `require_roles` dependency. Roles: admin, finance, sales, pm, employee.
- RBAC matrix: clients read = admin/pm/sales/finance; clients write = admin/pm/sales; delete = admin/pm; credential reveal = admin/pm; user mgmt + logs = admin; employee sees only assigned projects.
- Credentials/keys: JWT_SECRET + CRED_ENCRYPTION_KEY in backend/.env. Seeded creds in /app/memory/test_credentials.md (all users password: Dotindot@2026).

## Phase Status
### Phase 1 — DONE (Sept 7, 2026) ✅ tested (iteration_1: 24/24 backend, all frontend flows)
- Auth & RBAC (5 roles, seeded users, activity logging of login + client/project create/edit/delete + credential reveals)
- App shell: role-filtered sidebar (employee: Dashboard + Projects only), central search (clients + projects, navigating dropdown), role badge, logout
- Role-based dashboard: welcome, count stats, projects-by-status bar, clients-by-status donut, expiring-contracts (<30d) queue
- Clients module (full): filterable list w/ donut+bar header, per-client dashboard (health badge healthy/watch/at-risk, tabs: Overview charts, Projects, Contacts, Contracts w/ 30-day expiry flags, masked Credentials w/ admin-pm reveal + add/delete, Details, Notes), add/edit/delete client dialog
- Projects: 5-step guided wizard, filterable list + status chart, detail (milestones timeline, toggleable deliverables, team, budget ₹), employee scoping
- Admin user management (create, role assign, deactivate)
- Seed: 10 clients (India + Dubai + London, 2 contracts expiring <30d), 15 projects (₹50k–₹15L), idempotent

### Phase 2 — Finance Module — DONE (Sept 7, 2026)
- Backend `routes_finance.py` + `seed_finance.py` (idempotent, Apr–Sep 2026 history) + `storage.py` (Emergent Object Storage for receipts; EMERGENT_LLM_KEY in backend/.env)
- General Ledger: /api/finance/transactions (date-range/type/category/client/project filters, totals), CRUD, monthly trend + category donut charts, presets (this month/last month/quarter/YTD)
- Expenses workflow: submitted→approved→paid / rejected, server-side enforcement (400s), approval auto-posts ledger tx, receipt upload (multipart) + view, status tabs UI
- My Expenses page (/my-expenses): all roles submit + track own submissions
- Subscriptions: normalized monthly burn (₹1,12,983), renewal alerts <30d (3 seeded), spend-by-tool chart, CRUD
- Budgets: /api/finance/budgets/report?period= (YYYY-MM or YYYY-Qn), actual-vs-budget bars, overspend flagged red with % over (ai overspent in 2026-09), unbudgeted spend listing
- AI Spend sub-ledger: per-tool bar, monthly trend, per-client attribution, AI subscriptions
- Marketing: campaigns CRUD (channel meta/google/linkedin/other), attributed income via campaign_id on income tx, ROI per channel chart (overall 1.73x)
- Project profit: revenue − (linked expenses + cost_allocation), ranked list + chart, P&L section on project detail page; pm scoped to assigned projects
- Employee revenue: even split of project income among assigned members, ranked list + per-employee monthly trend
- Finance RBAC: full access admin+finance; expense submit + own-list for ALL roles; project-profit for admin/finance/pm(scoped); everything else 403 for sales/employee
- Finance actions logged to activity_logs (create/approve/reject/pay/etc.)
- Frontend: FinanceLayout sub-nav + 9 finance pages under src/pages/finance/, sidebar updated (Finance for admin/finance, Project Profit for pm, My Expenses for sales/pm/employee)

### Phase 3 — Sales & Marketing + CEO Dashboard — DONE (Sept 7, 2026)
- Backend: routes_sales.py (leads pipeline with stage_history, CRM activities, follow-ups, atomic won→client conversion with double-conversion guard, quotes with auto QTN-YYYY-NNN numbering + server-side totals + 18% GST + lazy auto-expire, targets vs actuals from won leads, /api/sales/overview conversion metrics) + routes_ceo.py (/api/ceo/dashboard admin-only, 8 metric groups, period + prev-period comparison) + seed_sales.py (idempotent: 18 leads lead-01..18, 11 activities, 8 quotes sales-quote-01..08/QTN-2026-001..008, 4 targets sales-target-01..04, quote counter)
- Sales RBAC: write = admin+sales; read = admin/sales/pm/finance; employee 403 on all /api/sales/*; /api/ceo/dashboard admin-only
- Conversion flow: won lead → convert dialog (new client prefilled or link existing) → optional project wizard prefill (?client&budget); converted leads stage-locked, lost can't convert, second attempt 400
- CEO metrics: MRR (active retainer contract value ÷ duration months; ARR=×12; 6-mo trend), CAC (ledger marketing spend ÷ won leads in period), revenue/employee, retention/churn (current status counts, labeled), margin + trend, pipeline by stage, headcount & utilization, revenue by region + top-3 (global expansion panel); every card has drill-down link
- Frontend: SalesLayout sub-nav + SalesOverview (funnel, conversion pills, source donut, follow-ups due, targets), PipelinePage (kanban 6 stages + stage select + filters + new-lead dialog), LeadDetailPage (stage stepper, activity timeline, convert dialog, quotes), QuotesPage, QuoteBuilderPage (live totals, GST toggle), QuoteViewPage (branded print-friendly layout, @media print CSS), TargetsPage, CeoDashboard (admin landing replaces generic dashboard; role-based HomeDashboard switch)
- Verified via curl: employee/pm 403s, 18 leads, double-conversion 400, lost-convert 400, win rate 57.1%, avg deal ₹10.6L, time-to-close 50.8d, targets (team Sep 62% behind / sales Sep 108% on-track), QTN-2026-008 auto-expired, CEO MRR ₹6.49L / ARR ₹77.9L / margin 70.1% / util 66.7% / top regions India-UAE-UK

### Phase 4 — Employees, Logs, Partnerships, Locations — DONE (Sept 7, 2026)
- Employees: routes_employees.py — directory (`/api/employees`, all roles, search/role/city filters), profile page (`/api/employees/{id}`: projects + training + performance stats; employee self-only), profile edit (admin any / self), training courses CRUD (admin+pm) + assignments (assign, progress 0-100 w/ auto status, complete, remove; assignee can self-update)
- Logs module: routes_logs.py — paginated `GET /api/logs` (filters user/action/entity_type/date range), `/api/logs/meta` (filter options + purge info), `POST /api/logs/purge` manual trigger; scheduler.py — APScheduler DAILY job 02:30 UTC purging logs >90 days, every run recorded in `purge_runs` (deleted_count, trigger); LogsPage UI: retention info strip (90d / last run / next run / purgeable count), filters, pagination, purge-now AlertDialog
- Partnerships: routes_partnerships.py — CRUD (write admin+finance, read staff, employee 403), stats (`/api/partnerships/stats`: active, renewing ≤60d, annual cost, unused benefit ₹ total), benefit mark-used/unused toggle updating totals; UI with stat cards, amber renewal alert strip, benefit rows w/ ₹ credit values
- Locations: routes_locations.py — hardcoded CITY_COORDS lookup (13 cities, no geocoding API), `/api/locations/map` groups clients/branches/employees per city; react-leaflet 5 + OpenStreetMap map with toggleable colored pin layers (clients orange, branches dark, team blue), popups linking to records, city summary list
- Seed (seed_phase4.py, idempotent): 3 new employee users (designer/dev/marketing@dotindot.com), profile enrichment for all 8 users, 5 courses, 10 assignments, 6 partnerships (2 renewing <60d; ₹1.85L unused benefits), 2 branches (Mumbai HQ, Dubai), 13 aged logs (10 purgeable >90d) guarded by seed_flags
- Sidebar: Employees (all roles), Partnerships/Locations (staff), Logs (admin) now live; only Reports + Settings remain placeholders

### Phase 5 — Reports & Exports (FINAL) — DONE (Sept 7, 2026)
- Export infrastructure: export_engine.py (branded Excel via openpyxl: orange styled headers, ₹ number formats, auto column widths, freeze panes; branded PDF via reportlab: orange dotindot header band with D-dot logo, generated-by/date footer, page numbers, ₹ glyph via DejaVu, landscape for wide tables)
- routes_exports.py: GET /api/exports/{dataset}?format=pdf|xlsx for 16 datasets honoring active filters + per-dataset RBAC; single-quote branded PDF GET /api/exports/quote/{id}; every export logged (report_exported) to activity_logs
- routes_reports.py: 4 templates (Monthly Financial Summary admin/finance, Client Status admin/finance/pm, Sales Pipeline admin/sales, Employee Activity admin) with period picker → on-screen preview (summary stats + section tables) + PDF/Excel download; custom builder (6 modules: clients, projects, ledger, expenses, leads, quotes — date range, module filters, column checkboxes, 20-row preview, export); employee 403 on all /api/reports/*
- Notifications: GET /api/notifications role-filtered (contracts ≤30d staff; subscriptions ≤30d + partnerships ≤60d + pending expense approvals admin/finance; overdue lead follow-ups admin/sales; overdue training for employee); NotificationsBell in top bar with count badge + dropdown
- UI: Export ▾ (PDF|Excel) on all 16 list pages passing live filters; Download PDF on quote view; ReportsPage + SettingsPage live; ALL placeholders and "Soon" badges removed — platform is feature-complete
- Cleanup: stale @dotindot.test users deleted on every startup (ignore-proof)

### Phase v2 — Major Upgrade: Granular Access, Growth & Ops Modules — DONE (Sept 2026)
- Branding/Auth: favicon D-mark + title "dotindot | Internal Platform", gradient wordmark, demo-login buttons REMOVED (real auth only), accounts migrated to @dotindot.in, new `super_admin` role (admin@dotindot.in), new admin Midhun (midhun@dotindot.in), new roles ads_manager (ads@dotindot.in) + social_manager (social@dotindot.in)
- Granular permissions (permissions.py): registry of keys grouped Core/Finance/Sales/Growth/Operations/System; role defaults ± per-user overrides; HTTP middleware enforces path-prefix → permission key (403); `GET /api/me/permissions`; Access Control screen `/access` (matrix + overrides + branch assignment + reset) for super_admin/admin
- Branch/location scoping: users with `assigned_branches` see only records tied to those branches across clients/projects/leads/search
- New modules: Assets (laptops/equipment, assign/return history, maintenance logs + due alerts, stats), Ads (manual campaigns w/ platform, spend, metric snapshots, ROAS; campaign detail page), Social (post scheduling calendar view + status workflow), Influencers (directory, per-platform rate cards, collaborations linking clients), Sales View (formerly Sales HUD; key `sales.hud` unchanged; `/hud` fullscreen dark TV mode: targets vs actuals hero, pipeline, leaderboard, 45s auto-refresh, ESC exit; launch button on Sales Overview)
- Cross-cutting UI: permission-driven sidebar (Core/Growth/Operations/System groups from /api/me/permissions), client detail Growth tab (ads/social/influencer rollup via /api/clients/{id}/growth-rollup), CEO dashboard "Performance by branch" panel (/api/locations/compare), employee profile Assets tab, notifications bell + asset maintenance + social post alerts, Reports upgraded visual-first (all 6 templates return `charts` rendered as recharts donut/bar + summary cards + tables; 2 new templates: ads-performance, location-comparison), Locations page Branch CRUD (admin), Users page new role options, Export menus on all new list views (19 datasets)
- Seed (seed_v2.py, idempotent): email migration, London branch (seed-branch-03), branch assignments, assets, ad campaigns, social posts, influencers
- v2.1 (Sept 2026): "Sales HUD" renamed to "Sales View" everywhere (labels only; permission key `sales.hud` stable); user lifecycle management — super_admin can permanently delete accounts (tombstone soft-delete preserving historical names as "Deleted user (X)", email freed, guards: no self-delete, no deleting last super_admin, pre-delete assignment warning); admin can deactivate non-admin only; deactivated users blocked at login + token check; all actions logged

## v2.2 Revision (Sept 2026)
- Map fix: Leaflet constrained (`.map-wrapper` isolation + z-index 0, ResizeObserver → `invalidateSize()`); modals/dropdowns always render above the map
- Sales View ticker: server-side sales-only (lead stage moves incl. won/lost, quote sent/accepted/rejected, client payments) — no other module events
- Full mobile responsiveness (360px+): sidebar → hamburger + slide-over Sheet drawer (data-testid mobile-menu-btn / mobile-sidebar), top-bar search collapses to icon (mobile-search-btn), 44px touch targets, no page-level horizontal scroll, tab lists wrap, kanban horizontal-scroll columns on mobile, dialogs scroll within 92vh
- Settings → Role Permissions (super_admin): matrix roles × permission keys editing DB-backed ROLE DEFAULTS (`role_defaults` collection, loaded at startup + applied live to middleware). GET/PUT `/api/access/role-defaults[/{role}]`. super_admin locked. Per-user overrides unchanged. Logged to activity_logs
- Settings → Workspace data manager (super_admin ONLY, 403 otherwise): `/api/workspace/*` — 21 collections, searchable/paginated lists, JSON record editor, HARD delete (true DB removal) with dependents detection (409 + counts → cascade delete/unset/pull or cancel), bulk delete with type-DELETE confirmation, guards (no self-delete / last super_admin), fully logged
- Location-specific reports: `branches` param on all template generate/export endpoints + custom builder; server-side scoped to user's assigned branches (`/api/reports/branch-options`); PDF/Excel headers include the branch filter; Location Comparison respects subset
- Password visibility eye-toggle on login, user-create, and new Settings → Change password (`POST /api/auth/change-password`)

## v2.3 Revision 2 (24 Sept 2026) — all 7 items shipped
1. Locations bug fixed: branch dialog no longer uses a fixed city list; verified in browser: add branch → success toast → appears in Branches table AND pinned on map immediately (map refetch on save/delete)
2. State & City comboboxes: `LocationFields` component (Country → State/UT → City, searchable Popover+Command) fed by `GET /api/locations/geo` (static India dataset `india_locations.py`: 36 states/UTs + cities + coords). Custom city allowed ("Use 'X'"); map falls back to state-capital coordinates when a city has no coords. Used in Branch dialog + Client form (client `state` field added to models)
3. Branch-wise roles: `users.branch_assignments [{branch_id, branch_role: manager|staff}]`; Access Control shows per-branch role picker (No access / Staff / Manager) → `PUT /api/access/users/{id}/branches {assignments}`. Manager = edit/delete branch records, Staff = view + own records (`permissions.user_branch_role`, `check_branch_write`). `BranchFilter` dropdown added to Clients, Projects, CEO dashboard, Finance overview, Sales overview (`?branch=` param)
4. Password Manager module (`/passwords`, perms `password_manager` + `password_manager.reveal`, System nav group): Fernet-encrypted vault, summary strip (entries / no-2FA / overdue / due-7d / renewals-30d), filters, green-amber-red change status, 2FA badge, owner/branch, strength meter + generator, reveal = re-enter login password → shown 30s then auto-hides, copy; all actions audited. In-app bell reminders (`kind: password`) — NO email (no provider configured)
5. Workspace undo: hard deletes snapshot into `deleted_records` (doc + cascade plan) with 24h `expires_at`; Settings → "Recently deleted" panel with Undo (`GET /api/workspace/recycle-bin`, `POST .../{id}/restore`); hourly APScheduler purge. Dialog copy updated
6. Sales View: polls every 15s; when `latest_won.at` changes → canvas-confetti burst + full-screen "DEAL WON — name · ₹value · closed by owner" splash (8s, data-testid hud-deal-won-splash)
7. Login history: `login` events logged; `GET /api/users` returns `last_login`; User Management shows "Last active" column (click → `GET /api/users/{id}/logins` dialog, last 25)
## v2.4 Revision 3 (29 Sept 2026) — all 6 items shipped
1. Access/loading fix: `AuthContext` exposes `ready` (true only after `/auth/me` + `/me/permissions` + `/dashboard/which` resolve); `Protected` shows one app-level loader (`app-loader`) then redirects to `/dashboard` if perm missing — no per-page spinners. Axios interceptor dispatches `app-forbidden` on module-403 → toast + redirect to own dashboard + perms refresh (`ForbiddenGuard`). `PATH_PERMISSIONS` audited: `/api/workspace` super_admin only (`__super_admin__`), `/api/dashboard/ceo` gated by `ceo_dashboard`; every nav item carries a perm so a toggle off hides it in desktop sidebar + mobile drawer + URL + API.
2. Assets delete: new perm `assets.delete` (Operations group; default only super_admin, admin excluded). `GET /api/assets/{id}/dependents` (assignment/location/maintenance warnings), `DELETE /api/assets/{id}`, `POST /api/assets/bulk-delete {ids}` — both snapshot into the 24h recycle bin and log `asset_deleted`. UI: per-row trash, multi-select + "Delete N selected" with typed DELETE; buttons hidden without perm.
3. Map fix: audited lat/lng flow (dataset tuples are (lat, lng); Leaflet `position=[lat,lng]`). Branches now persist `lat/lng` (`resolve_coords`: explicit → city dataset → state capital). Startup `repair_coordinates()` migration (idempotent) fixes swapped/missing/>3° off pins. Branch dialog has `PinPicker` mini-map with draggable pin (auto-seeded from city). Map auto-fits bounds, list/branch click flies to pin, `/api/locations/map?branch=` respects `branch_scope` + filter. Verified: Mumbai/Dubai/London/Bengaluru pins correct.
4. Location dropdowns everywhere: `LocationFields` in Branch, Client, Lead (`state` added to LeadIn/LeadUpdate), Employee profile (`country/state/city` on ProfileUpdate); asset assign location = branch Select; `BranchFilter` now uses scoped `GET /api/locations/branch-options`; Reports already used scoped branch chips. Only non-India fallback remains free text (by design).
5. Password reveal restructure: `POST /api/passwords/{id}/copy` (same own-password verification, logs `password_copied` separately from `password_revealed`); UI Copy button copies without displaying and clears clipboard after 30s; Reveal/Copy fully hidden without `password_manager.reveal`; UI copy states no-OTP (own password verification).
6. Role dashboards (`routes_dashboard.py`): `/api/dashboard/which` resolves landing (super_admin→ceo; admin w/o assignments or any branch_role=manager→manager; else staff). CEO dashboard extended with `CeoExtras` (assets, headcount by branch, password/security health, renewals 30d, critical activity feed). New `ManagerDashboard` (branch-scoped sales/revenue, team performance, assets, pending approvals/follow-ups/posts, activity) and `StaffDashboard` (projects, deliverables, sales/targets, assets, training, role extras, activity). `/dashboard/{ceo|manager|staff}` routes; non-super_admin redirected to own; super_admin gets `DashboardSwitcher`. All 360px-clean.
## v2.5 Revision 4 (30 Sept 2026) — data lifecycle
1. **Super admin deletes everything**: generic `routes_records.py` — `DELETE /api/records/{coll}/{id}`, `POST /api/records/{coll}/bulk-delete`, `GET .../dependents` for all 22 collections (incl. password_entries, activity_logs, users). Per-module `<module>.delete` permission keys added to every group (default OFF for all roles incl. admin; super_admin always). Auto-cascade/unlink (subscription/campaign → transactions unlinked; user → assets/leads/password entries/clients/branches unset, projects pulled, targets/training removed), 24h recycle-bin snapshot + audit (`record_deleted`, `records_bulk_deleted`). Frontend `RecordDelete.jsx` kit (checkbox + trash per row, "Delete N selected" with typed DELETE, dependents warning) wired on Subscriptions, Ledger, AI Spend, Expenses, Budgets, Leads (pipeline), Quotes, Targets, Marketing campaigns, Ads campaigns, Partnerships, Influencers, Social posts, Branches, Password entries, Clients, Projects. Logs page: super_admin "Purge all logs" (typed DELETE) → `POST /api/records/activity_logs/purge` writes meta entry `logs_purged`.
2. **Deleted employees gone everywhere**: `DELETE /api/users/{id}` is now a true hard delete through the same pipeline (no tombstone) — user disappears from every list/dropdown/aggregation/map/search because the doc no longer exists; their live JWT returns 401 immediately (`get_current_user` lookup). Assets/leads/password entries switch to explicit "Unassigned" badges for reassignment. `BranchFilter` cache cleared on `records-changed` event.
3. **Demo data removed permanently**: `purge_demo_data.py` (one-time) wiped every collection except users (kept admin@dotindot.in + midhun@dotindot.in) and role_defaults. `server.py` no longer imports/executes any seed (`seed_database`, `seed_finance`, `seed_sales`, `seed_phase4`, `seed_v2`, `seed_password_entries`); kept indexes, `load_role_defaults`, geo dataset, schedulers, `repair_coordinates`, plus `bootstrap.ensure_super_admin()` guard. Verified after restart: only users(2) + audit logs non-empty; all 31 pages render clean empty states with zero JS errors; all report templates return 200 on empty data.

## v2.6 Revision 5 (9 Oct 2026) — all 6 items shipped
1. **AI Agents tab** (`/agents`, `/agents/:id`; Operations nav; perms `ai_agents` / `ai_agents.manage` / `ai_agents.delete`): `routes_agents.py` — registry of AI assistants & automations (platform, type, status, purpose, owner, monthly cost, minutes-saved-per-run, access link), assignment to team members / clients / projects or "available to everyone", playbook + guardrails + saved prompts, run log (`ai_agent_usage`: task, client/project, minutes saved, outcome, 1–5 rating, tip). `GET /api/agents[/meta|/overview|/usage|/{id}]`, `POST/PUT /api/agents`, `POST /api/agents/{id}/usage`. Overview: active agents, monthly cost, hours saved 30d, cost per hour saved, idle agents (14d+), weekly trend, hours by agent, top users, "assigned but not using" adoption gaps. Non-managers only see agents assigned to them / open to all. UI: agent cards (log a run, playbook, edit), Usage & impact tab, Prompt library with copy. Employee profile gets an "AI agents" tab. Export dataset `ai-agents`.
2. **Org Structure tab** (`/org`; perms `org_structure` / `.manage` / `.delete`): `routes_org.py` — `org_nodes` tree (title, kind company/department/team/role, parent, people, responsibilities, KPIs, notes). Interactive mind map (root in the centre, branches left/right, colour per department, pan/drag, scroll/pinch zoom, fit, collapse/expand, search-and-jump, vacant-role flags) + List view (default on phones). Side panel: people, responsibilities, KPIs, reports-to, direct reports; Edit / Add below / Delete (keep children → move up, or delete whole branch). `POST /api/org/bootstrap` builds a starter chart from the current team (CEO → departments by role → roles by designation, with default responsibilities/KPIs); "Rebuild from team" replaces it (old chart → recycle bin). `GET /api/org/person/{id}` powers a "Role" tab on employee profiles. Cycle-safe moves. Export dataset `org-structure`. Unplaced people listed.
3. **Super admin / Admin (CEO) delete everything**: Admin/CEO role now has every `<module>.delete` key by default (permanent user deletion, purge-all-logs and the Workspace manager stay super-admin only). One-time startup migration `migrate_role_defaults_v26()` merges the new keys into role defaults already saved in the DB. Delete gaps filled: lead (detail page) + lead activities, quote (view page), employees (directory + profile, super admin), activity-log rows (single + bulk), My Expenses rows, AI agents/runs/prompts, org nodes. New generic line-item delete `DELETE /api/records/{coll}/{id}/items/{field}/{item_id}` (ad metric snapshots, influencer collaborations, asset maintenance entries, partnership benefits, client contacts/contracts/credentials, project milestones/deliverables, agent prompts) with inline two-tap confirm. Recycle bin: per-item "Delete for good" + "Empty bin" (`DELETE /api/workspace/recycle-bin[/{id}]`). Partnership delete now requires `partnerships.delete` and goes to the recycle bin.
4. **Project edit / restructure**: `ProjectEditDialog` (detail page "Edit project" + pencil on each list row) — name, client (move project to another client), status, location, description, start/end dates, budget, cost allocation, team, milestones (add/rename/date/done/reorder/remove), deliverables (same). `ProjectUpdate` accepts `client_id`; server validates empty name, end-before-start, unknown client; logs `project_restructured`.
5. **Partnerships checkbox bug**: root cause was the global phone rule `button { min-height: 44px }`, which stretched every checkbox (Radix checkbox is a button) into a tall pill app-wide — checkboxes/radios now excluded and fixed at 18px. Also the bulk "All" selector sat inside the card grid (pushing cards out of line) and each card's checkbox overlapped the edit/delete icons via negative margins — same layout bug fixed on Partnerships, Pipeline (it also broke the 6-column kanban), Influencers, Targets and Budgets. Benefit circles are now clickable to mark used/unused.
6. **Mobile clean-up (360–390px)**: every page audited per role. Fixes: CEO dashboard header controls wrap, big ₹ KPI figures no longer overflow 2-column tiles, Logs header wraps + table scrolls, Clients/Projects tables hide secondary columns on phones, Quote builder line items stack, lead activity form, client credential form, asset maintenance form, partnership benefit editor, HUD header, square 44px icon buttons, odd stat tiles span full width, bulk "All" selector hidden on empty lists.
- Optional demo data for the new modules: `seed_v26.py` (not run at startup).
- Tests: `tests/test_v26_rev5.py` (8 tests, self-contained); `test_v24_rev3` / `test_v25_rev4` updated for the new Admin/CEO delete defaults.


## v2.7 Revision 6 (9 Oct 2026) — all 3 items shipped
1. **API Credits** (Finance → API Credits tab, `/finance/api-credits`; perm `finance.api_credits`, deletes use `finance.delete`): `routes_api_credits.py` — `api_accounts` (provider, prepaid/postpaid, currency + ₹ rate, monthly budget, low-balance threshold, owner, linked AI agents, status, dashboard link, key hint — only the last 4 characters are ever stored, the server masks anything longer) and `api_credit_txns` (top-up / usage / refund / adjustment, units, tagged to client / project / agent). Per account: balance, ₹ equivalent, used this month, burn per day (30-day), runway in days, budget used %, projected month, over-budget and low-balance flags (threshold or < 7 days runway). Top-ups can post an expense to the ledger in ₹ (category `ai`, source `api_credits`). Bulk import of pasted usage rows (≤ 1000). Overview: totals, 30-day daily spend chart, this month's usage by client / project / agent / account, alerts. Bell alert kind `api_credit`. Export dataset `api-credits`. Endpoints `GET /api/finance/api-credits/meta|accounts|overview|txns|accounts/{id}`, `POST/PUT accounts`, `POST txns`, `POST txns/bulk`.
2. **Daily Reporting** (`/daily`, Core nav; perms `daily_reports` (everyone), `daily_reports.team` (PM/Admin/CEO), `daily_reports.delete`): `routes_daily.py` — one `daily_reports` doc per person per day. **My day**: pick In office / WFH / Field / Half day / Leave and check in; phone GPS is read once and matched to the nearest branch (haversine) → on-site / distance; late flag from office start + grace; check out (hours); end-of-day report (summary, tasks with project + hours, plan for tomorrow, blockers; draft or submit; editable for 3 days back); 14-day history. **Team today**: tiles (present, late, WFH, leave, not checked in, reports filed, off-site office check-ins), people grouped by location with state pills, location verdict, read report + leave a note, mark attendance (leave / absent / WFH …), date + branch filters. **Attendance**: month grid per person (colour per status, weekly off, missing days), present / late / leave / rate / average check-in, rate per location, export `attendance` (PDF/XLSX). **Settings** (admin): office hours, grace, report due time, on-site radius, weekly off days, require GPS for office check-ins (`db.settings` id `daily`). Branch pins come from Locations (city fallback). Staff dashboard nudge strip; bell alerts kind `daily` (not checked in, report pending, team members missing).
3. **Customer dashboard + PDF + client portal** (`routes_client_dashboard.py`): one builder feeds the internal page (`/clients/:id/dashboard`, "Client dashboard" button on the client page, `clients` perm, branch-scoped), a branded PDF (`/api/clients/{id}/dashboard/report`) and the client portal. Periods: this month, last month, last 3 / 6 months, year to date, custom. Content: KPIs (active projects, deliverables, milestones, payments, ad spend, ROAS, conversions, posts), projects with progress + next milestone, upcoming milestones, ad spend vs revenue (6 months) + campaigns, social by platform + scheduled posts, payments received, agreements, the dotindot team — never costs, margins, notes or credentials. **Client portal**: `portal_users` collection managed from the client dashboard (perm `client_portal`; generated password shown once, reset, disable, remove); `/portal/login` and `/portal` (period picker, Download PDF, change password, sign out); portal tokens are type `portal` and are rejected by every internal endpoint, staff tokens are rejected by `/api/portal/*`; deleting a client removes its logins. Login page links to the portal.
- Role-default migration generalised: `migrate_role_defaults()` runs `role_defaults_v26` then `role_defaults_v27` once each.
- CORS now exposes `Content-Disposition`, so downloads keep their real filenames in the browser.
- Optional demo data: `seed_v27.py` (not run at startup; portal demo logins `vikram@skylinerealty.in` / `hello@bombaybrew.in`, password `Client@2026`).
- Tests: `tests/test_v27_rev6.py` (28 tests, self-contained).

## v2.8 Revision 7 (9 Oct 2026) — all 4 items shipped
1. **Location-wise org chart** (`/org`): boxes can be tagged to a location (`org_nodes.branch_id`, "Location" field in the role form; empty = company-wide); people carry their home branch. New location picker filters the chart to one location (boxes there or holding people based there, plus everything above them; people from other locations hidden) and a **By location** view: Company → one box per branch (city, headcount) → that branch's departments, roles and people, with a "No location set" group when needed; location tiles show people / roles / vacancies; clicking a location opens its panel (team at the location, departments, "Add a role at …" pre-tagged). Phones get the list version. `GET /api/org/nodes` returns `branches` (headcount, head); export `org-structure` takes `branch` and adds a Location column. Deleting a branch unsets node tags.
2. **Weekly timesheets** (Daily Reporting → Timesheet, everyone; `routes_timesheets.py`, collection `timesheets`, one per person per Monday-start week): attendance per day (status, in, out, break → time at work; pre-filled from GPS check-ins) + hours by project/task with billable flag (pre-filled from daily-report task hours). Draft → Submit (from the week's last working day; every working day must be registered; hours can't be logged on leave days or in the future; leave can be planned ahead) → manager approves or sends back with a note → resubmit; managers can reopen. Nobody approves their own sheet (except super admin). Approval turns registered days without a check-in into attendance records (`source: "timesheet"`); GPS check-ins are kept. **Approvals** tab for managers (week picker, status chips, location filter, review dialog that flags self-registered days and in-times that differ from check-ins, export `timesheets`). Settings: hours per working day, approval on/off, **team cost per hour** by role (`/api/timesheets/cost-rates`, admin edit / finance read). Bell alerts kind `timesheet` (last week not submitted, sent back, N waiting). Phones get a day-by-day editor.
3. **Holiday calendar** (Daily Reporting → Holidays; `routes_holidays.py`, collection `holidays`, perm `holidays.manage`): public / company / regional (days off) and optional holidays, per location or everywhere. Month calendar with holidays, weekly offs and who's away (team for managers, self for staff), upcoming list, year list with edit/delete, paste-import ("date, name[, type]"), export `holidays`. Holidays now drive attendance: team view state `holiday`, month grid cell `holiday` (excluded from working days and rates), no check-in alerts on holidays, My day banner + upcoming holidays, staff dashboard strip, timesheet day headers. Role migration `role_defaults_v28` adds `holidays.manage` to Admin/CEO.
4. **8 new report templates** (`reports_v28.py`, grouped Money / Clients & delivery / Sales / People / Locations with a "New" badge; click a card to generate): Attendance & Punctuality (admin, PM), Timesheets & Utilisation (admin, PM, finance), Client Profitability — revenue vs expenses + AI/API usage + team cost from timesheets, margin and revenue concentration (admin, finance), Project Delivery & Deadlines — on track / at risk / late (admin, PM), Retainers & Renewals next 90 days (admin, finance, sales, PM), Cash Flow Trend with running position line chart (admin, finance), Lead Sources & Conversion (admin, sales), AI & API Costs by account / client / project / agent (admin, finance). All export to branded PDF/Excel and honour location filters. Reports page date presets now use the local date (fixed off-by-one in IST).
- Optional demo data: `seed_v28.py` (fixed-date holidays only — add festival dates from your HR list; cost rates; London/Dubai vacant roles; three weeks of timesheets).
- Tests: `tests/test_v28_rev7.py` (25 tests, self-contained).

## v2.9 Revision 8 (9 Oct 2026) — new logo & branding
- New dotindot. logo everywhere, rebuilt as vectors from the supplied artwork (`brand/`: wordmark, "D" mark and stacked lockup in colour and white; mark `#FF831F`, wordmark gradient `#FE7A18 → #FFAD42`). `DotindotLogo.jsx` now exports `DotindotWordmark`, `DotindotMark`, `DotindotStacked` (inline SVG from `brandPaths.js`).
- App: sidebar + phone header (wordmark, links home), login (white wordmark on the logo gradient with a large "D" watermark; colour wordmark on phones), client portal (stacked logo on sign-in, wordmark/mark in the header), Sales View, Settings, quote document. Brand gradient (avatars, bars, highlights) switched to the logo gradient app-wide; buttons/links keep the deeper `#F26B21` for legible white text.
- Browser/app icons: new `favicon.svg` + `favicon.ico`, `apple-touch-icon.png`, `manifest.json` (192/512 icons, theme `#FF831F`), page title "dotindot. Ops" and description.
- PDFs (`export_engine._page_decorator`, used by every export, report, quote and the client report): full-colour wordmark on a white header with a brand-gradient rule, small "D" mark in the footer. Excel: wordmark image in the top-left of every sheet (title moved to row 2, table header to row 5). Assets in `backend/assets/brand/`.
- Fixes: PDF title/subtitle overlap (leading), Cash Flow report shows its real 12-month window, "AI" category label.
- Tests: `tests/test_v29_brand.py` (logo images present in PDF + Excel exports).

## v3.0 Revision 9 (4 Nov 2026) — all 10 items shipped
1. **Super admin hard delete, anything**: every delete dialog gets a super-admin-only **Delete forever** tick (skips the 24 h recycle bin; typed DELETE) — `DELETE /api/records/{coll}/{id}?permanent=true`, bulk `{"permanent": true}`; anyone else asking for `permanent` gets 403. Workspace data manager now lists **every** collection in the database (curated + any other, except internals), with Delete forever on single/bulk deletes and **Delete all…** per module (`POST /api/workspace/{coll}/wipe`, typed `DELETE ALL`, cascades like single deletes; users keep super admins + yourself). Unmapped collections are super-admin-only. Audit: `record_deleted_forever`, `workspace_deleted_forever`, `workspace_wiped`.
2. **Map fixed, not removed**: root cause — cities missing from the dataset (Erode, Tiruppur, Trichy…) fell back to the **state capital**, so Erode branches sat on Chennai. Dataset completed (every listed city has its own pin, Tamil Nadu expanded), state-capital fallback removed, branch pins carry `pin_source` exact | city. Branch form: **Use my location** (GPS in the office), paste a Google Maps link or "lat, lng" (`POST /api/locations/parse-pin`; short links followed by hand to Google hosts only), or drag the pin. Locations page: branches on their exact pin, clients + team one marker per city (no fake offsets), banner listing branches still on a city-centre pin, unplaced list. Attendance treats a city-centre branch pin generously (no false off-site).
3. **Lead Flow** (`/lead-flow`, Growth nav + Sales tab; perms `lead_flow` / `lead_flow.manage`): `routes_lead_flow.py` — Sankey of Source → furthest stage → outcome, per-source table (leads, qualified, won/converted, value, cost per lead from matching ad spend) and leads-per-month by source. Two scopes: **our leads** (sales pipeline) and **client leads** (new `client_leads` collection: add, edit, paste/CSV import). Private **capture link** per client (and for us) — `POST /api/intake/leads/{key}` for website forms, Meta lead ads, Zapier/Make, WhatsApp tools; rotate any time. Client dashboard + PDF + **client portal** show the client's lead flow (`GET /api/portal/leads`).
4 + 9. **Support desk** (`/support`, Core nav, everyone; `routes_support.py`, collection `tickets`, numbers TKT-1001…): **Client support** — clients raise and follow tickets in the portal (Support tab: new ticket, replies, mark solved, 1–5 rating); **internal support** — any team member raises a request (IT & access, HR & payroll, finance, admin, tools…) under My requests. Desk (perm `support`): client / internal queues, assigned to me, status, priority, SLA due + overdue, assignee, category routing to an owner, internal notes never shown to the requester, reply & resolve / reply & wait. `support.manage` = assign, status, settings (SLA hours, routing); `support.delete`. Bell alerts kind `support`. Portal tokens can only open their own client's tickets.
5. **Payroll** (HR → Payroll, Incentives & bonus; perms `payroll` / `payroll.manage` / `payroll.delete`; `routes_payroll.py`): salary structures (basic, HRA, special, conveyance, other allowances; PF / ESI flags; PT; TDS; CTC split helper; every revision kept — each month uses the revision in force then), pay items (incentive, bonus, commission, arrears, reimbursement, deduction) pending → approved → into the run, **incentive plans** (monthly incentive on a target, yearly turnover bonus, sales commission, target-based salary increase — "Calculate" reads branch / company revenue or deals won and proposes items; approving an increase revises the structure), monthly **payroll runs** draft → finalise → paid (LOP days, joining/exit proration, optional LOP from attendance, salary-advance recovery from Loans, optional ledger posting), branded **payslip PDFs**, PF & ESI statutory sheet, Excel register. Statutory defaults (editable): PF 12 % employee / 12 % employer (EPS 8.33 %, rest EPF) on wages up to the **₹25,000 ceiling** (EPFO S.O. 5109(E), effective 17 Sep 2026), Labour Code rule (PF wages ≥ 50 % of fixed pay), EDLI 0.5 %, admin 0.5 %, ESI 0.75 % / 3.25 % up to ₹21,000 gross. Employees: **My HR & Payslips** (`/my-hr`) — payslip PDFs, CTC, incentives, own details, handovers, HR tasks, own onboarding / exit progress.
6. **Loans** (Finance → Loans; perm `finance.loans`; `routes_loans.py`): borrowed and lent (incl. employee advances), EMI schedule (reducing, flat, interest-only, interest-free; EMI override), repayments split into interest / principal, outstanding, interest paid this FY, next due + overdue, upcoming EMIs, payroll recovery for advances, optional ledger posting (`loan_emi`). Bell alerts kind `loan`.
7. **Investor portal** (`/investor/login` → `/investor`; `routes_investors.py`): admin page `/investors` (perm `investors*`, **super admin only by default** — location CEOs don't see it) — investors, investments (capital contribution, profit share, equity, convertible, debt, revenue share), returns paid (with TDS), valuations, updates (all or selected investors, links), investor logins, what company numbers to share (revenue, profit, clients, team, projects, pipeline). Investor sees only their own position: invested, current value (stake × latest valuation or principal for debt), paid out, multiple + XIRR, investments, payouts, company snapshot + trend, updates, **statement PDF**. Investor tokens (type `investor`) are rejected by staff and client-portal APIs and vice versa.
8. **HR hub** (`/hr`, People nav; new **HR Manager** role `hr`; perms `hr` / `hr.manage` / `hr.delete`; `routes_hr.py`): Overview (headcount by location / department, joiners & leavers, probation ends, birthdays & work anniversaries, missing documents, open onboarding / offboarding / KT, payroll status), **People** (full HR record: job, manager, employment type, probation, notice period, personal, emergency contact, documents checklist; PAN / UAN / PF / ESI / bank encrypted and masked, reveal needs manage + is logged; Aadhaar last 4 only), **Onboarding / Offboarding** checklists from editable templates (owners, due dates; offboarding lists assets to collect, opens a KT plan, F&F status, exit interview, can deactivate the login; the person and task owners see their own checklist), **Skills & training** (skill matrix 1–5, development plans linked to courses), **Knowledge transfer** (handover checklist, sessions, documents, receiver sign-off).
10. **AI settings** (Settings → AI, `/settings/ai`, perm `ai_settings`): AI providers for dotindot's own features (`routes_ai.py`). *Agent access was rebuilt in v3.4 — see below.*
- Role migration `role_defaults_v30` merges the new keys into saved role defaults (Admin/CEO gets support, lead flow, HR, payroll, loans, AI settings — not investors).
- Optional demo data: `seed_v30.py` (not run at startup; demo HR login `hr@dotindot.in` / `Dotindot@2026`, investor login `investor@dotindot.in` / `Investor@2026`).
- Hardening after an independent review: the support "assigned to me" view can't be widened with an assignee filter; nobody but a super admin can grant a permission they don't hold (so investor access can't be handed out by an admin); payslips keep only a masked UAN (full UAN only in the PF return, for payroll managers); AI filters only on fields the agent can read (no probing hidden values, no listing deleted users) and per-module hidden fields (client contact phones, exit details) are enforced; exit reason, interview notes, settlement figures and rehire eligibility stay with HR; salary-advance recovery never exceeds the month's pay; the CTC split now includes EDLI, PF admin and the Labour Code PF wage so CTC matches cost to company; search text is treated literally everywhere (no regex errors).
- Tests: `tests/test_v30_rev8.py` (38 tests, self-contained); `test_v24_rev3` geo test updated for the removed state-capital fallback.

## v3.1 Revision 10 (5 Nov 2026) — Digital Growth
**Digital Growth** (`/growth`, Growth nav; perms `growth` / `growth.manage` / `growth.delete`; `routes_growth.py`; collections `growth_accounts`, `growth_months`): tracks follower growth, views, reach and engagement month by month for every client's accounts **and dotindot's own**.
- Platforms: Instagram, Facebook, YouTube, LinkedIn, X, Threads, Pinterest, WhatsApp channel, Google Business Profile (reviews, rating, profile views, searches, calls, directions, website clicks), website analytics (users, sessions, page views, organic sessions, conversions), other. "Stock" numbers (followers, subscribers, totals, rating) are month-end levels; "flow" numbers (views, reach, impressions, interactions, clicks, watch hours) are the month's totals.
- Getting the numbers in: **Enter numbers** grid (one month, every account of a client, prefilled), **Import** (paste from a sheet or upload CSV — header aliases like "Video views", "Accounts reached", "Engagement"; month formats 2026-10 / Oct 2026 / 10/2026 / dd/mm/yyyy; dry-run check lists rows skipped and why), **AI agents** (new AI module `growth`, read + write monthly values), and **auto-sync**: YouTube (one YouTube Data API key in settings — subscribers, videos, lifetime views → month views from the month-end difference), Instagram professional accounts (Instagram Login via graph.instagram.com or Facebook Login via graph.facebook.com — followers, posts, and the month's views, reach, total interactions, link taps from account insights), Facebook Page followers. Tokens/keys encrypted, last 4 shown. Daily job 02:10 IST (`growth_sync_daily`); on the 1st–2nd it also closes last month's Instagram insights. Sync errors show on the account card.
- Views: per owner — KPI tiles (total social audience, new followers + growth %, views, engagement rate = interactions ÷ accounts reached, or ÷ views where reach isn't reported, accounts up to date), fastest-growing account, audience over time (followers or indexed growth %), views per month stacked by account, account cards (change pill, sparkline, goal progress, sync status, monthly numbers sheet). **All clients side by side** leaderboard. 3 / 6 / 12 months, ending any month (default last complete month; current month "so far").
- Reports: branded **PDF** (tiles, by-account table, audience + views charts, monthly table per account) and **Excel** (summary, by account, every monthly number with source) per owner; new report template **Digital Growth** (Reports → Clients & delivery). Client dashboard, **client portal** and the client monthly PDF get a Digital growth section (trend looks back 6 months even for a one-month report).
- Bell reminder (days 1–10) when active accounts are missing last month's numbers → opens the entry grid on the first client behind. Branch scope applies (a location user only sees its clients' accounts). Deleting a client deletes its growth accounts and numbers; deleting an account deletes its numbers.
- Role migration `role_defaults_v31`: Admin all growth keys; Social Media + Ads managers view + manage; Sales + PM view.
- Optional demo data: `seed_v31.py` (12 months for dotindot + 6 clients). Tests: `tests/test_v31_growth.py` (23 tests, self-contained).

## v3.2 Revision 11 (7 Nov 2026) — Quotations & Invoicing
**Billing** (Finance → Billing, `/finance/billing`; perms `billing` / `billing.manage` / `billing.delete`; `routes_billing.py`; collections `billing_docs`, `billing_terms`; settings doc `company`). Replaces Sales → Quotes (old quotes migrated as quotations, old routes redirect).
- **Company profile** (Settings → Company & billing): legal name, address, GSTIN/PAN/CIN/Udyam/LUT, bank + SWIFT, UPI id, logo, signature + signatory, certifications (name/issuer/number/validity/badge image), numbering prefixes, defaults (validity, due days, GST %, SAC, currency, footer note). Images stored as data URLs ≤400 KB, validated.
- **Terms library**: 28 built-in clauses across payment / scope / timeline / revisions / IP / confidentiality / cancellation / liability / ads / hosting / general, tagged by service type (web, seo, ads, social, branding, video, influencer, retainer, ai, export) and marked default-for quotation/invoice; editable, plus one-off custom clauses per document.
- **Documents**: quotation, proforma, tax invoice, credit note. INR with GST (CGST+SGST same state, IGST other state; validated against company and client state), zero-rated export/SEZ under LUT, or no tax. USD/EUR/AED/GBP/SGD/AUD/CAD with exchange rate (INR equivalent kept). Per-line SAC, qty/unit, discount %, tax %; overall discount; round-off to the rupee; amount in words (lakh/crore for INR); numbering `PREFIX/FY/0001` per type per April–March FY. Quote → proforma/invoice → credit note with links both ways; payments (part payments, method, reference, INR received for foreign), status derived (part paid / paid / overdue); duplicate; cancel. Edit locked once paid against.
- **PDF**: branded letterhead (uploaded logo or dotindot wordmark), parties + document facts, items table, totals, GST summary, **UPI QR** (`upi://pay` with exact balance + invoice number) on INR documents, bank/SWIFT block + "charges OUR" note for foreign, terms, certifications strip, signature; "Export invoice"/"Tax invoice"/"Proforma"/"Quotation" titles; Unicode-safe filenames.
- **Sharing**: share link `/share/{token}` (public, no login) shows the document, PDF and lets a prospect accept a quotation (name/email recorded, bell notification); client portal gets a "Quotes & invoices" tab (list, PDF, accept).
- Receivables summary (outstanding, overdue, ageing buckets, invoiced/collected this month, open quotes), bell alert for overdue invoices; branch scope on everything; AI module `billing` (read; secrets hidden).
- Tests: `tests/test_v32_billing.py` (19). Demo: `seed_v32.py`.

## v3.4 (15 Nov 2026) — full test pass + AI connections
**AI connections** (Settings → AI → Connections; perm `ai_settings`; `ai_connector.py`; collections `ai_connections`, `ai_conn_tokens`, `ai_activity` (90 days), `oauth_clients`, `oauth_requests`, `oauth_codes`; settings doc `ai` keeps `enabled` + `instructions`). Replaces the v3.0 module/token system (`dai_` tokens retired with a clear message; `/api/ai/v1/*` → 410).
- A connection works **as one login** — that login's role, permissions, branch scope and route checks apply to everything; changes are logged as "<name> (AI)". Only a super admin can connect an AI as someone else; an as-someone-else connection stops if the super admin who vouched for it is demoted or leaves; any connection stops if its login is closed.
- Access: Read only (GET + calculate/export POSTs) · Read & write (no deleting: DELETE, bulk-delete, purge, wipe) · Full control. Super-admin-only switches: change logins & permissions; read saved passwords & ID numbers (password reveal/copy, client credential reveal, HR reveal, PF/ESI statutory return).
- Never open to an AI: `/api/ai-*`, `/api/oauth`, `/api/mcp`, sign-in/passwords (only `GET /api/auth/me`), client & investor portals, recycle-bin restores/wipes, erasing the activity log, public website forms.
- **Claude / ChatGPT**: paste `https://dotindot.in/api/mcp` as a custom connector → OAuth 2.1 (dynamic client registration, PKCE S256, 1 h access tokens, 60-day rotating refresh tokens) → approval page `/app/connect-ai` (choose name, works-as, access; approving switches connections on if they were off). Metadata at `/.well-known/oauth-protected-resource[/api/mcp]` and `/.well-known/oauth-authorization-server[/api]` (also under `/api`).
- **Scripts / n8n / Claude Code**: access keys `dot_key_…` (shown once, SHA-256 hash stored, max 1 year, replace/pause/disconnect). `GET /api/mcp/openapi.json` lists only what the key may call.
- **MCP** `POST /api/mcp` (old `/api/ai/mcp` still answers): tools whoami, app_map, list_endpoints, describe_endpoint, call_api — every endpoint the login may use. 300 calls/min per connection; answers trimmed to 100 kB; every call (refused ones too) in Settings → AI → Activity.
- Set `PUBLIC_BASE_URL=https://dotindot.in` in backend `.env` only if the server sees a different host than people use.
**Fixes from the full test pass** (API crawl of every endpoint × role × bad input, page crawl of every screen × role, desktop + phone, existing suites):
- Team directory / profiles / logins list / `auth/me` no longer return personal HR records (address, DOB, emergency contact, bank, encrypted PAN/UAN) — that stays in HR with its own permission.
- Sign-in throttle on staff, client-portal and investor logins (8 wrong passwords per login per address, 40 per address, 100 per login in 15 min → 429).
- Lead flow: bad dates → 400 (was 500); website/webhook leads with numbers or lists in text fields no longer crash.

## v3.5 (17 Nov 2026) — clients are companies, recurring projects, MRR & ARR
- **Client = the company.** `clients.name` is the company (shown everywhere: lists, pickers, invoices, dashboards, search, exports, portal); the person is the main contact (`contacts[0]`). `company` mirrors `name` for older callers; sending person-in-name + company-in-company still works (`routes_clients.normalize_client`). Migration `clients_company_v35` converted existing clients once and refreshed every stored `client_name` copy; renaming a client keeps those copies in step. Duplicate company names are refused.
- **Projects are One-time or Recurring** (`billing_type`). One-time: `budget` = project value. Recurring: `recurring_amount` per `billing_cycle` (monthly / quarterly / half_yearly / yearly) from `start_date` to optional `end_date`; `budget` is an optional setup fee. Completing a recurring project stops its billing (end date = today). Internal projects never recur. `service` (web, software, social, ads, seo, branding, video, influencer, ai, other) is worked out from the name when left empty. Client "retainer" is derived from live recurring projects.
- **Finance → MRR & ARR** (`/finance/revenue`, permission `finance.revenue`, `routes_revenue.py`, maths in `revenue.py`): MRR today, ARR, 12-month trend, gained/lost per month (new, grew, shrank, left), MRR by client / service / branch, contracts ending in 90 days, this month's and next month's recurring bills, one-time work. **Draft invoices** turns this month's un-invoiced recurring bills into draft GST invoices (once per project per period, `recurring_period` on the invoice). CEO dashboard MRR uses the same numbers.
- Clients page: company + main contact, MRR/ARR per client, billing filter. Client page: MRR, invoiced, still to be paid, recurring vs one-time projects, Billing tab. Projects page: billing column, status chips, billing filter, MRR/ARR tiles. New-project wizard and Edit project have a Billing & dates step.
- Fixes: editing a project from the Projects list no longer blanks the screen; every page now has an error screen with Reload instead of a blank page; super admins see all expenses, can tick any project's milestones and update any training; old milestones without ids can be ticked; NaN amounts refused.

## Prioritized Backlog (post-launch ideas)
- P2: multi-currency, email alert digests, scheduled auto-generated monthly reports, quote e-signature

## User Personas
- Admin/CEO (Arjun): full access, user management, logs
- Finance (Priya): clients read, finance module (future)
- Sales (Rohan): client/project creation, leads (future)
- PM (Sneha): client/project management, credential reveal
- Employee (Karan): only assigned projects + dashboard

## v3.6 (18 Nov 2026) — location everywhere, location scores, dropdowns
- Every project, client and lead has a Dotindot location (branch). Client projects start at the client's location and can run from
  another one; moving a client moves the projects that followed it. Migration `locations_v36` fills client projects and leads.
- Scope: a person sees projects of their clients and projects run from their locations. MRR by location, compare, manager and
  CEO views use the project's location.
- Location targets (Sales → Targets → "A location"), monthly or quarterly, picked from a dropdown.
- `GET /dashboard/location-scores` (CEO: all; location managers: theirs): 0–100 per location — sales vs target 25, collections
  (invoices due in last 90 days) 25, active projects on track 25, client health 15, attendance 10; parts with no data are left
  out and re-weighted; under half the card = "early read". Shown on the CEO and manager dashboards.
- `GET /lookups` pick-lists (departments, designations, contact roles, course/partnership categories, education, subscription
  owners) — defaults plus values already in use; never built from HR personal data.
- Dropdowns: project/client/lead location, contact role, lead service, target period, HR department/designation/work location/
  blood group/gender/marital status/education/relation, hiring team/experience/location shown, course & partnership category,
  subscription owner, billing country & city, investor city. Leads export now respects location scope.

## v3.7 (18 Nov 2026) — always-active super admins, full user editing, location CEO reports
- Super admins are always active: no toggle in User Management; API, workspace edit and HR exit refuse to switch one off
  (demote first); you can't switch off or demote yourself; the last super admin can't be demoted; startup reactivates any.
- User Management → edit (pencil): name, email (login), phone, role, location, designation, department, join date, place,
  skills, bio, new password, login on/off. Only a super admin edits admin / super admin accounts (also on profiles).
- Location CEO = a person picked on each location (`branches.manager_id`; `users.ceo_of` kept in step; startup links a typed
  head name to the one active person with that name). A location CEO gets `ceo_dashboard`, lands on the CEO report scoped to
  their locations (can switch to the manager view); founder-only panels (security, renewals, critical feed) hidden for them.
- CEO report: location picker, income/expenses by location (ledger entries can carry a location; else project → client →
  company-wide), team cost from payslips, contribution; `GET /ceo/report.pdf?period=&branch=` downloads it.
- `/locations/compare` now respects the viewer's locations.

## v3.8 (19 Nov 2026) — Locations page rebuilt
- One call `GET /locations/insights?branch=` feeds the page (scoped like the CEO report; money only with ceo_dashboard /
  finance.revenue / finance.ledger). `/locations/compare` blanks revenue, pipeline and asset value for others.
- Tabs: Overview (KPIs, a card per location with score, counts, MRR, 6-month income sparkline; charts: income by location,
  clients and team, projects by status, MRR, open pipeline — each with a table view), India map (Leaflet locked to India,
  layers, city list, by-state chart), Outside India (by-country chart and country cards; nothing abroad on the map),
  Manage (cards on phones, table on wider screens; add/edit with the office pin — map only for India).
- Country = a real country name only (a region like "South" is ignored); a missing Indian state is worked out from the city.

## v3.9 (1 Dec 2026) — Tutorial: Learn dotindot, beginner to expert
- `/learn` (menu → Core → Tutorial, and the account menu): 49 lessons in four levels — Beginner (first week), Intermediate
  (doing the work), Advanced (running a team), Expert (running the company). Each lesson: why it matters, where it is,
  numbered steps using the exact on-screen labels, tips / watch-outs, and a button into the real screen.
- Lessons show only for screens the person can open (`perm` any-of, `roles`, or `when` on dashboard views), so every role
  gets its own course. Content lives in `frontend/src/pages/learn/lessons.js` — update it when a screen's labels change.
- Level checks (`/learn/check/:level`): questions tied to visible lessons, answers shuffled per question, 80% passes,
  best score kept, a pass is never taken away. Glossary of ~50 terms, search across lessons and terms, "Start over".
- Progress per login: `db.tutorial_progress` {id=user_id, user_id, done{lesson_id: first-done date}, checks{level: best,
  total, last, attempts, passed, passed_at}}. API: GET/DELETE `/tutorial/progress`, PUT `/tutorial/progress/{id}`
  {done}, PUT `/tutorial/checks/{level}` {score,total}, GET `/tutorial/team` (hr or user_management, location-scoped).
  Goes with the login when it's deleted; hidden from AI connections.
- Dashboard card nudges people with fewer than 3 lessons done (dismiss stays per browser). Learn pages load lazily.

## v4.0 (18 Dec 2026) — one-time password approvals, stay signed in, feels like an app on phones
- **Password vault: see once after a CEO approves.** Super admins and Admin / CEOs (`DIRECT_ROLES`) open passwords
  directly — eye/copy, their own login password, 30 seconds. Anyone else with `password_manager.reveal` taps
  "Ask to see" (optional reason) → a super admin, an Admin / CEO, or that entry's Location CEO (`users.ceo_of`) taps
  "Approve once" (or Decline with a note) → the asker can see or copy it **once** within 24 hours, for 30 seconds, after
  typing their own login password. A wrong login password doesn't use the approval. Nobody approves their own request.
  Direct viewers can't make requests (400). Each view, request and decision is logged and shows in the bell.
  - `db.password_view_requests` {id, entry_id, entry_name, branch_id, requester_id/_name, reason, status pending|approved|
    declined|used|cancelled|expired, created_at, decided_by/_name, decided_at, note, expires_at, used_at, used_action}.
  - API: POST `/passwords/{id}/request`; GET `/password-requests?view=approve|mine`; POST `/password-requests/{rid}/approve|
    decline|cancel`. Reveal/copy (`/passwords/{id}/reveal`) claims an approval atomically (optional `request_id`).
  - The vault list, summary, edit and delete are now location-scoped (your locations + entries with no location + your own).
  - Approvers get Vault / Requests tabs (`/passwords?tab=requests`); Location CEOs without the vault get
    `/password-requests` (menu → System). AI connections can read but never ask for or approve password views.
- **Stay signed in.** Login also returns a `refresh_token` (only its SHA-256 is stored in `db.login_sessions`, 30 days,
  sliding). The app swaps it for a new 12-hour access token when one runs out (`POST /auth/refresh`). Logout ends that
  device's session; changing your password signs out other devices (this one gets a new token); an admin resetting a
  password or deactivating a login signs out all their devices.
- **Feels like an app.** Installable (manifest with shortcuts: Check in, Claim an expense, Ask for help, Tutorial; white
  theme; maskable icon), a tiny service worker (`/app/sw.js`) that only serves an offline page — nothing else is cached,
  so deploys show up at once. Dashboard banner: Android "Install app", iPhone "Show me how" steps; account menu →
  "Install the app". Dark "You're offline" bar when the connection drops.
- **Phone details.** Call / WhatsApp / Email buttons on client and lead pages; tel: + WhatsApp links on employee and
  influencer profiles; the phone share sheet for billing links; login fields tuned for iOS/Android autofill; bigger tap
  areas for tab strips, dashboard switcher, switches, small card links ("View", "Clients →"), "Mark used", the skills
  matrix; no 9–10px text on phones; no grey tap flash or accidental text-select on nav.
- **Fix:** on phones a dialog's bottom buttons (DialogFooter) no longer ride up over the last field — the v3.4 sticky rule
  now leaves DialogFooter (`data-dlg-footer`) to pin itself.
- Tests: `backend/tests/test_v40_password_approval.py` (approval flow, scoping, bell, sessions); `test_v23_rev2` updated
  for the approval rule. Phone audit (iPhone 390, Android 412 & 360): 0 overflow, 0 errors, 0 small inputs on 70 pages.

## v4.1 (18 Dec 2026) — the ten: payments, reminders, two-step, alerts, leave, e-sign, CEO summary, receipts, GST, calendar
No new server packages: push encryption/VAPID use `cryptography`, TOTP is stdlib, email is smtplib, WhatsApp/Razorpay
are plain HTTPS (httpx), QR codes come from reportlab's encoder. Outside-service bases are env-overridable for tests:
`WHATSAPP_API_BASE`, `RAZORPAY_API_BASE`, `DOT_PUSH_ANY_HOST=1` (rig only), `UPLOAD_DIR`. New permission keys (role
migration `role_defaults_v41`): `finance.gst` (admin, finance), `leave.approve` (admin, hr), `integrations` (admin).
- **Settings → Messages & payments** (`/settings/messaging`, `integrations`): SMTP email, WhatsApp Cloud API (phone number
  ID, token, `invoice_reminder` template with 5 body values), Razorpay (key id/secret, webhook secret; webhook URL
  `/api/payments/razorpay/webhook`, event payment_link.paid), UPI on share links, reminder schedule, CEO summary, signed
  quotation options, recent sends (`db.message_log`). Secrets encrypted; only "saved"/last 4 shown. `messaging.py`,
  `routes_payments.py`, `routes_reminders.py`, `routes_digest.py`.
- **1 Payment links**: share page shows Amount due, **Pay with a UPI app** (upi:// on phones), a UPI QR (`/share/billing/
  {token}/upi.svg`) on computers, and **Pay online** (Razorpay payment link for the balance, reused while open). Paid →
  recorded once (`payments.reference` = Razorpay payment id) from the webhook or the signed return
  (`/share/billing/{token}/pay/confirm`, HMAC with the key secret + API re-check). Staff: **Online payment link**.
- **2 Reminders** (scheduler, IST): follow-ups 09:00 to each lead owner (phone alert + email); CEO summary 09:05;
  invoice reminders 10:00 — N days before due, on the due date, every N days overdue up to a limit, email with PDF +
  "View & pay" link and/or WhatsApp template; once a day per invoice (`last_reminder_on`), per-invoice switch
  (`reminders_off`), history in `doc.reminders`. Billing list → "payment reminders for today" with one-tap WhatsApp
  (wa.me) for when the API isn't connected. Runs are claimed once per day in `db.job_runs`. Super admin: POST
  `/reminders/run`. Links in messages use PUBLIC_BASE_URL, else the last public https address the app was used at.
- **3 Two-step login** (`routes_security.py`, `totp.py`): TOTP (RFC 6238, ±1 step, no reuse via last_step), 10 hashed
  backup codes, "don't ask again on this device for 30 days" (`db.mfa_trusted`, hashed device token kept per email in
  localStorage `dot_trust`), 5 tries per challenge. Required roles in `db.settings{id:"security"}` (default super_admin +
  admin) — they set it up at sign-in (QR + code). Sessions carry `mfa`; refresh is refused when two-step applies and the
  session didn't pass it. Super admin reset: POST `/users/{id}/2fa/reset`; locked out with nobody to reset it:
  `cd backend && ./venv/bin/python reset_2fa.py email@dotindot.in` on the server. Settings cards: Two-step login, Who must use two-step login (super admin).
- **4 Phone alerts** (`webpush.py`): VAPID keys made once (`db.settings{id:"push_keys"}`), RFC 8291 aes128gcm, only
  known push services; gone devices removed. `notify()` writes the bell inbox (`db.inbox`, read on open) and pushes by
  kind (approvals, leads, tasks, money, summary; per-person switches). Wired: password requests/decisions, leave
  requests/decisions, follow-ups, invoice paid online, quotation signed, CEO summary. sw.js shows and opens them.
- **5 Leave** (`routes_leave.py`, `/leave`, My HR → Leave): types with yearly days (Casual 12, Sick 12, Earned 15,
  Leave without pay), half days, per-person quotas, leave year start; working days only (weekly off + location
  holidays); approvers = super admin / Admin-CEO (in scope) / Location CEO of the person's home location /
  `leave.approve` in scope; approve marks `daily_reports` (leave / half_day + leave_id, skips checked-in days);
  cancel clears them; payroll `_attendance_lop`: unpaid leave 1 (0.5 half), paid leave 0.
- **6 E-signature** (`esign.py`): accepting on the share link / portal = signing (name, designation, drawn or typed
  signature PNG ≤150 KB, consent) → `doc.signature` {image, name, email, designation, signed_at, ip, device, via,
  SHA-256 fingerprint of number/date/lines/totals/terms}; signed block on the PDF. Then (setting `quotes.auto_project`)
  client from lead/billing details if needed, project (value = taxable, deliverables = lines, `source_quote_id`), lead
  → won. Staff "Mark accepted" also creates the project.
- **7 CEO morning summary** (`/ceo/daily-summary`, CEO dashboard "Today's summary"): money in yesterday, owed, overdue,
  signed quotes, new leads, follow-ups, attendance yesterday, on leave today, approvals waiting, late projects —
  per `ceo_scope`; pushed + emailed at 09:05 to Location CEOs (and super admins, company-wide).
- **8 Receipt reading**: POST `/finance/expenses/scan-receipt` (photo → straightened, ≤1800 px JPEG, saved; read by the
  configured AI provider via `routes_ai.llm_read_image` (vision model)) → amount, date, vendor, GSTIN, GST, bill no.
  Expenses gain `vendor`, `vendor_gstin` (validated), `gst_amount`, `invoice_no`. Storage falls back to local disk
  (`UPLOAD_DIR`, default backend/uploads, git-ignored) when the hosted store isn't configured or fails.
- **9 GST returns** (`/finance/gst`, `routes_gst.py`): month or FY quarter; GSTR-1 JSON (gstin, fp, b2b, b2cl (>₹1 lakh
  inter-state unregistered), b2cs, exp WOPAY, cdnr, cdnur, hsn{hsn_b2b,hsn_b2c}, doc_issue) and an Excel workbook in
  the offline tool's sheet layout + GSTR-3B + checks. 3B ITC from approved expenses with vendor GSTIN.
- **10 Calendar** (`routes_calendar.py`): private ICS link per person (hash stored, shown once, resettable):
  follow-ups, milestones / project end dates, own leave, location holidays, invoice due dates (billing). Google
  "Add" link (`render?cid=webcal://…`), Apple webcal. Lead page: Add to Google Calendar for one follow-up.
- AI connections: no access to security, messaging, push, inbox, calendar, payments; can't send reminders or links.
- Tutorial: +10 lessons (ask leave, phone alerts, two-step, calendar, signed quotes, get paid, approve leave, morning
  summary, GST returns, messages & payments), receipt scanning in the expense lesson, 2 new beginner check questions.
- Tests: `test_v41_messages_payments.py` (11), `test_v41_people_docs.py` (9); older acceptance tests now sign.

## v4.2 (18 Dec 2026) — website: every service listed plainly, E-commerce Management added
- **Ten services in three practices** (`website/src/content.mjs` → `practices`, each service has `group`):
  Marketing — Performance Marketing, Social Media Management, SEO & AI Search Optimisation, Influencer Marketing (new);
  Technology & e-commerce — E-commerce Management (new: Shopify/WooCommerce stores, Amazon/Flipkart/Meesho, listings
  and A+ content, pricing and promotions, order/returns coordination with the client's logistics partner, marketplace
  ads, account health, monthly channel report; no warehousing), Website Design & Development, ERP & Custom Software
  (new), AI Automation & Chatbots; Creative — Branding & Design (was "Logo, brand & video"), Video Production (new).
- Copy rewritten in a formal register: no slogans/taglines; service pages read Overview → Approach → Illustrative
  example (hypothetical, no client claims) → Deliverables → What we need from you → When this service fits →
  Timeline → FAQs → Technical scope → Related services (same practice first) → Request a proposal (service preselected).
- Home: the scroll story (orange full stop, word-by-word statement, services reel of dots) and the mouse-following
  dot are gone; a plain "Services" section lists all ten by practice. Services page: full catalogue with what each
  covers, "Find the right service" (objective → service), "Terms explained", "How engagements work". Mega menu,
  phone menu, footer, market pages and the contact form's "What do you need?" (optgroups) use the same groups.
- `/services/brand-video/` → 301 `/services/branding-design/` (web_static `OLD_SITE` on the public host, `.htaccess`).
- Share images re-rendered for the ten services, Services and Home; `node og.mjs --html <dir>` writes the cards as
  HTML when Node Playwright isn't installed.
- Dot: six starters (adds Sell online, Business software); guided chips list every service incl. E-commerce.
- App: project service `ecommerce` ("E-commerce"; inferred from e-commerce/Shopify/WooCommerce/marketplace/Amazon/
  Flipkart/Meesho before "web"), billing service tag `ecommerce`, MRR by service and recurring drafts follow it.
- Tests: `test_v42_services.py` (5).

## v4.3 (21 Dec 2026) — CAC report, MRR & ARR report, a visual CEO report
- **Shared maths** (`backend/unit_economics.py`, no routes): `acquisition()` — marketing spend (ledger category marketing,
  location via `tx_location`; company-wide spend only when no location is picked), sales team pay (payslip employer cost,
  role `sales`, home location; only for users with `payroll`), customers won (leads Won in the period; converted into a
  client that existed before the win = repeat business, not counted), CAC, fully loaded CAC, payback (CAC ÷ new
  customers' average MRR today), deal value per ₹1, 12-month trend, by source / channel (expense → campaign channel) /
  location. `mrr_period()` — month-end snapshots, start/end MRR, new / grew / shrank / lost, NRR, GRR, logo churn, ARPA,
  bridge, by service / location / client, contracts ending in 90 days.
- **Reports → Money** (`backend/reports_unit.py`): "MRR & ARR" (`mrr-arr`, roles admin/finance + `finance.revenue`) and
  "Customer Acquisition Cost (CAC)" (`cac`, roles admin/finance/sales + `finance.marketing`). New badge moved to these.
  Builders may take `user` (`NEEDS_USER`). Reports return `notes` (how the numbers are worked out); summary items take
  `note` and `tone` (good/bad). `/reports?t=<key>` opens and runs a report.
- **One chart spec for screen and PDF**: `{type line|area|bar|stacked|hbar|bridge|donut|meters|heat, title, sub, data,
  keys, names, colors, fmt money|pct|num, wide}`. Screen: `components/ReportChart.jsx` (`SpecChart`, `ReportChartCard`,
  `Sparkline`, `ShareMeter`; donut drawn as a segmented bar). PDF: `backend/pdf_charts.py` (reportlab vectors, validated
  palette, rounded data ends, hairline grid, selective labels). `build_pdf(..., charts=, notes=)`: tiles with notes, then
  charts two to a row, tables, notes. Every report PDF now carries its charts; existing chart specs got `fmt`.
- **CEO report**: PDF = headline tiles with ▲/▼ vs the period before + charts (income & expenses, margin, MRR, MRR
  bridge, pipeline by stage, CAC by month, location score, clients & team meters, location score heat strip, income by
  region) + notes; no tables. Screen: tiles with 6-month sparklines and share meters, no dual-axis chart, bridge,
  ranked bars for pipeline / regions, income vs pipeline per location, "Show as table" on every chart; CEO extras use
  share bars. `/ceo/dashboard` adds `mrr.bridge/start/net_new/growth_pct/nrr_pct`, `cac.trend/repeat_deals`;
  `margin.trend[].margin_pct` is null for months without income.
- Tutorial: CEO lesson updated, new lesson "Read the MRR & ARR and CAC reports" (60 lessons).
- Tests: `test_v43_unit_economics.py` (10).

## v4.4 (21 Dec 2026) — Team chat (like Odoo Discuss: talk + meeting links, no files)
- **Backend** `routes_team_chat.py`, permission `chat` (every staff role; `role_defaults_v44`; Settings → Role permissions
  label "Team chat"), `/api/team-chat/*`. Collections chat_conversations (channel | direct; members, formers, admins,
  reads {uid: seq}, muted, hidden, key = sorted member ids for direct; one `everyone` #general), chat_messages (text |
  meeting | system; seq, rev, mentions, meeting {provider, label, url, title}, soft delete), chat_prefs (meeting_url,
  alerts all | mentions | none), chat_presence (at, chat_at, open), counters `team-chat`.
- **Delivery**: one counter numbers every change (`rev`); `GET /team-chat/updates?after=&wait=20&open=&away=` long-polls
  (in-process wake + 2 s DB re-check for other processes), replies repeat a 25-rev look-back and the app merges by id
  (newer rev wins) and heals every 12th round. Works through the existing nginx (no WebSockets needed).
- **Rules**: members read; public channels readable before joining; private channels and DMs only by members (admins
  can't read others' DMs); a channel you left or were removed from sends only {id, member: false}; channel admins
  (creator, super admin, Admin/CEO) rename / describe / make private / archive / remove people / delete others'
  messages; anyone in a public channel can add people. Text ≤ 4000, edit/delete own. Search over your conversations.
- **Meetings**: Google Meet (open meet.google.com/new, paste the link), Zoom, Teams (paste; URLs validated per app),
  Jitsi (link made instantly), or "my meeting link" saved in Chat settings → a meeting card with Join / Copy link.
- **Phone alerts** (Web Push, alert kind `chat`): direct messages, @mentions and meetings (or all / none per person);
  never to someone who has chat open (polled in the last 35 s) or who muted the conversation. Bell inbox untouched.
- **App**: `/chat` (lazy) — conversation list (channels, direct messages, search people / channels / messages) and the
  conversation (day lines, "New" line, @mention picker, links, meeting cards, Seen in 1:1, edit/delete, details sheet:
  members, mute, leave). Full-bleed layout; on phones `/chat?c=<id>` takes the screen and the tab bar steps aside.
  Unread badge: top bar, menu item and phone tab bar ("Chat") via `lib/chatUnread.js` (one 30 s poll, instant from the
  chat screen). AI connections are refused on /api/team-chat. Tutorial: "Chat with your team" (61 lessons).
- Tests: `test_v44_team_chat.py` (9).

## v4.5 (21 Dec 2026) — Tasks & follow-ups in Team chat
- **What**: any message can become a **task** (what, for whom, due date + optional time, notes) or a **follow-up** (come
  back to it at a set time): ⋯ → Make it a task / Follow up, the **Task** button in a conversation, or New → New task or
  follow-up. Given to someone else → a card in that conversation (from Tasks: in your direct messages with them) with
  Mark done / Later / Edit; given to yourself → only on your list (and your managers'). Assignee must be in the
  conversation. Ticking off posts a one-line note; reassigning, editing and removing keep the card in step.
- **Backend** `routes_chat_tasks.py`, collection chat_tasks {kind task|followup, title, notes, assignee_id, created_by,
  watchers, due_date (India), due_time, due_at, remind_at, reminded_at, status open|done, done_at, done_by,
  conversation_id, source {message_id, author_id, text, seq}, card_message_id, card_seq, rev, deleted}; card messages are
  kind `task` with a `task` snapshot. `/api/team-chat/tasks` (POST create; PUT {title, notes, assignee_id, due_date,
  due_time, status}; DELETE; GET ?who=me|given|<person>&status=open|done), `/team-chat/tasks/team?branch=` (each person:
  open, overdue, today, done this week), `/team-chat/tasks/remind-now` (super admin). Bootstrap/updates carry `tasks`
  (same rev counter, live); `/team-chat/unread` adds `tasks_due`.
- **Rights**: the person, whoever gave it and admins tick it off; whoever gave it (or an admin) edits / reassigns /
  removes; the person can move a follow-up to later. New permission **`chat.team`** (`role_defaults_v45`: every role
  with `daily_reports.team` — admin, PM, HR): each person's list in their locations — the task, never the chat around it
  (source / conversation hidden unless the viewer can read that conversation). AI connections refused (/api/team-chat).
- **Alerts** (bell + phone, alert kind `tasks`): when given (and when reassigned), tasks on the morning they're due
  (09:30 India time, or 30 min before an earlier time; none if given on the day), follow-ups at their time, the giver
  when it's done, the person when it's reopened. Scheduler job `chat_task_reminders` every minute (claimed atomically).
- **App**: Tasks & follow-ups row at the top of Team chat (overdue / due today count) → `/chat?view=tasks` (`&t=<id>`):
  For me · Given by me · Team (managers: location filter, each person → their list, + Task); Open / Done; grouped
  Overdue / Today / Coming up / No due date; tick with Undo. Bell icons task / task_done / reminder. Tutorial lesson
  "Give tasks and follow-ups in chat" (62 lessons).
- Tests: `test_v45_chat_tasks.py` (8).

## v4.6 (24 Dec 2026) — Domains & hosting: renewals, health, usage, backups, security, alerts, provider accounts, AI agents
- **What**: one place (Operations → Domains & hosting, `/infra`) for every domain and website, hosting plan, server (VPS) and
  other renewing service, ours and clients'. Adding a domain is typing its name: registry (RDAP, WHOIS fallback), DNS, SSL,
  registrar and the website are looked up and watched. Tabs: Overview, Domains, Hosting, Servers, Email & other, Alerts,
  Connections; `/infra/:id` has renewal, 90-day uptime, response time or CPU / memory / disk, SSL, DNS, services, backups, a
  security checklist with fixes and a score (A–D), the sites on a server and its story. Shown on the client's page too.
- **Backend**: `infra_checks.py` (outside checks, no database: connects only to public addresses, one pinned IP per check),
  `infra_rules.py` (pure: checks → score, conditions → alerts), `infra_providers.py` (Hostinger, GoDaddy v3, Cloudflare,
  DigitalOcean; GET only), `infra_core.py` (engine, alerts, webhooks, jobs), `routes_infra.py` (`/api/infra/*`),
  `reports_infra.py` (report template `hosting`), `assets/infra/{install,agent}.sh`. Collections infra_items, infra_points
  (8 days), infra_days (400 days), infra_alerts, infra_log, infra_accounts (token encrypted), infra_hooks (secret encrypted),
  infra_keys (hashes only), infra_jobs; settings id `infra`.
- **Jobs** (scheduler.py, claimed so one process runs each): every 5 min websites + silent servers (two misses about a minute
  apart = down; nothing is called down while our own server has no internet), hourly at :17 provider accounts, daily 05:32 IST
  registry / DNS / protections (open `.git` / `.env` looked for weekly, daily while open) and clean-up.
- **Alerts** (kind `infra`; bell, phone, email for urgent ones, webhooks): renewal steps 30/14/7/3/1 days and late, down and
  back up, SSL (warns at a quarter of the certificate's life, max 21 days), nameservers / mail / transfer lock changed (stay
  until someone says it's fine), registry hold, private files open, backup late or failed, malware, disk (with "full in N
  days"), CPU / memory high, services down (stopped ≠ crashed; "It's meant to be off" mutes one), database port open, server
  silent, updates waiting, system / PHP out of support, provider can't sync, token ending. To the person responsible, and
  warnings and worse to everyone with `infra.manage` there. Take / hand back / snooze / done. Quiet hours 21:00–08:00: only
  urgent ones, the rest wait. One live alert per item and problem.
- **Servers without a provider**: read-only bash agent, installed with a one-time code (1 h) that is swapped for the server's own
  key (`srv_…`, root-only file); systemd timer or cron every 5 min; `--show`, `--now`, `--uninstall`. Answers are ignored, so it
  can't be used to run anything. Backups: provider, agent folder, a private backup address (`bk_…`) or by hand; restore tests.
- **Money**: price, cycle, who pays (us / rebill / client); "It's renewed" moves the date on, can post to the ledger, and a linked
  Finance subscription follows (and then stops its own bell reminder).
- **AI agents**: AI connections (key and OAuth) can be kept to chosen **areas**; MCP tool `hosting_status {name?, days?}`.
  Refused to every AI: provider accounts, webhooks, alert settings, server keys, backup addresses, running jobs.
- **Rights**: `infra` (see: admin, PM, finance), `infra.manage` (admin, PM), `infra.delete` (admin); `role_defaults_v46`. Location
  scope everywhere; provider accounts, webhooks and settings need every location.
- **Also fixed**: the bell's contract and follow-up reminders and the dashboard's client and project counts now respect a person's
  locations; mail titles are escaped; the page no longer loads Emergent's script and session recorder (left over from the
  first version).
- **Limits**: dotindot can't report its own server being down. Hostinger's API doesn't say how full a shared hosting plan is, so
  that number is typed in. GoDaddy needs a Personal Access Token (the old key + secret is being retired).
- Tutorial: "Keep domains, hosting and servers healthy", "Connect providers, servers and AI agents" (64 lessons).
- Tests: `test_v46_infra.py` (28). Rig stand-ins for providers, registry, DNS, websites and webhooks: qa/rig_infra.py.

## v4.6.1 (24 Dec 2026) — a complete check for errors
Everything was checked end to end: code, every address as every role, every screen on computer and phone, every button, the public
website, the client and investor pages, the upgrade from v4.3, a failing server, a slow line, three years of data. What it changed:
- **What comes in** (`input_guard.py`): impossible dates and months, NaN / huge numbers and hidden characters are refused with a
  sentence. **One Indian clock** (`clock.py`; `src/lib/dates.js`): "today" and "this month" are India's everywhere. Update bodies
  derive from their create model (`changes.py`), so an emptied box is saved empty.
- **Locations** (`scope.py`, one place for every rule): someone limited to locations gets those only, in lists, totals, downloads,
  reports, the bell and by address. Company-wide modules (GST, payroll, loans, budgets, subscriptions, API credits) switch off with a
  limit unless given (`permissions.WHOLE_COMPANY`). A location can't be deleted while it's somebody's only one; deleting it unlinks
  everything that points to it (its targets and own holidays go) and restoring puts it back.
- **Deletes**: every delete button goes to Recently deleted with what belongs to the record (`routes_records.hard_delete` is the only
  way, also for the workspace manager). An expense, API top-up, payroll or loan repayment takes its own ledger entry along; a deleted
  payroll releases its bonuses and loan deductions. Restoring never overwrites what somebody changed meanwhile.
- **Once means once**: requests that change the same record wait for each other (`one_at_a_time.py`, in memory, so the app must stay
  one process), and in the browser a second tap joins the first request (`src/lib/latest.js` `withOnce`). Answers that overtake each
  other when a filter is changed quickly are dropped (`{ latest: true }`, `useLoad`), and side panels never show or save over the
  record that was open before.
- **Billing**: a quotation the client accepted can't be changed or reopened (duplicate it); a copy or conversion takes the content
  only (`CONTENT`), never the signature, payment link or reminders. New documents wait for the standard terms.
- **What is left to pay** (`settling.py`, the only place that works it out): an advance recorded on a proforma moves to the invoice made
  from it; an issued credit note comes off its invoice (`credited`, status `credited`; never more than the invoice was for). Deleting or
  cancelling the invoice opens the quotation or proforma again, with its payments; restoring turns it back. A quotation expires on its
  date for the client too, not only once somebody opened the list. Online money lands on the document that counts, an open Razorpay link
  is closed when the amount changes, and money that came in twice is told to the people who look after billing.
- **People and pay**: a day somebody worked isn't a leave day (nor loss of pay); leave over New Year uses each year's allowance;
  a finalised or paid payroll month takes no new bonuses; salary advances are taken when an instalment is due, not before, and not
  again when paid by hand; the last loan instalment takes the rounding; exits can't be closed half-way, and what was handed out later can
  be ticked off. Tickets asked again get a new answer time, and the clock stands still while they wait for the person who asked.
- **One figure everywhere**: a location's revenue is the same for the Locations page, the
  CEO report, its manager and incentives; money for a client's project is that client's money (`locations_util.with_client`); the CEO
  report compares the month so far with as many days of the last one. A budget or target set again replaces the first. Subscriptions roll
  to their next renewal (`routes_finance.roll_renewals`), so the reminder comes every time.
- **Locations' Staff** change, convert and delete only their own clients, projects and leads (as Access control says), and the app offers
  the buttons only where they work (`useAuth().mayChange`). After signing in the app knows the person's locations at once.
- Ad numbers are entered as what came since the last entry; the form says so. "Branch" is "location" in every text, and names like
  LinkedIn, HR or AI are spelled right (`plain.words`, `labelize`).
- **When the server can't be reached**: nobody is signed out; the app says so and opens by itself when it's back (`NoServer.jsx`),
  pages show a bar with Try again, clients and investors get `CouldntLoad`. Tabs left open across a deploy keep working
  (`web_static.py` falls back to `build.prev` / `dist.prev`; `App.js` `page()` reloads once).
- **Website assistant**: a question, a service or "no" is no longer taken for the visitor's name; the money answer only comes to
  questions about money.
- An index that can't be made is a line in the log, not an app that won't start (`database.ensure_index`). Other services' errors are
  sentences (`plain.py`). `copyText` says "Copied" only when it was. HR can edit training courses.
- **Not changed, by design**: payments recorded on invoices don't reach the ledger by themselves (lesson "The ledger").
- Tests: `test_v461_error_check.py`, `test_v461_locations.py`, `test_v461_once.py`, `test_v461_settling.py`,
  `test_v461_people_money.py`; `tests/conftest.py` sets India time.

## v4.6.2 (25 Dec 2026) — found while making a preview of the new version
- **The top bar stays** when a page is scrolled, on phones and computers (search, chat, bell, the "You're offline" notice). `body` had
  `overflow-x: hidden` next to `html` since September, which made it a scroller of its own, so nothing `sticky` worked: keep `hidden`
  on `html` only and `clip` on `body` (`App.css`).
- **A page opens at its top**, however far down the one before it was (`AppLayout`; Back is left to the browser).
- **Links from the bell** also work when their page is already open: tickets nobody has, My HR → Leave, the morning summary (read the
  address with `useSearchParams`, not once at the start). "5 follow-ups today" opens at the follow-ups.
- **Phones**: New quotation / invoice has no empty gap at the top and its last field isn't under the two buttons (`PhoneActionBar` goes
  last on a page); a grid with one column is never wider than the screen (seen on MRR & ARR); the asset types stay inside their card.
- **Side panels** (a person, a ticket, a loan, an investor …) reach the bottom of a phone's screen, and the close button has its own
  corner: it lay over "Edit" and "Statement". `SheetHeader`'s first row leaves room for it, so keep that row first.

## v4.7 (25 Dec 2026) — an assistant in every client's login, in 13 languages
Asked for: "Each customer should have an AI chatbot inside their login" and "Regional languages support by the AI chatbot, also
understands the language".
- **What the client gets** (`components/assistant/*`, in `/portal`): the button "Ask Dot" on every tab, a card on Overview until it was
  used once, and a window (full screen on phones, a corner on computers; `#ask` in the address, so the phone's back button closes it).
  They write or speak (the browser's own speech recognition, where it has one) in any language; also Tamil, Hindi … typed in English
  letters. The language menu fixes one language; **The language I write in** follows them.
- **What it answers from** (`routes_portal_assistant.client_facts`): only what this client sees in their login: projects, milestones,
  bills, quotes and agreements to sign, results, social posts, team names, their tickets. Never costs, budgets, notes, credentials or
  internal ticket notes; the client id comes from the login, never from the question.
- **With an AI key** (Settings → AI; its own provider and model can be set) it understands any question. **Without one**, or when the
  provider fails or a limit is reached, `basic()` answers the common questions (to pay, projects, results, quotes, agreements,
  reports, tickets, team) from the same records in the same 13 languages. So it never says "try later".
- **Languages** (`backend/languages/*.json`, `regional.py`): English, Hindi, Tamil, Telugu, Kannada, Malayalam, Marathi, Bengali,
  Gujarati, Punjabi, Odia, Assamese, Urdu. One file per language: every sentence, month and the beginnings of words per subject, in
  its own letters and typed in English letters. To add one: copy `en.json`, fill every key, add it to `ORDER`; the tests check that
  nothing is missing. The sentences were written by the AI: **have a native speaker read each file once**.
  How well it understands without an AI key, measured on 107 everyday questions it wasn't prepared for: 93 right, 11 "I couldn't find
  the answer, shall I send it to the team?", 3 on the wrong subject. `tests/how_people_ask.txt` holds 539 such questions; add the ones
  it gets wrong there, then the missing word to the language's file. A phrase outweighs a word (`subject`): "the form on the website
  isn't working" is something to repair, not a question about the website project.
- **Honest**: amounts of ₹100 and more in an AI answer that aren't in the client's records get "Please check the exact
  amount in your bills" under them (`amounts`). It can't change, promise or approve; requests become a ticket **only when the client presses Send**
  (`/portal/assistant/ticket`), with an internal note for the team: the conversation, and an English translation when AI is on.
- **Limits**: 10 questions a minute per login; AI answers per person (40) and for everyone (400) a day, then it answers without AI.
  Card numbers are masked before they are kept or sent.
- **For the team** (Clients → Client assistant, `/clients/assistant`): conversations (with "In English"), which clients have a login,
  a switch per client, **Try it** as any client (nothing kept), how it answers. Reading needs `client_portal` or `support` and stops at
  the person's locations; setting it up needs `ai_settings`; AI connections can't change it. Conversations go with the login or client
  that is deleted (`portal_chats`; usage in `portal_chat_usage`; settings `settings {id: "client_assistant"}`).
- **AI in general** (`routes_ai._ask`): newer models think before they write and that counts toward the limit, so short answers came
  back empty: 4,000 tokens more room, low effort for Claude, and a second try without both when a provider refuses them (400). The
  default Claude model is `claude-sonnet-5-6`.
- **Test key** (Settings → AI → AI providers; runs by itself after a new key is saved) asks the model a real question, so a key without
  credit or an unknown model shows at once, in the provider's own words and never with the key (`_why`).
- **Website → Publish** builds into `dist.app` (`routes_website.py`). It used `dist.new`, the same folder as `deploy.sh`, so a publish
  during a deploy failed half-way (seen live on 21 Dec).
- Tests: `test_v47_client_assistant.py`. It needs the stand-in for the AI (`STUB/assistant`, `STUB/_ai`) of the test server.

## v4.8 (25 Dec 2026) — six things that run by themselves
Asked for: "Complete the all 6" (after "What other features needed"). How each works in detail is at the top of its backend file.

**1. Maintenance plans** (`plans.py`, `routes_plans.py`, Finance → Maintenance plans)
- What a client pays again and again. Every period is billed once, on its day or some days before, at 9:30, as a draft or sent with a link to pay
  (`plan.auto`; for stages `project.stage_bills`). New price from the next bill, or "it was always this"; pause, go on, end, bill now.
- `plans.as_projects()` turns plans into rows of recurring projects, so MRR, ARR, locations, CEO pages and the MRR report count them without knowing.
  A plan that comes from a project's repeating fee takes that fee over (`project.plan_id`). "Check and start plans" lists fees nobody bills any more.
- `billing_auto.py`: who a bill is for, which tax, sending it. **Bills nobody types in carry GST only when the company has a GSTIN.** A bill is
  marked sent only when it really went out; otherwise it stays a draft and says why.

**2. Stages, approval, extra work** (`stages.py`, `routes_stages.py`, `components/stages/*`, project page; `/approve/<token>`; client login)
- A milestone can carry an amount and wait for the client's yes; the yes finishes the stage and makes its bill, once. "Ask for changes" comes back with
  their words. A yes by phone can be written down. Extra work gets a price and days, and becomes a stage after the yes; clients can ask for it too.
- Approving is a deliberate tap on the page: opening the link (also by a mail scanner) changes nothing.

**3. Nightly backup** (`backup.py`, `backup_file.py`, `s3_store.py`, `restore_backup.py`, Settings → Backups, super admins only)
- 01:30 India time: database, uploaded files and `CRED_ENCRYPTION_KEY`, sealed so that only the backup password opens it (the server keeps the public half
  of a key made from it, never the password). Opened and counted after making, sent by email and/or to S3 storage, two more tries, then the bell.
- Email is limited to 18 MB: bigger backups go without the uploaded files and say so; online storage has room. Seven stay on the server (`backend/backups`).
- **Way back**: `restore_backup.py FILE --check`, then without it, with the app stopped. Tried on an empty and a full database here, not on the live server.

**4. Welcome form** (`welcome.py`, `welcome_questions.py`, `routes_welcome.py`, `/welcome/<token>`, Clients → Welcome forms)
- One private link in English or Tamil: business, people, GST (number checked) and address, brand and files, logins, own questions. Saved part by part.
- Empty client fields are filled in; what differs waits for "Use theirs / Keep ours". Logins go straight into the password manager, encrypted.

**5. Dot on WhatsApp** (`wa_chat.py`, `routes_whatsapp.py`, `meta_api.py`, `routes_meta.py`, Core → WhatsApp)
- One address for everything Meta sends: `/api/intake/meta`. Signed with the app secret or refused; kept first, dealt with afterwards; each message once.
- Only contacts let in under "Who can ask" (`clients.wa_people`) hear about an account, and only while the number is still on that client. Two companies on one
  number: Dot asks which. Others: a contact is told the team answers; an unknown number becomes a lead (source `whatsapp`).
- Letting somebody in, or connecting a chat to a client, sends what they asked before to Dot, so they needn't ask twice (`go_on`): only within the 24 hours, and
  not when one of us has the chat. While WhatsApp hides a person's number, the chat itself remembers its client (`wa_chats.linked`).
- A person who answers makes Dot quiet in that chat for the hours in the settings. Free text only within 24 hours of their last message (`window`).
- Voice messages are written down with OpenAI (`gpt-transcribe`) or Gemini, when such a key is there. People can hide their number behind a username
  (Meta then sends `user_id` only): they're connected by hand.
- A number works here or in the WhatsApp app, not in both. Meta's prices are not in the code except one line on the set-up page (December 2026).

**6. Ad leads** (`ad_leads.py`, `routes_ad_leads.py`, Sales → Ad leads)
- Facebook/Instagram lead forms → Sales, or a client's leads (with an email to them). Meta's news brings a lead in seconds; every 10 minutes each page's forms are
  looked at for missed ones; a lead that can't be fetched is tried nine times within about eight hours, and gets a fresh start as soon as the forms can be read
  again, a new key is saved, or somebody taps "Look for leads now". `ad_leads_in.id` is Meta's number for the lead: never twice.
- Needs a system-user token with `leads_retrieval, pages_show_list, pages_read_engagement, pages_manage_metadata`. Pages of clients: assigned to our business
  at Meta. Meta may want App Review for pages that aren't ours.
- `new_leads.py`: whoever gets in touch by himself is one lead (same phone or email while the first is open: added to it), and people are told. Website, chat and
  capture-link leads are announced too now; they were silent before.

Around them
- **The bell**: what just happened first (newest on top), then what is overdue (oldest on top); a site that is down stays first (`routes_misc.notifications`).
- `messaging.py`: errors say "Meta said: …"; templates `new_invoice`, `approval_request`, `welcome_form`, `lead_hello` are optional; WhatsApp Business Account ID is
  needed for receiving; default API version v25.0.
- **Website → Publish never worked on the live server** (12 of 12 tries, 10 Nov to 25 Dec): the build went well ("built 46 pages") and was thrown
  away. The same message comes here when the exit code gets lost: whoever starts the app ignores its children (SIGCHLD), and Python then reports 255. That is
  the likely cause there; look at the page after the first publish with v4.8. `publish()` now goes by the build's own last line
  ("built 49 pages"), and `server.py` listens to its children again. `test_v48_publish.py` starts the app the same way.
- **Timed jobs** (`scheduler.at`) are in UTC whatever clock the server is set to. A `CronTrigger` made without a time zone takes the server's.
- **Who is told** (`messaging.users_with`, `bill_people`): only people who can open the record. `branch_id=None` means "it has no location", so only
  people who see every location hear about it. The bell's signed quotations, Messages & payments → Recently sent, and "Recent activity here" keep to a
  person's locations too.
- A paid invoice with a credit note afterwards has a negative balance ("To give back"); it isn't overdue and isn't netted against other bills.
- New kinds of records are registered in: `server.py` (router, indexes), `permissions.PATH_PERMISSIONS`, `scope.PLACED/RECORDS`, `routes_workspace`
  (COLLECTIONS, DEPS), `routes_records.DELETE_KEYS`, `ai_connector.AREAS` and `refusal()`. Do the same for the next one.
- Seven lessons, seven questions and six glossary terms; privacy page: WhatsApp, forms on Facebook/Instagram, the welcome form.
- **Tried only against stand-ins** (`tests/pretend_meta.py`, a small S3 server, a mail catcher): WhatsApp, Meta, speech, S3, email. The first real message, lead and
  backup should be watched. The Tamil of the welcome form and approval page, and the new WhatsApp sentences in 13 languages, were written by the AI: have a native speaker read them.
- Tests: `test_v48_plans`, `_stages`, `_backup`, `_welcome`, `_whatsapp`, `_ad_leads` (the last two start their own copy of the app: `own_server.py`, needs a real MongoDB).

- Tests: `tests/test_v48_*.py` (`_places`: who sees and hears what, per location). They start their own server (`own_server.py`) and need `TEST_MONGO_URL`.

## v4.9 (26 Dec 2026) — the website, redesigned from scratch
Asked for: "completely redesign the complete website, it should completely make understand the customers why us and what we do and our experience in a semi corporate style".
Answers from Prathipan: three clients could be named (since v4.13 none is); no people by name; working since 2020, everyone skilled and trained to work with AI.

**The idea.** One orange line, "From the first click to the final invoice", with four stations: marketing & content, e-commerce & websites, AI automation, ERP & business software.
It says what we do (all ten services sit on it), why us (one team for the whole line) and shows it (each station has a real screen). See `website/README.md` for the pages.

**Truth rules** (keep them)
- Every claim can be checked on the site itself. No invented numbers, quotes, clients or results. "Set up to work with companies abroad", not "clients in 11 countries".
- A client is named only with permission (since v4.13: never). The assistant is told not to guess who it is.
- Screens are real, taken from the systems with sample data. Never use a customer's real details.
- Copy: plain and professional, British English, sentence case, no em dashes, no slogans in headings.

**Our work = projects** (`site_cases`, kind `cases`; they were "case studies")
- `website/src/projects.json` ships nine. `_seed_projects` turns them into rows once (`site_settings.seeded_project_slugs`, claimed one by one with `$ne` + `$addToSet`, so two requests can't add one twice).
  A row the team edits, hides or deletes stays that way; one nobody touched (`created_by` "website", `updated_at` = `created_at`) follows the file after a deploy. Articles work the same way now.
- `slug` is made once from the client's name and kept. `services` are slugs of the ten (the list in `ContentTab.jsx` must equal `content.mjs`; a test checks it). `scope` is one line per part.
- Pictures and logos of the built-in ones hang on the slug (`BUILT_IN` in `build.mjs`); an uploaded picture goes first. The editor shows them (`site_pictures`).
- `build.mjs` counts from the projects shown: the figures in the hero, the industries, the logo wall, the proofs under "Why dotindot" (`why`, with `without` as a fallback).
  With no `projects` key in content.json (first deploy, before the app restarts) the built-in ones are used.

**The assistant without an AI key** (`routes_chat._from_site`): answers from `site-index.json` (experience, reasons, price, contract, place, time zones, currencies, each service, markets, jobs, glossary).
"Yes" only where the site says so; being set up to work in a country isn't having clients there. GST, tax, legal and "how soon" go to a specialist. With an AI key the facts are cut (28,000 characters then, 38,000 since v4.10): insights come last.

**Also fixed**
- The link to the Clients page sent visitors to the app's login: `/clients/` is one of the app's old addresses (`APP_PAGES`) and won. Now `/our-work/`; `/work` and `/clients` redirect there on the public domain only.
- Prathipan's earlier wishes, kept: logins in the footer only, footer links in a new tab, footer centred on phones, light theme only, every service listed plainly.
- A form with scripts blocked opens an email instead of putting the details in the address.

Tests: `test_v49_our_work.py` (starts its own server, needs `TEST_MONGO_URL` and Node.js). Checked: 58 pages at 8 widths (no overflow, no broken picture, no console error), every internal link,
heading order, labels, title and description lengths, JSON-LD, all forms and the assistant against the real server on a computer and a phone, JavaScript off, Lighthouse mobile 97 to 100 / 100 / 100 (best practices needs HTTPS).

## v4.10 (27 Dec 2026) — the website: AI first
Asked for: "Ai automation and chatbots in the website. Elaborate it, dotindot is AI first marketing and technology company".

**What changed on the site** (see `website/README.md`)
- The company is "an AI-first marketing and technology company" everywhere (`WHAT` in `build.mjs`): top line, headline, footer, titles, search-engine data, llms.txt, the assistant, share images. "Agency" is gone.
- One service became two: **AI Chatbots & Assistants** (`/services/ai-chatbots/`, new) and **AI Automation** (`/services/ai-automation/`). Eleven services; the number is counted (`COUNT`), never typed.
- New page **AI-first** (`/ai-first/`) and a link in the main menu. Home: AI first, chatbots and automation come right after the logos, before the list of services.
- Example conversations (`demos`): solar installer (English), clinic (Tamil), online shop (Hindi typed in English letters), a company's own staff. Radio buttons and CSS, so they work without a script. Labelled as examples.
- `aiRuns` (what happens, what runs by itself, what the team does), `aiTrace` (one enquiry from the advertisement to the payment), `aiWork` (every service: AI and people; a test asks for both), `aiSelf` (what our own platform does by itself: every line must be a feature of the app).
- New real screens with sample data: the WhatsApp inbox, the AI connections with house rules, the morning summary (the first and the last with a phone version). The enquiry in the hero shows a real answer now.
- Projects: two of them name their secure access for AI assistants (they have an MCP connection: rights of one login, log, approval by a person).

**Facts behind the words** (checked 27 Dec 2026)
- Meta charges for WhatsApp replies too since 1 October 2026, after the first 1,000 for each number and month (they were free from November 2024). The site says "charged by Meta at its own rates".
- A number from the WhatsApp Business app can stay in the app beside Meta's platform ("coexistence"), but not every number: "usually, yes, we check it first". Our own inbox (v4.8) still needs a number of its own.
- OpenAI (API and business plans), Anthropic (commercial terms) and Google (paid Gemini API) don't train on business data by default. That is why it says "business accounts only".
- No voice (phone) assistants: not offered yet.

**The assistant without an AI key**
- Knows the AI questions (`_SITE_QUESTIONS` also looks in `ai_first.questions` of `site-index.json`), says that it is an assistant and not a person, and sends chatbot and automation questions to the right page.
- Writes back in 12 Indian languages (`_guided_in`): hello, what do you need, name and number, thank you. The language is kept over an "ok" or a number and changes when the visitor changes it. The sentences were written by the AI: have a native speaker read `site_hello`, `site_ask`, `site_done` in `backend/languages/`.
- The facts are cut at 38,000 characters now (`FACTS`).

**Also fixed**
- "Goes well with" at the end of every service page was invisible on phones and tablets: its list had the class `top`, the same as the bar above the header. It is `also` now.
- The header broke into two lines between 1080 and 1290 px once there was one more entry: the full menu starts at 1120 px, tighter and with "Free audit" up to 1320 px.

Tests: `test_v410_ai_first.py`; `test_v42_services`, `test_v49_our_work` and `test_v461_error_check` follow the new texts.

## v4.11 (27 Dec 2026) — AI credits: what is left on every LLM, and what each client used
Asked for: "Is there any mcp connections for tracking api credits", then "Want to track api credits balance on each llm and how much each client's used".

**The page** (Finance → API Credits; `frontend/src/pages/finance/credits/`)
- *Balances and clients*: what is left on each account (with how long it lasts and one useful button), and below it a bar for every client in the colours of the LLM accounts, for any month.
  Tap a client: days, models, what it was for, six months, a monthly limit. Tap an account: 30 days, balance, top-up, key, settings.
- *Keys*: the keys at the providers and a dropdown for the client each one works for. Keys named after a client are recognised ("Give them all"). It counts for everything the key ever used.
- *Entries*: top-ups and balances typed in; use that came in by itself is shown apart and can't be deleted (it would come back).
- A card "AI used this month" on the client's page. Export of use by client (`/exports/ai-clients?month=`). Client profitability and "AI & API Costs" use the same lines.

**Where the numbers come from** (`llm_accounts.py`; the documentation was read on 27 Dec 2026)

| Provider | Key it needs | Balance | Use |
|---|---|---|---|
| OpenAI | admin key, read only (`sk-admin-`) | not given: typed in, use is taken off it | `organization/costs`, by day, key and line item |
| Claude | admin key (`sk-ant-admin`), needs an organisation in the Console | not given: typed in | Usage and Cost Analytics API (beta header `analytics-usage-cost-2026-08-24`), by day, key and model; falls back to `cost_report` (workspaces only) |
| OpenRouter | management key | live | keys + activity (30 whole days) + today's `usage_daily` |
| DeepSeek | ordinary key | live | how far the balance went down |
| ElevenLabs | key that may read the user | live, in credits; ₹ with the plan's price | how far the credits went down |
| Gemini and others | – | typed in | what this app counted itself |

- Read every hour (`scheduler._ai_credits`, minute 37): 8 days back, once a day 35, the first time from the 1st of last month. Days are UTC, like the providers'.
- The app's own AI (`llm_usage.py`): every answer's tokens are counted for day, model, purpose and client (`ai_usage_days`), priced with OpenRouter's public list (once a day; a price can be typed in).
  All model calls go through `llm_complete`, `llm_read_image`, `llm_hear` in `routes_ai.py`: **give `used=(purpose, client_id)` when you add one**. Counting never gets in the way of an answer.
- The app's key serves many clients and the provider sees one key. `derive()` finds that key by its last characters and shares its cost out by our own count (`split()`), so nothing is counted twice.
  A key we can't find (`lost`): the Keys tab asks which one it is, or "It's from another account".
- `derive()` writes the usage lines (`api_credit_txns`, `source` report/app, ids made from their content), so balances, reports and profit read one table. A day keeps its ₹ rate (European Central Bank through frankfurter.dev).
- Collections: `api_account_keys` (encrypted, never sent out), `api_sources`, `api_reports`, `api_balance_days`, `ai_usage_days`, `ai_client_limits`; settings `ai_prices`, `ai_credit_alerts`.

**Who may**: the page needs `finance.api_credits` (whole company only). Connecting, changing and removing a key also needs `ai_settings`, and never an AI connection (`ai_connector.refusal`); a connected AI can read all the rest,
so "how much is left on OpenAI" and "what did this client use this month" work from Claude or ChatGPT through our own connection.

**Alerts**: low credit (under the limit somebody set, or less than 7 days left), a connection that hasn't worked for 12 hours, a client at 80% and 100% of its limit. In the bell as long as they last; once as a phone alert (group "Money").
Nothing is switched off by itself.

**Not verified yet**: no real provider account was at hand. Everything is tested against copies of the documented answers (`tests/pretend_llms.py`); the first real key of each provider is the last test. The Claude report is a beta and may change.

Tests: `test_v411_ai_credits.py` (needs `TEST_MONGO_URL`). `OwnServer` always starts with the pretend providers; `srv.run("…")` runs a job of the app the way the scheduler does.

## v4.12 (27 Dec 2026) — Password Manager: which apps are premium, and on which plan (only admins)
Asked for: "Password manager should show which are the premium apps and subscription like pro or max what plan only for admin".

**The page** (`PasswordManagerPage.jsx`, `pages/passwords/plans.jsx`, `PlanFields.jsx`)
- Every login has a mark: "Premium · Max", "Free" or "Set plan", with cost and next renewal beside it. Tap it, choose a plan: saved at once. The form (opened at that part with "Another name, cost, renewal…") has the rest.
- The figures on top are shortcuts now: tap "Premium apps", "Renewals in 30 days", "Without 2FA" … to see just those, again to see all. A dropdown (Premium, Free, No plan set, Renews in 30 days), and the search finds plan names.
- Plan names: a tool we know offers its own (Claude, ChatGPT, Gemini, Canva; read on their price pages on 27 Dec 2026), any other a general list; every name can be typed. Out-of-date names do no harm.
- 2FA and "change the password" share the column "Security", so that the table still fits on a laptop.

**Who sees it**: the roles super admin and Admin / CEO (`login_plans.seen_by`), nobody else, whatever permissions they were given; there is no permission to hand out.
- `_public()` leaves `login_plans.FIELDS` out unless the plan is handed over. For others: not in the list, not in the answer after saving, not in the summary, no `plan=` filter (403), searching a plan name finds nothing, no "renews soon" in the bell.
- What others send for these fields is dropped, not refused: a page that was still open from before sends them empty, and that must not wipe a plan.

**The rules** (`backend/login_plans.py`)
- `level`: premium, free or "" (nobody has said). A name with the word "free" is free, except a trial and "Ad-free". Without a name: premium when there is a cost, a renewal or a linked subscription.
- `subscription_id` links a login to Finance → Subscriptions (several logins may share one): cost, cycle and renewal come from there and the login's own are cleared. Only for admins who see Finance's subscriptions of the whole company; others see the plan without the cost, and can't change the link.
  Cancelled there: "Cancelled in Finance", still counted as premium until an admin says what it is on now. Deleted there: the link goes (`DEPS`), the plan stays.
- Own cost: `billing_cycle` monthly, quarterly or yearly. Entries from before have none and were typed as "Cost ₹ / year": yearly.
- `renews_on` moves on by itself once the day has passed (month ends included). The bell: own dates 7 days before, to admins only; linked ones are reminded by Finance (30 days).

**Also fixed, everywhere in the app**: on a scrolled page the bar at the top vanished while a menu, dropdown or dialog was open, and with an ordinary scrollbar the page got 8 px narrower.
The library behind them sets `overflow: hidden` and a margin on `body`, but here `html` scrolls (`App.css`, `html body[data-scroll-locked]`).

Tests: `test_v412_password_plans.py`. `OwnServer` starts with an empty pretend Meta and the key of its own process now: before, two test files could disturb each other, depending on their order.

## v4.13 (28 Dec 2026) — the website: solutions instead of names, and the whole width
Asked for: "On the front end don't share client names only show the technological solutions and don't talk about internal solutions and website looks boxed give width".

**What the website says now**
- No client is named, in no place: pages, addresses, pictures, file names, `llms.txt`, what the assistant knows. "Our work", the logos and the screenshots are gone. In their place: **Solutions** (`/solutions/`), ten of them, each with a page: what it does, for whom it is made, what it works with and what it is built with.
- Nothing about the software dotindot uses inside its own company: no "we use what we build", no screens of this app. The client login is mentioned as something the client gets, in one line, and linked in the footer.
- What stays countable: "Seven business systems and six online stores delivered" (`built` in `content.mjs`), "since 2020", 13 languages. "Which clients have you worked for?" is one of the questions, with an honest answer: we don't publish names.
- Testimonials show the role and the kind of business. The name and the company stay in the app, for ourselves.

**Example screens** (`website/src/screens.mjs`, `screens.css`) are drawn in HTML with invented data and say so. They scale with their own width (container queries), are read by search engines, and replace 24 pictures. The CSS goes only into pages that show one.

**Wide** (`styles.css`): the page fills the window up to 1,856 px, margins and type grow with it. No cards, frames or panels around sections: bands of colour, a title left and the words right, lists under fine rules, screens that run out at the right edge, the orange line from edge to edge. Checked from 320 to 2,560 px on every page.

**Content and the app**
- `website/src/solutions.json` ships ten; `_seed_solutions` (routes_website.py) adds each one once to `site_solutions`. One that nobody touched follows the file; one that was edited, hidden or deleted stays that way.
- **The first start after the deploy** (`_retire_projects`): old projects nobody had edited are deleted. One that was edited becomes a hidden solution without the client, so that nothing typed is lost and nothing is shown. Clients' logos (`site_clients`) are no longer exported. Then the site is published by itself, so the names leave it with the deploy.
- Website → Content: *Solutions* and *Testimonials*, without a field that would put a name on the page, and with a note that says why. `POST /website/clients` and `/website/cases` are gone (404).
- Old addresses (`/our-work/…`, `/work`, `/clients`) lead to `/solutions/` (`web_static.MOVED`).

**The assistant** (`routes_chat.py`): never names a client, doesn't talk about our own systems, and answers from the solutions: one for a kind of company, what they are built with, who owns the code. The same rules are in the instructions for the AI. `FACTS` is 42,000 characters now, so that solutions added in the editor don't push anything out.

**Accessibility and speed**: Lighthouse on nine pages, 28 December 2026, on a test server that compresses like the live one: mobile 97 to 100, desktop 100, accessibility, good practice and search basics 100. A page weighs about 100 KB with its fonts.

**In the app**: the top bar was 4 px too wide on screens of 320 px.

**Not done, worth knowing**: the names are still in this repository (older versions, tests, notes), and the repository is public on GitHub.

Tests: `test_v413_solutions.py` (was `test_v49_our_work.py`). It looks for the names of clients in everything the build writes; they stand in the test as fingerprints (SHA-256), not as words. A new client whose name must not appear: add its fingerprint to the list.

## v4.14 (28 Dec 2026) — the website: photographs and motion
Asked for: "Add some real life images with animations the website looks blant make it more interesting".

**What visitors see**
- **Home**: the four stations of the line are four photographs from edge to edge (a camera, a payment, a phone, a parcel), each with the small record a system keeps of that moment. The orange line draws itself and uncovers them one after the other, the cards arrive, the assistant answers in the third one. On a phone the pictures come right after the title and are pushed along with the thumb.
- **Solutions we build**: beside the list stands the place each one is made for, a building site, a roof, a warehouse, with the software on a phone-sized screen in front. The scene follows the reading while one scrolls, and the pointer. On a phone the picture stays under the header while the list runs past it.
- A photograph behind the example conversations (the messages come one after the other), a wide one before "Automation" and before "How we work", one beside the services of every part, one with every article.
- **Every other page**: services and markets have a photograph beside the title, solutions stand with their screen in front of one, AI-first, Why, How we work, About, Markets and the articles have a band across the page. About shows the industries as a strip that moves sideways while one scrolls.

**Rules for the pictures**: everyday work, hands, places and machines rather than faces; no client, no logo of one; never presented as our team, our rooms or our clients. 26 stock photographs under the Unsplash licence; their numbers were checked against public copies from before the paid part of Unsplash started, or on the site itself. Names of the photographers: `/picture-credits/` (footer, not for search engines).

**Motion**: one language, "the line moves, and what it passes appears" (`styles.css`, `site.js`). A photograph lies under a cover in its own colour; the orange line is the edge of the cover and pushes it off to the right (`.ph::after`, a `transform`). Not with `clip-path` on the picture: that can't be animated from "covered" to "none", so the pictures were simply there while the line ran over them. No loops, no autoplay, nothing that has to be waited for before one can read or tap. `prefers-reduced-motion` and pages without JavaScript show everything at once. Scroll-driven parts use `animation-timeline` where the browser has it; elsewhere they stand still.

**Weight**: WebP in two or three sizes, lazy, the first one with priority, `sizes` for each place. Lighthouse on a phone: 97 to 100, on a computer 100; accessibility, good practice and search 100; no layout shift. The home page weighs about 410 KB when it opens on a phone, the others 110 to 520 KB.

**In the app: Website → Photos** (`PhotosTab.jsx`, `site_settings.photos`)
- Shows every photograph with the pages it is on (from `site-index.json`). *Use my own*: the browser makes a large picture smaller before it travels, the server turns it upright, refuses less than 1,000 pixels, keeps 1,800 px and a second one of 800 px for phones (`POST /website/media?photo=true`). A description is asked for. *Stock photograph* brings the first one back. A picture that has gone missing gives way to the stock photograph.
- **Fixed on the way**: pictures from a phone held upright came out lying on their side in the whole website editor (the note in the file which way is up was dropped). The server now names the type of WebP pictures, fonts and the web app manifest itself (`web_static.py`): older versions of Python don't know them, and a file of an unknown type goes out as plain text.

Tools: `website/tools/photo.py` crops, grades and saves a stock photograph and writes its entry. Tests: `test_v414_photos.py`.
