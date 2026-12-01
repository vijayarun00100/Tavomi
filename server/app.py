"""Tavomi HTTP API. Every financial read and write resolves the current case membership."""

import asyncio
import base64
import hashlib
import io
import json
import mimetypes
import os
import re
import secrets
import stat
import tempfile
import threading
import time
import uuid
import zipfile
from collections import Counter
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile

from . import db, first_steps, runs, speech, worker
from .catalog import LABELS
from .document_facts import case_map
from .evidence import (
    PAGE_SIZE,
    answer_coverage,
    find_units,
    all_units,
    matching_units,
    packaged_units,
    terms,
)
from .evidence_agent import investigate
from .finance import (
    CATEGORY_COMMAND,
    DEMO_RECEIPTS,
    add_demo_receipt,
    build_answer,
    case_for_selection,
    demo_file,
    mask,
    new_answer,
    next_to_check,
    seed_case,
)
from .fixtures import BANK as SAMPLE_STATEMENT, RECEIPTS, ident
from .preview import match_number, preview_original
from .services import (
    DictationError,
    ai_config,
    features,
    hosted_vision,
    identity_document,
    is_support_request,
    speech_config,
    transcribe,
    voice_provider,
)

MEGABYTE = 1024 * 1024
MAX_FILE = 20_000_000
EXTENSIONS = {
    ".csv",
    ".tsv",
    ".xlsx",
    ".xlsm",
    ".ods", ".odt", ".pptx",
    ".xls",
    ".docx",
    ".doc",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".txt",
    ".md", ".json", ".xml", ".ofx", ".eml", ".html", ".rtf",
    ".tif",
    ".tiff",
    ".heic", ".heif",
}
LANGUAGES = {"en", "hi", "ta"}
PACKAGED_DOCUMENTS = {SAMPLE_STATEMENT, *(ident(item[0]) for item in RECEIPTS)}
GOOGLE_PICTURE = re.compile(
    r"https://lh[1-6]\.googleusercontent\.com/[A-Za-z0-9_~.%=-][A-Za-z0-9_~.%!$&'()*+,;=:@/?-]*"
)
FAMILY_ARCHIVE_EMAIL_DIGEST = (
    "1006694bc28254a8a0796b180c6ad518b4ec4ad38590caa355f4b508280fd8ea"
)


@asynccontextmanager
async def lifespan(_app):
    db.init()
    stop = threading.Event()
    threads = []
    if not db.DSN and os.getenv("TAVOMI_INLINE_WORKER", "1") == "1":
        threads = [threading.Thread(target=target, args=(stop,), daemon=True) for target in (worker.run, runs.run)]
        for thread in threads:
            thread.start()
    yield
    stop.set()
    for thread in threads:
        thread.join(timeout=2)


app = FastAPI(title="Tavomi", lifespan=lifespan)


class RequestLimits:
    """Bound chunked bodies as well as posted content lengths before multipart spooling."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        limit = {"/api/upload": MAX_FILE + 65536, "/api/voice": 12_000_000}.get(
            path, 128 * 1024
        )
        size = 0
        value = dict(scope["headers"]).get(b"content-length", b"0")
        if not value.isdigit() or int(value) > limit:
            return await JSONResponse(
                {"detail": "Request exceeds the size limit."}, 413
            )(scope, receive, send)

        async def bounded():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > limit:
                raise HTTPException(413, "Request exceeds the size limit.")
            return message

        async def private_send(message):
            if message["type"] == "http.response.start" and path.startswith("/api/"):
                message["headers"].extend(
                    [
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                    ]
                )
            await send(message)

        await self.app(scope, bounded, private_send)


app.add_middleware(RequestLimits)


@app.exception_handler(db.CaseUnavailable)
async def unavailable(_request, _exc):
    return JSONResponse({"detail": "Case access changed. Sign in again."}, 401)


def require(value, detail, status=422):
    if not value:
        raise HTTPException(status, detail)


def field(body, key, maximum, allow_empty=False):
    text = body.get(key, "")
    require(
        isinstance(text, str)
        and len(text) <= maximum
        and (allow_empty or text.strip()),
        "Invalid " + key + ".",
    )
    return text.strip()


def session(request, connection, *, case_required=True):
    if isinstance(request, runs.Context):
        row = runs.actor(connection, request)
        require(row and str(row["case_id"]) == request.case_id, "This question is paused or its access changed.", 409)
        return session_ids(row)
    token = request.headers.get("Authorization", "")
    require(
        token.startswith("Bearer ") and len(token) <= 160,
        "Sign in to access this case.",
        401,
    )
    if db.DSN:
        connection.execute(
            "SELECT set_config('tavomi.session_digest',?,true)", (db.digest(token[7:]),)
        )
        row = connection.execute(
            "SELECT p.*,tavomi_is_family_archive() AS is_family_archive FROM tavomi_session_profile() p"
        ).fetchone()
    else:
        row = connection.execute(
            """SELECT s.user_id,s.case_id,u.name,u.demo,m.role,u.picture,f.case_id IS NOT NULL AS is_family_archive
            FROM sessions s JOIN users u ON u.id=s.user_id LEFT JOIN members m ON m.case_id=s.case_id AND m.user_id=s.user_id
            LEFT JOIN family_archive f ON f.case_id=s.case_id WHERE s.digest=? AND s.expires>?
            AND (s.case_id IS NULL OR m.role IS NOT NULL)
            AND (f.case_id IS NULL OR (f.owner_id=s.user_id AND s.archive_verified=1 AND m.role='owner'))""",
            (db.digest(token[7:]), int(time.time())),
        ).fetchone()
    require(row, "Session expired or access was removed.", 401)
    require(not case_required or row["case_id"], "Choose or create a workspace first.", 409)
    return session_ids(row)


def session_ids(row):
    return dict(row) | {
        "user_id": str(row["user_id"]),
        "case_id": str(row["case_id"]) if row["case_id"] else None,
    }


def expected_case(request, person):
    expected = request.headers.get("X-Tavomi-Case")
    require(
        expected is None or expected == person["case_id"],
        "The workspace changed. Reopen it and try again.",
        409,
    )


def sample_case(case):
    if "isSampleCase" in case:
        return case["isSampleCase"]
    return any(d["id"] == SAMPLE_STATEMENT for d in case["documents"])


def folder_id(case, value):
    if value is None:
        return None
    require(
        isinstance(value, str) and any(f["id"] == value for f in case["folders"]),
        "Folder not found in this workspace.",
        404,
    )
    return value


def clean(value):
    if isinstance(value, list):
        return [clean(item) for item in value]
    if isinstance(value, dict):
        return {
            k: clean(v)
            for k, v in value.items()
            if not k.startswith("_") and k not in {"panFingerprints", "referenceKey"}
        }
    return value


def view(connection, person, case=None):
    cid = person["case_id"]
    if case is None:
        case = db.read_case(connection, cid)[0] if cid else db.initial_case("", {})
    return clean(
        {
            **case,
            "userId": person["user_id"],
            "caseId": cid,
            "isDemo": bool(person["demo"]),
            "isSampleCase": sample_case(case),
            "hostedVision": hosted_vision(),
            "isFamilyArchive": bool(person.get("is_family_archive")),
            "paymentToCheckId": (next_to_check(case["transactions"]) or {}).get("id"),
            "documents": [{"folderId": None, **doc} for doc in case["documents"]],
            "userName": person["name"],
            "userPicture": None if person["demo"] else person["picture"],
            "role": person["role"],
            "answers": worker.current_answers(connection, person["user_id"], cid, case) if cid else [],
            "agentRuns": runs.active_runs(connection, cid, person["user_id"]),
            "caseMap": case_map(case),
            "firstSteps": {language: first_steps.sections(language) for language in LANGUAGES},
        }
    )


def trusted_google_picture(picture):
    if (
        isinstance(picture, str)
        and len(picture) <= 2048
        and GOOGLE_PICTURE.fullmatch(picture)
    ):
        return picture
    return None


def archive_eligible(claims):
    email = claims.get("email")
    return (
        claims.get("email_verified") is True
        and isinstance(email, str)
        and email.isascii()
        and secrets.compare_digest(
            db.digest(email.strip().casefold()), FAMILY_ARCHIVE_EMAIL_DIGEST
        )
    )


def login(subject=None, name="Meena", picture=None, archive_verified=False):
    issuer = "https://accounts.google.com"
    picture = trusted_google_picture(picture) if subject else None
    with db.transaction(True) as connection:
        data = None if subject else db.initial_case(
            "Appa’s financial records", {**seed_case(), "isDemo": True, "isSampleCase": True}
        )
        if db.DSN:
            token = secrets.token_urlsafe(32)
            hashed = db.digest(token)
            created = connection.execute(
                "SELECT tavomi_signin(?,?,?,?,?) AS created",
                (subject, name, db.case_metadata(data) if data else None, hashed, picture),
            ).fetchone()["created"]
            connection.execute(
                "SELECT set_config('tavomi.session_digest',?,true)", (hashed,)
            )
            person = session_ids(
                connection.execute("SELECT * FROM tavomi_session_profile()").fetchone()
            )
            if created:
                db.store_transactions(
                    connection, person["case_id"], data["transactions"]
                )
            if subject:
                db.archive_access(connection, hashed, subject, archive_verified)
            return {"token": token, "state": view(connection, person)}
        identity = None
        if subject:
            identity = connection.execute(
                "SELECT user_id FROM identities WHERE issuer=? AND subject=?",
                (issuer, subject),
            ).fetchone()
        if identity:
            uid = str(identity["user_id"])
            case = connection.execute(
                """SELECT m.case_id FROM members m WHERE m.user_id=?
                AND NOT EXISTS(SELECT 1 FROM family_archive f WHERE f.case_id=m.case_id)
                ORDER BY CASE WHEN m.role='owner' THEN 0 ELSE 1 END,m.case_id LIMIT 1""",
                (uid,),
            ).fetchone()
            cid = str(case["case_id"]) if case else None
            picture = connection.execute(
                "UPDATE users SET name=?,picture=COALESCE(?,picture) WHERE id=? RETURNING picture",
                (name, picture, uid),
            ).fetchone()["picture"]
        else:
            uid = str(
                connection.execute(
                    "INSERT INTO users(name,demo,picture) VALUES(?,?,?) RETURNING id",
                    (name, int(not subject), picture),
                ).fetchone()["id"]
            )
            if subject:
                connection.execute(
                    "INSERT INTO identities(issuer,subject,user_id) VALUES(?,?,?)",
                    (issuer, subject, uid),
                )
            cid = db.new_case(connection, uid, data) if data else None
        token = db.make_session(connection, uid, cid)
        if subject:
            db.archive_access(connection, db.digest(token), subject, archive_verified)
        membership = connection.execute(
            "SELECT role FROM members WHERE case_id=? AND user_id=?", (cid, uid)
        ).fetchone() if cid else None
        return {
            "token": token,
            "state": view(
                connection,
                {
                    "user_id": uid,
                    "case_id": cid,
                    "name": name,
                    "picture": picture,
                    "demo": not subject,
                    "role": membership["role"] if membership else None,
                },
            ),
        }


@app.get("/api/features")
def capability_list():
    return {**features(), "agentRuns": runs.enabled()}


@app.get("/api/health")
def health():
    with db.transaction() as connection:
        connection.execute("SELECT 1")
    return {"status": "ok"}


@app.post("/api/session/demo")
def start_demo():
    return login()


def verified_google_claims(body, invalid_status=401):
    audiences = {
        s.strip()
        for key in ("GOOGLE_CLIENT_IDS", "GOOGLE_WEB_CLIENT_ID", "GOOGLE_CLIENT_ID")
        for s in os.getenv(key, "").split(",")
        if s.strip()
    }
    require(audiences, "Google sign-in is not configured.", 503)
    token = field(body, "idToken", 12000)
    from google.auth.exceptions import GoogleAuthError
    from google.auth.transport.requests import Request as GoogleRequest
    from google.oauth2 import id_token

    try:
        claims = id_token.verify_oauth2_token(
            token, GoogleRequest(), audience=list(audiences)
        )
    except (ValueError, GoogleAuthError):
        raise HTTPException(invalid_status, "Google could not verify this sign-in.")
    require(
        claims.get("iss") in ("accounts.google.com", "https://accounts.google.com")
        and claims.get("aud") in audiences
        and isinstance(claims.get("sub"), str)
        and bool(claims["sub"]),
        "Google identity is invalid.",
        invalid_status,
    )
    return claims


@app.post("/api/session/google")
def start_google(body: dict):
    claims = verified_google_claims(body)
    return login(
        claims["sub"],
        mask(claims.get("name") or "Family member")[:100],
        claims.get("picture"),
        archive_eligible(claims),
    )


@app.post("/api/session/google/photo")
def refresh_google_photo(request: Request, body: dict):
    with db.transaction() as connection:
        person = session(request, connection, case_required=False)
        require(not person["demo"], "A signed-in Google account is required.", 403)

    # Verification may fetch signing keys. Recheck the bearer in the write transaction.
    claims = verified_google_claims(body, invalid_status=403)
    subject, picture = claims["sub"], trusted_google_picture(claims.get("picture"))
    with db.transaction(True) as connection:
        person = session(request, connection, case_required=False)
        if db.DSN:
            row = connection.execute(
                "SELECT picture FROM tavomi_refresh_picture(?,?)", (subject, picture)
            ).fetchone()
        else:
            row = connection.execute(
                """UPDATE users SET picture=COALESCE(?,picture)
                WHERE id=? AND demo=0 AND EXISTS (
                    SELECT 1 FROM identities i WHERE i.user_id=users.id
                    AND i.issuer='https://accounts.google.com' AND i.subject=?
                ) RETURNING picture""",
                (picture, person["user_id"], subject),
            ).fetchone()
        require(row, "This Google account does not match the active account.", 403)
        db.archive_access(
            connection,
            db.digest(request.headers["Authorization"][7:]),
            subject,
            archive_eligible(claims),
        )
        return {"userPicture": row["picture"]}


@app.post("/api/session/logout")
def logout(request: Request):
    with db.transaction(True) as connection:
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if db.DSN:
            connection.execute(
                "SELECT set_config('tavomi.session_digest',?,true)", (db.digest(token),)
            )
            connection.execute("SELECT tavomi_logout()")
        else:
            connection.execute(
                "DELETE FROM sessions WHERE digest=?", (db.digest(token),)
            )
    return {"ok": True}


@app.get("/api/state")
def current_state(request: Request):
    with db.transaction() as connection:
        person = session(request, connection, case_required=False)
        expected_case(request, person)
        return view(connection, person)


def ids_in_case(body, key, case):
    values = body.get(key, [])
    valid = {item["id"] for item in case["transactions"]}
    require(
        isinstance(values, list)
        and len(values) <= 500
        and all(isinstance(x, str) and x in valid for x in values),
        "Selection contains an unavailable transaction.",
    )
    return list(dict.fromkeys(values))


# With a model key, anonymous visitors share these limits so a public link
# cannot spend without end. Signed-in people are not limited.
GUEST_AGENT_TURNS = 240
GUEST_AGENT_TURNS_PER_DAY = 3000
GUEST_SPEECH_PARTS = 60
GUEST_SPEECH_PARTS_PER_DAY = 1500
guest_turns = Counter()


def take_agent_turn(person):
    return take_guest_turn(person, "agent", GUEST_AGENT_TURNS, GUEST_AGENT_TURNS_PER_DAY)


def take_guest_turn(person, service, per_visitor, per_day):
    """Count a guest's use of a paid or shared service. Signed-in people are not capped."""
    # ponytail: counted in this process and reset on restart. Store it if the API scales out.
    if not person["demo"]:
        return True
    day = (service, date.today().isoformat())
    visitor = (*day, person["user_id"])
    if guest_turns[visitor] >= per_visitor or guest_turns[day] >= per_day:
        return False
    guest_turns[visitor] += 1
    guest_turns[day] += 1
    return True


def chat_history(answers, chat):
    """Follow-ups see their own chat. A request without a chat sees everything, as before."""
    return [a for a in answers if a.get("chatId") == chat] if chat else answers


def question_focus(raw, selected, case, answers):
    require(
        isinstance(raw, dict)
        and set(raw) <= {"answerId", "transactionId", "documentId"},
        "Invalid record focus.",
    )
    documents = {item["id"] for item in case["documents"]}
    transactions = {item["id"] for item in case["transactions"]}
    available = {
        "documentId": documents,
        "transactionId": transactions,
        "answerId": {item["id"] for item in answers},
    }
    for key, value in raw.items():
        require(
            isinstance(value, str) and value in available[key],
            "The focused record is unavailable.",
            404,
        )
    prior = next(
        (a for a in reversed(answers) if a["id"] == raw.get("answerId") or not raw), {}
    )
    prior_ids = [
        i
        for s in prior.get("sections", [])
        for i in s.get("transactionIds", [])
        if i in transactions
    ]
    cited = {
        source["documentId"]
        for part in prior.get("sections", [])
        for source in part.get("citations", ())
        if source["documentId"] in documents
    }
    return {
        "payments": selected
        or (
            [raw["transactionId"]]
            if "transactionId" in raw
            else list(dict.fromkeys(prior_ids))
        ),
        "document": raw.get("documentId")
        or (next(iter(cited)) if len(cited) == 1 else None),
    }


@app.get("/api/questions/{request_id}/progress")
def question_progress(request_id: str, request: Request):
    require(len(request_id) <= 128, "Question not found.", 404)
    with db.transaction() as connection:
        person = session(request, connection, case_required=False)
        expected_case(request, person)
        record = connection.execute(
            "SELECT activity,expires FROM requests WHERE case_id=? AND user_id=? AND key=?",
            (person["case_id"], person["user_id"], request_id),
        ).fetchone()
        require(record is not None, "Question not found.", 404)
        live = record["expires"] > time.time() and record["activity"].startswith("[")
        steps = json.loads(record["activity"]) if live else []
        return {"activity": steps[-1] if steps else None, "steps": steps}


def ask(request, body):
    background = request if isinstance(request, runs.Context) else None
    question = field(body, "question", 4000)
    require(not is_support_request(question), "Open Take a Moment for private support.")
    question = mask(question)
    language = body.get("language", "en")
    require(
        isinstance(language, str) and language in LANGUAGES,
        "Unsupported conversation language.",
    )
    key = field(body, "requestId", 128)
    chat = field(body, "chatId", 64) if body.get("chatId") else None
    raw_focus = body.get("focus", {})
    if isinstance(raw_focus, dict):
        raw_focus = dict(sorted(raw_focus.items()))
    claim = str(uuid.uuid4())
    with db.transaction(True) as connection:
        person = session(request, connection)
        expected_case(request, person)
        uid, cid = person["user_id"], person["case_id"]
        case, _ = db.read_case(connection, cid, lock=None if background else True)
        require(
            session(request, connection)["case_id"] == cid,
            "Active case changed. Try again.",
            409,
        )
        selected = (
            ids_in_case(body, "selectedIds", case) if body.get("selectedIds") else []
        )
        parts = [question, language, selected]
        if raw_focus:
            parts.append(raw_focus)
        if chat:
            parts.append(chat)
        fingerprint = db.digest(db.dumps(parts))
        params = (cid, uid, key)
        seen = None if background else connection.execute(
            "SELECT fingerprint,claim,expires,answer_id FROM requests WHERE case_id=? AND user_id=? AND key=?",
            params,
        ).fetchone()
        if seen:
            require(
                seen["fingerprint"] == fingerprint,
                "This request ID was used for another question.",
                409,
            )
            if not seen["claim"]:
                return {
                    **view(connection, person, case),
                    "answerId": seen["answer_id"] or None,
                }
            require(
                seen["expires"] <= time.time(),
                "This question is still being checked. Try again shortly.",
                409,
            )
        answers = worker.current_answers(connection, uid, cid, case)
        focus = question_focus(raw_focus, selected, case, chat_history(answers, chat))
        if background:
            run_row = connection.execute("SELECT revision,checkpoint,reply,retries FROM agent_runs WHERE id=?", (background.id,)).fetchone()
            require(run_row, "Question run unavailable.", 409)
            checkpoint = json.loads(run_row["checkpoint"]) if run_row["checkpoint"] and run_row["revision"] == case.get("_evidenceRevision", 0) else None
            reply = run_row["reply"]
            runs.update(connection, background, revision=case.get("_evidenceRevision", 0), interaction="")
        else:
            connection.execute(
            """INSERT INTO requests(case_id,user_id,key,fingerprint,claim,expires,activity) VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(case_id,user_id,key) DO UPDATE SET
                   claim=excluded.claim,expires=excluded.expires,activity=excluded.activity""",
            (
                *params,
                fingerprint,
                claim,
                int(time.time()) + 45,
                json.dumps(["Checking your records"]),
            ),
            )

    config = ai_config()
    # With a key the model answers everything. Applying a family category is an app command.
    use_model = bool(config) and not first_steps.requested(question) and (bool(background) or not re.search(CATEGORY_COMMAND, question, re.IGNORECASE))
    revision = case.get("_evidenceRevision", 0)
    records = case_for_selection({**case, "answers": chat_history(answers, chat)}, selected)
    provider_documents = [doc for doc in records["documents"] if not doc.get("localOnly") and not identity_document(doc["name"])]
    if use_model:
        records = {**records, "documents": provider_documents}
    if focus["document"] and not any(d["id"] == focus["document"] for d in records["documents"]):
        focus["document"] = None
    answer = None
    searched_documents = set()

    def check_access():
        with db.transaction(bool(background)) as connection:
            current = session(request, connection)
            require(current["case_id"] == cid, "Active case changed. Try again.", 409)
            if background and not runs.renew(connection, background):
                return False
            record = connection.execute(
                "SELECT data FROM cases WHERE id=?", (cid,)
            ).fetchone()
            current_case = json.loads(record["data"]) if record else {}
            return current_case.get("_evidenceRevision", 0) == revision

    def read_lines():
        """Every row of every readable file, for sums over layouts Tavomi has no parser for. Not for selected transactions."""
        if selected:
            return []
        eligible = {d["id"] for d in provider_documents}
        builtin = [d["id"] for d in provider_documents if d["id"] in PACKAGED_DOCUMENTS]
        with db.transaction() as connection:
            current = session(request, connection)
            require(current["case_id"] == cid, "Active case changed. Try again.", 409)
            stored = all_units(connection, cid, eligible)
        return list(packaged_units(builtin)) + stored

    def find_passages(query, document_id, offset, *, locator=None):
        # A statement page can contain several payments. Use structured evidence for selected turns.
        if selected:
            return [], False
        eligible = {d["id"] for d in provider_documents}
        builtin = [d["id"] for d in provider_documents if d["id"] in PACKAGED_DOCUMENTS]
        units = matching_units(packaged_units(builtin), query, document_id)
        if locator:
            units = [unit for unit in units if unit["locator"].casefold() == locator.casefold()]
        page = units[offset : offset + PAGE_SIZE]
        with db.transaction() as connection:
            current = session(request, connection)
            require(current["case_id"] == cid, "Active case changed. Try again.", 409)
            stored, more = find_units(
                connection, cid, query, document_id, max(0, offset - len(units)), allowed=eligible, locator=locator
            )
        matches = page + stored[: PAGE_SIZE - len(page)]
        searched_documents.update(item["document_id"] for item in matches)
        if not document_id and terms(query):
            searched_documents.update(builtin)
            searched_documents.update(
                d["id"] for d in case["documents"] if d.get("searchCoverage") == "ready"
            )
        return (
            matches,
            more or len(units) > offset + PAGE_SIZE,
        )

    steps = ["Checking your records"]

    def publish_activity(step):
        steps.append(step)
        with db.transaction(True) as connection:
            current = session(request, connection)
            require(current["case_id"] == cid, "Active case changed. Try again.", 409)
            if background:
                runs.event(connection, background, step)
                return
            connection.execute(
                "UPDATE requests SET activity=? WHERE case_id=? AND user_id=? AND key=? AND claim=?",
                (json.dumps(steps), *params, claim),
            )

    def release_claim(connection):
        if background:
            return
        connection.execute(
            "UPDATE requests SET expires=0,activity='' WHERE case_id=? AND user_id=? AND key=? AND claim=?",
            (*params, claim),
        )

    def give_up(detail, status):
        with db.transaction(True) as connection:
            session(request, connection)
            if background:
                runs.update(connection, background, status="failed", lease=0, detail=detail)
                return
            release_claim(connection)
        raise HTTPException(status, detail)

    def save_checkpoint(data):
        with db.transaction(True) as connection:
            require(runs.update(connection, background, checkpoint=db.dumps(data), reply="", lease=int(time.time()) + runs.LEASE),
                    "Question is paused or stopped.", 409)

    def take_call():
        if not background:
            return take_agent_turn(person)
        with db.transaction(True) as connection:
            return runs.take_call(connection, background, person)

    changed = "Your records changed while this was being checked. Send it again."
    if background and not config and not first_steps.requested(question):
        return give_up("The configured answer service is unavailable. Retry when it is configured.", 503)
    if use_model:
        answer = investigate(
            config,
            records,
            question,
            language,
            focus,
            find_passages,
            check_access,
            read_lines=read_lines,
            selected=selected,
            publish_activity=publish_activity,
            take_call=take_call,
            checkpoint=checkpoint if background else None,
            reply=reply if background else None,
            save_checkpoint=save_checkpoint if background else None,
            interactive=bool(background),
        )
        if answer and answer.get("_support"):
            with db.transaction(True) as connection:
                person = session(request, connection)
                if background:
                    runs.update(connection, background, status="support", lease=0,
                                payload=db.dumps({**body, "question": ""}), checkpoint="", reply="", interaction="", detail="")
                    return None
                connection.execute("UPDATE requests SET claim='',expires=0,activity='' WHERE case_id=? AND user_id=? AND key=? AND claim=?",
                                   (*params, claim))
                return {**view(connection, person), "support": True, "answerId": None}
        if answer and answer.get("_failure"):
            return give_up(answer["_failure"], 429 if "limit" in answer["_failure"] else 503)
        if background and answer and "_retry" in answer:
            retries = run_row["retries"] + 1
            if retries > 4:
                return give_up("The answer service is still unavailable. Retry when it is ready.", 503)
            delay = max(2 ** retries, answer["_retry"])
            with db.transaction(True) as connection:
                runs.update(connection,background,status="retry_scheduled",lease=0,wake=int(time.time())+delay,retries=retries,
                            detail=f"Waiting for the answer service. Retrying in {delay} seconds.")
            return None
        if background and answer and answer.get("_interaction"):
            interaction = {**answer["_interaction"], "id": str(uuid.uuid4())}
            with db.transaction(True) as connection:
                runs.update(connection, background, interaction=db.dumps(interaction), lease=0,
                            status="waiting_for_approval" if interaction["kind"] == "approval" else "waiting_for_user")
            return None
        if answer is None:
            if not check_access():
                if background:
                    with db.transaction(True) as connection:
                        runs.update(connection, background, status="queued", lease=0, checkpoint="", detail="Records changed. Checking again.")
                    return None
                return give_up(changed, 409)
            return give_up("Tavomi couldn’t finish this answer. Send it again.", 503)

    with db.transaction(True) as connection:
        person = session(request, connection)
        require(person["case_id"] == cid, "Active case changed. Try again.", 409)
        if background and db.DSN:
            require(connection.execute("SELECT tavomi_agent_lock_case() AS ok").fetchone()["ok"], "Question access changed.", 409)
        case, version = db.read_case(connection, cid, lock=None if background else True)
        require(
            session(request, connection)["case_id"] == cid,
            "Active case changed. Try again.",
            409,
        )
        current_revision = case.get("_evidenceRevision", 0)
        answers = worker.current_answers(connection, uid, cid, case)
        if answer and current_revision != revision:
            if background:
                runs.update(connection, background, status="queued", lease=0, checkpoint="", detail="Records changed. Checking again.")
                return None
            release_claim(connection)
            return JSONResponse({"detail": changed}, status_code=409)
        if answer:
            answer["answerMode"] = "agent"
            answer["steps"] = steps[-12:] if not background else [row["activity"] for row in reversed(connection.execute(
                "SELECT activity FROM agent_events WHERE run_id=? ORDER BY sequence DESC LIMIT 12",(background.id,)).fetchall())]
            answer["_searchedDocuments"] = sorted(searched_documents)
        else:
            answer = build_answer(
                {**case, "answers": chat_history(answers, chat)},
                question,
                language,
                selected_ids=selected,
                use_model=False,
                focused=focus["document"],
            )
            answer["answerMode"] = "local"
        answer["focusedDocument"] = focus["document"]
        answer.update(selectedIds=selected, _revision=current_revision)
        answer["scope"] = "selection" if selected else "workspace"
        answer["chatId"] = chat or answer["id"]
        coverage = answer_coverage(case_for_selection(case, selected), answer)
        if coverage:
            answer["coverage"] = coverage
        if not background:
            done = connection.execute(
            """UPDATE requests SET claim='',expires=0,activity='',answer_id=?
               WHERE case_id=? AND user_id=? AND key=? AND claim=?""",
            (answer["id"], *params, claim),
            )
            require(done.rowcount == 1, "This question was retried in another request.", 409)
        answers.append(answer)
        db.save_history(connection, uid, cid, answers)
        db.conversation(cid, uid, version, answers)
        if background:
            require(runs.update(connection, background, status="succeeded", lease=0, checkpoint="", reply="", detail="",
                                answer_id=answer["id"]), "Question is paused or stopped.", 409)
            return None
        return {**view(connection, person, case), "answerId": answer["id"]}


def store_note(case, body):
    note_id = field(body, "id", 100, True) or str(uuid.uuid4())
    status = body.get("status", "open")
    require(isinstance(status, str) and status.lower() in {"open", "contacted", "submitted"}, "Choose a valid note status.")
    note = {"id": note_id, "title": mask(field(body, "title", 180)),
            "text": mask(field(body, "text", 16000, True)), "status": status.lower()}
    case["notes"] = [n for n in case["notes"] if n["id"] != note_id] + [note]


def set_category(case, body):
    ids = ids_in_case(body, "ids", case)
    category = field(body, "category", 48)
    require(ids and category in LABELS, "Choose transactions and a valid category.")
    for row in case["transactions"]:
        if row["id"] in ids:
            row["familyCategory"] = category
    worker.evidence_changed(case)


@app.post("/api/agent-runs", status_code=202)
def enqueue_run(request: Request, body: dict):
    require(runs.enabled(), "Background questions are unavailable.", 503)
    raw_question = field(body, "question", 4000)
    require(not is_support_request(raw_question), "Open Take a Moment for private support.")
    language = body.get("language", "en")
    require(isinstance(language, str) and language in LANGUAGES, "Unsupported conversation language.")
    request_id, chat = field(body, "requestId", 128), field(body, "chatId", 64)
    with db.transaction(True) as connection:
        person = session(request, connection)
        expected_case(request, person)
        cid, uid = person["case_id"], person["user_id"]
        case, _ = db.read_case(connection, cid, lock=True)
        require(session(request, connection)["case_id"] == cid, "The workspace changed.", 409)
        selected = ids_in_case(body, "selectedIds", case)
        focus = body.get("focus", {})
        question_focus(focus, selected, case, chat_history(worker.current_answers(connection, uid, cid, case), chat))
        payload = {"question": mask(raw_question), "language": language, "chatId": chat,
                   "requestId": request_id, "selectedIds": selected, "focus": dict(sorted(focus.items()))}
        fingerprint = db.digest(db.dumps(payload))
        prior = connection.execute("SELECT * FROM agent_runs WHERE case_id=? AND user_id=? AND request_id=?",
                                   (cid, uid, request_id)).fetchone()
        if prior:
            require(prior["fingerprint"] == fingerprint, "This request ID belongs to another question.", 409)
            return runs.snapshot(connection, prior)
        busy = connection.execute("""SELECT id FROM agent_runs WHERE case_id=? AND user_id=? AND chat_id=?
            AND status IN ('queued','running','retry_scheduled','waiting_for_user','waiting_for_approval','paused')""", (cid, uid, chat)).fetchone()
        require(not busy, "Finish or stop the current question in this chat first.", 409)
        run_id = str(uuid.uuid4())
        grant = db.digest(request.headers["Authorization"][7:])
        connection.execute("""INSERT INTO agent_runs(id,case_id,user_id,chat_id,request_id,fingerprint,grant_digest,payload,updated)
            VALUES(?,?,?,?,?,?,?,?,?)""", (run_id,cid,uid,chat,request_id,fingerprint,grant,db.dumps(payload),int(time.time())))
        row = connection.execute("SELECT * FROM agent_runs WHERE id=?", (run_id,)).fetchone()
        return runs.snapshot(connection, row)


def owned_run(connection, request, run_id, *, lock=False):
    person = session(request, connection)
    expected_case(request, person)
    row = connection.execute("SELECT * FROM agent_runs WHERE id=? AND case_id=? AND user_id=?" + (" FOR UPDATE" if lock and db.DSN else ""),
                             (str(run_id), person["case_id"], person["user_id"])).fetchone()
    require(row, "Question run not found.", 404)
    return person, row


@app.get("/api/agent-runs/{run_id}/events")
def run_events(run_id: uuid.UUID, request: Request, after: int = Query(0, ge=0)):
    with db.transaction() as connection:
        _, row = owned_run(connection, request, run_id)
        return runs.snapshot(connection, row, after)


@app.post("/api/agent-runs/{run_id}/{command}")
def control_run(run_id: uuid.UUID, command: str, request: Request, body: dict):
    require(command in {"stop", "retry", "reply", "detail"}, "Unknown question action.", 404)
    with db.transaction(True) as connection:
        person = session(request, connection)
        case, _ = db.read_case(connection, person["case_id"], lock=True)
        person, row = owned_run(connection, request, run_id, lock=True)
        status, key = row["status"], str(run_id)
        now = int(time.time())
        grant = db.digest(request.headers["Authorization"][7:])
        if command == "stop":
            if status in runs.ACTIVE:
                connection.execute("UPDATE agent_runs SET status='stopped',claim='',lease=0,interaction='',reply='',checkpoint='',updated=? WHERE id=?", (now,key))
        else:
            require(runs.enabled(), "Background questions are unavailable.", 503)
            reply = ""
            if command == "retry":
                require(status in {"failed","paused","stopped"}, "This question is already active or complete.", 409)
                other = connection.execute("""SELECT id FROM agent_runs WHERE case_id=? AND user_id=? AND chat_id=? AND id<>?
                    AND status IN ('queued','running','retry_scheduled','waiting_for_user','waiting_for_approval','paused')""",
                    (person["case_id"],person["user_id"],row["chat_id"],key)).fetchone()
                require(not other, "Stop the other active question in this chat first.", 409)
            elif command == "detail":
                require(status in {"queued","running","retry_scheduled"}, "Reply to the pending question first.", 409)
                message = field(body, "text", 1200)
                require(not is_support_request(message), "Open Take a Moment for private support.")
                reply = mask(message)
            else:
                require(status in {"waiting_for_approval","waiting_for_user"} and row["interaction"], "This question has already moved on.", 409)
                interaction = json.loads(row["interaction"])
                require(field(body,"interactionId",80) == interaction["id"], "This question has already moved on.", 409)
                if status == "waiting_for_user":
                    message = field(body,"text",1200)
                    require(not is_support_request(message), "Open Take a Moment for private support.")
                    reply = mask(message)
                else:
                    approved = body.get("approved")
                    require(type(approved) is bool, "Choose Allow or Not now.")
                    if approved:
                        require(case.get("_evidenceRevision",0) == row["revision"], "Records changed. Stop this request and ask again.",409)
                        if interaction["type"] == "note":
                            store_note(case, {"id": key, "title": interaction["title"], "text": interaction["text"]})
                            reply = "Visit note saved. You can open it in Visit notes."
                        elif interaction["type"] == "categorize":
                            set_category(case, interaction)
                            reply = "Family category saved for the selected payments."
                        else:
                            raise HTTPException(422,"This action cannot be applied.")
                        db.save_case(connection,person["case_id"],case,ledger=interaction["type"]=="categorize")
                    else:
                        reply = "Action declined. You can keep asking about the records in this chat."
                    payload = json.loads(row["payload"])
                    answer = new_answer(payload["question"],payload["language"],reply,[])
                    answer.update(chatId=row["chat_id"],answerMode="action",selectedIds=payload["selectedIds"],
                                  scope="selection" if payload["selectedIds"] else "workspace", _revision=case.get("_evidenceRevision",0))
                    answers = worker.current_answers(connection,person["user_id"],person["case_id"],case)
                    db.save_history(connection,person["user_id"],person["case_id"],answers+[answer])
                    connection.execute("""UPDATE agent_runs SET status='succeeded',claim='',lease=0,interaction='',reply='',checkpoint='',answer_id=?,updated=? WHERE id=?""",
                                       (answer["id"],now,key))
                    return runs.snapshot(connection,connection.execute("SELECT * FROM agent_runs WHERE id=?", (key,)).fetchone())
            connection.execute("UPDATE agent_runs SET status='queued',claim='',lease=0,interaction='',reply=?,grant_digest=?,detail='',retries=0,wake=0,updated=? WHERE id=?",
                               (reply,grant,now,key))
        return runs.snapshot(connection,connection.execute("SELECT * FROM agent_runs WHERE id=?", (key,)).fetchone())


@app.post("/api/action")
def action(request: Request, body: dict):
    kind = field(body, "type", 40)
    if kind == "ask":
        return ask(request, body)
    with db.transaction(True) as connection:
        person = session(request, connection)
        expected_case(request, person)
        uid, cid = person["user_id"], person["case_id"]
        case, version = db.read_case(connection, cid, lock=True)
        # A membership revocation can race the initial session lookup while acquiring the case lock.
        require(
            session(request, connection)["case_id"] == cid,
            "Active case changed. Try again.",
            409,
        )
        answers = worker.current_answers(connection, uid, cid, case)
        if kind in {"rate", "deleteAnswer"}:
            answer_id = field(body, "answerId", 120)
            entry = next((a for a in answers if a["id"] == answer_id), None)
            if kind == "rate":
                require(entry, "Answer not found.", 404)
                rating = body.get("rating")
                require(
                    type(rating) is int and rating in (-1, 0, 1),
                    "Choose a valid rating.",
                )
                entry["rating"] = rating
            else:
                answers = [a for a in answers if a["id"] != answer_id]
            db.save_history(connection, uid, cid, answers)
        elif kind == "caseName":
            case["caseName"] = mask(field(body, "caseName", 120))
        elif kind == "createFolder":
            name = mask(field(body, "name", 120))
            require(not any(ord(c) < 32 for c in name), "Invalid folder name.")
            if not any(
                f["name"].casefold() == name.casefold() for f in case["folders"]
            ):
                case["folders"].append({"id": str(uuid.uuid4()), "name": name})
        elif kind == "moveDocuments":
            require(
                "folderId" in body, "Choose a destination folder or the workspace root."
            )
            destination = folder_id(case, body["folderId"])
            ids = body.get("ids")
            require(
                isinstance(ids, list)
                and 0 < len(ids) <= 500
                and all(isinstance(i, str) for i in ids),
                "Choose valid documents.",
            )
            selected = set(ids)
            require(
                selected <= {d["id"] for d in case["documents"]},
                "Document not found in this workspace.",
                404,
            )
            for doc in case["documents"]:
                if doc["id"] in selected:
                    doc["folderId"] = destination
        elif kind == "pan":
            pan = field(body, "pan", 12, True).upper()
            require(
                not pan or re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", pan),
                "Enter a ten-character PAN.",
            )
            case["panMasked"] = "••••••" + pan[-4:] if pan else ""
            case["panOwner"] = (
                mask(field(body, "panOwner", 120, True) or "Record holder")
                if pan
                else ""
            )
            case["_panFingerprint"] = db.pan_fingerprint(pan) if pan else ""
            worker.update_pan(case)
        elif kind == "categorize":
            set_category(case, body)
        elif kind == "demoReceipt":
            require(
                person["demo"] and sample_case(case),
                "Sample receipts are available in the fictional case.",
                403,
            )
            which = body.get("which", "july")
            require(
                isinstance(which, str) and which in DEMO_RECEIPTS,
                "Choose a sample receipt.",
            )
            before = worker.explanations(case)
            add_demo_receipt(case, which)
            worker.evidence_changed(case, before)
        elif kind == "saveNote":
            store_note(case, body)
        elif kind == "firstStep":
            key = field(body, "id", 30)
            complete = body.get("completed")
            require(any(key == step[0] for step in first_steps.STEPS) and type(complete) is bool, "Choose a first step.")
            steps = set(case.get("completedFirstSteps", []))
            (steps.add if complete else steps.discard)(key)
            case["completedFirstSteps"] = sorted(steps)
        elif kind == "hostedAnalysis":
            require(person["role"] == "owner" and not person["demo"], "The workspace owner manages document analysis.",403)
            enabled = body.get("enabled")
            require(type(enabled) is bool, "Choose whether to use hosted document analysis.")
            case["hostedAnalysis"] = enabled
        elif kind == "aiReading":
            require(person["role"] == "owner" and not person["demo"], "The workspace owner manages photo reading.", 403)
            enabled = body.get("enabled")
            require(type(enabled) is bool, "Choose whether an AI service may read photos and scans.")
            case["aiReading"] = enabled
        elif kind == "reindexRecords":
            require(person["role"] == "owner" and not person["demo"], "Only the owner can reindex records.",403)
            if db.DSN:
                connection.execute("SELECT tavomi_reindex_records()")
            else:
                connection.execute("""UPDATE jobs SET index_only=1,status='queued',lease=0,claim='',attempts=0,allow_vision=0
                    WHERE file_id IN (SELECT id FROM files WHERE case_id=?) AND status IN ('done','review')""",(cid,))
            for doc in case["documents"]:
                if connection.execute("SELECT 1 FROM files WHERE id=? AND case_id=?", (doc["id"],cid)).fetchone():
                    doc["searchCoverage"] = "pending"
        elif kind == "deleteNote":
            note_id = field(body, "id", 100)
            case["notes"] = [n for n in case["notes"] if n["id"] != note_id]
        else:
            raise HTTPException(422, "Unknown case action.")
        db.save_case(
            connection, cid, case, ledger=kind in {"categorize", "demoReceipt"}
        )
        if kind in {"deleteAnswer", "categorize", "demoReceipt"}:
            db.conversation(
                cid,
                uid,
                version + 1,
                worker.current_answers(connection, uid, cid, case),
            )
        return view(connection, person, case)


@app.post("/api/speech")
def speak_answer(request: Request, body: dict):
    """One part of a saved answer as audio. The caller names an answer and never sends text."""
    text_only = body.get("textOnly", False)
    require(type(text_only) is bool, "Invalid speech mode.")
    config = speech_config() if not text_only else None
    require(text_only or config, "Spoken answers use this device's voice.", 503)
    answer_id = field(body, "answerId", 64)
    part = body.get("part", 0)
    require(type(part) is int and part >= 0, "Unknown part of the answer.")
    with db.transaction() as connection:
        person = session(request, connection)
        expected_case(request, person)
        case, _ = db.read_case(connection, person["case_id"])
        answers = worker.current_answers(
            connection, person["user_id"], person["case_id"], case
        )
    answer = next((a for a in answers if a.get("id") == answer_id), None)
    require(answer, "Answer not found.", 404)
    parts = speech.spoken_parts(answer)
    if text_only:
        return {"parts": parts}
    require(part < len(parts), "Unknown part of the answer.", 404)
    require(
        take_guest_turn(
            person, "speech", GUEST_SPEECH_PARTS, GUEST_SPEECH_PARTS_PER_DAY
        ),
        "This demo has reached its voice limit for today.",
        429,
    )
    try:
        audio = speech.synthesize(config, parts[part], answer.get("language", "en"))
    except speech.SpeechError:
        raise HTTPException(503, "Spoken answers use this device's voice.")
    return {"parts": parts, "audio": base64.b64encode(audio).decode()}


@app.post("/api/voice")
async def voice(request: Request, language: str = "en", provider: str | None = None):
    with db.transaction() as connection:
        session(request, connection)
    require(language in LANGUAGES, "Unsupported conversation language.")
    require(
        provider is None or provider == "wispr",
        "Tavomi uses Wispr Flow for dictation. Refresh the app before recording again.",
        409,
    )
    active_provider = voice_provider()
    require(
        active_provider,
        "Wispr Flow is not connected. You can type your question.",
        503,
    )
    try:
        text = await asyncio.to_thread(transcribe, await request.body(), language)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except DictationError as exc:
        raise HTTPException(exc.status, str(exc))
    return {"text": text, "provider": active_provider}


def checked_format(path, ext):
    with path.open("rb") as f:
        header = f.read(4096)
    valid = False
    if ext in {".csv", ".tsv", ".txt", ".md", ".json", ".xml", ".ofx", ".eml", ".html", ".rtf"}:
        valid = b"\0" not in header or header.startswith((b"\xff\xfe", b"\xfe\xff"))
    elif ext in {".doc", ".xls"}:
        valid = header.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
    elif ext in {".docx", ".xlsx", ".xlsm", ".ods", ".odt", ".pptx"}:
        try:
            with zipfile.ZipFile(path) as z:
                entries = z.infolist()
                manifest = {".docx":"word/document.xml", ".ods":"content.xml", ".odt":"content.xml", ".pptx":"ppt/presentation.xml"}
                valid = manifest.get(ext,"xl/workbook.xml") in z.namelist()
                valid = (
                    valid
                    and len(entries) <= 6000
                    and sum(x.file_size for x in entries) <= 100 * MEGABYTE
                )
        except (zipfile.BadZipFile, ValueError):
            valid = False
    elif ext == ".pdf":
        valid = b"%PDF-" in header[:1024]
    elif ext == ".png":
        valid = header.startswith(b"\x89PNG\r\n\x1a\n")
    elif ext in {".jpg", ".jpeg"}:
        valid = header.startswith(b"\xff\xd8\xff")
    elif ext in {".tif", ".tiff"}:
        valid = header.startswith((b"II*\x00", b"MM\x00*"))
    elif ext == ".webp":
        valid = header.startswith(b"RIFF") and header[8:12] == b"WEBP"
    elif ext in {".heic", ".heif"}:
        valid = header[4:8] == b"ftyp" and header[8:12] in {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}
    require(
        valid, "The file does not match its extension or is too large to unpack.", 415
    )


def store_upload(request, file, fictional=False, destination=None, replaces=None):
    with db.transaction() as connection:
        person = session(request, connection)
        expected_case(request, person)
    require(
        not person["demo"] or fictional,
        "The demo accepts fictional records only. Sign in to upload family records.",
        403,
    )
    name = Path((file.filename or "").replace("\\", "/")).name
    ext = Path(name).suffix.lower()
    require(
        name and len(name) <= 240 and not any(ord(c) < 32 for c in name),
        "Invalid filename.",
    )
    require(ext in EXTENSIONS, "Unsupported file type.", 415)
    uid, cid = person["user_id"], person["case_id"]
    document_id = str(uuid.uuid4())
    key = "/".join((cid, document_id, "original" + ext))
    final = db.file_path(key)
    size = 0
    sha = hashlib.sha256()
    written = False
    committed = False
    with tempfile.NamedTemporaryFile(dir=db.FILES, delete=False) as temporary:
        staging = Path(temporary.name)
        try:
            while chunk := file.file.read(262144):
                size += len(chunk)
                require(size <= MAX_FILE, "Choose a file of 20 MB or less.", 413)
                sha.update(chunk)
                temporary.write(chunk)
            require(size, "This file is empty.")
            temporary.flush()
            os.fsync(temporary.fileno())
            temporary.close()
            checked_format(staging, ext)
            with db.transaction(True) as connection:
                require(
                    session(request, connection)["case_id"] == cid,
                    "Active case changed. Try again.",
                    409,
                )
                case, _ = db.read_case(connection, cid, lock=True)
                if replaces:
                    require(any(doc["id"] == replaces for doc in case["documents"]), "Original document not found.",404)
                destination = folder_id(case, destination)
                require(
                    session(request, connection)["case_id"] == cid,
                    "Active case changed. Try again.",
                    409,
                )
                existing = connection.execute(
                    "SELECT id FROM files WHERE case_id=? AND checksum=?",
                    (cid, sha.hexdigest()),
                ).fetchone()
                if existing:
                    previous = next(
                        d for d in case["documents"] if d["id"] == str(existing["id"])
                    )
                    if previous.get("folderId") != destination:
                        location = next(
                            (
                                f["name"]
                                for f in case["folders"]
                                if f["id"] == previous.get("folderId")
                            ),
                            "Workspace files",
                        )
                        raise HTTPException(
                            409,
                            f"This file is already in {location}. Use Select files and Move files to move it.",
                        )
                    return view(connection, person, case)
                quota = connection.execute(
                    "SELECT COALESCE(SUM(bytes),0) AS used,COUNT(*) AS count FROM files WHERE case_id=?",
                    (cid,),
                ).fetchone()
                max_docs, max_bytes = (
                    (12, 20 * MEGABYTE) if person["demo"] else (200, 200 * MEGABYTE)
                )
                require(
                    int(quota["used"]) + size <= max_bytes
                    and quota["count"] < max_docs,
                    "Case document limit reached.",
                    413,
                )
                final.parent.mkdir(mode=0o700, parents=True, exist_ok=False)
                os.replace(staging, final)
                written = True
                connection.execute(
                    "INSERT INTO files(id,case_id,uploader,name,storage_key,checksum,bytes) VALUES(?,?,?,?,?,?,?)",
                    (document_id, cid, uid, name, key, sha.hexdigest(), size),
                )
                connection.execute("INSERT INTO jobs(file_id,status,allow_vision) VALUES(?,'queued',?)",
                                   (document_id, int(hosted_vision() and (fictional if person["demo"] else case.get("aiReading", True)))))
                case["documents"].append(
                    {
                        "id": document_id,
                        "name": mask(name),
                        **({"replacesDocumentId": replaces} if replaces else {}),
                        "kind": "Document",
                        "status": "processing",
                        "folderId": destination,
                        "detail": "Reading the source document.",
                    }
                )
                db.save_case(connection, cid, case)
                result = view(connection, person, case)
            committed = True
            return result
        finally:
            temporary.close()
            staging.unlink(missing_ok=True)
            if written and not committed:
                final.unlink(missing_ok=True)


def upload_bundle(request, upload_file, fictional, destination, replaces=None):
    require(not replaces, "Choose a single replacement file for this document.")
    accepted, issues = None, []
    try:
        with zipfile.ZipFile(upload_file.file) as archive:
            entries = [item for item in archive.infolist() if not item.is_dir()]
            require(0 < len(entries) <= 20 and sum(item.file_size for item in entries) <= 40 * MEGABYTE,
                    "ZIP files may contain up to 20 files and 40 MB when unpacked.",413)
            for item in entries:
                target = PurePosixPath(item.filename.replace("\\","/"))
                mode = item.external_attr >> 16
                if target.is_absolute() or ".." in target.parts or ":" in item.filename or stat.S_ISLNK(mode) or item.flag_bits & 1:
                    issues.append(f"{mask(target.name)}: unsafe or locked archive entry.")
                    continue
                if target.suffix.lower() not in EXTENSIONS or item.file_size > MAX_FILE:
                    issues.append(f"{mask(target.name)}: unsupported format or size.")
                    continue
                try:
                    with io.BytesIO(archive.read(item)) as data:
                        accepted = store_upload(request, UploadFile(data, filename=target.name), fictional, destination)
                except (zipfile.BadZipFile, RuntimeError):
                    issues.append(f"{mask(target.name)}: could not read the archive entry.")
                except HTTPException as error:
                    if error.status_code in {401,403,409}:
                        raise
                    issues.append(f"{mask(target.name)}: {error.detail}")
    except zipfile.BadZipFile as exc:
        raise HTTPException(415,"Choose a valid ZIP file.") from exc
    require(accepted is not None, "No usable files in the archive. " + " ".join(issues)[:1000], 422)
    return {**accepted,"uploadIssues":issues}


@app.post("/api/upload")
async def upload(request: Request):
    with db.transaction() as connection:
        session(request, connection)
    async with request.form(max_files=1, max_fields=3) as form:
        file = form.get("file")
        require(isinstance(file, UploadFile), "Choose a document.")
        return await asyncio.to_thread(
            upload_bundle if Path(file.filename or "").suffix.lower() == ".zip" else store_upload,
            request,
            file,
            form.get("fictional") == "true",
            form.get("folderId"),
            form.get("replacesDocumentId"),
        )


@app.post("/api/files/{document_id}/unlock")
def unlock_pdf(document_id: uuid.UUID, request: Request, body: dict):
    from pypdf import PdfReader, PdfWriter

    password = body.get("password")
    require(isinstance(password,str) and 0 < len(password) <= 256, "Enter the PDF password.")
    with db.transaction() as connection:
        person = session(request,connection)
        expected_case(request,person)
        row = connection.execute("SELECT name,storage_key FROM files WHERE id=? AND case_id=?", (str(document_id),person["case_id"])).fetchone()
        require(row and Path(row["name"]).suffix.lower() == ".pdf", "PDF not found.",404)
        path = db.file_path(row["storage_key"])
    try:
        with path.open("rb") as raw, tempfile.SpooledTemporaryFile(max_size=MAX_FILE, mode="w+b") as unlocked:
            original = PdfReader(raw)
            require(original.is_encrypted,"This PDF does not need unlocking.")
            require(original.decrypt(password),"The PDF password did not match.",422)
            require(len(original.pages) <= 60,"Split the unlocked PDF into at most 60 pages per upload.",413)
            writer = PdfWriter()
            for page in original.pages:
                writer.add_page(page)
            writer.write(unlocked)
            require(unlocked.tell() <= MAX_FILE,"The unlocked PDF is over 20 MB.",413)
            unlocked.seek(0)
            name = Path(row["name"]).stem[:210] + " (unlocked).pdf"
            return store_upload(request,UploadFile(unlocked,filename=name),bool(person["demo"]),body.get("folderId"),str(document_id))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422,"This PDF could not be unlocked. Check the password or upload an unlocked copy.") from exc


@app.get("/api/files/{document_id}")
def get_file(document_id: str, request: Request):
    with db.transaction() as connection:
        person = session(request, connection, case_required=False)
        expected_case(request, person)
        metadata = connection.execute(
            "SELECT data FROM cases WHERE id=?", (person["case_id"],)
        ).fetchone()
        require(
            metadata
            and any(
                d["id"] == document_id
                for d in json.loads(metadata["data"])["documents"]
            ),
            "Document not found.",
            404,
        )
        if re.fullmatch(r"[0-9a-fA-F-]{36}", document_id):
            row = connection.execute(
                "SELECT name,storage_key FROM files WHERE id=? AND case_id=?",
                (document_id, person["case_id"]),
            ).fetchone()
            if row:
                path = db.file_path(row["storage_key"])
                require(path.is_file(), "Original document unavailable.", 404)
                return FileResponse(
                    path,
                    filename=row["name"],
                    media_type=mimetypes.guess_type(path.name)[0]
                    or "application/octet-stream",
                    headers={"Content-Security-Policy": "sandbox; default-src 'none'"},
                )
        try:
            if person["is_family_archive"]:
                from .family_archive import archive_file

                contents, name, content_type = archive_file(document_id)
            elif person["demo"]:
                contents, name, content_type = demo_file(document_id)
            else:
                raise HTTPException(404, "Original document unavailable.")
        except (KeyError, ValueError, FileNotFoundError, TypeError):
            raise HTTPException(404, "Original document unavailable.")
        return Response(
            contents,
            media_type=content_type,
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''"
                + quote(name, safe=""),
                "Content-Security-Policy": "sandbox; default-src 'none'",
            },
        )


@app.get("/api/files/{document_id}/preview")
def preview_file(
    document_id: str,
    request: Request,
    page: int = Query(1, ge=1, le=25000),
    sheet: int = Query(1, ge=1, le=250),
):
    return case_preview(document_id, request, page, sheet, "")


@app.post("/api/files/{document_id}/preview")
def preview_citation(
    document_id: str,
    request: Request,
    locator: str = Body(..., embed=True, max_length=350),
    page: int = Query(1, ge=1, le=25000),
    sheet: int = Query(1, ge=1, le=250),
):
    return case_preview(document_id, request, page, sheet, locator)


def case_preview(document_id, request, page, sheet, locator):
    original = get_file(document_id, request)
    indexed_text = None
    if isinstance(original, FileResponse):
        unit = "Page" if Path(original.path).suffix.lower() == ".pdf" else "Image"
        location = f"{unit} {match_number(locator, unit) or page}"
        with db.transaction() as connection:
            person = session(request, connection)
            expected_case(request, person)
            metadata = connection.execute(
                "SELECT data FROM cases WHERE id=?", (person["case_id"],)
            ).fetchone()
            doc = next(
                (
                    d
                    for d in json.loads(metadata["data"])["documents"]
                    if d["id"] == document_id
                ),
                None,
            )
            require(doc, "Document not found.", 404)
            if location in doc.get("_imageMethods", {}):
                units = connection.execute(
                    "SELECT text FROM evidence_units WHERE case_id=? AND document_id=? AND locator=? ORDER BY position LIMIT 16",
                    (person["case_id"], document_id, location),
                ).fetchall()
                indexed_text = "\n".join(row["text"] for row in units)
    return preview_original(original, page, sheet, locator, indexed_text)


@app.post("/api/cases/invite")
def invite(request: Request):
    with db.transaction(True) as connection:
        person = session(request, connection)
        require(
            person["role"] == "owner" and not person["demo"],
            "Only the signed-in owner may invite family members.",
            403,
        )
        require(
            not person["is_family_archive"],
            "This fictional archive is private to its owner.",
            403,
        )
        token = secrets.token_urlsafe(32)
        connection.execute(
            "INSERT INTO invites(digest,case_id,expires) VALUES(?,?,?)",
            (db.digest(token), person["case_id"], int(time.time()) + 86400),
        )
        return {"inviteToken": token, "expiresIn": 86400}


@app.get("/api/cases/members")
def list_members(request: Request):
    with db.transaction() as connection:
        person = session(request, connection)
        expected_case(request, person)
        require(not person["demo"], "Sign in to see family access.", 403)
        rows = connection.execute("SELECT * FROM tavomi_case_members()").fetchall() if db.DSN else connection.execute(
            """SELECT m.user_id,u.name,m.role,(SELECT COUNT(*) FROM files f WHERE f.case_id=m.case_id AND f.uploader=m.user_id) AS uploads
            FROM members m JOIN users u ON u.id=m.user_id WHERE m.case_id=? ORDER BY m.role DESC,u.name""",
            (person["case_id"],)).fetchall()
        return [{"id": str(row["user_id"]), "name": mask(row["name"]), "role": row["role"], "uploads": row["uploads"]} for row in rows]


@app.post("/api/cases/join")
def join(request: Request, body: dict):
    token = field(body, "inviteToken", 130)
    with db.transaction(True) as connection:
        person = session(request, connection, case_required=False)
        require(not person["demo"], "Sign in to join a family case.", 403)
        if db.DSN:
            joined = connection.execute(
                "SELECT tavomi_redeem(?) AS ok", (db.digest(token),)
            ).fetchone()
            require(joined["ok"], "Invitation unavailable.", 404)
            return view(connection, session(request, connection))
        row = connection.execute(
            """DELETE FROM invites WHERE digest=? AND expires>?
            AND NOT EXISTS (SELECT 1 FROM family_archive f WHERE f.case_id=invites.case_id)
            RETURNING case_id""",
            (db.digest(token), int(time.time())),
        ).fetchone()
        require(row, "Invitation unavailable.", 404)
        cid = str(row["case_id"])
        db.read_case(connection, cid, lock=True)
        connection.execute(
            "INSERT INTO members(case_id,user_id,role) VALUES(?,?,'member') ON CONFLICT DO NOTHING",
            (cid, person["user_id"]),
        )
        connection.execute(
            "UPDATE sessions SET case_id=? WHERE digest=?",
            (cid, db.digest(request.headers["Authorization"][7:])),
        )
        return view(connection, session(request, connection))


@app.get("/api/cases")
def list_cases(request: Request):
    with db.transaction() as connection:
        session(request, connection, case_required=False)
        if db.DSN:
            return [
                dict(r) | {"id": str(r["id"])}
                for r in connection.execute(
                    "SELECT * FROM tavomi_case_list(?)", (SAMPLE_STATEMENT,)
                ).fetchall()
            ]
        rows = connection.execute(
            """SELECT m.case_id,m.role,c.data,f.case_id IS NOT NULL AS is_family_archive
            FROM sessions s JOIN members m ON m.user_id=s.user_id JOIN cases c ON c.id=m.case_id
            LEFT JOIN family_archive f ON f.case_id=c.id WHERE s.digest=?
            AND (f.case_id IS NULL OR (f.owner_id=s.user_id AND m.role='owner' AND s.archive_verified=1))""",
            (db.digest(request.headers["Authorization"][7:]),),
        ).fetchall()
        result = []
        for row in rows:
            metadata = json.loads(row["data"])
            result.append(
                {
                    "id": str(row["case_id"]),
                    "name": metadata["caseName"],
                    "role": row["role"],
                    "isSampleCase": sample_case(metadata),
                    "isFamilyArchive": bool(row["is_family_archive"]),
                }
            )
        return result


@app.post("/api/cases/create")
def create_case(request: Request, body: dict):
    name = mask(field(body, "name", 120))
    require(not any(ord(c) < 32 for c in name), "Invalid workspace name.")
    with db.transaction(True) as connection:
        person = session(request, connection, case_required=False)
        uid = person["user_id"]
        if "requestId" in body:
            try:
                request_id = uuid.UUID(field(body, "requestId", 40))
            except ValueError:
                raise HTTPException(422, "Invalid creation request ID.")
            cid = str(uuid.uuid5(uuid.UUID(uid), "new-workspace/" + str(request_id)))
        else:
            cid = str(uuid.uuid4())
        case = db.initial_case(
            name, {"isDemo": bool(person["demo"]), "isSampleCase": False}
        )
        if db.DSN:
            created = connection.execute(
                "SELECT tavomi_create_case(?,?) AS ok", (cid, db.case_metadata(case))
            ).fetchone()
            require(created["ok"], "Workspace unavailable.", 404)
        else:
            db.new_case(connection, uid, case, cid)
            connection.execute(
                "UPDATE sessions SET case_id=? WHERE digest=?",
                (cid, db.digest(request.headers["Authorization"][7:])),
            )
        return view(connection, session(request, connection))


@app.post("/api/cases/select")
def select_case(request: Request, body: dict):
    with db.transaction(True) as connection:
        session(request, connection, case_required=False)
        try:
            cid = str(uuid.UUID(field(body, "caseId", 40)))
        except ValueError:
            raise HTTPException(422, "Invalid case.")
        if db.DSN:
            changed = connection.execute(
                "SELECT tavomi_select(?) AS ok", (cid,)
            ).fetchone()
            require(changed["ok"], "Case unavailable.", 404)
            return view(connection, session(request, connection))
        require(
            connection.execute(
                """SELECT 1 FROM members m JOIN sessions s ON s.user_id=m.user_id
                LEFT JOIN family_archive f ON f.case_id=m.case_id WHERE m.case_id=? AND s.digest=?
                AND (f.case_id IS NULL OR (f.owner_id=s.user_id AND m.role='owner' AND s.archive_verified=1))""",
                (cid, db.digest(request.headers["Authorization"][7:])),
            ).fetchone(),
            "Case unavailable.",
            404,
        )
        connection.execute(
            "UPDATE sessions SET case_id=? WHERE digest=?",
            (cid, db.digest(request.headers["Authorization"][7:])),
        )
        return view(connection, session(request, connection))


@app.delete("/api/cases/members/{user_id}")
def revoke_member(user_id: str, request: Request):
    with db.transaction(True) as connection:
        person = session(request, connection)
        require(
            person["role"] == "owner", "Only the case owner may revoke access.", 403
        )
        db.read_case(connection, person["case_id"], lock=True)
        try:
            member = str(uuid.UUID(user_id))
        except ValueError:
            raise HTTPException(422, "Invalid member.")
        if db.DSN:
            changed = connection.execute(
                "SELECT tavomi_revoke(?) AS ok", (member,)
            ).fetchone()
            require(changed["ok"], "Member not found.", 404)
            return {"ok": True}
        changed = connection.execute(
            "DELETE FROM members WHERE user_id=? AND case_id=? AND role='member'",
            (member, person["case_id"]),
        )
        require(changed.rowcount, "Member not found.", 404)
        return {"ok": True}


web = Path(os.environ.get("TAVOMI_WEB_DIR", db.BASE / "dist"))
if web.is_dir() and (web / "index.html").is_file():

    @app.api_route("/workspaces", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/workspaces/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def workspace_page():
        return FileResponse(web / "index.html")

    app.mount("/", StaticFiles(directory=web, html=True), name="web")
