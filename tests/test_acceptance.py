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
from threading import Event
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
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
from PIL import Image, ImageDraw

from server import db, worker
from server.app import app, login
from server.evidence_agent import FIELDS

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


def agent_step(action, **fields):
    return json.dumps(
        {
            "action": action,
            "ids": [],
            "offset": 0,
            **dict.fromkeys(FIELDS, ""),
            **fields,
        }
    )


def receipt_photo(text):
    image = Image.new("RGB", (1100, 440), "white")
    ImageDraw.Draw(image).multiline_text(
        (40, 35), text, fill="black", font_size=32, spacing=12
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def mixed_scan():
    raster = BytesIO()
    Image.open(
        BytesIO(
            receipt_photo(
                "FICTIONAL SCANNED TABLE\nDate  Merchant  Debit\n2026-07-05  Nila Loom Jewels  2000"
            )
        )
    ).save(raster, format="PDF")
    writer = PdfWriter()
    page = writer.add_page(PdfReader(raster).pages[0])
    page.merge_translated_page(PdfReader(BytesIO(pdf_receipt())).pages[0], 0, -350)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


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

    def create_workspace(self, name="Fictional records"):
        return self.ok(self.client.post(
            "/api/cases/create", headers=self.headers, json={"name": name}
        ))

    def open_test_workspace(self, subject):
        self.headers = authorization(login(subject))
        return self.create_workspace()

    def test_agent_reads_unknown_document_and_reopens_the_citation(self):
        self.open_test_workspace("agent-fictional-owner")
        doc = self.upload(
            "Paper Kestrel holding notice.txt",
            b"FICTIONAL HOLDING NOTICE\n\nAmber Kite Units: 12\nReport date: 2026-06-30\n",
        )
        self.assertEqual(doc["searchCoverage"], "ready")
        steps = [
            agent_step("search", query="Amber Kite"),
            agent_step("read", ids=["e2"]),
            agent_step("answer", ids=["f1"]),
        ]
        with (
            patch.dict(
                os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}
            ),
            patch(
                "server.evidence_agent.request_topic_text", side_effect=steps
            ) as provider,
        ):
            result = self.ask("How many Amber Kite units did the notice show?")
            self.assertEqual(result["answerMode"], "agent")
            self.assertEqual(provider.call_count, 3)

            self.assertIn("Amber Kite Units: 12", result["summary"])
            reference = result["sections"][0]["citations"][0]
            self.assertEqual(reference["documentId"], doc["id"])
            preview = self.client.post(
                f"/api/files/{doc['id']}/preview",
                headers=self.headers,
                json={"locator": reference["locator"]},
            )
            self.ok(preview)
            visitor = authorization(login("unrelated-fictional-owner"))
            self.assertEqual(
                self.client.get(f"/api/files/{doc['id']}", headers=visitor).status_code,
                404,
            )
            # Without a key the app answers by itself and calls no one.
            with patch.dict(os.environ, {"AI_PROVIDER": "local"}):
                self.assertEqual(self.ask("Show holdings")["answerMode"], "local")
            self.assertEqual(provider.call_count, 3)

    def test_a_failed_model_answer_is_reported_and_can_be_sent_again(self):
        request = {"type": "ask", "question": "Who is R. Kumar?", "requestId": "again"}
        send = lambda: self.client.post("/api/action", headers=self.headers, json=request)
        with patch.dict(
            os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}
        ):
            with patch(
                "server.evidence_agent.request_topic_text", side_effect=OSError("down")
            ) as provider:
                failed = send()
            # Tried twice, then said so. The app's own rules never stand in.
            self.assertEqual((failed.status_code, provider.call_count), (503, 2))
            self.assertEqual(self.state()["answers"], [])
            with patch(
                "server.evidence_agent.request_topic_text",
                return_value=agent_step("answer", ids=["p1"]),
            ):
                answer = self.ok(send())["answers"][-1]
            self.assertEqual(answer["answerMode"], "agent")

    def test_no_matches_reports_which_statement_was_checked_and_the_unreadable_page(self):
        self.open_test_workspace("coverage-fictional-owner")
        statement = self.upload(
            "ledger.csv", b"Date,Description,Debit,Reference\n2026-06-01,Nila Loom,100,QA-LEDGER\n"
        )
        with patch("server.worker.recognize", return_value=""):
            scan = self.upload("partial.pdf", mixed_scan())
        self.assertEqual(scan["unreadableLocations"], ["Page 1"])
        expected = [{"documentId": scan["id"], "status": "partial", "locations": ["Page 1"]}]

        local = self.ask("Show debt repayments")
        self.assertEqual(local["coverage"]["checkedDocumentIds"], [statement["id"]])
        self.assertEqual(local["coverage"]["incomplete"], expected)

        with (
            patch.dict(os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}),
            patch("server.evidence_agent.request_topic_text", side_effect=[
                agent_step("total", query="Mortgage"), agent_step("answer", ids=["f1"]),
            ]),
        ):
            agent = self.ask("Show mortgage repayments", language="hi")
        self.assertEqual(agent["coverage"]["checkedDocumentIds"], [statement["id"]])
        self.assertEqual(agent["coverage"]["incomplete"], expected)
        self.assertEqual(self.state()["answers"][-1]["coverage"], agent["coverage"])
        spoken = self.ok(self.client.post(
            "/api/speech", headers=self.headers,
            json={"answerId": agent["id"], "textOnly": True},
        ))
        self.assertIn("कुछ रिकॉर्ड उपलब्ध नहीं थे", " ".join(spoken["parts"]))

    def test_evidence_changed_during_answer_releases_the_retry(self):
        payload = {"type": "ask", "question": "Who is R. Kumar?", "requestId": "changed"}
        def send():
            return self.client.post("/api/action", headers=self.headers, json=payload)

        def change_evidence(*_args, **_kwargs):
            self.upload("new.txt", b"Fictional evidence about an open payment.")
            return agent_step("answer", ids=["p1"])

        with patch.dict(os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}):
            with patch("server.evidence_agent.request_topic_text", side_effect=change_evidence):
                response = send()
            self.assertEqual(response.status_code, 409)
            self.assertIn("Your records changed", response.json()["detail"])
            with patch("server.evidence_agent.request_topic_text", return_value=agent_step("answer", ids=["p1"])):
                self.assertEqual(len(self.ok(send())["answers"]), 1)

    def test_selected_agent_checks_only_the_selected_rows_until_scope_widens(self):
        rows = self.state()["transactions"]
        payment = next(row for row in rows if row["date"] == "2026-07-05")
        dividend = next(row for row in rows if "DEMO INDUSTRIES" in row["name"])
        chat_id = "selection-test"

        def model(_config, _instructions, raw, _schema, **_kwargs):
            state = json.loads(raw)
            history = state["history"]
            if state["scope"] == "workspace":
                return agent_step("answer", ids=["f1"]) if history else agent_step("total", query="DEMO INDUSTRIES")
            if not history:
                self.assertEqual(len(state["documents"]), 1)
                self.assertEqual(len(state["focus"]), 1)
                return agent_step("search", query="DEMO INDUSTRIES")
            if len(history) == 1:
                self.assertEqual(history[-1]["result"]["payments"], [])
                self.assertEqual(history[-1]["result"]["passages"], [])
                return agent_step("read", ids=[state["documents"][0]["id"]])
            if len(history) == 2:
                findings = history[-1]["result"]
                self.assertEqual(len(findings), 1)
                self.assertIn("Selected entries", findings[0]["text"])
                self.assertNotIn("DEMO INDUSTRIES", findings[0]["text"])
                return agent_step("total")
            return agent_step("answer", ids=["f2"])

        with (
            patch.dict(os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}),
            patch("server.evidence_agent.request_topic_text", side_effect=model),
        ):
            for question in ("How much did I pay?", "What about the dividend?"):
                answer = self.ask(question, selectedIds=[payment["id"]], chatId=chat_id)
                self.assertEqual(answer["scope"], "selection")
                self.assertEqual(answer["sections"][0]["transactionIds"], [payment["id"]])
                self.assertEqual(answer["sections"][0]["debitPaise"], 200000)
                self.assertEqual(answer["sections"][0]["creditPaise"], 0)
            wide = self.ask("What dividends are in the workspace?", selectedIds=[], chatId=chat_id)
            self.assertEqual(wide["scope"], "workspace")
            self.assertEqual(wide["chatId"], chat_id)
            self.assertEqual(wide["sections"][0]["transactionIds"], [dividend["id"]])
            self.assertEqual(wide["sections"][0]["creditPaise"], 86000)

    def test_model_answers_from_prepared_findings_and_they_follow_new_evidence(self):
        with (
            patch.dict(
                os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}
            ),
            patch(
                "server.evidence_agent.request_topic_text",
                return_value=agent_step("answer", ids=["p1"], narration=["findings"]),
            ) as provider,
        ):
            answer = self.ask("Which payment needs a receipt?")
            self.assertEqual((answer["answerMode"], provider.call_count), ("agent", 1))
            self.assertIn("5 Jul 2026", answer["summary"])
            self.assertTrue(answer["sections"][0]["offerSampleReceipt"])
            self.assertEqual(answer["steps"][0], "Checking your records")
            self.assertIn("11 documents and 14 payments", answer["steps"][1])
            self.assertNotIn("_narration", answer)
            updated = self.act("demoReceipt")["answers"][-1]
            speech_reply = self.ok(self.client.post(
                "/api/speech", headers=self.headers,
                json={"answerId": answer["id"], "textOnly": True},
            ))
            self.assertEqual(provider.call_count, 1)
        self.assertTrue(updated["updated"])
        self.assertIn("repair", updated["changeNote"])
        self.assertIn("R. Kumar", updated["summary"])
        self.assertIn("repair", " ".join(speech_reply["parts"]))
        self.assertIn("R. Kumar", " ".join(speech_reply["parts"]))

    def test_a_checked_answer_drops_its_blocks_when_new_evidence_changes_it(self):
        blocks = [{"type": "text", "text": "One payment of {p1.total} still needs a receipt", "fact": "p1", "chart": ""}]
        with (
            patch.dict(os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}),
            patch("server.evidence_agent.request_topic_text",
                  return_value=agent_step("answer", ids=["p1"], blocks=blocks, followUps=["Who was paid most?"])),
        ):
            answer = self.ask("Which payment needs a receipt?")
            self.assertEqual(answer["blocks"][0]["text"], "One payment of ₹2,000 still needs a receipt")
            self.assertEqual(answer["followUps"], ["Who was paid most?"])
            updated = self.act("demoReceipt")["answers"][-1]
        self.assertTrue(updated["updated"])
        self.assertNotIn("blocks", updated)
        self.assertNotIn("followUps", updated)

    def test_hindi_model_narration_is_private_and_uses_verified_amounts(self):
        with (
            patch.dict(os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key", "SPEECH_PROVIDER": "device"}),
            patch("server.evidence_agent.request_topic_text") as provider,
        ):
            for opening in ("findings", "कोई भुगतान नहीं हुआ।"):
                with self.subTest(opening=opening):
                    provider.return_value = agent_step("answer", ids=["p1"], narration=[opening])
                    answer = self.ask("What does the statement contain?", "hi")
                    self.assertIn("₹43,980", answer["summary"])
                    self.assertNotIn("_narration", answer)
                    self.assertNotIn("_spoken", answer["sections"][0])
                    result = self.ok(self.client.post(
                        "/api/speech", headers=self.headers,
                        json={"answerId": answer["id"], "textOnly": True},
                    ))
                    self.assertNotIn("audio", result)
                    words = " ".join(result["parts"])
                    self.assertIn("इस स्टेटमेंट में चौदह प्रविष्टियाँ हैं।", words)
                    self.assertIn("पाँच मई दो हज़ार छब्बीस", words)
                    self.assertIn("तैंतालीस हज़ार नौ सौ अस्सी रुपये", words)
                    self.assertIn("दो हज़ार एक सौ दस रुपये", words)
                    self.assertIn("Moonfern Life Cover", words)
                    self.assertNotIn("₹43,980", words)
                    self.assertNotIn("कोई भुगतान नहीं हुआ।", words)
                    self.assertEqual("आपके रिकॉर्ड में यह जानकारी मिली है।" in words, opening == "findings")
            self.assertEqual(provider.call_count, 2)

    def test_agent_can_read_the_open_document_without_a_second_search(self):
        self.open_test_workspace("direct-document-fictional-owner")
        doc = self.upload(
            "Paper Kestrel notice.txt", b"FICTIONAL NOTICE\nAmber Kite Units: 12\n"
        )
        steps = [agent_step("read", ids=["e1"]), agent_step("answer", ids=["f1"])]
        with (
            patch.dict(
                os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}
            ),
            patch(
                "server.evidence_agent.request_topic_text", side_effect=steps
            ) as provider,
        ):
            answer = self.ask(
                "इस नोटिस में कितनी यूनिट हैं?", "hi", focus={"documentId": doc["id"]}
            )
            self.assertEqual(
                answer["sections"][0]["citations"][0]["documentId"], doc["id"]
            )
            self.assertEqual(answer["answerMode"], "agent")
            self.assertIn("Amber Kite Units: 12", answer["summary"])
            self.assertEqual(provider.call_count, 2)

    def test_question_progress_is_live_and_private_to_its_author(self):
        self.open_test_workspace("progress-owner")
        member = authorization(login("progress-relative"))
        outsider = authorization(login("progress-other-workspace"))
        invite = self.ok(self.client.post("/api/cases/invite", headers=self.headers))
        self.ok(
            self.client.post(
                "/api/cases/join",
                headers=member,
                json={"inviteToken": invite["inviteToken"]},
            )
        )
        held, resume = Event(), Event()

        def model_reply(*args, **kwargs):
            if not json.loads(args[2])["history"]:
                return agent_step(
                    "search", query="Private fixture query", category="insurance"
                )
            held.set()
            self.assertTrue(resume.wait(8))
            return agent_step("clarify", query="payment")

        request_body = {
            "type": "ask",
            "question": "Check the insurer payments",
            "requestId": "live-progress-fixture",
        }
        progress_url = "/api/questions/live-progress-fixture/progress"
        with (
            patch.dict(
                os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}
            ),
            patch("server.evidence_agent.request_topic_text", side_effect=model_reply),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            pending = pool.submit(
                self.client.post, "/api/action", headers=self.headers, json=request_body
            )
            try:
                self.assertTrue(held.wait(8))
                update = self.ok(self.client.get(progress_url, headers=self.headers))
                self.assertEqual(update["steps"][0], "Checking your records")
                self.assertIn("Found 0 payments", update["activity"])
                self.assertIn(
                    "Searching your payments and documents for “Private fixture query”",
                    update["steps"],
                )
                for other in (member, outsider):
                    self.assertEqual(
                        self.client.get(progress_url, headers=other).status_code, 404
                    )
                self.assertEqual(self.client.get(progress_url).status_code, 401)
            finally:
                resume.set()
            self.ok(pending.result(timeout=8))
            self.assertEqual(
                self.ok(self.client.get(progress_url, headers=self.headers)),
                {"activity": None, "steps": []},
            )

    def test_agent_keeps_wrong_reference_unconfirmed_and_replays_with_new_evidence(
        self,
    ):
        self.open_test_workspace("jeweller-fictional-owner")
        self.upload(
            "Nila Loom bank.csv",
            b"Date,Name,Debit,Reference\n2026-07-05,Nila Loom Jewels,2000,NILA-JUL-26\n",
        )
        self.upload(
            "different-reference.txt",
            b"Nila Loom Jewels\nGold scheme instalment\nReference: NILA-ALT-26\nAmount: INR 2000\n",
        )
        payment = self.state()["transactions"][0]
        self.assertEqual(payment["status"], "possible")
        request = {
            "type": "ask",
            "question": "Does that receipt match?",
            "language": "en",
            "focus": {"transactionId": payment["id"]},
            "requestId": "jeweller-review",
        }
        steps = [agent_step("compare", ids=["e3"]), agent_step("answer", ids=["f1"])]
        with (
            patch.dict(
                os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key"}
            ),
            patch(
                "server.evidence_agent.request_topic_text", side_effect=steps
            ) as provider,
        ):
            original = self.ok(
                self.client.post("/api/action", headers=self.headers, json=request)
            )
            answer_id = original["answerId"]
            self.assertEqual(original["answers"][-1]["answerMode"], "agent")
            self.assertIn("references differ", original["answers"][-1]["summary"])
            self.assertEqual(
                self.ok(
                    self.client.post("/api/action", headers=self.headers, json=request)
                )["answerId"],
                answer_id,
            )
            self.act("rate", answerId=answer_id, rating=1)
            self.upload(
                "july-repair.txt",
                b"Nila Loom Jewels\nChain clasp repair\nReference: NILA-JUL-26\nAmount: INR 2000\n",
            )
            updated = self.state()["answers"][-1]
            self.assertEqual(updated["id"], answer_id)
            self.assertIn("Repair", updated["summary"])
            self.assertTrue(updated["updated"])
            self.assertEqual(updated["rating"], 1)
            self.assertEqual(provider.call_count, 2)

    def test_hosted_vision_follows_the_setting_the_workspace_switch_and_the_identity_check(self):
        text = "Fictional receipt\nChain clasp repair\nReference: NILA-JUL-26\nAmount: INR 2000"
        with (
            patch.dict(
                os.environ, {"AI_PROVIDER": "gloo", "GLOO_API_KEY": "synthetic-key", "TAVOMI_HOSTED_VISION": "0"}
            ),
            patch("server.worker.read_hosted_image", return_value=text) as remote,
            patch("server.worker.recognize", return_value="Local extraction") as local,
        ):
            self.upload("guest-local.png", receipt_photo("Flag off"))
            remote.assert_not_called()
            with patch.dict(os.environ, {"TAVOMI_HOSTED_VISION": "1"}):
                eligible = self.upload("guest-fictional.png", receipt_photo("Eligible"))
                self.assertEqual(eligible["searchCoverage"], "ready")
                remote.assert_called_once()
                local.return_value = "PAN Card\nQAXTR1234Z"
                identity = self.upload("guest-identity.png", receipt_photo("Identity"))
                self.assertEqual(identity["searchCoverage"], "private")
                local.return_value = ""
                self.upload("guest-unreadable.png", receipt_photo("Unreadable"))
                local.return_value = "Local extraction"
                self.open_test_workspace("image-fictional-owner")
                self.upload("private-read-by-ai.png", receipt_photo("Private workspace"))
                self.assertEqual(remote.call_count, 2)  # a private workspace reads with the AI by default
                local.return_value = "PAN Card\nQAXTR1234Z"
                self.upload("private-identity.png", receipt_photo("Private identity"))
                self.assertEqual(remote.call_count, 2)  # an identity document is never sent
                local.return_value = "Local extraction"
                self.act("aiReading", enabled=False)
                self.upload("private-switched-off.png", receipt_photo("Switched off"))
                self.assertEqual(remote.call_count, 2)  # the owner switch stops it
            self.assertEqual(local.call_count, 7)

    def test_equal_amount_and_reference_do_not_override_holder_mismatch(self):
        self.open_test_workspace("two-holder-fictional-owner")
        self.upload(
            "holders.csv",
            (
                b"Date,Name,Debit,Reference,Holder\n"
                b"2026-06-05,Paper Kite Life,12000,PAPER-KITE-26,Sample Holder A\n"
                b"2026-06-05,Paper Kite Life,12000,PAPER-KITE-26,Sample Holder B\n"
            ),
        )
        self.upload(
            "premium.txt",
            b"Insurance premium\nReference: PAPER-KITE-26\nAmount: INR 12000\nPolicyholder: Sample Holder B\n",
        )
        rows = self.state()["transactions"]
        self.assertEqual(
            [(row["holder"], row["status"]) for row in rows],
            [("Sample Holder A", "possible"), ("Sample Holder B", "documented")],
        )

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

    def test_follow_ups_stay_inside_their_chat(self):
        def say(question, chat):
            return self.ask(question, chatId=chat)

        first = say("Show gold scheme payments", "chat-gold")
        other = say("Who received these monthly payments?", "chat-monthly")
        follow = say("Which documents should I take?", "chat-gold")
        self.assertEqual(
            [first["chatId"], other["chatId"], follow["chatId"]],
            ["chat-gold", "chat-monthly", "chat-gold"],
        )
        # The follow-up is about the gold scheme, not the question asked in between.
        self.assertEqual(follow["sections"][0]["topic"], "gold")
        alone = self.ask("Show repairs")
        self.assertEqual(alone["chatId"], alone["id"])

    def test_duplicate_submission_private_support_and_notes(self):
        ask = {
            "type": "ask",
            "requestId": "one-off",
            "question": "My father died in July. Show jewellers.",
        }

        def send(_):
            return self.client.post("/api/action", headers=self.headers, json=ask)

        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(send, range(5)))
        # A duplicate that arrives while the first is being answered is told to retry.
        self.assertLessEqual({r.status_code for r in responses}, {200, 409})
        replies = [r.json() for r in responses if r.status_code == 200]
        replies.append(self.ok(send(0)))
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
        self.assertEqual(self.ok(send(0))["answers"], [])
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
        self.assertIsNone(owner["state"]["caseId"])
        self.assertEqual(self.ok(self.client.get("/api/cases", headers=authorization(owner))), [])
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
        self.assertEqual(self.client.post(
            "/api/action", headers=self.headers, json={"type": "createFolder", "name": "Should wait"}
        ).status_code, 409)
        workspace = self.create_workspace()
        self.assertEqual(self.state()["documents"], [])
        family_picture = "https://lh4.googleusercontent.com/a/fictional-relative"
        relative = self.ok(signin("relative", picture=family_picture))
        self.assertIsNone(relative["state"]["caseId"])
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
            self.assertEqual(snapshot["caseId"], workspace["caseId"])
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
