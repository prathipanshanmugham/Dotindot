from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

import os
import logging
import math
import signal
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

from database import db, client, ensure_index
from storage import init_storage
from scheduler import start_scheduler, stop_scheduler
from permissions import permission_middleware
from routes_auth import router as auth_router
from routes_users import router as users_router
from routes_clients import router as clients_router
from routes_projects import router as projects_router
from routes_misc import router as misc_router
from routes_finance import router as finance_router
from routes_sales import router as sales_router
from routes_ceo import router as ceo_router
from routes_employees import router as employees_router
from routes_logs import router as logs_router
from routes_partnerships import router as partnerships_router
from routes_locations import router as locations_router
from routes_exports import router as exports_router
from routes_reports import router as reports_router
from routes_access import router as access_router
from routes_assets import router as assets_router
from routes_ads import router as ads_router
from routes_social import router as social_router
from routes_influencers import router as influencers_router
from routes_hud import router as hud_router
from routes_workspace import router as workspace_router
from routes_passwords import router as passwords_router
from routes_records import router as records_router
from bootstrap import ensure_super_admin
from routes_locations import repair_coordinates
from routes_dashboard import router as dashboard_router
from routes_agents import router as agents_router
from routes_org import router as org_router
from routes_api_credits import router as api_credits_router
from routes_daily import router as daily_router
from routes_client_dashboard import router as client_dashboard_router
from routes_holidays import router as holidays_router
from routes_timesheets import router as timesheets_router
from routes_support import router as support_router
from routes_lead_flow import router as lead_flow_router
from routes_hr import router as hr_router
from routes_payroll import router as payroll_router
from routes_loans import router as loans_router
from routes_investors import router as investors_router
from routes_ai import router as ai_router
import ai_connector
from routes_growth import router as growth_router
from routes_billing import router as billing_router
from routes_website import router as website_router
from routes_chat import router as chat_router
from routes_jobs import router as jobs_router
from routes_revenue import router as revenue_router
from routes_plans import router as plans_router
from routes_stages import router as stages_router
from routes_scores import router as scores_router
from routes_location_insights import router as location_insights_router
from routes_tutorial import router as tutorial_router
# v4.1
from messaging import router as messaging_router
from routes_payments import router as payments_router
from routes_reminders import router as reminders_router
from routes_security import router as security_router
from routes_leave import router as leave_router
from routes_team_chat import router as team_chat_router
from routes_chat_tasks import router as chat_tasks_router
from routes_infra import router as infra_router
from routes_portal_assistant import router as portal_assistant_router
from routes_backups import router as backups_router
from routes_welcome import router as welcome_router
from routes_meta import router as meta_router
from routes_whatsapp import router as whatsapp_router
from routes_ad_leads import router as ad_leads_router
from routes_digest import router as digest_router
from routes_gst import router as gst_router
from routes_calendar import router as calendar_router
from input_guard import InputGuard
from one_at_a_time import OneAtATime

# Some programs start the app with "ignore what becomes of children" (SIGCHLD). Then nobody can tell whether something it runs, like the website build, went well.
if hasattr(signal, "SIGCHLD") and signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN:
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)

app = FastAPI(
    title="Dotindot Internal Operations Platform",
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    """Same 422 as FastAPI's default, but never fails on input it can't echo back (NaN, Infinity, bytes)."""
    def safe(v):
        if isinstance(v, float) and not math.isfinite(v):
            return str(v)
        if isinstance(v, dict):
            return {k: safe(x) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [safe(x) for x in v]
        if isinstance(v, (str, int, float, bool)) or v is None:
            return v
        return str(v)
    errors = [{k: safe(v) for k, v in e.items() if k != "ctx"} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(OverflowError)
async def _too_large(request: Request, exc: OverflowError):
    """A number or a date too large to work with. It comes from what was sent, so it's a 400, and it is still written to the log."""
    logger.warning("Too large in %s %s: %s", request.method, request.url.path, exc, exc_info=exc)
    return JSONResponse(status_code=400, content={"detail": "One of the numbers or dates is too large"})


@app.exception_handler(Exception)
async def _unexpected(request: Request, exc: Exception):
    """Anything unforeseen: a sentence people can read. The server's log keeps the details (Starlette passes the error on after this)."""
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on our side. Try again, and tell your admin if it keeps happening."})


for r in (auth_router, users_router, clients_router, projects_router, misc_router, finance_router, sales_router, ceo_router,
          employees_router, logs_router, partnerships_router, locations_router, exports_router, reports_router,
          access_router, assets_router, ads_router, social_router, influencers_router, hud_router, workspace_router,
          passwords_router, dashboard_router, records_router, agents_router, org_router,
          api_credits_router, daily_router, client_dashboard_router, holidays_router, timesheets_router,
          support_router, lead_flow_router, hr_router, payroll_router, loans_router, investors_router, ai_router, growth_router, billing_router, website_router, chat_router, jobs_router,
          revenue_router, plans_router, stages_router, scores_router, location_insights_router, tutorial_router, messaging_router, payments_router, reminders_router,
          security_router, leave_router, digest_router, gst_router, calendar_router, team_chat_router, chat_tasks_router, infra_router, portal_assistant_router, backups_router, welcome_router, meta_router, whatsapp_router, ad_leads_router, ai_connector.router):
    app.include_router(r, prefix="/api")
app.include_router(ai_connector.root_router)   # /.well-known/oauth-* for Claude / ChatGPT connectors

app.add_middleware(OneAtATime)   # two changes to the same record wait for each other
app.add_middleware(InputGuard)   # no impossible dates, numbers or hidden characters get past here
# Granular permission enforcement (registered before CORS so CORS stays outermost)
app.middleware("http")(permission_middleware)
app.add_middleware(ai_connector.ActivityMiddleware)   # every call made with an AI key, for Settings → AI → Activity

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],  # lets the browser read download filenames
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


@app.get("/api/")
async def root():
    return {"message": "Dotindot Ops API", "status": "ok"}


@app.on_event("startup")
async def startup():
    await ensure_index("users", "email", unique=True)
    await ensure_index("clients", "id", unique=True)
    await ensure_index("projects", "id", unique=True)
    await ensure_index("activity_logs", "timestamp")
    await ensure_index("tutorial_progress", "user_id", unique=True)
    await ensure_index("transactions", "id", unique=True)
    await ensure_index("transactions", "date")
    await ensure_index("expenses", "id", unique=True)
    await ensure_index("subscriptions", "id", unique=True)
    await ensure_index("budgets", "id", unique=True)
    await ensure_index("campaigns", "id", unique=True)
    await ensure_index("leads", "id", unique=True)
    await ensure_index("quotes", "id", unique=True)
    await ensure_index("targets", "id", unique=True)
    await ensure_index("lead_activities", "lead_id")
    await ensure_index("training_courses", "id", unique=True)
    await ensure_index("training_assignments", "id", unique=True)
    await ensure_index("training_assignments", "user_id")
    await ensure_index("partnerships", "id", unique=True)
    await ensure_index("branches", "id", unique=True)
    await ensure_index("assets", "id", unique=True)
    await ensure_index("ad_campaigns", "id", unique=True)
    await ensure_index("social_posts", "id", unique=True)
    await ensure_index("social_posts", "scheduled_at")
    await ensure_index("influencers", "id", unique=True)
    await ensure_index("purge_runs", "run_at")
    await ensure_index("ai_agents", "id", unique=True)
    await ensure_index("ai_agent_usage", "agent_id")
    await ensure_index("ai_agent_usage", "date")
    await ensure_index("org_nodes", "id", unique=True)
    await ensure_index("org_nodes", "parent_id")
    await ensure_index("api_accounts", "id", unique=True)
    await ensure_index("api_credit_txns", "account_id")
    await ensure_index("api_credit_txns", "date")
    await ensure_index("daily_reports", "id", unique=True)
    await ensure_index("daily_reports", [("user_id", 1), ("date", 1)], unique=True)
    await ensure_index("daily_reports", "date")
    await ensure_index("portal_users", "email", unique=True)
    await ensure_index("portal_users", "client_id")
    await ensure_index("holidays", "id", unique=True)
    await ensure_index("holidays", "date")
    await ensure_index("timesheets", "id", unique=True)
    await ensure_index("timesheets", [("user_id", 1), ("week_start", 1)], unique=True)
    await ensure_index("timesheets", [("week_start", 1), ("status", 1)])
    # v3.0
    await ensure_index("tickets", "id", unique=True)
    await ensure_index("tickets", [("kind", 1), ("status", 1)])
    await ensure_index("tickets", "client_id")
    await ensure_index("tickets", "assignee_id")
    await ensure_index("client_leads", "id", unique=True)
    await ensure_index("client_leads", [("client_id", 1), ("date", -1)])
    await ensure_index("lead_intake_keys", "key", unique=True)
    await ensure_index("hr_onboarding", "id", unique=True)
    await ensure_index("hr_offboarding", "id", unique=True)
    await ensure_index("hr_kt", "id", unique=True)
    await ensure_index("hr_skill_plans", "id", unique=True)
    await ensure_index("salary_structures", "user_id", unique=True)
    await ensure_index("payroll_runs", "month", unique=True)
    await ensure_index("payslips", "id", unique=True)
    await ensure_index("payslips", [("run_id", 1), ("user_id", 1)])
    await ensure_index("pay_items", "id", unique=True)
    await ensure_index("pay_items", [("user_id", 1), ("month", 1)])
    await ensure_index("incentive_plans", "id", unique=True)
    await ensure_index("loans", "id", unique=True)
    await ensure_index("investors", "id", unique=True)
    await ensure_index("investments", "investor_id")
    await ensure_index("investor_returns", "investor_id")
    await ensure_index("investor_users", "email", unique=True)
    await ai_connector.ensure_indexes()
    # v4.0 stay-signed-in sessions and one-time password approvals
    await ensure_index("login_sessions", "token_hash", unique=True)
    await ensure_index("login_sessions", "user_id")
    await ensure_index("password_view_requests", "id", unique=True)
    await ensure_index("password_view_requests", [("entry_id", 1), ("requester_id", 1), ("status", 1)])
    await ensure_index("password_view_requests", [("status", 1), ("created_at", -1)])
    # v4.1 messages, phone alerts, two-step login, leave, calendar links
    await ensure_index("message_log", "at")
    await ensure_index("message_log", "ref_id")
    await ensure_index("push_subscriptions", "endpoint", unique=True)
    await ensure_index("push_subscriptions", "user_id")
    await ensure_index("inbox", [("user_id", 1), ("read", 1), ("at", -1)])
    await ensure_index("user_mfa", "user_id", unique=True)
    await ensure_index("mfa_trusted", "hash", unique=True)
    await ensure_index("mfa_challenges", "id", unique=True)
    # v4.4 team chat
    await ensure_index("chat_conversations", "id", unique=True)
    await ensure_index("chat_conversations", "members")
    await ensure_index("chat_conversations", "rev")
    await ensure_index("chat_conversations", [("kind", 1), ("key", 1)])
    await ensure_index("chat_messages", "id", unique=True)
    await ensure_index("chat_messages", [("conversation_id", 1), ("seq", 1)])
    await ensure_index("chat_messages", [("conversation_id", 1), ("rev", 1)])
    await ensure_index("chat_presence", "user_id", unique=True)
    await ensure_index("chat_prefs", "user_id", unique=True)
    from infra_core import ensure_indexes as infra_indexes
    await infra_indexes()
    from plans import ensure_indexes as plan_indexes
    await plan_indexes()   # v4.8
    from welcome import ensure_indexes as welcome_indexes
    await welcome_indexes()
    from wa_chat import ensure_indexes as whatsapp_indexes, pick_up
    await whatsapp_indexes()
    from ad_leads import ensure_indexes as ad_lead_indexes
    await ad_lead_indexes()
    await pick_up()        # WhatsApp messages that came in just before a restart
    from routes_backups import ensure_indexes as backup_indexes
    await backup_indexes()
    from backup import tidy_up as backup_tidy_up
    await backup_tidy_up()
    from stages import ensure_indexes as stage_indexes
    await stage_indexes()
    from routes_portal_assistant import ensure_indexes as assistant_indexes
    await assistant_indexes()   # v4.7
    from llm_accounts import start as start_llm_accounts
    await start_llm_accounts()  # v4.11
    await ensure_index("chat_tasks", "id", unique=True)
    await ensure_index("chat_tasks", [("assignee_id", 1), ("status", 1)])
    await ensure_index("chat_tasks", [("created_by", 1), ("status", 1)])
    await ensure_index("chat_tasks", [("watchers", 1), ("rev", 1)])
    await ensure_index("chat_tasks", [("status", 1), ("remind_at", 1)])
    await ensure_index("chat_conversations", "everyone", unique=True, sparse=True)   # one #general
    await ensure_index("leave_requests", "id", unique=True)
    await ensure_index("leave_requests", [("user_id", 1), ("status", 1)])
    await ensure_index("leave_requests", "day_list")
    await ensure_index("calendar_feeds", "hash", unique=True)
    await ensure_index("calendar_feeds", "user_id", unique=True)
    await ensure_index("job_runs", "id", unique=True)
    await ensure_index("growth_accounts", "id", unique=True)
    await ensure_index("growth_accounts", "owner")
    await ensure_index("growth_months", "id", unique=True)
    await ensure_index("growth_months", [("account_id", 1), ("month", 1)], unique=True)
    await ensure_index("growth_months", [("owner", 1), ("month", 1)])
    await ensure_index("billing_docs", "id", unique=True)
    await ensure_index("billing_docs", "share_token", unique=True)
    await ensure_index("billing_docs", [("type", 1), ("status", 1), ("date", -1)])
    await ensure_index("billing_docs", "client_id")
    await ensure_index("billing_docs", "source_id")
    await ensure_index("billing_terms", "id", unique=True)
    from routes_billing import migrate_old_quotes, ensure_default_terms
    await ensure_default_terms()
    await migrate_old_quotes()
    from settling import settle_credits
    await settle_credits()        # credit notes from before they counted on their invoice
    from routes_clients import migrate_clients_v35
    await migrate_clients_v35()   # client = company; recurring billing fields on projects
    from locations_util import migrate_locations_v36
    await migrate_locations_v36()  # every client project and lead gets a location
    from routes_users import ensure_super_admin_active
    await ensure_super_admin_active()  # a super admin is always active
    from locations_util import migrate_location_ceos_v37
    await migrate_location_ceos_v37()  # a location's head becomes its CEO (a person); ceo_of kept in step
    from locations_util import fill_clients
    await fill_clients()  # money for a client's project counts for that client
    # Ignore-proof cleanup: remove any stale test users (test_*@dotindot.test) on every startup
    removed = await db.users.delete_many({"email": {"$regex": r"@dotindot\.test$"}})
    if removed.deleted_count:
        logger.info(f"Removed {removed.deleted_count} stale test users (@dotindot.test)")
    # Demo seeding removed (v2.5): only a minimal super_admin guard so a fresh deploy is usable.
    await ensure_super_admin()
    from permissions import load_role_defaults, migrate_role_defaults
    await load_role_defaults()
    await migrate_role_defaults()
    await repair_coordinates()
    start_scheduler()
    from routes_website import sync_on_startup
    import asyncio as _aio
    _aio.get_event_loop().create_task(sync_on_startup())  # new built-in articles after a deploy (rebuilds in the background)
    try:
        init_storage()
        logger.info("Object storage initialized")
    except Exception as e:
        logger.error(f"Object storage init failed (receipt uploads unavailable): {e}")
    logger.info("Startup complete: indexes ensured, no demo seeding")


@app.on_event("shutdown")
async def shutdown_db_client():
    stop_scheduler()
    client.close()


# One web app: the website at /, the app at /app. Registered last so every /api route above wins.
from web_static import router as web_router  # noqa: E402
app.include_router(web_router)
ai_connector.init(app)
