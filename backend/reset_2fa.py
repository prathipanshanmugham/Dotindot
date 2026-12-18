"""Locked out of two-step login with no backup codes (and no other super admin to reset it)? On the server:

    cd /var/www/dotindot/backend && ./venv/bin/python reset_2fa.py you@dotindot.in

Clears that login's authenticator, trusted devices and sessions. If their role must use two-step login, they set it
up again at the next sign-in. Logged in the activity log as "two_step_reset" by "server console".
"""
import asyncio
import sys
from datetime import datetime, timezone
import uuid


async def main(email: str) -> int:
    from database import db
    u = await db.users.find_one({"email": email.strip().lower()}, {"_id": 0, "id": 1, "name": 1})
    if not u:
        print(f"No login with the email {email}")
        return 1
    await db.user_mfa.delete_one({"user_id": u["id"]})
    await db.mfa_trusted.delete_many({"user_id": u["id"]})
    await db.users.update_one({"id": u["id"]}, {"$set": {"mfa_enabled": False}})
    await db.login_sessions.update_many({"user_id": u["id"], "revoked": False}, {"$set": {"revoked": True}})
    await db.activity_logs.insert_one({"id": str(uuid.uuid4()), "user_id": None, "user_email": None, "user_name": "server console", "role": "system",
                                       "action": "two_step_reset", "entity_type": "user", "entity_id": u["id"], "entity_name": u["name"],
                                       "timestamp": datetime.now(timezone.utc).isoformat()})
    print(f"Two-step login reset for {u['name']} ({email}). They set it up again at the next sign-in.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(asyncio.run(main(sys.argv[1])))
