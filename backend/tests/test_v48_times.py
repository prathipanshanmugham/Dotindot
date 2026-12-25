"""v4.8 — What runs by itself runs at India's times, whatever clock the server is set to."""
import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:1")
os.environ.setdefault("DB_NAME", "unused")
os.environ.setdefault("JWT_SECRET", "test-only")
from cryptography.fernet import Fernet  # noqa: E402
os.environ.setdefault("CRED_ENCRYPTION_KEY", Fernet.generate_key().decode())
import scheduler  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
EVENING = datetime(2026, 12, 25, 21, 0, tzinfo=IST)


def test_everything_runs_at_indias_times():
    async def jobs():
        scheduler.start_scheduler()
        try:
            return {j.id: j.trigger for j in scheduler._scheduler.get_jobs()}
        finally:
            scheduler.stop_scheduler()
    j = asyncio.run(jobs())
    assert all(str(t.timezone) == "UTC" for t in j.values())
    first = lambda i: j[i].get_next_fire_time(None, EVENING).astimezone(IST).strftime("%d %H:%M")      # noqa: E731
    assert {i: first(i) for i in ("followup_reminders_daily", "ceo_summary_daily", "plans_daily", "invoice_reminders_daily", "dates_passed_daily", "jobs_close_daily", "infra_daily")} == {
        "followup_reminders_daily": "26 09:00", "ceo_summary_daily": "26 09:05", "plans_daily": "26 09:30", "invoice_reminders_daily": "26 10:00", "dates_passed_daily": "26 00:01", "jobs_close_daily": "26 00:05", "infra_daily": "26 05:32"}
    assert first("backup_nightly") == "25 21:30"                             # every hour at half past: 01:30 is one of them, and the next two are the second and third try
