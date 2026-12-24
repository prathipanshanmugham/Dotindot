from dotenv import load_dotenv
from pathlib import Path

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

import os
import logging
import math
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.cors import CORSMiddleware

from database import db, client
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
from routes_digest import router as digest_router
from routes_gst import router as gst_router
from routes_calendar import router as calendar_router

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

for r in (auth_router, users_router, clients_router, projects_router, misc_router, finance_router, sales_router, ceo_router,
          employees_router, logs_router, partnerships_router, locations_router, exports_router, reports_router,
          access_router, assets_router, ads_router, social_router, influencers_router, hud_router, workspace_router,
          passwords_router, dashboard_router, records_router, agents_router, org_router,
          api_credits_router, daily_router, client_dashboard_router, holidays_router, timesheets_router,
          support_router, lead_flow_router, hr_router, payroll_router, loans_router, investors_router, ai_router, growth_router, billing_router, website_router, chat_router, jobs_router,
          revenue_router, scores_router, location_insights_router, tutorial_router, messaging_router, payments_router, reminders_router,
          security_router, leave_router, digest_router, gst_router, calendar_router, team_chat_router, chat_tasks_router, infra_router, ai_connector.router):
    app.include_router(r, prefix="/api")
app.include_router(ai_connector.root_router)   # /.well-known/oauth-* for Claude / ChatGPT connectors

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
    await db.users.create_index("email", unique=True)
    await db.clients.create_index("id", unique=True)
    await db.projects.create_index("id", unique=True)
    await db.activity_logs.create_index("timestamp")
    await db.tutorial_progress.create_index("user_id", unique=True)
    await db.transactions.create_index("id", unique=True)
    await db.transactions.create_index("date")
    await db.expenses.create_index("id", unique=True)
    await db.subscriptions.create_index("id", unique=True)
    await db.budgets.create_index("id", unique=True)
    await db.campaigns.create_index("id", unique=True)
    await db.leads.create_index("id", unique=True)
    await db.quotes.create_index("id", unique=True)
    await db.targets.create_index("id", unique=True)
    await db.lead_activities.create_index("lead_id")
    await db.training_courses.create_index("id", unique=True)
    await db.training_assignments.create_index("id", unique=True)
    await db.training_assignments.create_index("user_id")
    await db.partnerships.create_index("id", unique=True)
    await db.branches.create_index("id", unique=True)
    await db.assets.create_index("id", unique=True)
    await db.ad_campaigns.create_index("id", unique=True)
    await db.social_posts.create_index("id", unique=True)
    await db.social_posts.create_index("scheduled_at")
    await db.influencers.create_index("id", unique=True)
    await db.purge_runs.create_index("run_at")
    await db.ai_agents.create_index("id", unique=True)
    await db.ai_agent_usage.create_index("agent_id")
    await db.ai_agent_usage.create_index("date")
    await db.org_nodes.create_index("id", unique=True)
    await db.org_nodes.create_index("parent_id")
    await db.api_accounts.create_index("id", unique=True)
    await db.api_credit_txns.create_index("account_id")
    await db.api_credit_txns.create_index("date")
    await db.daily_reports.create_index("id", unique=True)
    await db.daily_reports.create_index([("user_id", 1), ("date", 1)], unique=True)
    await db.daily_reports.create_index("date")
    await db.portal_users.create_index("email", unique=True)
    await db.portal_users.create_index("client_id")
    await db.holidays.create_index("id", unique=True)
    await db.holidays.create_index("date")
    await db.timesheets.create_index("id", unique=True)
    await db.timesheets.create_index([("user_id", 1), ("week_start", 1)], unique=True)
    await db.timesheets.create_index([("week_start", 1), ("status", 1)])
    # v3.0
    await db.tickets.create_index("id", unique=True)
    await db.tickets.create_index([("kind", 1), ("status", 1)])
    await db.tickets.create_index("client_id")
    await db.tickets.create_index("assignee_id")
    await db.client_leads.create_index("id", unique=True)
    await db.client_leads.create_index([("client_id", 1), ("date", -1)])
    await db.lead_intake_keys.create_index("key", unique=True)
    await db.hr_onboarding.create_index("id", unique=True)
    await db.hr_offboarding.create_index("id", unique=True)
    await db.hr_kt.create_index("id", unique=True)
    await db.hr_skill_plans.create_index("id", unique=True)
    await db.salary_structures.create_index("user_id", unique=True)
    await db.payroll_runs.create_index("month", unique=True)
    await db.payslips.create_index("id", unique=True)
    await db.payslips.create_index([("run_id", 1), ("user_id", 1)])
    await db.pay_items.create_index("id", unique=True)
    await db.pay_items.create_index([("user_id", 1), ("month", 1)])
    await db.incentive_plans.create_index("id", unique=True)
    await db.loans.create_index("id", unique=True)
    await db.investors.create_index("id", unique=True)
    await db.investments.create_index("investor_id")
    await db.investor_returns.create_index("investor_id")
    await db.investor_users.create_index("email", unique=True)
    await ai_connector.ensure_indexes()
    # v4.0 stay-signed-in sessions and one-time password approvals
    await db.login_sessions.create_index("token_hash", unique=True)
    await db.login_sessions.create_index("user_id")
    await db.password_view_requests.create_index("id", unique=True)
    await db.password_view_requests.create_index([("entry_id", 1), ("requester_id", 1), ("status", 1)])
    await db.password_view_requests.create_index([("status", 1), ("created_at", -1)])
    # v4.1 messages, phone alerts, two-step login, leave, calendar links
    await db.message_log.create_index("at")
    await db.message_log.create_index("ref_id")
    await db.push_subscriptions.create_index("endpoint", unique=True)
    await db.push_subscriptions.create_index("user_id")
    await db.inbox.create_index([("user_id", 1), ("read", 1), ("at", -1)])
    await db.user_mfa.create_index("user_id", unique=True)
    await db.mfa_trusted.create_index("hash", unique=True)
    await db.mfa_challenges.create_index("id", unique=True)
    # v4.4 team chat
    await db.chat_conversations.create_index("id", unique=True)
    await db.chat_conversations.create_index("members")
    await db.chat_conversations.create_index("rev")
    await db.chat_conversations.create_index([("kind", 1), ("key", 1)])
    await db.chat_messages.create_index("id", unique=True)
    await db.chat_messages.create_index([("conversation_id", 1), ("seq", 1)])
    await db.chat_messages.create_index([("conversation_id", 1), ("rev", 1)])
    await db.chat_presence.create_index("user_id", unique=True)
    await db.chat_prefs.create_index("user_id", unique=True)
    from infra_core import ensure_indexes as infra_indexes
    await infra_indexes()
    await db.chat_tasks.create_index("id", unique=True)
    await db.chat_tasks.create_index([("assignee_id", 1), ("status", 1)])
    await db.chat_tasks.create_index([("created_by", 1), ("status", 1)])
    await db.chat_tasks.create_index([("watchers", 1), ("rev", 1)])
    await db.chat_tasks.create_index([("status", 1), ("remind_at", 1)])
    try:
        await db.chat_conversations.create_index("everyone", unique=True, sparse=True)   # one #general
    except Exception as e:
        logger.warning(f"chat index (everyone): {e}")
    await db.leave_requests.create_index("id", unique=True)
    await db.leave_requests.create_index([("user_id", 1), ("status", 1)])
    await db.leave_requests.create_index("day_list")
    await db.calendar_feeds.create_index("hash", unique=True)
    await db.calendar_feeds.create_index("user_id", unique=True)
    await db.job_runs.create_index("id", unique=True)
    await db.growth_accounts.create_index("id", unique=True)
    await db.growth_accounts.create_index("owner")
    await db.growth_months.create_index("id", unique=True)
    await db.growth_months.create_index([("account_id", 1), ("month", 1)], unique=True)
    await db.growth_months.create_index([("owner", 1), ("month", 1)])
    await db.billing_docs.create_index("id", unique=True)
    await db.billing_docs.create_index("share_token", unique=True)
    await db.billing_docs.create_index([("type", 1), ("status", 1), ("date", -1)])
    await db.billing_docs.create_index("client_id")
    await db.billing_terms.create_index("id", unique=True)
    from routes_billing import migrate_old_quotes, ensure_default_terms
    await ensure_default_terms()
    await migrate_old_quotes()
    from routes_clients import migrate_clients_v35
    await migrate_clients_v35()   # client = company; recurring billing fields on projects
    from locations_util import migrate_locations_v36
    await migrate_locations_v36()  # every client project and lead gets a location
    from routes_users import ensure_super_admin_active
    await ensure_super_admin_active()  # a super admin is always active
    from locations_util import migrate_location_ceos_v37
    await migrate_location_ceos_v37()  # a location's head becomes its CEO (a person); ceo_of kept in step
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
