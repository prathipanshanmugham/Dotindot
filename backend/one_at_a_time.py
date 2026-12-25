"""Two changes to the same record wait for each other.

Most actions look first and change after: is this expense still waiting? then pay it and write the ledger entry. When two people (or a person
and an AI, or one impatient thumb) did that in the same moment, both looked before either had changed anything, and the ledger got two entries,
one quotation became two invoices, or one of two payments was lost. So requests that change the same record go one at a time, and the second one
sees what the first one did. Different records, and everything that only reads, are never held up.

The app runs as one process (deploy/README.md), so the queue is kept here in memory.
"""
import asyncio
import hashlib
import re
from typing import Optional

READS = {"GET", "HEAD", "OPTIONS"}
RECORD = re.compile(r"(?=.*\d)[\w.@-]{6,}$")                      # the part of an address that names a record: a UUID, "seed-client-10"…
# made at most once for the whole company, whoever asks
ONCE = {"/api/hr/payroll/runs", "/api/revenue/draft-invoices", "/api/website-publish", "/api/reminders/run", "/api/backups/run", "/api/team-chat/tasks/remind-now", "/api/infra/run", "/api/org/bootstrap"}
# long conversations with another service: nothing to protect, and they would hold others up
FREE = ("/api/mcp", "/api/ai/", "/api/oauth/", "/api/chat")
# they ask another service and can take a while: only the same question waits, not someone who edits the record meanwhile
SLOW = ("/check", "/sync", "/test", "/remind", "/payment-link", "/send")


def queue_for(method: str, path: str, authorization: str) -> Optional[str]:
    """The name of the queue this request waits in, or None."""
    if method in READS or not path.startswith("/api/") or path.startswith(FREE):
        return None
    if path.endswith(SLOW):
        return path
    parts = path.rstrip("/").split("/")
    for n, part in enumerate(parts[3:], 3):                        # everything about one record shares its queue
        if RECORD.match(part):
            return "/".join(parts[:n + 1])
    if path.rstrip("/") in ONCE:
        return path.rstrip("/")
    if not authorization:                                         # sign-in and the website's forms
        return None
    return f"{path} {hashlib.sha256(authorization.encode()).hexdigest()[:16]}"      # adding something: one at a time for each person


class OneAtATime:
    def __init__(self, app):
        self.app, self.queues = app, {}

    async def __call__(self, scope, receive, send):
        name = None
        if scope["type"] == "http":
            who = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"authorization"), "")
            name = queue_for(scope["method"], scope["path"], who)
        if name is None:
            return await self.app(scope, receive, send)
        queue = self.queues.setdefault(name, [asyncio.Lock(), 0])
        queue[1] += 1
        mine = False
        try:
            await queue[0].acquire()
            mine = True

            async def answer(message):
                nonlocal mine
                if mine and message["type"] == "http.response.start":     # done; how fast the answer travels is nobody else's concern
                    mine = False
                    queue[0].release()
                await send(message)
            await self.app(scope, receive, answer)
        finally:
            if mine:
                queue[0].release()
            queue[1] -= 1
            if not queue[1]:
                self.queues.pop(name, None)
