"""Transactional case storage. PostgreSQL is used in Compose; SQLite supports local development."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
import time
import uuid
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FILES = Path(os.environ.get("TAVOMI_FILES_DIR", BASE / "private/uploads")).resolve()
SQLITE = Path(os.environ.get("TAVOMI_SQLITE_PATH", BASE / "private/tavomi.sqlite3"))
DSN = os.environ.get("DATABASE_URL") or os.environ.get("TAVOMI_DATABASE_URL")
REDIS_URL = os.environ.get("REDIS_URL") or os.environ.get("TAVOMI_REDIS_URL")


class Database:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, query, params=()):
        return self.connection.execute(
            query.replace("?", "%s") if DSN else query, params
        )

    def executemany(self, query, rows):
        if DSN:
            with self.connection.cursor() as cursor:
                cursor.executemany(query.replace("?", "%s"), rows)
        else:
            self.connection.executemany(query, rows)


@contextmanager
def transaction(write=False):
    if DSN:
        import psycopg
        from psycopg.rows import dict_row

        con = psycopg.connect(DSN, row_factory=dict_row)
    else:
        SQLITE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        con = sqlite3.connect(SQLITE, timeout=30, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.create_function("gen_random_uuid", 0, lambda: str(uuid.uuid4()))
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield Database(con)
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def init(role="tavomi_api"):
    """Runtime logins can use the schema but cannot migrate or bypass its policies."""
    FILES.mkdir(mode=0o700, parents=True, exist_ok=True)
    if DSN:
        with transaction() as db:
            row = db.execute(
                """SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"""
            ).fetchone()
            if row["rolname"] != role or row["rolsuper"] or row["rolbypassrls"]:
                raise RuntimeError(
                    "Use the restricted PostgreSQL runtime login for this service."
                )
            if not db.execute(
                """SELECT bool_and(row_security_active(table_name::regclass)) AS protected
                    FROM unnest(ARRAY['cases','files','jobs','case_transactions','transaction_sources','history','requests','family_archive','evidence_units','agent_runs']) AS table_name"""
            ).fetchone()["protected"]:
                raise RuntimeError(
                    "PostgreSQL row-level security must apply to all case tables."
                )
            if (
                db.execute(
                    "SELECT MAX(version) AS version FROM tavomi_schema"
                ).fetchone()["version"]
                != 7
            ):
                raise RuntimeError(
                    "Run the Tavomi database migration before starting the service."
                )
        return
    migrate()


def migrate():
    FILES.mkdir(mode=0o700, parents=True, exist_ok=True)
    ident = "UUID" if DSN else "TEXT"
    uuid_key = f"{ident} PRIMARY KEY DEFAULT (gen_random_uuid())"
    sessions = f"sessions (digest TEXT PRIMARY KEY, user_id {ident} NOT NULL REFERENCES users(id), case_id {ident} REFERENCES cases(id), expires BIGINT NOT NULL)"
    tables = [
        f"users (id {uuid_key}, name TEXT NOT NULL, demo INTEGER NOT NULL)",
        f"identities (issuer TEXT NOT NULL, subject TEXT NOT NULL, user_id {ident} NOT NULL REFERENCES users(id), PRIMARY KEY(issuer,subject))",
        f"cases (id {uuid_key}, data TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1)",
        f"members (case_id {ident} REFERENCES cases(id), user_id {ident} REFERENCES users(id), role TEXT NOT NULL, PRIMARY KEY(case_id,user_id))",
        sessions,
        f"history (case_id {ident} REFERENCES cases(id), user_id {ident} REFERENCES users(id), data TEXT NOT NULL, PRIMARY KEY(case_id,user_id))",
        f"requests (case_id {ident} REFERENCES cases(id), user_id {ident} REFERENCES users(id), key TEXT NOT NULL, fingerprint TEXT NOT NULL, PRIMARY KEY(case_id,user_id,key))",
        f"files (id {ident} PRIMARY KEY, case_id {ident} NOT NULL REFERENCES cases(id), uploader {ident} NOT NULL REFERENCES users(id), name TEXT NOT NULL, storage_key TEXT NOT NULL, checksum TEXT NOT NULL, bytes BIGINT NOT NULL, UNIQUE(case_id,checksum))",
        f"jobs (file_id {ident} PRIMARY KEY REFERENCES files(id), status TEXT NOT NULL, lease BIGINT NOT NULL DEFAULT 0, claim TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0)",
        f"agent_runs (id {uuid_key}, case_id {ident} NOT NULL REFERENCES cases(id) ON DELETE CASCADE, user_id {ident} NOT NULL REFERENCES users(id) ON DELETE CASCADE, chat_id TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, grant_digest TEXT NOT NULL, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', claim TEXT NOT NULL DEFAULT '', lease BIGINT NOT NULL DEFAULT 0, wake BIGINT NOT NULL DEFAULT 0, retries INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT -1, checkpoint TEXT NOT NULL DEFAULT '', interaction TEXT NOT NULL DEFAULT '', reply TEXT NOT NULL DEFAULT '', answer_id TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '', updated BIGINT NOT NULL, UNIQUE(case_id,user_id,request_id))",
        f"agent_events (run_id {ident} NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE, sequence INTEGER NOT NULL, activity TEXT NOT NULL, PRIMARY KEY(run_id,sequence))",
        "agent_usage (day TEXT NOT NULL, subject TEXT NOT NULL, calls INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day,subject))",
        f"case_transactions (case_id {ident} NOT NULL REFERENCES cases(id), id TEXT NOT NULL, position INTEGER NOT NULL, txn_date TEXT NOT NULL, amount_paise BIGINT NOT NULL CHECK(amount_paise>=0), direction TEXT NOT NULL CHECK(direction IN ('debit','credit')), category TEXT NOT NULL, document_id TEXT NOT NULL, locator TEXT NOT NULL, details TEXT NOT NULL, PRIMARY KEY(case_id,id))",
        f"transaction_sources (case_id {ident} NOT NULL, transaction_id TEXT NOT NULL, kind TEXT NOT NULL, position INTEGER NOT NULL, document_id TEXT NOT NULL, locator TEXT NOT NULL, details TEXT NOT NULL, PRIMARY KEY(case_id,transaction_id,kind,position), FOREIGN KEY(case_id,transaction_id) REFERENCES case_transactions(case_id,id) ON DELETE CASCADE)",
        f"evidence_units (case_id {ident} NOT NULL REFERENCES cases(id) ON DELETE CASCADE, document_id TEXT NOT NULL, position INTEGER NOT NULL, locator TEXT NOT NULL, text TEXT NOT NULL, search_text TEXT NOT NULL, PRIMARY KEY(case_id,document_id,position))",
        "tavomi_schema (version INTEGER PRIMARY KEY)",
        f"invites (digest TEXT PRIMARY KEY, case_id {ident} REFERENCES cases(id), expires BIGINT NOT NULL)",
        f"family_archive (slot INTEGER PRIMARY KEY CHECK(slot=1), case_id {ident} UNIQUE NOT NULL REFERENCES cases(id), owner_id {ident} NOT NULL REFERENCES users(id))",
    ]
    with transaction(True) as db:
        if DSN:
            db.execute("SELECT pg_advisory_xact_lock(75821891)")
        for table in tables:
            db.execute("CREATE TABLE IF NOT EXISTS " + table)
        db.execute("CREATE INDEX IF NOT EXISTS jobs_pending ON jobs(status,lease)")
        db.execute(
            "CREATE INDEX IF NOT EXISTS transactions_by_date ON case_transactions(case_id,txn_date,category)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS transactions_by_document ON case_transactions(case_id,document_id)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS sources_by_document ON transaction_sources(case_id,document_id)"
        )
        if not db.execute(
            "SELECT version FROM tavomi_schema WHERE version=1"
        ).fetchone():
            for case in db.execute("SELECT id,data FROM cases").fetchall():
                snapshot = json.loads(case["data"])
                store_transactions(db, case["id"], snapshot.pop("transactions", []))
                db.execute(
                    "UPDATE cases SET data=? WHERE id=?", (dumps(snapshot), case["id"])
                )
            db.execute("INSERT INTO tavomi_schema(version) VALUES(1)")
        if not db.execute(
            "SELECT version FROM tavomi_schema WHERE version=2"
        ).fetchone():
            db.execute("ALTER TABLE users ADD COLUMN picture TEXT")
            db.execute("INSERT INTO tavomi_schema(version) VALUES(2)")
        if not db.execute(
            "SELECT version FROM tavomi_schema WHERE version=4"
        ).fetchone():
            db.execute(
                "ALTER TABLE sessions ADD COLUMN archive_verified INTEGER NOT NULL DEFAULT 0"
            )
        if not db.execute("SELECT 1 FROM tavomi_schema WHERE version=5").fetchone():
            db.execute(
                "ALTER TABLE jobs ADD COLUMN index_only INTEGER NOT NULL DEFAULT 0"
            )
            db.execute("ALTER TABLE requests ADD COLUMN claim TEXT NOT NULL DEFAULT ''")
            db.execute(
                "ALTER TABLE requests ADD COLUMN expires BIGINT NOT NULL DEFAULT 0"
            )
            db.execute(
                "ALTER TABLE requests ADD COLUMN answer_id TEXT NOT NULL DEFAULT ''"
            )
            db.execute(
                """UPDATE jobs SET index_only=1,status='queued',lease=0,claim='',attempts=0
                       WHERE status IN ('done','review')"""
            )
            db.execute("INSERT INTO tavomi_schema(version) VALUES(5)")
        if not db.execute("SELECT 1 FROM tavomi_schema WHERE version=6").fetchone():
            db.execute(
                "ALTER TABLE requests ADD COLUMN activity TEXT NOT NULL DEFAULT ''"
            )
            db.execute("INSERT INTO tavomi_schema(version) VALUES(6)")
        if not db.execute("SELECT 1 FROM tavomi_schema WHERE version=7").fetchone():
            if DSN:
                db.execute("ALTER TABLE sessions ALTER COLUMN case_id DROP NOT NULL")
            elif any(column["name"] == "case_id" and column["notnull"] for column in db.execute("PRAGMA table_info(sessions)")):
                db.execute("ALTER TABLE sessions RENAME TO sessions_with_case")
                db.execute("CREATE TABLE " + sessions)
                db.execute("ALTER TABLE sessions ADD COLUMN archive_verified INTEGER NOT NULL DEFAULT 0")
                db.execute("""INSERT INTO sessions(digest,user_id,case_id,expires,archive_verified)
                              SELECT digest,user_id,case_id,expires,archive_verified FROM sessions_with_case""")
                db.execute("DROP TABLE sessions_with_case")
            db.execute("INSERT INTO tavomi_schema(version) VALUES(7)")
        # Additive only, so the previous build still accepts schema version 7 and can be rolled back to.
        if DSN:
            db.execute("ALTER TABLE jobs ADD COLUMN IF NOT EXISTS allow_vision INTEGER NOT NULL DEFAULT 0")
        elif not any(column["name"] == "allow_vision" for column in db.execute("PRAGMA table_info(jobs)")):
            db.execute("ALTER TABLE jobs ADD COLUMN allow_vision INTEGER NOT NULL DEFAULT 0")
        db.execute("CREATE INDEX IF NOT EXISTS agent_ready ON agent_runs(status,lease,updated)")
        db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS agent_active_chat ON agent_runs(case_id,user_id,chat_id)
            WHERE status IN ('queued','running','retry_scheduled','waiting_for_user','waiting_for_approval','paused')""")
        if not DSN:
            for event in ("INSERT", "UPDATE"):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS family_member_{event}
                    BEFORE {event} ON members WHEN EXISTS (
                        SELECT 1 FROM family_archive f WHERE f.case_id=NEW.case_id
                        AND (f.owner_id<>NEW.user_id OR NEW.role<>'owner'))
                    BEGIN SELECT RAISE(ABORT,'Private workspace'); END""")
            db.execute("""CREATE TRIGGER IF NOT EXISTS family_invite_insert BEFORE INSERT ON invites
                WHEN EXISTS(SELECT 1 FROM family_archive WHERE case_id=NEW.case_id)
                BEGIN SELECT RAISE(ABORT,'Private workspace'); END""")
        if DSN:
            from .postgres import install

            install(db.connection)
        # v3 requires the new subject-bound profile update function on PostgreSQL.
        db.execute(
            "INSERT INTO tavomi_schema(version) VALUES(3) ON CONFLICT(version) DO NOTHING"
        )
        db.execute(
            "INSERT INTO tavomi_schema(version) VALUES(4) ON CONFLICT(version) DO NOTHING"
        )


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


@lru_cache(maxsize=1)
def _pan_key():
    """Publish a complete key atomically so API and worker always use the same key."""
    FILES.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = FILES / ".pan-key"
    if not key.exists():
        with tempfile.NamedTemporaryFile(dir=FILES, delete=False) as temporary:
            temporary.write(secrets.token_bytes(32))
            temporary.flush()
            os.fsync(temporary.fileno())
        try:
            os.link(temporary.name, key)
        except FileExistsError:
            pass
        finally:
            os.unlink(temporary.name)
    return key.read_bytes()


def pan_fingerprint(pan):
    return hmac.new(
        _pan_key(), pan.strip().upper().encode(), hashlib.sha256
    ).hexdigest()


def read_case(db, case_id, lock=False):
    suffix = (" FOR UPDATE" if lock else " FOR SHARE") if DSN and lock is not None else ""
    row = db.execute(
        "SELECT data,version FROM cases WHERE id=?" + suffix, (case_id,)
    ).fetchone()
    if not row:
        raise CaseUnavailable()
    case = json.loads(row["data"])
    case.setdefault("folders", [])
    records = db.execute(
        """SELECT * FROM case_transactions WHERE case_id=? ORDER BY position""",
        (case_id,),
    ).fetchall()
    items = {}
    for record in records:
        items[record["id"]] = {
            **json.loads(record["details"]),
            "id": record["id"],
            "date": record["txn_date"],
            "amountPaise": record["amount_paise"],
            "direction": record["direction"],
            "category": record["category"],
            "documentId": record["document_id"],
            "locator": record["locator"],
            "evidence": [],
        }
    for source in db.execute(
        "SELECT * FROM transaction_sources WHERE case_id=? ORDER BY transaction_id,kind,position",
        (case_id,),
    ).fetchall():
        items[source["transaction_id"]].setdefault(source["kind"], []).append(
            {
                **json.loads(source["details"]),
                "documentId": source["document_id"],
                "locator": source["locator"],
            }
        )
    case["transactions"] = list(items.values())
    return case, row["version"]


class CaseUnavailable(Exception):
    """A case or its membership disappeared during this request."""


LEDGER_FIELDS = {
    "id",
    "date",
    "amountPaise",
    "direction",
    "category",
    "documentId",
    "locator",
    "evidence",
    "additionalSources",
}


def store_transactions(db, case_id, rows):
    # The caller holds the case lock. Reconciliation may merge imported rows or replace evidence.
    db.execute("DELETE FROM case_transactions WHERE case_id=?", (case_id,))
    ledger, sources = [], []
    for position, row in enumerate(rows):
        ledger.append(
            (
                case_id,
                row["id"],
                position,
                row["date"],
                row["amountPaise"],
                row["direction"],
                row["category"],
                row["documentId"],
                row["locator"],
                dumps({k: v for k, v in row.items() if k not in LEDGER_FIELDS}),
            )
        )
        for kind in ("evidence", "additionalSources"):
            for index, source in enumerate(row.get(kind, [])):
                sources.append(
                    (
                        case_id,
                        row["id"],
                        kind,
                        index,
                        source["documentId"],
                        source["locator"],
                        dumps(
                            {
                                k: v
                                for k, v in source.items()
                                if k not in ("documentId", "locator")
                            }
                        ),
                    )
                )
    cursor = db.connection.cursor()
    try:
        for table, columns, values in (
            (
                "case_transactions",
                "case_id,id,position,txn_date,amount_paise,direction,category,document_id,locator,details",
                ledger,
            ),
            (
                "transaction_sources",
                "case_id,transaction_id,kind,position,document_id,locator,details",
                sources,
            ),
        ):
            if values:
                placeholders = ",".join(["%s" if DSN else "?"] * len(values[0]))
                cursor.executemany(
                    f"INSERT INTO {table}({columns}) VALUES({placeholders})", values
                )
    finally:
        cursor.close()


def case_metadata(case):
    return dumps({k: v for k, v in case.items() if k != "transactions"})


def save_case(db, case_id, data, *, ledger=False):
    db.execute(
        "UPDATE cases SET data=?, version=version+1 WHERE id=?",
        (case_metadata(data), case_id),
    )
    if ledger:
        store_transactions(db, case_id, data["transactions"])


def history(db, user_id, case_id):
    row = db.execute(
        "SELECT data FROM history WHERE user_id=? AND case_id=?", (user_id, case_id)
    ).fetchone()
    return json.loads(row["data"]) if row else []


def save_history(db, user_id, case_id, answers):
    db.execute(
        "INSERT INTO history(case_id,user_id,data) VALUES(?,?,?) ON CONFLICT(case_id,user_id) DO UPDATE SET data=excluded.data",
        (case_id, user_id, dumps(answers)),
    )


def summarize(records):
    """Preserve the last finding and its source transaction IDs under each topic."""
    topics = {}
    for record in records:
        for topic in record.get("topics", []):
            topics[topic["title"]] = topic
    return {
        "turns": sum(r.get("turns", 1) for r in records),
        "topics": list(topics.values()),
    }


def memory(answers):
    records = []
    for answer in answers:
        topics = [
            {
                "title": s["title"],
                "finding": s.get("text", "")[:480],
                "transactionIds": s.get("transactionIds", [])[:30],
            }
            for s in answer.get("sections", [])
        ]
        records.append(
            {"answerId": answer["id"], "question": answer["question"], "topics": topics}
        )
    groups, blocks = [], []
    for offset in range(0, len(records) - 9, 10):
        blocks.append(summarize(records[offset : offset + 10]))
        if len(blocks) == 10:
            groups.append(summarize(blocks))
            blocks = []
    return {
        "groups": groups,
        "blocks": blocks,
        "recent": records[len(records) // 10 * 10 :],
    }


@lru_cache(maxsize=1)
def cache():
    if REDIS_URL:
        import redis

        return redis.Redis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_timeout=0.4,
            socket_connect_timeout=0.4,
            retry_on_timeout=False,
        )
    return None


def conversation(case_id, user_id, version, answers):
    key = f"tavomi:memory:{case_id}:{user_id}"
    history_hash = digest(dumps(answers))
    client = cache()
    if client is not None:
        import redis

        try:
            cached = client.get(key)
            if cached:
                payload = json.loads(cached)
                if (
                    payload["version"] == version
                    and payload.get("historyHash") == history_hash
                ):
                    return payload["memory"]
        except (redis.RedisError, ValueError, KeyError):
            pass
    result = memory(answers)
    if client is not None:
        try:
            client.setex(
                key,
                86400,
                dumps(
                    {"version": version, "historyHash": history_hash, "memory": result}
                ),
            )
        except redis.RedisError:
            pass
    return result


def make_session(db, user_id, case_id):
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO sessions(digest,user_id,case_id,expires) VALUES(?,?,?,?)",
        (digest(token), user_id, case_id, int(time.time()) + 86400 * 30),
    )
    return token


def initial_case(name, seed):
    return {
        "caseName": name,
        "documents": [],
        "folders": [],
        "transactions": [],
        "notes": [],
        "panMasked": "",
        **seed,
    }


def new_case(db, user_id, data, case_id=None):
    case_id = case_id or str(uuid.uuid4())
    row = db.execute(
        "INSERT INTO cases(id,data) VALUES(?,?) ON CONFLICT(id) DO NOTHING RETURNING id",
        (case_id, case_metadata(data)),
    ).fetchone()
    if not row:
        owner = db.execute(
            "SELECT 1 FROM members WHERE case_id=? AND user_id=? AND role='owner'",
            (case_id, user_id),
        ).fetchone()
        if not owner:
            raise CaseUnavailable()
        return case_id
    db.execute(
        "INSERT INTO members(case_id,user_id,role) VALUES(?,?,'owner')",
        (case_id, user_id),
    )
    store_transactions(db, case_id, data["transactions"])
    return case_id


def _archive_case():
    from .family_archive import ARCHIVE_NAME, seed_archive

    return initial_case(
        ARCHIVE_NAME, {**seed_archive(), "isDemo": False, "isSampleCase": False}
    )


def archive_access(db, session_digest, subject, verified):
    if DSN:
        created = db.execute(
            "SELECT * FROM tavomi_archive_access(?,?)", (subject, verified)
        ).fetchone()
        if created:
            case = _archive_case()
            cid = created["new_case"]
            db.execute("UPDATE cases SET data=? WHERE id=?", (case_metadata(case), cid))
            store_transactions(db, cid, case["transactions"])
            if not db.execute(
                "SELECT tavomi_select(?) AS restored", (created["prior_case"],)
            ).fetchone()["restored"]:
                raise CaseUnavailable()
        return

    # SQLite holds BEGIN IMMEDIATE throughout identity verification and first-time seeding.
    actor = db.execute(
        """SELECT s.user_id,s.case_id,s.archive_verified FROM sessions s
        JOIN identities i ON i.user_id=s.user_id WHERE s.digest=? AND s.expires>?
        AND i.issuer='https://accounts.google.com' AND i.subject=?""",
        (session_digest, int(time.time()), subject),
    ).fetchone()
    if not actor:
        return
    uid, cid = actor["user_id"], actor["case_id"]
    archive = db.execute(
        "SELECT case_id,owner_id FROM family_archive WHERE slot=1"
    ).fetchone()
    if not verified or (archive and archive["owner_id"] != uid):
        if actor["archive_verified"]:
            if archive and archive["case_id"] == cid:
                remaining = db.execute(
                    """SELECT case_id FROM members WHERE user_id=? AND case_id<>?
                    ORDER BY (role='owner') DESC,case_id LIMIT 1""",
                    (uid, cid),
                ).fetchone()
                cid = remaining["case_id"] if remaining else None
            db.execute(
                "UPDATE sessions SET archive_verified=0,case_id=? WHERE digest=?",
                (cid, session_digest),
            )
        return
    if not archive:
        archive_id = new_case(db, uid, _archive_case())
        db.execute(
            "INSERT INTO family_archive(slot,case_id,owner_id) VALUES(1,?,?)",
            (archive_id, uid),
        )
    db.execute(
        "UPDATE sessions SET archive_verified=1 WHERE digest=?", (session_digest,)
    )


def file_path(storage_key):
    path = (FILES / storage_key).resolve()
    if not path.is_relative_to(FILES):
        raise ValueError("Invalid document path")
    return path


if __name__ == "__main__":
    migrate()
