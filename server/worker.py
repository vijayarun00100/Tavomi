"""Lease-backed extraction shared by the standalone worker and local development server."""

import logging
import os
import time
import uuid
from contextlib import contextmanager
from threading import Event, Thread

from . import db
from .evidence import answer_coverage, replace_units
from .evidence_agent import refresh_agent_answer
from .finance import NOTED_ROWS, build_answer, case_for_selection, change_note, mask, read_upload, reconcile
from .ingest import infer, recognize
from .services import ai_config, identity_document, read_hosted_image

log = logging.getLogger(__name__)
# Saved answers are revised when next viewed, so a case remembers recent changes.
REMEMBERED_CHANGES = 200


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


def add_change_note(answer, case):
    """Say which payments cited by the answer have gained evidence since it was saved."""
    cited = {i for s in answer["sections"] for i in s.get("transactionIds", [])}
    rows = {t["id"]: t for t in case["transactions"]}
    changes = {
        c["id"]: c
        for c in case.get("_evidenceChanges", [])
        if c["revision"] > answer.get("_revision", 0)
        and c["id"] in cited
        and c["id"] in rows
    }
    if changes:
        answer["changeIds"] = list(changes)
        answer["changeNote"] = " ".join(
            change_note(rows[i], changes[i], answer.get("language", "en"))
            for i in list(changes)[:NOTED_ROWS]
        )


def displayed_sections(sections):
    return [{key: value for key, value in section.items() if key != "_spoken"} for section in sections]


def current_answers(connection, user_id, case_id, case):
    """Revise only this member's history under their own case-scoped session."""
    answers = db.history(connection, user_id, case_id)
    revision = case.get("_evidenceRevision", 0)
    if all(a.get("_revision", 0) == revision for a in answers):
        return answers
    prior = []
    for old in answers:
        if old.get("_revision", 0) != revision:
            if old.get("answerMode") == "action":
                prior.append(old)
                continue
            scoped_case = case_for_selection(case, old.get("selectedIds"))
            if old.get("answerMode") == "agent":
                new = refresh_agent_answer(old, scoped_case)
                if new is None:
                    old["needsReview"] = True
                    old["_revision"] = revision
                    prior.append(old)
                    continue
            else:
                new = build_answer(
                    {
                        **case,
                        "answers": [
                            a for a in prior if a.get("chatId") == old.get("chatId")
                        ]
                        if old.get("chatId")
                        else prior,
                    },
                    old["question"],
                    old.get("language", "en"),
                    selected_ids=old.get("selectedIds"),
                    use_model=False,
                    focused=old.get("focusedDocument"),
                )
            # A checked answer's summary is its spoken blocks, so only its sections show whether the evidence changed.
            changed = displayed_sections(new["sections"]) != displayed_sections(old["sections"]) or (
                not old.get("blocks") and new.get("summary") != old.get("summary")
            )
            if changed:
                old.pop("blocks", None)  # they were written for the old evidence
                old.pop("followUps", None)
                old.setdefault(
                    "original",
                    {"summary": old.get("summary"), "sections": old["sections"]},
                )
                add_change_note(old, case)
                old["summary"] = new["summary"]
                old.pop("proposedAction", None)
                if "proposedAction" in new:
                    old["proposedAction"] = new["proposedAction"]
                old["updated"] = True
            old["sections"] = new["sections"]
            old["_revision"] = revision
            old.pop("_searchedDocuments", None)
            old["scope"] = "selection" if old.get("selectedIds") else "workspace"
            coverage = answer_coverage(scoped_case, old)
            if coverage:
                old["coverage"] = coverage
            else:
                old.pop("coverage", None)
        prior.append(old)
    return prior


def explanations(case):
    return {
        t["id"]: (t.get("status"), t.get("documentedCategory"))
        for t in case["transactions"]
    }


def evidence_changed(case, before=None):
    """Reconcile the case and remember which payments gained or lost agreement.

    Pass `before` when the caller has already reconciled the new evidence.
    """
    before = before or explanations(case)
    reconcile(case)
    update_pan(case)
    revision = case.get("_evidenceRevision", 0) + 1
    case["_evidenceRevision"] = revision
    after = explanations(case)
    changes = [
        {
            "revision": revision,
            "id": t["id"],
            "category": t["documentedCategory"],
            "documentName": next(
                (
                    e["label"]
                    for e in t["evidence"]
                    if e.get("category") == t["documentedCategory"]
                ),
                "",
            ),
        }
        for t in case["transactions"]
        if t["status"] in ("documented", "conflict")
        and before.get(t["id"]) != after[t["id"]]
    ]
    case["_evidenceChanges"] = (case.get("_evidenceChanges", []) + changes)[
        -REMEMBERED_CHANGES:
    ]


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


def image_reader(methods, index_only, allow_vision=False):
    """Local OCR first. When the workspace allows it, the AI reads the picture too, unless the page is an identity document."""
    config = ai_config()
    started = time.monotonic()

    def read(image, locator):
        text = None
        local = recognize(image)
        if config and allow_vision and not index_only and local.strip() and not identity_document(local) and time.monotonic() - started < 240:
            text = read_hosted_image(config, image)
        methods[locator] = "local" if text is None else "vision"
        return local if text is None else text

    return read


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
        if db.DSN:
            connection.execute("SELECT set_config('tavomi.job_claim',?,true)", (claim,))
        job = connection.execute("SELECT index_only,allow_vision FROM jobs WHERE file_id=?", (file_id,)).fetchone()
        index_only = job["index_only"]
    units = []
    image_methods = {}
    try:
        if row["attempts"] >= 3:
            raise ValueError("Import exhausted retries")
        with extraction_lease(file_id, claim):
            with db.transaction() as connection:
                if db.DSN:
                    connection.execute("SELECT set_config('tavomi.job_claim',?,true)", (claim,))
                source_case, _ = db.read_case(connection,case_id)
            propose = None
            if source_case.get("hostedAnalysis") and not index_only:
                from .understand import propose_columns

                propose = propose_columns
            doc, transactions = read_upload(
                db.file_path(row["storage_key"]),
                row["name"],
                file_id,
                index=units,
                read_image=image_reader(image_methods, index_only, job["allow_vision"] and not identity_document(row["name"])),
                case_id=case_id,
                propose_columns=propose,
            )
            if units and not doc.get("localOnly") and source_case.get("hostedAnalysis"):
                from .understand import analyse

                doc.setdefault("typedRecords", []).extend(analyse(units))
        doc["_imageMethods"] = image_methods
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
            "searchCoverage": "review",
            "_imageMethods": {},
            "detail": "The original is available. Check its format or upload a clearer copy.",
        }
        if row["name"].lower().endswith(".pdf"):
            try:
                from pypdf import PdfReader

                with db.file_path(row["storage_key"]).open("rb") as original:
                    if PdfReader(original).is_encrypted:
                        doc.update(locked=True, detail="This PDF requires a password. Add an unlocked copy for local processing.")
            except Exception:
                pass
        units, transactions, terminal = [], [], "review"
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
        replace_units(connection, case_id, file_id, units)
        if index_only:
            doc = {
                key: doc[key]
                for key in ("searchCoverage", "unreadableLocations", "_imageMethods", "localOnly", "typedRecords")
                if key in doc
            }
        case["documents"] = [
            (
                (
                    {**item, **doc}
                    if index_only
                    else {**doc, "folderId": item.get("folderId"), "replacesDocumentId": item.get("replacesDocumentId")}
                )
                if item["id"] == file_id
                else item
            )
            for item in case["documents"]
        ]
        if index_only:
            ledger_changed = False
            for row in case["transactions"]:
                if row["documentId"] != file_id or row.get("baseCategory",row["category"]) != "unknown" or row.get("familyCategory"):
                    continue
                inferred = infer(row["name"] + " " + row.get("description", ""))
                if inferred != "unknown":
                    row["baseCategory"] = inferred
                    ledger_changed = True
            if ledger_changed:
                evidence_changed(case)
            else:
                case["_evidenceRevision"] = case.get("_evidenceRevision", 0) + 1
        else:
            case["transactions"].extend(transactions)
            evidence_changed(case)
        db.save_case(connection, case_id, case, ledger=not index_only or ledger_changed)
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
    from . import runs

    logging.basicConfig(level=os.getenv("TAVOMI_LOG_LEVEL", "WARNING"))  # DEBUG shows the commands the AI runs
    db.init("tavomi_worker")
    if os.getenv("TAVOMI_AGENT_RUNS", "0") == "1":
        for number in range(runs.QUESTION_THREADS):
            Thread(target=runs.run, daemon=True, name=f"agent-runs-{number}").start()
    run()
