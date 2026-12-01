"""Durable, case-bound question runs. Workers own a run only while its lease is live."""

import json
import logging
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Event
from uuid import uuid4

from . import db
from .services import ai_config, mask

log = logging.getLogger(__name__)
LEASE = 90
QUESTION_THREADS = 4  # a slow question must not block the others
ACTIVE = ("queued", "running", "retry_scheduled", "waiting_for_user", "waiting_for_approval", "paused")
SQLITE_GRANT = """EXISTS(SELECT 1 FROM sessions s JOIN members m ON (m.user_id,m.case_id)=(r.user_id,r.case_id)
    LEFT JOIN family_archive f ON f.case_id=r.case_id WHERE s.digest=r.grant_digest AND s.user_id=r.user_id
    AND s.expires>? AND (f.case_id IS NULL OR (f.owner_id=r.user_id AND m.role='owner' AND s.archive_verified=1)))"""


def enabled():
    return os.getenv("TAVOMI_AGENT_RUNS", "0") == "1" and bool(ai_config())


@dataclass(frozen=True)
class Context:
    id: str
    claim: str
    case_id: str

    @property
    def headers(self):
        return {"X-Tavomi-Case": self.case_id}


def actor(connection, run):
    if db.DSN:
        connection.execute("SELECT set_config('tavomi.agent_run',?,true),set_config('tavomi.agent_claim',?,true)", (run.id, run.claim))
        return connection.execute("SELECT * FROM tavomi_agent_actor()").fetchone()
    now = int(time.time())
    return connection.execute(f"""SELECT r.user_id,r.case_id,u.name,u.demo,m.role,u.picture,f.case_id IS NOT NULL AS is_family_archive
        FROM agent_runs r JOIN users u ON u.id=r.user_id JOIN members m ON (m.user_id,m.case_id)=(r.user_id,r.case_id)
        LEFT JOIN family_archive f ON f.case_id=r.case_id WHERE r.id=? AND r.claim=? AND r.status='running'
        AND r.lease>? AND {SQLITE_GRANT}""", (run.id, run.claim, now, now)).fetchone()


def claim():
    owner = str(uuid4())
    now = int(time.time())
    with db.transaction(True) as connection:
        if db.DSN:
            key = connection.execute("SELECT tavomi_claim_agent(?) AS id", (owner,)).fetchone()["id"]
            if not key:
                return None
            connection.execute("SELECT set_config('tavomi.agent_run',?,true),set_config('tavomi.agent_claim',?,true)", (str(key), owner))
        else:
            connection.execute("DELETE FROM agent_runs WHERE status IN ('succeeded','failed','stopped','support') AND updated<?", (now-604800,))
            connection.execute(f"""UPDATE agent_runs AS r SET status='paused',claim='',lease=0,updated=?
                WHERE status IN ('queued','running','retry_scheduled','waiting_for_user','waiting_for_approval') AND NOT {SQLITE_GRANT}""", (now, now))
            candidate = connection.execute("""SELECT id FROM agent_runs WHERE status='queued' OR
                (status='running' AND lease<=?) OR (status='retry_scheduled' AND wake<=?) ORDER BY updated,id LIMIT 1""", (now,now)).fetchone()
            if not candidate:
                return None
            key = candidate["id"]
            connection.execute("UPDATE agent_runs SET status='running',claim=?,lease=? WHERE id=?", (owner, now + LEASE, key))
        row = connection.execute("SELECT case_id,payload FROM agent_runs WHERE id=?", (str(key),)).fetchone()
        if row:
            return Context(str(key), owner, str(row["case_id"])), json.loads(row["payload"])
    return None


def update(connection, run, **fields):
    if not actor(connection, run):
        return False
    fields["updated"] = int(time.time())
    names = ",".join(name + "=?" for name in fields)
    return connection.execute(f"UPDATE agent_runs SET {names} WHERE id=? AND claim=? AND status='running'",
                              (*fields.values(), run.id, run.claim)).rowcount == 1


def renew(connection, run):
    return update(connection, run, lease=int(time.time()) + LEASE)


def event(connection, run, message):
    message = mask(message)[:300]
    if not update(connection, run, lease=int(time.time()) + LEASE):
        return False
    connection.execute("""INSERT INTO agent_events(run_id,sequence,activity)
        SELECT ?,COALESCE(MAX(sequence),0)+1,? FROM agent_events WHERE run_id=?""", (run.id, message, run.id))
    return True


def take_call(connection, run, person):
    if not renew(connection, run):
        return False
    if not person["demo"]:
        return True
    today = datetime.now(UTC).date().isoformat()
    if db.DSN:
        return connection.execute("SELECT tavomi_agent_meter(?,240,3000) AS ok", (today,)).fetchone()["ok"]
    user = person["user_id"]
    connection.executemany("INSERT INTO agent_usage(day,subject) VALUES(?,?) ON CONFLICT DO NOTHING", [(today, "guest"), (today, user)])
    entries = {row["subject"]: row["calls"] for row in connection.execute(
        "SELECT subject,calls FROM agent_usage WHERE day=? AND subject IN ('guest',?)", (today, user)).fetchall()}
    if entries["guest"] >= 3000 or entries[user] >= 240:
        return False
    connection.execute("UPDATE agent_usage SET calls=calls+1 WHERE day=? AND subject IN ('guest',?)", (today, user))
    return True


def snapshot(connection, row, after=0):
    events = [dict(entry) for entry in connection.execute("""SELECT sequence,activity FROM (
            SELECT sequence,activity FROM agent_events WHERE run_id=? AND sequence>? ORDER BY sequence DESC LIMIT 20
        ) AS recent ORDER BY sequence""", (str(row["id"]), after)).fetchall()]
    payload = json.loads(row["payload"])
    return {"id": str(row["id"]), "chatId": row["chat_id"], "status": row["status"], "question": payload["question"],
            "selectedIds": payload.get("selectedIds", []), "language": payload["language"], "events": events,
            "cursor": events[-1]["sequence"] if events else after, "detail": row["detail"],
            "interaction": (json.loads(row["interaction"]) if row["interaction"] else None), "answerId": row["answer_id"] or None}


def active_runs(connection, case_id, user_id):
    if not case_id or not enabled():
        return []
    return [snapshot(connection, row) for row in connection.execute("""SELECT * FROM agent_runs WHERE case_id=? AND user_id=?
        AND status IN ('queued','running','retry_scheduled','waiting_for_user','waiting_for_approval','paused','failed') ORDER BY updated DESC LIMIT 20""",
        (case_id, user_id)).fetchall()]


def run(stop=None):
    from .app import ask

    stop = stop or Event()
    while not stop.is_set():
        try:
            item = claim() if enabled() else None
            if item:
                context, payload = item
                try:
                    ask(context, payload)
                except Exception as error:
                    log.info("Question run did not complete (%s)", type(error).__name__)
                    with db.transaction(True) as connection:
                        update(connection, context, status="failed", lease=0,
                               detail="Tavomi couldn’t finish checking these records. Retry the question.")
                continue
        except Exception as error:
            log.warning("Agent worker will retry after %s", type(error).__name__)
        stop.wait(1)
