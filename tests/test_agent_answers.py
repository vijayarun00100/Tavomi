"""What people see when they ask about files, totals and references."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import db, ingest
from server.evidence import matching_units, packaged_units
from server.evidence_agent import Investigation, comparison, payment_total
from server.finance import add_demo_receipt, build_answer, seed_case
from server.fixtures import BANK, ident


def tool(**values):
    empty = dict.fromkeys(("query", "document", "category", "direction", "start", "end", "holder"), "")
    return {"action": "total", "ids": [], "offset": 0, **empty, **values}


def row(case, reference):
    return next(t for t in case["transactions"] if t["reference"] == reference)


class LocalAnswerTest(unittest.TestCase):
    def ask(self, question, case=None, language="en"):
        answer = build_answer(case or seed_case(), question, language, use_model=False)
        return answer["sections"]

    def test_document_questions_describe_the_files(self):
        sections = self.ask("what does the document contain?")
        self.assertEqual(len(sections), 6)
        statement = sections[0]
        for expected in ("14 entries", "5 May 2026", "12 Jul 2026", "Paid ₹43,980", "Received ₹2,110", "R. Kumar"):
            self.assertIn(expected, statement["text"])
        self.assertEqual(statement["citations"][0]["documentId"], BANK)
        receipt = self.ask("What does the May receipt say?")
        self.assertEqual(len(receipt), 1)
        self.assertIn("TVM-G0505", receipt[0]["text"])
        self.assertIn("Gold scheme", receipt[0]["text"])
        for language in ("ta", "hi"):
            question = {"ta": "இந்த ஆவணத்தில் என்ன இருக்கிறது?", "hi": "इस दस्तावेज़ में क्या है?"}[language]
            self.assertTrue(self.ask(question, language=language))

    def test_asking_what_a_file_is_describes_it(self):
        for question in ("what document is it?", "What is this file?", "what kind of document is this"):
            sections = self.ask(question)
            self.assertIn("Statement with 14 entries", sections[0]["text"], question)
        guide = self.ask("Which documents should I take to the SBI bank?")
        self.assertEqual([s["topic"] for s in guide], ["guide"])

    def test_reading_a_statement_gives_its_summary_before_its_rows(self):
        case = seed_case()
        units = list(packaged_units([BANK]))

        def find(query, document_id, offset):
            return matching_units(units, query, document_id)[offset : offset + 12], False

        investigation = Investigation(case, "en", find)
        first = investigation.read([investigation.handle("document", BANK)], "")[0]
        self.assertIn("Statement with 14 entries", first["text"])

    def test_largest_check_and_reference_questions(self):
        largest = self.ask("What was the biggest payment?")[0]
        self.assertIn("₹12,000: 22 Jun 2026 · Sunpetal Life Assurance", largest["text"])
        check = self.ask("Which payments should I be worried about?")[0]
        self.assertEqual(check["transactionIds"], [row(seed_case(), "TVM-G0705")["id"]])
        cited = self.ask("What is TVM-U0517?")
        self.assertEqual(cited[0]["transactionIds"], [row(seed_case(), "TVM-U0517")["id"]])


class AgentFindingTest(unittest.TestCase):
    def test_totals_name_what_was_added_and_how_certain_it_is(self):
        case = seed_case()
        rows = case["transactions"]
        may = tool(query="Malligai", start="2026-05-01", end="2026-05-31")
        june = tool(query="Malligai", start="2026-06-01", end="2026-06-30")
        first = payment_total([rows[0]], may, "en")
        second = payment_total([rows[2]], june, "en")
        self.assertNotEqual(first["title"], second["title"])
        self.assertIn("1 May 2026 – 31 May 2026", first["title"])
        self.assertEqual(first["text"], "1 entry. Paid ₹2,000. Every entry has a supporting record.")
        dividend = payment_total([row(case, "TVM-D0712")], tool(), "en")["text"]
        self.assertIn("unconfirmed", dividend)
        self.assertNotIn("Paid", dividend)
        self.assertIn("1 of 3", payment_total([rows[0], rows[1], rows[3]], tool(), "en")["text"])
        nothing = Investigation(case, "en", lambda *a: ([], False)).execute(tool(category="debt", start="2027-01-01"))
        self.assertIn("No matching entries", nothing["text"])

    def test_payment_evidence_links_its_receipt_and_offers_the_missing_one(self):
        case = seed_case()
        open_row = comparison(row(case, "TVM-G0705"), case["documents"], "en")
        self.assertTrue(open_row["offerSampleReceipt"])
        self.assertIn("TVM-G0705", open_row["text"])
        add_demo_receipt(case)
        matched = comparison(row(case, "TVM-G0705"), case["documents"], "en")
        self.assertEqual([c["documentId"] for c in matched["citations"]], [ident("July repair receipt")])
        self.assertNotIn("offerSampleReceipt", matched)

    def test_sample_files_are_searchable_without_an_upload(self):
        units = list(packaged_units([BANK, ident("May scheme receipt")]))
        found = matching_units(units, "Purpose", ident("May scheme receipt"))
        self.assertTrue(any("Gold scheme instalment" in unit["text"] for unit in found))
        self.assertTrue(matching_units(units, "Kumar"))
        self.assertEqual(matching_units(units, ""), [])


class MixedPageTest(unittest.TestCase):
    PAGE = "Date,Description,Debit,Credit,Reference\n2026-06-10,Fictional Insurer,12000,,AAA-111111\n"

    def extract(self, region_text, image_text, page_text):
        class Region:
            def extract_text(self):
                return region_text

        class Page:
            width = height = 100
            images = [{"x0": 0, "top": 0, "x1": 100, "bottom": 100}]

            def extract_text(self):
                return page_text

            def extract_tables(self):
                return []

            def crop(self, box):
                return Region()

        class Pdf:
            pages = [Page()]

            def __enter__(self):
                return self

            def __exit__(self, *error):
                pass

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "s.pdf"
            path.write_bytes(b"x")
            with (
                patch.object(db, "FILES", Path(folder).resolve() / "files"),
                patch("pdfplumber.open", return_value=Pdf()),
                patch.object(ingest, "read_pdf_image", return_value=image_text),
            ):
                db._pan_key.cache_clear()
                return ingest.read_upload(path, "s.pdf", "doc")[1]

    def test_a_picture_over_a_text_layer_is_not_counted_again(self):
        self.assertEqual(len(self.extract(self.PAGE, self.PAGE, self.PAGE)), 1)

    def test_a_scanned_table_under_a_text_header_is_still_read(self):
        self.assertEqual(len(self.extract("", self.PAGE, "Fictional Bank statement header")), 1)
