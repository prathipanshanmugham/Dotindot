"""Daily background job that purges activity logs older than RETENTION_DAYS."""
import uuid
import logging
from datetime import datetime, timezone, timedelta
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from database import db

logger = logging.getLogger(__name__)

RETENTION_DAYS = 90
_scheduler = None


async def purge_old_logs(trigger: str = "scheduled") -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).isoformat()
    res = await db.activity_logs.delete_many({"timestamp": {"$lt": cutoff}})
    run = {
        "id": str(uuid.uuid4()),
        "run_at": datetime.now(timezone.utc).isoformat(),
        "deleted_count": res.deleted_count,
        "trigger": trigger,
        "retention_days": RETENTION_DAYS,
        "cutoff": cutoff,
    }
    await db.purge_runs.insert_one(dict(run))
    logger.info(f"Log purge ({trigger}): deleted {res.deleted_count} logs older than {cutoff}")
    return run


async def purge_deleted_records(trigger: str = "scheduled") -> int:
    """Hourly: permanently remove workspace delete-snapshots older than 24h."""
    cutoff = datetime.now(timezone.utc).isoformat()
    res = await db.deleted_records.delete_many({"expires_at": {"$lt": cutoff}})
    if res.deleted_count:
        logger.info(f"Recycle-bin purge ({trigger}): {res.deleted_count} snapshots now permanent")
    return res.deleted_count


async def sync_growth_accounts(trigger: str = "scheduled") -> dict:
    """Daily (02:10 IST): refresh every Digital Growth account that's connected to YouTube / Instagram / Facebook."""
    from routes_growth import sync_all
    try:
        res = await sync_all(trigger)
        logger.info(f"Growth sync ({trigger}): {res}")
        return res
    except Exception as e:  # never let a platform outage break the scheduler
        logger.error(f"Growth sync failed: {e}")
        return {"error": str(e)}


async def _followups():
    from routes_reminders import run_followup_reminders
    try:
        logger.info(f"Follow-up reminders: {await run_followup_reminders()}")
    except Exception as e:
        logger.error(f"Follow-up reminders failed: {e}")


async def _ceo_summaries():
    from routes_digest import run_daily_summaries
    try:
        logger.info(f"CEO summaries: {await run_daily_summaries()}")
    except Exception as e:
        logger.error(f"CEO summaries failed: {e}")


async def _task_reminders():
    from routes_chat_tasks import run_task_reminders
    try:
        await run_task_reminders()
    except Exception:  # pragma: no cover
        logger.exception("Team chat task reminders failed")


async def _infra(job: str, minutes: float):
    """v4.6 Domains & hosting: watch (every 5 minutes), provider sync (hourly), the daily look (05:30 India time)."""
    import infra_core
    try:
        if await infra_core.claim(job, minutes):
            res = await {"watch": infra_core.run_watch, "sync": infra_core.run_sync, "daily": infra_core.run_daily}[job]()
            if job != "watch":
                logger.info(f"Domains & hosting {job}: {res}")
    except Exception:  # noqa: BLE001 — one bad run must not stop the next
        logger.exception(f"Domains & hosting {job} failed")


async def _ai_credits():
    """v4.11 LLM accounts: what is left and what was used, read from the providers every hour; the models' prices and the rupee once a day."""
    from infra_core import claim
    from llm_accounts import hourly
    try:
        if await claim("ai_credits", 45):
            res = await hourly()
            if res["read"]:
                logger.info(f"AI credits: {res}")
    except Exception:  # noqa: BLE001 — in an hour it tries again
        logger.exception("Reading the LLM accounts failed")


async def _dates_passed():
    from routes_finance import roll_renewals
    from settling import refresh_statuses
    try:
        await refresh_statuses()
        await roll_renewals()
    except Exception:  # noqa: BLE001 — the Billing and Subscriptions pages do the same when they're opened
        logger.exception("Dates that passed weren't followed up")


async def _plans():
    """v4.8 Maintenance plans: today's bills, once a day from 09:30 India time (later when the server was off then), before the invoice reminders."""
    from plans import run_plans
    from stages import nudge_team
    try:
        res = await run_plans()
        if "skipped" not in res:
            logger.info(f"Maintenance plans: {res}")
    except Exception:  # noqa: BLE001 — one bad run must not stop the next
        logger.exception("Maintenance plans failed")
    from wa_chat import purge_files as purge_chat_files
    from welcome import nudge_team as nudge_about_forms, purge_files
    for what in (nudge_team, nudge_about_forms, purge_files, purge_chat_files):          # approvals and welcome forms the client left for 3 or 7 days; files of forms and chats that are gone
        try:
            await what()
        except Exception:  # noqa: BLE001
            logger.exception("Looking after open questions to clients failed (%s)", what.__module__)


async def _whatsapp():
    """v4.8 WhatsApp messages and ad leads that were kept but not dealt with (the app was restarted in between, or Meta didn't answer)."""
    from ad_leads import try_again
    from wa_chat import pick_up
    for what in (pick_up, try_again):
        try:
            await what()
        except Exception:  # noqa: BLE001 — in a minute it tries again
            logger.exception("Picking up what Meta sent failed (%s)", what.__module__)


async def _ad_leads():
    """v4.8 Every ten minutes: does a form have leads we never heard about?"""
    from ad_leads import look_everywhere
    try:
        n = await look_everywhere()
        if n:
            logger.info(f"Ad leads: {n} brought in by looking")
    except Exception:  # noqa: BLE001
        logger.exception("Looking for ad leads failed")


async def _backups():
    """v4.8 The nightly backup: 01:30 India time, tried again an hour later when it failed (and made later when the server was off then)."""
    from backup import nightly
    try:
        res = await nightly()
        if "skipped" not in res:
            logger.info(f"Nightly backup: {res}")
    except Exception:  # noqa: BLE001
        logger.exception("The nightly backup failed")


async def _invoice_reminders():
    from routes_reminders import run_invoice_reminders
    try:
        logger.info(f"Invoice reminders: {await run_invoice_reminders()}")
    except Exception as e:
        logger.error(f"Invoice reminders failed: {e}")


def at(**when) -> CronTrigger:
    """A time in UTC, whatever clock the server is set to. (A trigger on its own takes the server's: on one set to India time, 10:00 came at 04:30.)"""
    return CronTrigger(timezone="UTC", **when)


def start_scheduler():
    global _scheduler
    if _scheduler:
        return
    _scheduler = AsyncIOScheduler(timezone="UTC")
    _scheduler.add_job(purge_old_logs, at(hour=2, minute=30), id="log_purge_daily", replace_existing=True)
    _scheduler.add_job(purge_deleted_records, at(minute=15), id="recycle_purge_hourly", replace_existing=True)
    _scheduler.add_job(sync_growth_accounts, at(hour=20, minute=40), id="growth_sync_daily", replace_existing=True)
    # v4.1 mornings in India: follow-up reminders 09:00, CEO summaries 09:05, client invoice reminders 10:00 (UTC below)
    _scheduler.add_job(_followups, at(hour=3, minute=30), id="followup_reminders_daily", replace_existing=True)
    _scheduler.add_job(_ceo_summaries, at(hour=3, minute=35), id="ceo_summary_daily", replace_existing=True)
    _scheduler.add_job(_task_reminders, at(minute="*"), id="chat_task_reminders", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_whatsapp, at(minute="*", second=30), id="whatsapp_pick_up", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_ad_leads, at(minute="3-59/10"), id="ad_leads_look", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_plans, at(hour="4-15", minute=0), id="plans_daily", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_backups, at(minute=0), id="backup_nightly", replace_existing=True, max_instances=1, coalesce=True)   # on the hour in UTC = half past in India
    _scheduler.add_job(_invoice_reminders, at(hour=4, minute=30), id="invoice_reminders_daily", replace_existing=True)
    _scheduler.add_job(_infra, at(minute="*/5"), args=["watch", 4], id="infra_watch", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_infra, at(minute=17), args=["sync", 50], id="infra_sync_hourly", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_infra, at(hour=0, minute=2), args=["daily", 600], id="infra_daily", replace_existing=True, max_instances=1, coalesce=True)
    _scheduler.add_job(_ai_credits, at(minute=37), id="ai_credits_hourly", replace_existing=True, max_instances=1, coalesce=True)
    from routes_jobs import close_expired_jobs, purge_orphan_cvs
    _scheduler.add_job(close_expired_jobs, at(hour=18, minute=35), id="jobs_close_daily", replace_existing=True)  # just past midnight IST
    _scheduler.add_job(_dates_passed, at(hour=18, minute=31), id="dates_passed_daily", replace_existing=True)
    _scheduler.add_job(purge_orphan_cvs, at(hour=3, minute=10), id="cv_purge_daily", replace_existing=True)
    _scheduler.start()
    logger.info("Schedulers started (log purge daily 02:30 UTC, recycle-bin purge hourly, growth sync daily 20:40 UTC / 02:10 IST)")


def get_next_run():
    if _scheduler:
        job = _scheduler.get_job("log_purge_daily")
        if job and job.next_run_time:
            return job.next_run_time.isoformat()
    return None


def stop_scheduler():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None
