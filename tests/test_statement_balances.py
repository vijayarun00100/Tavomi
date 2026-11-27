"""Explicit statement balances check the import without creating ledger entries."""

import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from server.ingest import read_upload


class StatementBalanceTests(unittest.TestCase):
    def setUp(self):
        self.header = ["Date", "Narration", "Debit", "Credit", "Balance"]
        self.debit = ["2026-07-11", "Shop", "250.10", "", "749.90"]
        self.credit = ["2026-07-21", "Refund", "", "10.05", "759.95"]
        self.opening = ["2026-07-01", "Opening balance", "", "", "1,000.00 Cr"]
        self.closing = ["2026-07-31", "Closing balance", "", "", "759.95"]

    def read(self, rows, extension="csv", extra_sheet=False):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ("fictional." + extension)
            if extension == "csv":
                with path.open("w", newline="", encoding="utf-8") as stream:
                    csv.writer(stream).writerows(rows)
            else:
                wb = Workbook()
                ws = wb.active
                ws.title = "July statement"
                for row in rows:
                    ws.append(row)
                if extra_sheet:
                    wb.create_sheet("Another account").append(self.header)
                wb.save(path)
            return read_upload(path, path.name, "balance-test")

    def test_matches_exact_paise_without_creating_transactions(self):
        doc, txns = self.read(
            [self.header, self.opening, self.debit, self.credit, self.closing]
        )
        self.assertEqual(
            [(t["direction"], t["amountPaise"]) for t in txns],
            [("debit", 25010), ("credit", 1005)],
        )
        self.assertEqual(doc["status"], "ready")
        self.assertIn("Closing balance agrees", doc["detail"])
        self.assertIn("opening row 2, closing row 5", doc["detail"])
        self.assertNotIn("need review", doc["detail"])

    def test_reverse_order_spreadsheet_and_negative_opening(self):
        rows = [
            ["Closing balance: 90.00 Dr"],
            self.header,
            ["2026-07-31", "Refund", None, 20.25],
            ["2026-07-01", "Fees", 10.25, None],
            ["Opening balance", "100.00 Dr"],
        ]
        doc, txns = self.read(rows, "xlsx")
        self.assertEqual(len(txns), 2)
        self.assertIn("July statement · opening row 5, closing row 1", doc["detail"])
        self.assertIn("Closing balance agrees", doc["detail"])

    def test_mismatch_preserves_values_and_flags_original(self):
        doc, txns = self.read(
            [
                ["Opening balance", 0],
                self.header,
                self.debit,
                self.credit,
                ["Closing balance", "80.01"],
            ]
        )
        self.assertEqual(len(txns), 2)
        self.assertEqual(doc["status"], "review")
        self.assertIn("expected −₹240.05, statement shows ₹80.01", doc["detail"])
        self.assertIn("Sheet 1 · opening row 1, closing row 5", doc["detail"])

    def test_abstains_on_incomplete_or_ambiguous_inputs(self):
        cases = {
            "one marker": [self.header, self.opening, self.debit],
            "duplicate": [
                self.header,
                self.opening,
                self.debit,
                self.opening,
                self.closing,
            ],
            "no balance value": [
                self.header,
                ["Opening balance", ""],
                self.debit,
                self.closing,
            ],
            "different currency": [
                self.header,
                ["Opening balance", "USD 100.00"],
                self.debit,
                self.closing,
            ],
            "multiple numeric values": [
                self.header,
                ["Opening balance", "100", "120"],
                self.debit,
                self.closing,
            ],
            "invalid transaction": [
                self.header,
                self.opening,
                self.debit,
                ["2026-07-10", "Bad row", "?", ""],
                self.closing,
            ],
            "two accounts": [
                self.header + ["Account"],
                self.opening,
                self.debit + ["Account A"],
                self.credit + ["Account B"],
                self.closing,
            ],
            "multiple periods": [
                self.header + ["Statement period"],
                self.opening,
                self.debit + ["Q1"],
                self.credit + ["Q2"],
                self.closing,
            ],
            "outside dated markers": [
                self.header,
                self.opening,
                self.debit,
                ["2026-06-30", "Refund", "", 20],
                self.closing,
            ],
            "repeated header": [
                self.header,
                self.opening,
                self.debit,
                self.header,
                self.credit,
                self.closing,
            ],
        }
        for description, rows in cases.items():
            with self.subTest(description=description):
                doc, _ = self.read(rows)
                self.assertIn("Balance check unavailable", doc["detail"])
                self.assertNotIn("expected", doc["detail"])
        sheet, _ = self.read(
            [self.header, self.opening, self.debit, self.credit, self.closing],
            "xlsx",
            extra_sheet=True,
        )
        self.assertIn("Balance check unavailable", sheet["detail"])

    def test_opening_and_closing_column_names_dont_hide_transaction_header(self):
        doc, txns = self.read(
            [
                [
                    "Date",
                    "Description",
                    "Debit",
                    "Credit",
                    "Opening Balance",
                    "Closing Balance",
                ],
                ["2026-07-15", "Books", "10.00", "", "100.00", "90.00"],
            ]
        )
        self.assertEqual([t["amountPaise"] for t in txns], [1000])
        self.assertEqual(doc["detail"], "1 transaction(s) extracted")

    def test_simple_statement_keeps_existing_import_and_never_guesses_balances(self):
        doc, txns = self.read([self.header, self.debit, self.credit])
        self.assertEqual(doc["detail"], "2 transaction(s) extracted")
        self.assertEqual(len(txns), 2)
