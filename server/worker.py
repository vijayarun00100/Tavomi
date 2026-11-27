"""Lease-backed extraction shared by the standalone worker and local development server."""

import logging
import time
import uuid
from contextlib import contextmanager
from threading import Event, Thread

from . import db
from .finance import build_answer, mask, read_upload, reconcile

log = logging.getLogger(__name__)


def update_pan(case):
    fingerprint = case.get("_panFingerprint")
    for doc in case["documents"]:
        doc["panMatch"] = bool(
            fingerprint and fingerprint in (doc.get("panFingerprints") or [])
        )
        if doc["panMatch"]:
            doc["panOwner"] = case.get("panOwner", "Record holder")
        else:
            doc.pop("panOwner", None)


def current_answers(connection, user_id, case_id, case):
    """Revise only this member's history under their own case-scoped session."""
    answers = db.history(connection, user_id, case_id)
    revision = case.get("_evidenceRevision", 0)
    if all(a.get("_revision", 0) == revision for a in answers):
        return answers
    prior = []
    for old in answers:
        if old.get("_revision", 0) != revision:
            new = build_answer(
                {**case, "answers": prior},
                old["question"],
                old.get("language", "en"),
                selected_ids=old.get("selectedIds"),
                use_model=False,
            )
            if (new["sections"], new.get("summary")) != (
                old["sections"],
                old.get("summary"),
            ):
                old.setdefault(
                    "original",
                    {"summary": old.get("summary"), "sections": old["sections"]},
                )
                old["sections"] = new["sections"]
                old["summary"] = new["summary"]
                old.pop("proposedAction", None)
                if "proposedAction" in new:
                    old["proposedAction"] = new["proposedAction"]
                old["updated"] = True
            old["_revision"] = revision
        prior.append(old)
    return prior


def evidence_changed(case):
    reconcile(case)
    update_pan(case)
    case["_evidenceRevision"] = case.get("_evidenceRevision", 0) + 1


def renew_job_lease(file_id, claim):
    now = int(time.time())
    with db.transaction(True) as connection:
        if db.DSN:
            connection.execute("SELECT set_config('tavomi.job_claim',?,true)", (claim,))
            # The same database clock is used for claims, RLS checks and renewal.
            changed = connection.execute(
                """UPDATE jobs SET lease=extract(epoch FROM statement_timestamp())::bigint+300
                   WHERE file_id=? AND claim=? AND status='processing'""",
                (file_id, claim),
            )
        else:
            changed = connection.execute(
                "UPDATE jobs SET lease=? WHERE file_id=? AND claim=? AND status='processing' AND lease>?",
                (now + 300, file_id, claim, now),
            )
        return changed.rowcount == 1


@contextmanager
def extraction_lease(file_id, claim):
    """Keep a live OCR job claim fresh. A failed process relinquishes its lease after five minutes."""
    stop = Event()

    def heartbeat():
        deadline = time.monotonic() + 1800
        while not stop.wait(60) and time.monotonic() < deadline:
            try:
                if not renew_job_lease(file_id, claim):
                    return
            except Exception as exc:  # noqa: BLE001 - let the next heartbeat retry database or transport errors
                log.warning("Document lease renewal failed (%s)", type(exc).__name__)

    thread = Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)


def process_one():
    now = int(time.time())
    with db.transaction(True) as connection:
        claim = str(uuid.uuid4())
        if db.DSN:
            row = connection.execute(
                "SELECT * FROM tavomi_claim(?)", (claim,)
            ).fetchone()
        else:
            row = connection.execute(
                """SELECT j.file_id,j.attempts,f.case_id,f.storage_key,f.name FROM jobs j JOIN files f ON f.id=j.file_id
                WHERE j.status='queued' OR (j.status='processing' AND j.lease<=?) ORDER BY j.attempts,j.file_id LIMIT 1""",
                (now,),
            ).fetchone()
            if row:
                connection.execute(
                    "UPDATE jobs SET status='processing',claim=?,lease=?,attempts=attempts+1 WHERE file_id=?",
                    (claim, now + 300, row["file_id"]),
                )
        if not row:
            return False
        file_id, case_id = str(row["file_id"]), str(row["case_id"])
    try:
        if row["attempts"] >= 3:
            raise ValueError("Import exhausted retries")
        with extraction_lease(file_id, claim):
            doc, transactions = read_upload(
                db.file_path(row["storage_key"]), row["name"], file_id
            )
        doc["id"] = file_id
        terminal = "done"
    except Exception as exc:  # noqa: BLE001 - third-party readers have independent exception types
        log.warning(
            "Document extraction needs review for job %s (%s)",
            file_id,
            type(exc).__name__,
        )
        doc = {
            "id": file_id,
            "name": mask(row["name"]),
            "kind": "Document",
            "status": "review",
            "detail": "The original is available. Check its format or upload a clearer copy.",
        }
        transactions, terminal = [], "review"
    with db.transaction(True) as connection:
        if db.DSN:
            connection.execute("SELECT set_config('tavomi.job_claim',?,true)", (claim,))
        lock = " FOR UPDATE" if db.DSN else ""
        valid = connection.execute(
            "SELECT 1 FROM jobs WHERE file_id=? AND claim=? AND status='processing'"
            + lock,
            (file_id, claim),
        ).fetchone()
        if not valid:
            return True
        case, _ = db.read_case(connection, case_id, lock=True)
        case["documents"] = [
            {**doc, "folderId": item.get("folderId")} if item["id"] == file_id else item
            for item in case["documents"]
        ]
        case["transactions"].extend(transactions)
        evidence_changed(case)
        db.save_case(connection, case_id, case, ledger=True)
        updated = connection.execute(
            "UPDATE jobs SET status=?,lease=0 WHERE file_id=? AND claim=? AND status='processing'",
            (terminal, file_id, claim),
        )
        if updated.rowcount != 1:
            raise RuntimeError("Document lease expired before completion")
    return True


def run(stop=None):
    stop = stop or Event()
    while not stop.is_set():
        try:
            if process_one():
                continue
        except Exception as exc:  # noqa: BLE001 - the supervisor must survive transient database failures
            log.error("Extraction worker will retry after %s", type(exc).__name__)
        stop.wait(1)


if __name__ == "__main__":
    db.init("tavomi_worker")
    run()
