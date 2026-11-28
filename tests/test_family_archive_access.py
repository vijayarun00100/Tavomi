"""Account-bound archive, source preview and ledger tests with synthetic identities."""

import hashlib
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from server import db
from server.app import app

EMAIL = "archive-owner@example.test"
OWNER = "synthetic-archive-owner"


class FamilyArchiveAccessTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        pg = os.getenv("TAVOMI_ARCHIVE_TEST_POSTGRES") == "1"
        if pg:
            self.assertIn(
                "tavomi_archive_qa",
                db.DSN or "",
                "Use a disposable archive QA database",
            )
        self.enterContext(
            patch.multiple(
                db,
                FILES=root / "files",
                SQLITE=root / "test.sqlite",
                REDIS_URL=None,
                DSN=db.DSN if pg else None,
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "TAVOMI_INLINE_WORKER": "0",
                    "GOOGLE_CLIENT_IDS": "archive-test",
                    "GOOGLE_WEB_CLIENT_ID": "",
                    "GOOGLE_CLIENT_ID": "",
                    "AI_PROVIDER": "local",
                    "TAVOMI_RECORDINGS_MANIFEST": "",
                    "TAVOMI_DIRECTORY": "",
                },
            )
        )
        self.enterContext(
            patch(
                "server.app.FAMILY_ARCHIVE_EMAIL_DIGEST",
                hashlib.sha256(EMAIL.encode()).hexdigest(),
            )
        )
        self.tokens = {}

        def verify(token, request, audience):
            if token not in self.tokens:
                raise ValueError("Unknown fictional identity")
            return self.tokens[token]

        self.enterContext(
            patch("google.oauth2.id_token.verify_oauth2_token", side_effect=verify)
        )
        for cache in (db.cache, db._pan_key):
            cache.cache_clear()
            self.addCleanup(cache.cache_clear)
        self.client = self.enterContext(TestClient(app))

    def credential(self, subject=OWNER, email=EMAIL, verified=True):
        token = uuid4().hex
        self.tokens[token] = {
            "iss": "https://accounts.google.com",
            "aud": "archive-test",
            "sub": subject,
            "name": "Fictional tester",
            "email": email,
            "email_verified": verified,
        }
        return {"idToken": token}

    def ok(self, result):
        # An unexpected response must not print its private state or bearer.
        self.assertEqual(result.status_code, 200, result.request.url.path)
        return result.json()

    def sign(self, subject=OWNER, email=EMAIL, verified=True):
        return self.ok(
            self.client.post(
                "/api/session/google", json=self.credential(subject, email, verified)
            )
        )

    def headers(self, session):
        return {"Authorization": "Bearer " + session["token"]}

    def archives(self, h):
        return [
            c
            for c in self.ok(self.client.get("/api/cases", headers=h))
            if c.get("isFamilyArchive")
        ]

    def open(self, h):
        listed = self.archives(h)
        self.assertEqual(len(listed), 1)
        return self.ok(
            self.client.post(
                "/api/cases/select", headers=h, json={"caseId": listed[0]["id"]}
            )
        )

    def state(self, h):
        return self.ok(self.client.get("/api/state", headers=h))

    def assert_ledger_access(self, h, cid, visible):
        if not db.DSN:
            return
        with db.transaction() as conn:
            conn.execute(
                "SELECT set_config('tavomi.session_digest',?,true)",
                (db.digest(h["Authorization"][7:]),),
            )
            for table in ("case_transactions", "transaction_sources"):
                count = conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE case_id=?", (cid,)
                ).fetchone()["n"]
                self.assertEqual(count > 0, visible)

    def assert_hidden(self, h, cid, did):
        self.assertEqual(len(self.archives(h)), 0)
        self.assertEqual(
            self.client.post(
                "/api/cases/select", headers=h, json={"caseId": cid}
            ).status_code,
            404,
        )
        for path in ("/api/files/" + did, "/api/files/" + did + "/preview"):
            self.assertEqual(self.client.get(path, headers=h).status_code, 404)
        self.assertEqual(
            self.client.post(
                "/api/files/" + did + "/preview", headers=h, json={"locator": "Page 1"}
            ).status_code,
            404,
        )
        self.assert_ledger_access(h, cid, False)

    def test_existing_subject_grant_is_session_scoped_and_unshareable(self):
        ordinary = self.sign(verified=False)
        stale = self.headers(ordinary)
        home = ordinary["state"]["caseId"]
        self.assertEqual(self.archives(stale), [])
        verified = self.sign(email=EMAIL.upper())
        self.assertEqual(ordinary["state"]["userId"], verified["state"]["userId"])
        h = self.headers(verified)
        state = self.open(h)
        cid, did = state["caseId"], state["documents"][0]["id"]
        self.assertTrue(state["isFamilyArchive"])
        self.assertFalse(state["isDemo"] or state["isSampleCase"])
        self.assertEqual(
            self.client.post("/api/cases/invite", headers=h).status_code, 403
        )
        self.assertEqual(self.state(stale)["caseId"], home)
        self.assert_ledger_access(h, cid, True)
        self.assert_hidden(stale, cid, did)
        for value in (False, "true", 1):
            self.assert_hidden(self.headers(self.sign(verified=value)), cid, did)
        forged = self.credential(
            "synthetic-outsider", "unrelated@example.test", True
        ) | {"email": EMAIL, "email_verified": True}
        self.assert_hidden(
            self.headers(self.ok(self.client.post("/api/session/google", json=forged))),
            cid,
            did,
        )
        guest = self.ok(
            self.client.post(
                "/api/session/demo", json={"email": EMAIL, "email_verified": True}
            )
        )
        self.assert_hidden(self.headers(guest), cid, did)
        self.assert_hidden(
            self.headers(self.sign("different-google-subject")), cid, did
        )
        self.assertEqual(self.client.get("/api/files/" + did).status_code, 401)
        path = "/api/session/google/photo"
        wrong = self.client.post(
            path, headers=h, json=self.credential("different-google-subject")
        )
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(self.state(h)["caseId"], cid)
        self.ok(self.client.post(path, headers=stale, json=self.credential()))
        self.assertEqual(self.state(stale)["caseId"], home)
        self.assertEqual(self.open(stale)["caseId"], cid)
        self.ok(
            self.client.post(path, headers=stale, json=self.credential(verified=False))
        )
        self.assertFalse(self.state(stale)["isFamilyArchive"])
        self.assert_hidden(stale, cid, did)
        self.assertEqual(len(self.archives(h)), 1)
        self.ok(self.client.post("/api/session/logout", headers=h))
        self.assertEqual(
            self.client.get("/api/files/" + did, headers=h).status_code, 401
        )

    def test_concurrent_eligible_signins_preserve_edits_and_matched_originals(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            sessions = list(pool.map(lambda _: self.sign(), range(2)))
        self.assertEqual(sessions[0]["state"]["userId"], sessions[1]["state"]["userId"])
        h = self.headers(sessions[0])
        state = self.open(h)
        self.assertEqual(
            self.archives(self.headers(sessions[1]))[0]["id"], state["caseId"]
        )
        docs = {d["id"]: d for d in state["documents"]}
        rows = state["transactions"]
        self.assertEqual(len({r["id"] for r in rows}), len(rows))

        def fiscal_year(row):
            when = date.fromisoformat(row["date"])
            return when.year - (when.month < 4)

        self.assertEqual({fiscal_year(r) for r in rows}, {2022, 2023, 2024, 2025})
        for year in range(2022, 2026):
            banks = {
                docs[r["documentId"]]["folderId"]
                for r in rows
                if fiscal_year(r) == year
            }
            self.assertGreaterEqual(len(banks), 2)
        gold = [
            r
            for r in rows
            if r["status"] == "documented" and r.get("documentedCategory") == "gold"
        ]
        self.assertTrue(gold)
        selected = gold[0]
        peers = [
            r
            for r in rows
            if r["name"] == selected["name"]
            and r["amountPaise"] == selected["amountPaise"]
        ]
        self.assertTrue(
            any(r["category"] == "unknown" and not r["evidence"] for r in peers)
        )
        self.assertTrue(any(r["category"] == "repair" and r["evidence"] for r in peers))
        self.assertTrue(any(r["category"] == "salary" and r["evidence"] for r in rows))
        for r in gold:
            self.assertTrue(
                any(
                    e["documentId"] in docs
                    and e["documentId"] != r["documentId"]
                    and e["category"] == "gold"
                    and e["locator"]
                    for e in r["evidence"]
                )
            )
        evidence = selected["evidence"][0]
        for source in (selected, evidence):
            path = "/api/files/" + source["documentId"]
            original = self.client.get(path, headers=h)
            self.assertEqual(original.status_code, 200)
            self.assertIn("no-store", original.headers["cache-control"])
            preview = self.ok(
                self.client.post(
                    path + "/preview", headers=h, json={"locator": source["locator"]}
                )
            )
            if source is selected:
                self.assertEqual(preview["kind"], "table")
                row = next(
                    r for r in preview["rows"] if r["number"] == preview["focus"]
                )
                self.assertTrue(selected["reference"] in row["cells"])
            else:
                self.assertTrue(original.content.startswith(b"%PDF"))
                self.assertEqual(preview["page"], 1)
                self.assertTrue(
                    preview["image"] and selected["reference"] in preview["text"]
                )
        asked = self.ok(
            self.client.post(
                "/api/action",
                headers=h,
                json={
                    "type": "ask",
                    "question": "Show gold scheme payments",
                    "requestId": str(uuid4()),
                },
            )
        )
        answer = asked["answers"][-1]
        self.assertEqual(
            answer["sections"][0]["totalPaise"], sum(r["amountPaise"] for r in gold)
        )
        name = "Fictional saved folder " + uuid4().hex[:8]
        self.ok(
            self.client.post(
                "/api/action", headers=h, json={"type": "createFolder", "name": name}
            )
        )
        self.ok(self.client.post("/api/session/logout", headers=h))
        restored = self.open(self.headers(self.sign()))
        self.assertTrue(any(f["name"] == name for f in restored["folders"]))
        self.assertTrue(any(a["id"] == answer["id"] for a in restored["answers"]))
        self.assertEqual(restored["caseId"], state["caseId"])
        self.assertEqual(set(docs), {d["id"] for d in restored["documents"]})
        self.assertEqual(len(restored["transactions"]), len(rows))
        row = next(r for r in restored["transactions"] if r["id"] == selected["id"])
        self.assertEqual(row["evidence"][0]["documentId"], evidence["documentId"])
        self.assertEqual(row["evidence"][0]["locator"], evidence["locator"])
