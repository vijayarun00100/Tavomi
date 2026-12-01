"""Storage migration and optional live PostgreSQL/Redis release checks."""

import json
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from server import db


class StorageMigrationTest(unittest.TestCase):
    def test_worker_lease_renewal_and_reclaimed_import(self):
        from server import worker

        with (
            TemporaryDirectory() as directory,
            patch.multiple(
                db,
                DSN=None,
                SQLITE=Path(directory) / "s.sqlite",
                FILES=Path(directory).resolve() / "files",
            ),
        ):
            db.init()
            file_id = str(uuid4())
            with db.transaction(True) as connection:
                uid = connection.execute(
                    "INSERT INTO users(name,demo) VALUES('Test',0) RETURNING id"
                ).fetchone()["id"]
                case = db.initial_case(
                    "Test case",
                    {"documents": [{"id": file_id, "status": "processing"}]},
                )
                cid = db.new_case(connection, uid, case)
                key = cid + "/" + file_id + "/original.csv"
                path = db.file_path(key)
                path.parent.mkdir(parents=True)
                path.write_text(
                    "Date,Name,Debit,Credit,Reference\n2026-05-01,Synthetic,10.50,,QA-123456\n"
                )
                connection.execute(
                    "INSERT INTO files(id,case_id,uploader,name,storage_key,checksum,bytes) VALUES(?,?,?,?,?,?,?)",
                    (
                        file_id,
                        cid,
                        uid,
                        "test.csv",
                        key,
                        "test-digest",
                        path.stat().st_size,
                    ),
                )
                connection.execute(
                    "INSERT INTO jobs(file_id,status,lease,claim) VALUES(?,'processing',?,'first-claim')",
                    (file_id, int(time.time()) + 5),
                )
            self.assertFalse(worker.renew_job_lease(file_id, "stale-claim"))
            self.assertTrue(worker.renew_job_lease(file_id, "first-claim"))
            self.assertFalse(worker.process_one())
            with db.transaction(True) as connection:
                self.assertGreater(
                    connection.execute("SELECT lease FROM jobs").fetchone()["lease"],
                    int(time.time()) + 290,
                )
                connection.execute(
                    "UPDATE jobs SET lease=0 WHERE file_id=?", (file_id,)
                )
            self.assertFalse(worker.renew_job_lease(file_id, "first-claim"))
            self.assertTrue(worker.process_one())
            self.assertFalse(worker.process_one())
            with db.transaction() as connection:
                state, _ = db.read_case(connection, cid)
                self.assertEqual(
                    [r["amountPaise"] for r in state["transactions"]], [1050]
                )
                self.assertEqual(state["documents"][0]["status"], "ready")
                original_id = state["transactions"][0]["id"]
                self.assertEqual(
                    connection.execute(
                        "SELECT COUNT(*) AS n FROM evidence_units"
                    ).fetchone()["n"],
                    2,
                )

            with db.transaction(True) as connection:
                connection.execute(
                    "UPDATE jobs SET index_only=1,status='queued',attempts=0"
                )
            self.assertTrue(worker.process_one())
            with db.transaction() as connection:
                state, _ = db.read_case(connection, cid)
                self.assertEqual(
                    [row["id"] for row in state["transactions"]], [original_id]
                )
                self.assertEqual(
                    connection.execute(
                        "SELECT COUNT(*) AS n FROM evidence_units"
                    ).fetchone()["n"],
                    2,
                )

    def test_existing_case_moves_to_indexed_ledger_and_retains_sources(self):
        from server.finance import seed_case

        case = db.initial_case("Migration example", seed_case())
        with (
            TemporaryDirectory() as directory,
            patch.multiple(
                db,
                DSN=None,
                SQLITE=Path(directory) / "case.sqlite",
                FILES=Path(directory).resolve() / "files",
            ),
        ):
            # Create the pre-migration shape in a disposable database.
            with db.transaction(True) as connection:
                connection.execute(
                    "CREATE TABLE users(id TEXT PRIMARY KEY, name TEXT NOT NULL, demo INTEGER NOT NULL)"
                )
                connection.execute(
                    "INSERT INTO users VALUES(?,?,0)", (str(uuid4()), "Existing user")
                )
                connection.execute(
                    "CREATE TABLE cases(id TEXT PRIMARY KEY DEFAULT(gen_random_uuid()),data TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 1)"
                )
                cid = str(uuid4())
                connection.execute(
                    "INSERT INTO cases(id,data) VALUES(?,?)", (cid, db.dumps(case))
                )
            db.init()
            db.init()
            with db.transaction() as connection:
                self.assertIsNone(
                    connection.execute(
                        "SELECT picture FROM users WHERE name='Existing user'"
                    ).fetchone()["picture"]
                )
                self.assertEqual(db.read_case(connection, cid), (case, 1))
                stored = connection.execute(
                    "SELECT data FROM cases WHERE id=?", (cid,)
                ).fetchone()["data"]
                self.assertNotIn("transactions", json.loads(stored))
                total = connection.execute(
                    "SELECT SUM(amount_paise) AS total FROM case_transactions WHERE case_id=? AND category='gold'",
                    (cid,),
                ).fetchone()
                self.assertEqual(total["total"], 400000)
                self.assertEqual(
                    connection.execute(
                        "SELECT count(*) AS n FROM transaction_sources WHERE case_id=?",
                        (cid,),
                    ).fetchone()["n"],
                    sum(len(t.get("evidence", [])) for t in case["transactions"]),
                )


@unittest.skipUnless(
    db.DSN and os.getenv("TAVOMI_POSTGRES_TEST_API"),
    "requires the dedicated PostgreSQL/Redis review stack",
)
class PostgreSQLIntegrationTest(unittest.TestCase):
    def test_workspace_creation_folders_and_session_isolation(self):
        from concurrent.futures import ThreadPoolExecutor

        import requests

        from server.app import login

        api = os.environ["TAVOMI_POSTGRES_TEST_API"].rstrip("/")
        subject = "workspace-check-" + str(uuid4())
        picture = "https://lh3.googleusercontent.com/a/fictional-workspace-owner"
        session = login(subject, picture=picture)
        headers = {"Authorization": "Bearer " + session["token"]}

        def post(path, **kwargs):
            response = requests.post(api + path, headers=headers, timeout=10, **kwargs)
            self.assertEqual(response.status_code, 200, response.text[:200])
            return response.json()

        self.assertIsNone(session["state"]["caseId"])
        self.assertEqual(requests.get(api + "/api/cases", headers=headers, timeout=10).json(), [])
        original = post("/api/cases/create", json={"name": "First workspace"})["caseId"]
        other = login(subject)
        self.assertEqual(other["state"]["userPicture"], picture)
        other_headers = {"Authorization": "Bearer " + other["token"]}
        creation = {"name": "Family records", "requestId": str(uuid4())}
        with ThreadPoolExecutor(max_workers=2) as pool:
            made, retry = pool.map(
                lambda _: post("/api/cases/create", json=creation), range(2)
            )
        self.assertEqual(retry["caseId"], made["caseId"])
        self.assertNotEqual(made["caseId"], original)
        self.assertEqual(made["userPicture"], picture)
        self.assertEqual(made["documents"], [])
        self.assertEqual(made["folders"], [])
        unchanged = requests.get(
            api + "/api/state", headers=other_headers, timeout=10
        ).json()
        self.assertEqual(unchanged["caseId"], original)
        cases = requests.get(api + "/api/cases", headers=headers, timeout=10).json()
        self.assertEqual({c["id"] for c in cases}, {made["caseId"], original})
        self.assertTrue(all(not c["isSampleCase"] for c in cases))
        folder = post(
            "/api/action", json={"type": "createFolder", "name": "Statements"}
        )["folders"][0]
        fixture = (
            b"Date,Name,Debit,Credit,Reference\n2026-06-19,Test,14.44,,QA-14072026\n"
        )
        added = post(
            "/api/upload",
            files={"file": ("test.csv", fixture)},
            data={"folderId": folder["id"]},
        )
        doc = added["documents"][0]
        self.assertEqual(doc["folderId"], folder["id"])
        for _ in range(50):
            doc = requests.get(api + "/api/state", headers=headers, timeout=10).json()[
                "documents"
            ][0]
            if doc["status"] != "processing":
                break
            time.sleep(0.2)
        self.assertEqual(doc["folderId"], folder["id"])
        self.assertEqual(doc["status"], "ready")
        invalid = {"type": "moveDocuments", "ids": [doc["id"]], "folderId": None}
        self.assertEqual(
            requests.post(
                api + "/api/action", headers=other_headers, json=invalid, timeout=10
            ).status_code,
            404,
        )
        self.assertEqual(
            post("/api/action", json=invalid)["documents"][0]["folderId"], None
        )
        source = api + "/api/files/" + doc["id"]
        self.assertEqual(
            requests.get(source, headers=headers, timeout=10).content, fixture
        )
        self.assertEqual(
            requests.get(source, headers=other_headers, timeout=10).status_code, 404
        )
        self.assertEqual(
            post("/api/cases/select", json={"caseId": original})["documents"], []
        )
        self.assertEqual(
            requests.get(source, headers=headers, timeout=10).status_code, 404
        )

    def test_runtime_roles_evidence_worker_private_history_and_revocation(self):
        import requests

        from server.app import login

        endpoint = os.environ["TAVOMI_POSTGRES_TEST_API"].rstrip("/")
        stamp = str(uuid4())
        # Synthetic identities enter immediately after the verified-token boundary.
        owner = login("test-owner-" + stamp)
        relative = login("test-relative-" + stamp)
        visitor = login()
        sessions = [owner, relative, visitor]
        http = [requests.Session() for _ in sessions]
        for client, session in zip(http, sessions):
            client.headers["Authorization"] = "Bearer " + session["token"]
            self.addCleanup(client.close)
        a, b, demo = http

        def post(client, route, **kwargs):
            response = client.post(endpoint + route, timeout=15, **kwargs)
            self.assertEqual(response.status_code, 200, response.text[:200])
            return response.json()

        def ask(client, request_id=None):
            return post(
                client,
                "/api/action",
                json={
                    "type": "ask",
                    "question": "Show gold scheme",
                    "requestId": request_id or str(uuid4()),
                },
            )["answers"][-1]

        self.assertIsNone(owner["state"]["caseId"])
        self.assertIsNone(relative["state"]["caseId"])
        post(a, "/api/cases/create", json={"name": "Fictional family records"})

        def set_session(con, token):
            con.execute(
                "SELECT set_config('tavomi.session_digest',?,true)", (db.digest(token),)
            )

        with db.transaction() as con:
            self.assertEqual(
                con.execute("SELECT current_user AS role").fetchone()["role"],
                "tavomi_api",
            )
            roles = con.execute(
                "SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname IN ('tavomi_api','tavomi_worker')"
            ).fetchall()
            self.assertEqual(len(roles), 2)
            self.assertTrue(
                all(not r["rolsuper"] and not r["rolbypassrls"] for r in roles)
            )
            self.assertEqual(
                con.execute("SELECT count(*) AS n FROM cases").fetchone()["n"], 0
            )
            for table in (
                "case_transactions",
                "transaction_sources",
                "history",
                "files",
                "requests",
                "cases",
            ):
                self.assertTrue(
                    con.execute(
                        "SELECT rowsecurity FROM pg_tables WHERE tablename=?", (table,)
                    ).fetchone()["rowsecurity"]
                )
            set_session(con, visitor["token"])
            self.assertEqual(
                con.execute("SELECT id FROM cases").fetchone()["id"].hex,
                visitor["state"]["caseId"].replace("-", ""),
            )
            ledger = con.execute(
                "SELECT SUM(amount_paise) AS paise FROM case_transactions WHERE category='gold'"
            ).fetchone()
            self.assertEqual(ledger["paise"], 400000)
            self.assertEqual(
                con.execute("SELECT count(*) AS n FROM transaction_sources").fetchone()[
                    "n"
                ],
                sum(len(row.get("evidence", [])) for row in visitor["state"]["transactions"]),
            )
            self.assertFalse(
                con.execute(
                    "SELECT pg_has_role(current_user,'tavomi_worker','MEMBER') AS allowed"
                ).fetchone()["allowed"]
            )
        self.assertEqual(ask(demo)["sections"][0]["totalPaise"], 400000)
        key = (
            "tavomi:memory:"
            + visitor["state"]["caseId"]
            + ":"
            + visitor["state"]["userId"]
        )
        self.assertTrue(db.cache().exists(key))

        content = b"Date,Name,Debit,Credit,Reference\n2026-06-19,TEST FIXTURE,14.44,,QA-14072026\n"
        files = {"file": ("synthetic.csv", content)}
        self.assertEqual(
            demo.post(endpoint + "/api/upload", files=files, timeout=10).status_code,
            403,
        )
        state = post(a, "/api/upload", files=files)
        for _ in range(50):
            state = a.get(endpoint + "/api/state", timeout=10).json()
            if state["documents"][0]["status"] != "processing":
                break
            time.sleep(0.15)
        self.assertEqual(state["documents"][0]["status"], "ready")
        self.assertEqual(state["transactions"][0]["amountPaise"], 1444)
        original = endpoint + "/api/files/" + state["documents"][0]["id"]
        self.assertEqual(b.get(original, timeout=10).status_code, 404)
        progress_id = str(uuid4())
        owner_answer = ask(a, progress_id)
        progress = endpoint + f"/api/questions/{progress_id}/progress"
        self.assertEqual(a.get(progress, timeout=10).json(), {"activity": None, "steps": []})
        self.assertEqual(b.get(progress, timeout=10).status_code, 404)
        token = post(a, "/api/cases/invite")["inviteToken"]
        joined = post(b, "/api/cases/join", json={"inviteToken": token})
        self.assertEqual(joined["answers"], [])
        self.assertEqual(b.get(original, timeout=10).content, content)
        self.assertEqual(b.get(progress, timeout=10).status_code, 404)
        member_answer = ask(b)
        with db.transaction() as con:
            set_session(con, relative["token"])
            rows = con.execute("SELECT data FROM history").fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0]["data"])[0]["id"], member_answer["id"])
            self.assertNotEqual(member_answer["id"], owner_answer["id"])
            self.assertEqual(
                len(con.execute("SELECT * FROM case_transactions").fetchall()), 1
            )
        self.assertEqual(
            a.delete(
                endpoint + "/api/cases/members/" + relative["state"]["userId"],
                timeout=10,
            ).status_code,
            200,
        )
        self.assertEqual(b.get(original, timeout=10).status_code, 401)
        with db.transaction() as con:
            set_session(con, relative["token"])
            self.assertEqual(
                con.execute("SELECT count(*) AS n FROM case_transactions").fetchone()[
                    "n"
                ],
                0,
            )
            self.assertEqual(
                con.execute("SELECT count(*) AS n FROM history").fetchone()["n"], 0
            )


if __name__ == "__main__":
    unittest.main()
