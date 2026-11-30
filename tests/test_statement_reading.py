"""Statement rows survive different layouts, and crisis phrases are recognised."""

import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from server.ingest import read_upload
from server.services import is_urgent

HEADER = ["Date", "Narration", "Debit", "Credit", "Balance"]


def read(rows, extension="csv"):
    with TemporaryDirectory() as directory:
        path = Path(directory) / ("fictional." + extension)
        if extension == "csv":
            with path.open("w", newline="", encoding="utf-8") as stream:
                csv.writer(stream).writerows(rows)
        else:
            sheet = Workbook()
            for row in rows:
                sheet.active.append(row)
            sheet.save(path)
        return read_upload(path, path.name, "statement-reading-test")


class StatementReadingTests(unittest.TestCase):
    def test_newest_first_statement_with_balances_keeps_every_row(self):
        doc, txns = read([HEADER,
                          ["2026-07-03", "Rent", "300.00", "", "400.00"],
                          ["2026-07-02", "Shop", "200.00", "", "700.00"],
                          ["2026-07-01", "Salary", "", "900.00", "900.00"]])
        self.assertEqual(len(txns), 3)
        self.assertNotIn("need review", doc["detail"])

    def test_oldest_first_statement_still_keeps_every_row(self):
        _, txns = read([HEADER,
                        ["2026-07-01", "Salary", "", "900.00", "900.00"],
                        ["2026-07-02", "Shop", "200.00", "", "700.00"],
                        ["2026-07-03", "Rent", "300.00", "", "400.00"]])
        self.assertEqual(len(txns), 3)

    def test_dates_that_never_pass_the_twelfth_are_read_day_first_and_noted(self):
        doc, txns = read([HEADER,
                          ["05/06/2026", "Shop", "10.00", "", ""],
                          ["06/06/2026", "Shop", "20.00", "", ""],
                          ["07/06/2026", "Shop", "30.00", "", ""]])
        self.assertEqual([t["date"] for t in txns], ["2026-06-05", "2026-06-06", "2026-06-07"])
        self.assertIn("read day first", doc["detail"])

    def test_a_day_past_the_twelfth_shows_the_order_without_a_note(self):
        doc, txns = read([HEADER, ["05/06/2026", "Shop", "10.00", "", ""], ["25/06/2026", "Shop", "20.00", "", ""]])
        self.assertEqual([t["date"] for t in txns], ["2026-06-05", "2026-06-25"])
        self.assertNotIn("read day first", doc["detail"])

    def test_excel_floating_point_balances_are_rounded(self):
        _, txns = read([HEADER,
                        ["2026-07-01", "Salary", None, 900.1, 900.1],
                        ["2026-07-02", "Shop", 0.3, None, 899.8000000000001]], "xlsx")
        self.assertEqual([t["amountPaise"] for t in txns], [90010, 30])

    def test_dr_balances_are_negative_and_keep_their_rows(self):
        _, txns = read([HEADER,
                        ["2026-07-01", "Fee", "100.00", "", "100.00 Dr"],
                        ["2026-07-02", "Fee", "50.00", "", "150.00 Dr"]])
        self.assertEqual(len(txns), 2)

    def test_an_odd_balance_keeps_its_row_and_is_listed_for_review(self):
        doc, txns = read([HEADER,
                          ["2026-07-01", "Salary", "", "900.00", "900.00"],
                          ["2026-07-02", "Shop", "200.00", "", "not shown"],
                          ["2026-07-03", "Rent", "300.00", "", "400.00"]])
        self.assertEqual(len(txns), 3)
        self.assertEqual(len(doc["reviewRows"]), 1)
        self.assertIn("row 3", doc["reviewRows"][0]["locator"])
        self.assertIn("1 row(s) need review", doc["detail"])

    def test_cr_in_an_amount_column_is_a_two_rupee_credit(self):
        _, txns = read([["Date", "Narration", "Amount"], ["2026-07-01", "Interest", "2 Cr"]])
        self.assertEqual([(t["direction"], t["amountPaise"]) for t in txns], [("credit", 200)])

    def test_crore_in_free_text_is_never_a_payment(self):
        _, txns = read([HEADER, ["2026-07-01", "Sanction letter for 2 Cr loan", "50.00", "", ""]])
        self.assertEqual([t["amountPaise"] for t in txns], [5000])


class LayoutTests(unittest.TestCase):
    def test_headings_split_over_two_rows_by_merged_cells_are_joined(self):
        doc, txns = read([["Statement title"], ["Date", "Particulars", None, "Amount (INR)", None, "Balance"],
                          [None, "Narration", "Reference", "Debit", "Credit", "Balance (INR)"],
                          ["2026-07-01", "Salary", "R1", None, 900, 900], ["2026-07-02", "Shop", "R2", 200, None, 700]], "xlsx")
        self.assertEqual([(t["direction"], t["amountPaise"]) for t in txns], [("credit", 90000), ("debit", 20000)])
        self.assertTrue(all("row 4" in t["locator"] or "row 5" in t["locator"] for t in txns))
        self.assertEqual(doc["kind"], "statement")

    def test_a_data_cell_that_says_debit_is_not_mistaken_for_a_second_heading_row(self):
        _, txns = read([["Time", "Paid to", "Amount", "Type"], ["2026-07-01 10:00", "Shop", "50", "DEBIT"], ["2026-07-02 10:00", "Shop", "70", "DEBIT"]])
        self.assertEqual([t["amountPaise"] for t in txns], [5000, 7000])

    def test_a_semicolon_file_with_comma_thousands_keeps_its_amounts_whole(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "semicolon.csv"
            path.write_text("Date;Narration;Debit;Credit;Balance\n2026-07-01;Shop;1,250.00;;98,750.00\n2026-07-02;Rent;16,000.00;;82,750.00\n", encoding="cp1252")
            _, txns = read_upload(path, path.name, "semicolon-test")
        self.assertEqual([t["amountPaise"] for t in txns], [125000, 1600000])

    def test_tamil_headings_with_signed_text_amounts_are_read(self):
        _, txns = read([["தேதி", "விவரம்", "தொகை (INR)", "இருப்பு"], ["03-07-2026", "Rent received", "9,500.00 Cr", "109,500.00 Cr"],
                        ["04-07-2026", "Water charges", "540.00 Dr", "108,960.00 Cr"]], "xlsx")
        self.assertEqual([(t["direction"], t["amountPaise"]) for t in txns], [("credit", 950000), ("debit", 54000)])

    def test_a_receipt_that_only_says_inr_and_ref_is_extracted(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "receipt.txt"
            path.write_text("Malligai Jewellers\nGold scheme instalment\nRs. 5,000/-\nRef MJ-2504\n", encoding="utf-8")
            doc, _ = read_upload(path, path.name, "receipt-test")
        self.assertEqual((doc["kind"], doc["lines"][0]["amountPaise"]), ("receipt", 500000))

    def test_a_receipt_with_two_different_amounts_is_left_for_a_person(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "receipt.txt"
            path.write_text("Gold scheme instalment\nINR 5,000.00 paid, INR 7,000.00 due\nRef MJ-2504\n", encoding="utf-8")
            doc, _ = read_upload(path, path.name, "receipt-test")
        self.assertEqual(doc["kind"], "document")


class CrisisPhraseTests(unittest.TestCase):
    def test_distress_phrases_are_recognised(self):
        for text in ("I dont want to live anymore", "I don't want to live anymore", "there is no point in living",
                     "I want to end it all", "வாழ பிடிக்கலை", "jeene ka mann nahi", "மனசு பாரமா இருக்கு, சாகணும்"):
            self.assertTrue(is_urgent(text), text)

    def test_ordinary_questions_are_not_urgent(self):
        for text in ("I don't want to live in Chennai anymore, which bank pays the rent?",
                     "Which payment ends it all in July?", "வாழ்க்கை காப்பீடு எங்கே?", "Where is the life insurance receipt?"):
            self.assertFalse(is_urgent(text), text)


if __name__ == "__main__":
    unittest.main()
