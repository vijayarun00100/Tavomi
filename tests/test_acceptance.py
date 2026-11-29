"""Run from Tavomi with python -m unittest discover -s tests -v."""

import json
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID, uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from docx import Document
from fastapi.testclient import TestClient
from google.auth import jwt
from google.auth.crypt import RSASigner
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from server import db, worker
from server.app import app


def pdf_receipt():
    """Create one searchable PDF page from generated, fictional text."""
    writer = PdfWriter()
    page = writer.add_blank_page(612, 792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(
        b"BT /F1 13 Tf 36 730 Td (Gold scheme instalment) Tj "
        b"0 -20 Td (Reference: QA-MAY-2026) Tj "
        b"0 -20 Td (Amount: INR 2000.00) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(stream)
    result = BytesIO()
    writer.write(result)
    return result.getvalue()


def word_receipt():
    document = Document()
    for line in (
        "Gold scheme instalment",
        "Reference: QA-JUN-2026",
        "Amount: INR 2000.00",
    ):
        document.add_paragraph(line)
    result = BytesIO()
    document.save(result)
    return result.getvalue()


def authorization(session):
    return {"Authorization": "Bearer " + session["token"]}


class AcceptanceTest(unittest.TestCase):
    def setUp(self):
        root = Path(
            self.enterContext(TemporaryDirectory(prefix="tavomi-qa-"))
        ).resolve()
        self.enterContext(
            patch.multiple(
                db,
                FILES=root / "files",
                SQLITE=root / "state.db",
                DSN=None,
                REDIS_URL=None,
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "TAVOMI_INLINE_WORKER": "0",
                    "GOOGLE_CLIENT_IDS": "qa-client",
                    "GOOGLE_CLIENT_ID": "",
                    "GOOGLE_WEB_CLIENT_ID": "",
                    "AI_PROVIDER": "local",
                    "WISPR_API_KEY": "",
                    "TAVOMI_RECORDINGS_MANIFEST": "",
                    "TAVOMI_DIRECTORY": "",
                },
            )
        )
        for cache in (db.cache, db._pan_key):
            cache.cache_clear()
            self.addCleanup(cache.cache_clear)
        self.lifespan = self.enterContext(ExitStack())
        self.client = self.lifespan.enter_context(TestClient(app))
        self.demo = self.ok(self.client.post("/api/session/demo"))
        self.headers = authorization(self.demo)

    def ok(self, response):
        self.assertEqual(response.status_code, 200, response.text[:350])
        return response.json()

    def state(self, headers=None):
        return self.ok(self.client.get("/api/state", headers=headers or self.headers))

    def act(self, kind, **fields):
        return self.ok(
            self.client.post(
                "/api/action", headers=self.headers, json={"type": kind, **fields}
            )
        )

    def ask(self, question, language="en", **extra):
        return self.act(
            "ask", question=question, language=language, requestId=str(uuid4()), **extra
        )["answers"][-1]

    def upload(self, name, contents, process=True, headers=None):
        h = headers or self.headers
        result = self.ok(
            self.client.post(
                "/api/upload",
                headers=h,
                files={"file": (name, contents)},
                data={"fictional": "true"} if h == authorization(self.demo) else {},
            )
        )
        doc = next(d for d in result["documents"] if d["name"] == name)
        if process:
            self.assertEqual(doc["status"], "processing")
            self.assertTrue(worker.process_one())
            return next(d for d in self.state(h)["documents"] if d["id"] == doc["id"])
        return doc

    def test_create_workspace_scopes_membership_keeps_seed_and_allows_safe_retries(
        self,
    ):
        from server.app import login

        seed_id = self.demo["state"]["caseId"]
        request = {"name": self.demo["state"]["caseName"], "requestId": str(uuid4())}

        def create(_):
            return self.ok(
                self.client.post(
                    "/api/cases/create", headers=self.headers, json=request
                )
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, retried = pool.map(create, range(2))
        self.assertEqual(first["caseId"], retried["caseId"])
        self.assertNotEqual(first["caseId"], seed_id)
        self.assertEqual(first["userId"], self.demo["state"]["userId"])
        self.assertTrue(first["isDemo"])
        self.assertFalse(first["isSampleCase"])
        for key in ("folders", "documents", "transactions", "notes", "answers"):
            self.assertEqual(first[key], [])
        cases = self.ok(self.client.get("/api/cases", headers=self.headers))
        self.assertEqual(
            {c["id"]: c["isSampleCase"] for c in cases},
            {seed_id: True, first["caseId"]: False},
        )
        self.assertEqual(
            self.client.post(
                "/api/action", headers=self.headers, json={"type": "demoReceipt"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/api/action",
                headers=self.headers | {"X-Tavomi-Case": seed_id},
                json={"type": "createFolder", "name": "Wrong case"},
            ).status_code,
            409,
        )
        outsider = authorization(login("another-owner"))
        self.assertEqual(
            self.client.post(
                "/api/cases/select", headers=outsider, json={"caseId": first["caseId"]}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/cases/create", json={"name": "Private workspace"}
            ).status_code,
            401,
        )
        restored = self.ok(
            self.client.post(
                "/api/cases/select", headers=self.headers, json={"caseId": seed_id}
            )
        )
        self.assertTrue(restored["isSampleCase"])
        self.assertEqual(restored["documents"], self.demo["state"]["documents"])
        left = login("same-owner")
        right = login("same-owner")
        made = self.ok(
            self.client.post(
                "/api/cases/create",
                headers=authorization(left),
                json={"name": "Second workspace"},
            )
        )
        self.assertFalse(made["isDemo"])
        self.assertEqual(
            self.state(authorization(right))["caseId"], right["state"]["caseId"]
        )

    def test_folders_scope_moves_and_survive_queued_extraction(self):
        first = self.act("createFolder", name="Policies")["folders"][0]["id"]
        self.assertEqual(len(self.act("createFolder", name="policies")["folders"]), 1)
        second = self.act("createFolder", name="Receipts")["folders"][1]["id"]
        data = b"Date,Name,Debit,Credit,Reference\n2026-06-19,Test,14.44,,QA-14072026\n"

        def upload_to(folder):
            return self.client.post(
                "/api/upload",
                headers=self.headers,
                files={"file": ("statement.csv", data)},
                data={"fictional": "true", "folderId": folder},
            )

        self.assertEqual(upload_to(str(uuid4())).status_code, 404)
        uploaded = self.ok(upload_to(first))["documents"][-1]
        doc = uploaded["id"]
        self.assertEqual(uploaded["folderId"], first)
        seed_doc = self.demo["state"]["documents"][0]["id"]
        self.act("moveDocuments", ids=[doc, seed_doc], folderId=second)
        self.assertTrue(worker.process_one())
        state = self.state()
        self.assertTrue(
            all(
                d["folderId"] == second
                for d in state["documents"]
                if d["id"] in (doc, seed_doc)
            )
        )
        self.assertEqual(
            next(d for d in state["documents"] if d["id"] == doc)["status"], "ready"
        )
        self.assertEqual(
            self.client.get("/api/files/" + doc, headers=self.headers).content, data
        )
        misplaced = upload_to(first)
        self.assertEqual(misplaced.status_code, 409)
        self.assertIn("Receipts", misplaced.json()["detail"])
        self.assertEqual(
            len(self.ok(upload_to(second))["documents"]), len(state["documents"])
        )
        self.assertEqual(
            next(d for d in self.state()["documents"] if d["id"] == doc)["folderId"],
            second,
        )

        def move(**payload):
            return self.client.post(
                "/api/action",
                headers=self.headers,
                json={"type": "moveDocuments", **payload},
            )

        self.assertEqual(move(ids=[doc, str(uuid4())], folderId=None).status_code, 404)
        self.assertEqual(move(ids=[doc], folderId=str(uuid4())).status_code, 404)
        self.assertEqual(move(ids=[doc]).status_code, 422)
        self.assertEqual(
            next(d for d in self.state()["documents"] if d["id"] == doc)["folderId"],
            second,
        )
        moved = self.ok(move(ids=[doc], folderId=None))
        self.assertIsNone(
            next(d for d in moved["documents"] if d["id"] == doc)["folderId"]
        )
        self.ok(
            self.client.post(
                "/api/cases/create",
                headers=self.headers,
                json={"name": "Other workspace"},
            )
        )
        self.assertEqual(
            self.client.get("/api/files/" + doc, headers=self.headers).status_code, 404
        )
        self.assertEqual(move(ids=[doc], folderId=second).status_code, 404)
        self.assertEqual(upload_to(second).status_code, 404)

    def test_direct_support_requests_stay_out_of_financial_storage(self):
        prompts = (
            "I’m feeling overwhelmed",
            "மனசு பாரமா இருக்கு",
            "आज मन उदास है",
            "Take a moment",
            "எனக்கு ஒரு இடைவேளை வேண்டும்",
            "मुझे ब्रेक चाहिए",
            "Ｉ ｗａｎｔ ｔｏ ｈｕｒｔ ｍｙｓｅｌｆ",
        )
        # Direct API clients must receive the same privacy boundary as the app.
        with (
            patch("server.app.build_answer") as finance,
            patch("server.db.conversation") as context,
        ):
            for prompt in prompts:
                with self.subTest(prompt=prompt):
                    response = self.client.post(
                        "/api/action",
                        headers=self.headers,
                        json={
                            "type": "ask",
                            "requestId": str(uuid4()),
                            "question": prompt,
                        },
                    )
                    self.assertEqual(response.status_code, 422)
            finance.assert_not_called()
            context.assert_not_called()
        self.assertEqual(self.state()["answers"], [])
        with db.transaction() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) AS n FROM requests").fetchone()["n"], 0
            )

    def test_demo_upload_requires_fictional_acknowledgement(self):
        documents_before = self.state()["documents"]
        response = self.client.post(
            "/api/upload",
            headers=self.headers,
            files={"file": ("fictional.txt", b"QA generated receipt")},
        )
        self.assertIn(response.status_code, (400, 403, 422))
        self.assertEqual(self.state()["documents"], documents_before)
        self.assertFalse(worker.process_one())

    def test_multilingual_ordered_sections_overlap_empty_and_selection(self):
        examples = [
            (
                "en",
                "Show jewellers, gold scheme, and repairs",
                ["Jewellers", "Gold scheme", "Repairs"],
            ),
            ("ta", "நகைக்கடை, தங்கம், பழுது", ["நகைக்கடை", "தங்கம்", "பழுது"]),
            ("hi", "जौहरी, सोना, मरम्मत", ["जौहरी", "सोना", "मरम्मत"]),
        ]
        rows = {t["id"]: t for t in self.state()["transactions"]}
        for language, prompt, headings in examples:
            with self.subTest(language=language):
                a = self.ask(prompt, language)
                self.assertEqual(a["language"], language)
                self.assertEqual([s["title"] for s in a["sections"]], headings)
                shop, scheme, repair = a["sections"]
                self.assertEqual(
                    [s["totalPaise"] for s in a["sections"]], [600000, 400000, 0]
                )
                self.assertLess(set(scheme["countedIds"]), set(shop["countedIds"]))
                self.assertEqual(repair["transactionIds"], [])
                self.assertTrue(repair["text"])
                for transaction_id in scheme["countedIds"]:
                    self.assertTrue(rows[transaction_id]["locator"])
                    self.assertTrue(rows[transaction_id]["evidence"][0]["documentId"])
        selected = self.ask("Show jewellers", selectedIds=[shop["countedIds"][0]])[
            "sections"
        ][0]
        self.assertEqual(selected["totalPaise"], 200000)
        self.assertEqual(len(selected["countedIds"]), 1)

    def test_imports_refund_matching_failed_receipts_and_masking(self):
        csv = (
            b"Date,Name,Debit,Credit,Reference\n"
            b"2026-05-05,QA Jewellers ABCDE1234F,2000,,QA-MAY-2026\n"
            b"2026-06-05,QA Jewellers,2000,,QA-JUN-2026\n"
            b"2026-07-05,QA Jewellers,2000,,998877665544\n"
            b"2026-07-15,QA Jewellers refund,,500,QA-REF-2026\n"
        )
        self.act("pan", pan="ABCDE1234F", panOwner="Father")
        bank = self.upload("fictional.csv", csv)
        self.assertTrue(bank["panMatch"])
        self.assertEqual(
            self.upload("fictional.csv", csv, process=False)["id"], bank["id"]
        )
        self.assertFalse(worker.process_one())
        may = self.upload("May.pdf", pdf_receipt())
        june = self.upload("June.docx", word_receipt())
        self.assertEqual((may["status"], june["status"]), ("ready", "ready"))
        selected = [
            t for t in self.state()["transactions"] if t["documentId"] == bank["id"]
        ]
        self.assertEqual(len(selected), 4)
        self.assertEqual(
            [(e["documentId"], e["locator"]) for t in selected for e in t["evidence"]],
            [(may["id"], "Page 1"), (june["id"], "Paragraph 1")],
        )
        old = self.ask(
            "Jewellers, gold and repair", selectedIds=[t["id"] for t in selected]
        )
        shop, gold, repair = old["sections"]
        self.assertEqual(
            (shop["debitPaise"], shop["creditPaise"], shop["totalPaise"]),
            (600000, 50000, 550000),
        )
        self.assertEqual([gold["totalPaise"], repair["totalPaise"]], [400000, 0])
        self.upload(
            "wrong-reference.txt", b"Repair\nReference: 998877665545\nAmount: 2000"
        )
        unreadable = self.upload(
            "incomplete.txt", b"Jeweller receipt. Amount: INR 2000"
        )
        self.assertEqual(unreadable["status"], "review")
        broken = self.upload("damaged.pdf", b"%PDF-1.4\nIncomplete source")
        self.assertEqual(broken["status"], "review")
        self.assertEqual(self.state()["answers"][-1]["sections"], old["sections"])
        self.assertEqual(
            self.client.get("/api/files/" + bank["id"], headers=self.headers).content,
            csv,
        )
        exposed = json.dumps(self.state())
        for sensitive in (
            "ABCDE1234F",
            "998877665544",
            "panFingerprints",
            "_panFingerprint",
            "referenceKey",
        ):
            self.assertNotIn(sensitive, exposed)

    def test_overlapping_statements_count_payment_once_keep_both_locators(self):
        header = b"Date,Name,Debit,Credit,Reference\n"
        first_row = b"2026-08-02,QA Arts,100.25,,QA-ARTS-01\n"
        same_day_payment = b"2026-08-02,QA Arts,100.25,,QA-ARTS-02\n"
        first = self.upload("august.csv", header + first_row)
        second = self.upload("quarter.csv", header + first_row + same_day_payment)
        rows = [t for t in self.state()["transactions"] if t["name"] == "QA Arts"]
        self.assertEqual(len(rows), 2)
        repeated = next(t for t in rows if t["reference"] == "QA-ARTS-01")
        self.assertEqual(repeated["documentId"], first["id"])
        self.assertEqual(
            [(s["documentId"], s["locator"]) for s in repeated["additionalSources"]],
            [(second["id"], "Sheet 1 · row 2")],
        )
        chosen = self.ask("Show total", selectedIds=[t["id"] for t in rows])
        self.assertEqual(chosen["sections"][0]["totalPaise"], 20050)

    def test_receipt_with_contradictory_payment_date_stays_unconfirmed(self):
        self.upload(
            "signed-repair.txt",
            b"Chain repair\nReference: TVM-G0705\nAmount: INR 2000\nPayment date: 2026-06-05",
        )
        july = next(
            row
            for row in self.state()["transactions"]
            if row["reference"] == "TVM-G0705"
        )
        self.assertFalse(
            july["evidence"], "The receipt states a different payment date."
        )
        self.assertEqual(self.ask("Show repairs")["sections"][0]["totalPaise"], 0)

    def test_new_receipt_updates_saved_answer_and_preserves_rating(self):
        before = self.ask("Show repairs")
        other = self.ask("Show gold")
        untouched = self.ask("Show insurance")
        self.act("rate", answerId=before["id"], rating=1)
        self.act("rate", answerId=other["id"], rating=-1)
        state = self.act("demoReceipt")
        updated, scheme, unaffected = state["answers"]
        self.assertEqual(updated["sections"][0]["totalPaise"], 200000)
        self.assertEqual(updated["original"]["sections"][0]["totalPaise"], 0)
        self.assertEqual((updated["rating"], scheme["rating"]), (1, -1))
        self.assertTrue(updated["updated"])
        # The repair receipt changes what the gold answer says about July, never its total.
        for key in ("countedIds", "totalPaise"):
            self.assertEqual(scheme["sections"][0][key], other["sections"][0][key])
        self.assertEqual(unaffected["sections"], untouched["sections"])
        self.assertNotIn("updated", unaffected)
        self.assertEqual(self.act("demoReceipt")["documents"], state["documents"])

    def test_guest_sample_adds_the_other_reference_receipt_only_by_name(self):
        state = self.act("demoReceipt", which="mismatch")
        added = next(
            d for d in state["documents"] if "another reference" in d["name"]
        )
        self.assertIn(
            b"TVM-R0705",
            self.client.get("/api/files/" + added["id"], headers=self.headers).content,
        )
        july = next(t for t in state["transactions"] if t["reference"] == "TVM-G0705")
        self.assertEqual(
            [m["documentId"] for m in july["nearMisses"]], [added["id"]]
        )
        for which in ("august", ["july"]):
            response = self.client.post(
                "/api/action",
                headers=self.headers,
                json={"type": "demoReceipt", "which": which},
            )
            self.assertEqual(response.status_code, 422)

    def test_sample_files_upload_into_an_empty_workspace(self):
        self.ok(
            self.client.post(
                "/api/cases/create", headers=self.headers, json={"name": "Samples"}
            )
        )
        samples = Path(__file__).resolve().parent.parent / "samples"

        def add(name):
            doc = self.upload(name, (samples / name).read_bytes())
            self.assertEqual(doc["status"], "ready")
            return sorted(self.state()["transactions"], key=lambda t: t["date"])

        rows = add("fictional-statement.csv")
        self.assertEqual([t["category"] for t in rows], ["insurance"] * 3)
        rows = add("fictional-receipt-different-reference.txt")
        self.assertEqual([len(t["evidence"]) for t in rows], [0, 0, 0])
        self.assertEqual([len(t["nearMisses"]) for t in rows], [0, 0, 1])
        rows = add("fictional-receipt-matching.txt")
        self.assertEqual([len(t["evidence"]) for t in rows], [0, 0, 1])
        self.assertEqual(
            (rows[2]["status"], rows[2]["documentedCategory"]),
            ("documented", "insurance"),
        )
        section = self.ask("Appa account-la insurance payment irukka?")["sections"][0]
        self.assertEqual(section["topic"], "insurance")
        self.assertEqual(len(section["transactionIds"]), 3)

    def test_updated_answer_says_what_the_new_receipt_changed(self):
        self.ask("Which payment needs a receipt?")
        self.ask("Show R. Kumar payments")
        july = next(
            t for t in self.state()["transactions"] if t["reference"] == "TVM-G0705"
        )
        self.act("demoReceipt")
        # A later change to the case must not erase the note.
        self.act("demoReceipt", which="mismatch")
        asked, unrelated = self.state()["answers"]
        self.assertTrue(asked["updated"])
        self.assertEqual(asked["changeIds"], [july["id"]])
        for words in ("repair", "Malligai Jewellers", "5 Jul 2026"):
            self.assertIn(words, asked["changeNote"])
        self.assertNotIn("changeNote", unrelated)
        self.assertNotIn("_evidenceChanges", self.state())

    def test_payment_to_check_follows_the_needs_a_receipt_answer(self):
        def check():
            state = self.state()
            chosen = next(
                t
                for t in state["transactions"]
                if t["id"] == state["paymentToCheckId"]
            )
            cited = self.ask("Which payment needs a receipt?")["sections"][0]
            self.assertEqual(cited["transactionIds"], [chosen["id"]])
            return chosen["reference"]

        self.assertEqual(check(), "TVM-G0705")
        self.act("demoReceipt")
        self.assertEqual(check(), "TVM-U0517")

    def test_duplicate_submission_private_support_and_notes(self):
        ask = {
            "type": "ask",
            "requestId": "one-off",
            "question": "My father died in July. Show jewellers.",
        }

        def send(_):
            return self.ok(
                self.client.post("/api/action", headers=self.headers, json=ask)
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(send, range(5)))
        self.assertEqual(len({s["answers"][0]["id"] for s in replies}), 1)
        self.assertEqual(len(self.state()["answers"]), 1)
        conflict = self.client.post(
            "/api/action", headers=self.headers, json={**ask, "question": "Show debt"}
        )
        self.assertEqual(conflict.status_code, 409)
        for language, text in (
            ("en", "I want to hurt myself"),
            ("ta", "என்னை காயப்படுத்த"),
            ("hi", "खुद को नुकसान"),
        ):
            result = self.client.post(
                "/api/action",
                headers=self.headers,
                json={
                    **ask,
                    "requestId": str(uuid4()),
                    "question": text,
                    "language": language,
                },
            )
            self.assertEqual(result.status_code, 422)
            self.assertNotIn(text, json.dumps(self.state(), ensure_ascii=False))
        note = self.act(
            "saveNote",
            title="Call shop",
            text="Call 9876543210 about ₹2,000",
            status="open",
        )["notes"][0]
        self.assertNotIn("9876543210", note["text"])
        self.assertIn("₹2,000", note["text"])
        self.act(
            "saveNote",
            id=note["id"],
            title="Called shop",
            text="Awaiting receipt",
            status="contacted",
        )
        self.assertEqual(self.state()["notes"][0]["status"], "contacted")
        self.assertEqual(self.act("deleteNote", id=note["id"])["notes"], [])
        self.act("deleteAnswer", answerId=replies[0]["answers"][0]["id"])
        self.assertEqual(send(0)["answers"], [])
        self.assertEqual(
            self.client.post(
                "/api/voice", headers=self.headers, content=b""
            ).status_code,
            503,
        )

    def test_memory_compaction_keeps_latest_source_at_10_100_and_101(self):
        answers = []
        for count in range(1, 102):
            answers.append(
                {
                    "id": str(count),
                    "question": "Show gold",
                    "sections": [
                        {
                            "title": "Gold",
                            "text": str(count),
                            "transactionIds": [f"tx-{count}"],
                        }
                    ],
                }
            )
            if count not in (9, 10, 99, 100, 101):
                continue
            with self.subTest(count=count):
                memory = db.conversation(
                    self.demo["state"]["caseId"],
                    self.demo["state"]["userId"],
                    count,
                    answers,
                )
                self.assertEqual(
                    [len(memory[k]) for k in ("groups", "blocks", "recent")],
                    [count // 100, count % 100 // 10, count % 10],
                )
                latest = (memory["groups"] + memory["blocks"] + memory["recent"])[-1][
                    "topics"
                ][0]
                self.assertEqual(
                    (latest["finding"], latest["transactionIds"]),
                    (str(count), [f"tx-{count}"]),
                )

    def google_token_factory(self):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name(
            [x509.NameAttribute(NameOID.COMMON_NAME, "Fixture certificate")]
        )
        now = datetime.now(UTC)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(1)
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256())
        )
        self.enterContext(
            patch(
                "google.oauth2.id_token._fetch_certs",
                return_value={
                    "qa-cert": cert.public_bytes(serialization.Encoding.PEM).decode()
                },
            )
        )
        private = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        signer = RSASigner.from_string(private, key_id="qa-cert")

        def issue(subject, **overrides):
            timestamp = int(time.time())
            claims = {
                "sub": subject,
                "aud": "qa-client",
                "iss": "https://accounts.google.com",
                "iat": timestamp,
                "exp": timestamp + 300,
                **overrides,
            }
            return jwt.encode(signer, claims).decode()

        return issue

    def test_authenticated_photo_refresh_is_bound_to_existing_google_identity(self):
        issue = self.google_token_factory()
        owner = self.ok(
            self.client.post(
                "/api/session/google", json={"idToken": issue("owner", name="Owner")}
            )
        )
        owner_headers = authorization(owner)
        relative = self.ok(
            self.client.post("/api/session/google", json={"idToken": issue("relative")})
        )
        active = self.ok(
            self.client.post(
                "/api/cases/create",
                headers=owner_headers,
                json={"name": "Another workspace"},
            )
        )
        owner_photo = "https://lh3.googleusercontent.com/a/fictional-photo"

        def refresh(subject="owner", headers=owner_headers, **claims):
            return self.client.post(
                "/api/session/google/photo",
                headers=headers,
                json={
                    "idToken": issue(subject, **claims),
                    "picture": owner_photo,
                },
            )

        def session_links():
            with db.transaction() as connection:
                return [
                    tuple(row)
                    for row in connection.execute(
                        "SELECT digest,user_id,case_id FROM sessions ORDER BY digest"
                    ).fetchall()
                ]

        links = session_links()
        self.assertEqual(refresh(headers={}).status_code, 401)
        self.assertEqual(
            refresh(headers=self.headers, picture=owner_photo).status_code, 403
        )
        for subject in ("relative", "never-signed-in"):
            self.assertEqual(refresh(subject, picture=owner_photo).status_code, 403)
        self.assertEqual(
            refresh(aud="wrong-client", picture=owner_photo).status_code, 403
        )
        self.assertEqual(
            self.ok(refresh(picture="https://example.org/untrusted")),
            {"userPicture": None},
        )
        self.assertEqual(
            self.ok(refresh(name="Different", picture=owner_photo)),
            {"userPicture": owner_photo},
        )
        self.assertEqual(self.ok(refresh()), {"userPicture": owner_photo})
        state = self.state(owner_headers)
        self.assertEqual(
            (state["userName"], state["caseId"], state["userPicture"]),
            ("Owner", active["caseId"], owner_photo),
        )
        self.assertIsNone(self.state(authorization(relative))["userPicture"])
        self.assertIsNone(self.state(self.headers)["userPicture"])
        self.assertEqual(session_links(), links)
        with db.transaction() as connection:
            self.assertIsNone(
                connection.execute(
                    "SELECT 1 FROM identities WHERE subject='never-signed-in'"
                ).fetchone()
            )

    def test_signed_sessions_case_isolation_restart_worker_and_revocation(self):
        issue = self.google_token_factory()

        def signin(subject, **overrides):
            return self.client.post(
                "/api/session/google",
                json={
                    "idToken": issue(subject, **overrides),
                    "picture": "https://lh3.googleusercontent.com/a/unverified",
                },
            )

        for overrides in (
            {"aud": "another-client"},
            {"iss": "other"},
            {"exp": int(time.time()) - 300},
        ):
            self.assertEqual(signin("owner", **overrides).status_code, 401)
        with ThreadPoolExecutor(max_workers=3) as pool:
            concurrent = [self.ok(r) for r in pool.map(signin, ["owner"] * 3)]
        owner = concurrent[0]
        self.assertEqual(
            len({(s["state"]["userId"], s["state"]["caseId"]) for s in concurrent}), 1
        )
        UUID(owner["state"]["userId"])
        self.assertIsNone(owner["state"]["userPicture"])
        self.assertIsNone(self.demo["state"]["userPicture"])
        for untrusted in (
            "http://lh3.googleusercontent.com/a/fixture",
            "https://lh3.googleusercontent.com.example.org/a/fixture",
            "https://lh3.googleusercontent.com@elsewhere.example/a/fixture",
            "https://lh3.googleusercontent.com:8521/a/fixture",
            ["https://lh3.googleusercontent.com/a/fixture"],
        ):
            self.assertIsNone(
                self.ok(signin("owner", picture=untrusted))["state"]["userPicture"]
            )
        owner_picture = "https://lh3.googleusercontent.com/a/fictional-owner=s96-c"
        owner = self.ok(signin("owner", picture=owner_picture))
        self.assertEqual(owner["state"]["userPicture"], owner_picture)
        self.assertEqual(
            self.ok(signin("owner"))["state"]["userPicture"], owner_picture
        )
        self.headers = authorization(owner)
        self.assertEqual(self.state()["documents"], [])
        family_picture = "https://lh4.googleusercontent.com/a/fictional-relative"
        relative = self.ok(signin("relative", picture=family_picture))
        member = authorization(relative)
        self.assertNotEqual(owner["state"]["userId"], relative["state"]["userId"])
        csv = b"Date,Name,Debit,Credit,Reference\n2026-07-14,Test contractor,14.44,,QA-14072026\n"
        doc_id = self.upload("test.csv", csv, process=False)["id"]
        self.ask("Show debt")
        file_url = "/api/files/" + doc_id
        self.assertEqual(self.client.get(file_url, headers=member).status_code, 404)
        token = self.ok(self.client.post("/api/cases/invite", headers=self.headers))[
            "inviteToken"
        ]
        self.ok(
            self.client.post(
                "/api/cases/join", headers=member, json={"inviteToken": token}
            )
        )
        self.assertEqual(self.state(member)["answers"], [])
        self.assertEqual(self.state(member)["userPicture"], family_picture)
        self.assertEqual(self.state()["userPicture"], owner_picture)
        self.assertEqual(self.client.get(file_url, headers=member).content, csv)
        # Start a new app lifespan against the same temporary database with its normal worker.
        self.lifespan.close()
        with patch.dict(os.environ, {"TAVOMI_INLINE_WORKER": "1"}):
            self.client = self.lifespan.enter_context(TestClient(app))
            restarted = self.client
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                snapshot = self.ok(restarted.get("/api/state", headers=self.headers))
                if snapshot["documents"][0]["status"] != "processing":
                    break
                time.sleep(0.05)
            self.assertEqual(snapshot["documents"][0]["status"], "ready")
            self.assertEqual(snapshot["transactions"][0]["amountPaise"], 1444)
            self.assertEqual(snapshot["caseId"], owner["state"]["caseId"])
            self.assertEqual(snapshot["userPicture"], owner_picture)
            self.assertEqual(len(snapshot["answers"]), 1)
        self.ok(
            self.client.delete(
                "/api/cases/members/" + relative["state"]["userId"],
                headers=self.headers,
            )
        )
        self.assertEqual(self.client.get(file_url, headers=member).status_code, 401)
        self.ok(self.client.post("/api/session/logout", headers=self.headers))
        self.assertEqual(
            self.client.get(file_url, headers=self.headers).status_code, 401
        )
        replacement = "https://lh3.googleusercontent.com/a/updated-photo"
        again = self.ok(signin("owner", picture=replacement))
        self.assertEqual(again["state"]["userPicture"], replacement)
        self.assertEqual(again["state"]["userId"], owner["state"]["userId"])
        self.assertEqual(
            self.client.get(file_url, headers=authorization(again)).content, csv
        )
