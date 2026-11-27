import base64
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from server import db
from server.app import app
from server.preview import read_preview


class DocumentPreviewTest(unittest.TestCase):
    def setUp(self):
        self.directory = Path(
            self.enterContext(tempfile.TemporaryDirectory())
        ).resolve()
        self.enterContext(
            patch.multiple(
                db,
                FILES=self.directory / "uploads",
                SQLITE=self.directory / "test.db",
                DSN=None,
                REDIS_URL=None,
            )
        )
        self.enterContext(patch.dict(os.environ, {"TAVOMI_INLINE_WORKER": "0"}))
        self.client = self.enterContext(TestClient(app))
        session = self.client.post("/api/session/demo").json()
        self.headers = {"Authorization": "Bearer " + session["token"]}
        self.docs = session["state"]["documents"]

    def upload(self, name, contents):
        response = self.client.post(
            "/api/upload",
            headers=self.headers,
            data={"fictional": "true"},
            files={"file": (name, contents)},
        )
        self.assertEqual(response.status_code, 200, response.text[:250])
        return next(d["id"] for d in response.json()["documents"] if d["name"] == name)

    def get(self, file_id, **params):
        url = "/api/files/" + file_id + "/preview"
        locator = params.pop("locator", None)
        if locator:
            response = self.client.post(url, params=params, json={"locator": locator}, headers=self.headers)
        else:
            response = self.client.get(url, params=params, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text[:250])
        self.assertIn("no-store", response.headers["cache-control"])
        return response.json()

    def test_fixture_originals_include_the_exact_cited_row_and_line(self):
        statement, receipt, *_ = self.docs
        rows = self.get(statement["id"], locator="Sheet 1 · row 2")
        self.assertEqual(rows["kind"], "table")
        self.assertEqual(rows["focus"], 2)
        self.assertEqual(
            rows["rows"][0]["cells"][:4], ["Date", "Name", "Debit", "Credit"]
        )
        self.assertEqual(rows["rows"][1]["number"], 2)
        text = self.get(receipt["id"], locator="Line 6")
        self.assertEqual(text["focus"], 6)
        self.assertIn("Purpose", text["rows"][5]["cells"][0])

    def test_private_upload_membership_and_missing_original(self):
        file_id = self.upload("Fictional.txt", b"Private fictional fixture\n")
        url = "/api/files/" + file_id + "/preview"
        self.assertEqual(self.client.get(url).status_code, 401)
        stranger = self.client.post("/api/session/demo").json()["token"]
        response = self.client.get(url, headers={"Authorization": "Bearer " + stranger})
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("Private fictional fixture", response.text)
        self.assertEqual(
            self.get(file_id)["rows"][0]["cells"], ["Private fictional fixture"]
        )
        next((self.directory / "uploads").rglob("original.txt")).unlink()
        self.assertEqual(self.client.get(url, headers=self.headers).status_code, 404)

    def test_csv_excel_and_word_tables_page_without_losing_the_citation(self):
        csv_id = self.upload(
            "book.csv", ("Date;Name\n" + "2026-01-01;Fictional\n" * 25).encode("utf-16")
        )
        result = self.get(csv_id, locator="Sheet 1 · row 24")
        self.assertEqual(result["page"], 2)
        self.assertIn(
            {"number": 24, "cells": ["2026-01-01", "Fictional"]}, result["rows"]
        )
        self.assertFalse(result["hasNext"])
        self.assertTrue(self.get(csv_id)["hasNext"])
        book = Workbook()
        book.create_sheet("Second").append(["A1", "பதிவு"])
        result_file = io.BytesIO()
        book.save(result_file)
        file_id = self.upload("Fictional.xlsx", result_file.getvalue())
        sheet = self.get(file_id, locator="Second · row 1")
        self.assertEqual(
            (sheet["sheet"], sheet["rows"][0]["cells"]), (2, ["A1", "பதிவு"])
        )
        doc = Document()
        doc.add_paragraph("Document introduction")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Fictional receipt"
        result_file = io.BytesIO()
        doc.save(result_file)
        file_id = self.upload("Fictional.docx", result_file.getvalue())
        self.assertEqual(
            self.get(file_id)["rows"][0]["cells"][0], "Document introduction"
        )
        self.assertEqual(
            self.get(file_id, locator="Table 1 · row 1")["rows"][0]["cells"],
            ["Fictional receipt"],
        )

    def test_pdf_has_actual_page_pixels_and_correct_selectable_text(self):
        writer = PdfWriter()
        for text in ["First page", "Second page"]:
            page = writer.add_blank_page(300, 200)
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
            stream.set_data(f"BT /F1 15 Tf 10 110 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
        contents = io.BytesIO()
        writer.write(contents)
        file_id = self.upload("Pages.pdf", contents.getvalue())
        result = self.get(file_id, locator="Page 2, table 1 · row 3")
        self.assertEqual((result["page"], result["pageCount"]), (2, 2))
        self.assertEqual(result["text"], "Second page")
        self.assertFalse(result["ocr"])
        img = Image.open(io.BytesIO(base64.b64decode(result["image"])))
        self.assertEqual(img.size, (result["width"], result["height"]))
        self.assertLess(img.getextrema()[0][0], 100)

    def test_scan_keeps_frame_while_ocr_is_unavailable(self):
        file = self.directory / "Scan.tiff"
        Image.new("RGB", (80, 40), "red").save(
            file, save_all=True, append_images=[Image.new("RGB", (40, 80), "blue")]
        )
        with patch(
            "server.ingest.recognize", side_effect=RuntimeError("OCR unavailable")
        ):
            result = read_preview(file, ".tiff", 2, 1, "")
        self.assertEqual(
            (result["width"], result["height"], result["page"], result["pageCount"]),
            (40, 80, 2, 2),
        )
        self.assertEqual(result["text"], "")
        self.assertTrue(result["image"])
        self.assertEqual(read_preview(file, ".bin", 1, 1, "")["kind"], "unavailable")
