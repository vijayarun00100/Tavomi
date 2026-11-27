"""Validate the fictional archive from its downloadable originals, independently of the seed."""

import csv
import io
import re
import tempfile
import unittest
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from server.family_archive import BANKS, JEWELLER, archive_file, seed_archive
from server.finance import build_answer, reconcile
from server.ingest import read_upload
from server.preview import read_preview


def paise(cell):
    return int(Decimal(cell or "0") * 100)


class FamilyArchiveTest(unittest.TestCase):
    def test_every_original_reimports_to_the_same_payment_and_evidence(self):
        seed = seed_archive()
        imported = {"documents": [], "transactions": []}
        by_statement = defaultdict(list)
        for txn in seed["transactions"]:
            by_statement[txn["documentId"]].append(txn)
        balances = defaultdict(list)
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("server.db._pan_key", return_value=b"fictional-archive-test"),
        ):
            for source in seed["documents"]:
                with self.subTest(original=source["name"]):
                    content, filename, mime = archive_file(source["id"])
                    self.assertEqual(source["name"], filename)
                    path = Path(directory) / filename
                    path.write_bytes(content)
                    doc, tx = read_upload(path, filename, source["id"])
                    self.assertEqual(doc["status"], "ready", doc["detail"])
                    self.assertEqual(doc["kind"], source["kind"])
                    imported["documents"].append(doc)
                    imported["transactions"].extend(tx)
                    if source["kind"] == "statement":
                        self.assertEqual(mime, "text/csv")
                        bank = next(bank for bank in BANKS if bank in filename)
                        rows = list(csv.reader(io.StringIO(content.decode())))
                        start_day = rows[2][1]
                        end_day = rows[3][1]
                        self.assertEqual(start_day[5:], "04-01")
                        self.assertEqual(
                            end_day, str(int(start_day[:4]) + 1) + "-03-31"
                        )
                        self.assertIn("Closing balance agrees", doc["detail"])
                        self.assertEqual(len(tx), len(by_statement[source["id"]]))
                        balance = opening = paise(rows[4][2])
                        for txn in by_statement[source["id"]]:
                            line = int(txn["locator"].split("row ")[1])
                            day, name, _, dr, cr, ref, after = rows[line - 1]
                            self.assertEqual(
                                (day, name, ref),
                                (txn["date"], txn["name"], txn["reference"]),
                            )
                            self.assertEqual(txn["amountPaise"], paise(dr or cr))
                            self.assertEqual(
                                txn["direction"], "debit" if dr else "credit"
                            )
                            balance += paise(cr) - paise(dr)
                            self.assertEqual(paise(after), balance)
                            self.assertGreaterEqual(balance, 0)
                        self.assertEqual(balance, paise(rows[-1][2]))
                        self.assertEqual(len({t["date"][:7] for t in tx}), 12)
                        balances[bank].append((opening, balance))
                        last = tx[-1]
                        preview = read_preview(path, ".csv", 1, 1, last["locator"])
                        highlighted = next(
                            r
                            for r in preview["rows"]
                            if r["number"] == preview["focus"]
                        )
                        self.assertIn(last["reference"], highlighted["cells"])
                    else:
                        self.assertEqual(mime, "application/pdf")
                        self.assertEqual(len(doc["lines"]), 1)
                        fact = doc["lines"][0]
                        for key in (
                            "category",
                            "reference",
                            "date",
                            "amountPaise",
                            "locator",
                        ):
                            self.assertEqual(fact[key], source["lines"][0][key], key)
                        preview = read_preview(path, ".pdf", 1, 1, fact["locator"])
                        self.assertEqual(preview["page"], 1)
                        self.assertIn(fact["reference"], preview["text"])
                        self.assertIn("FICTIONAL RECORD", preview["text"])
                        if fact["category"] == "salary":
                            payroll = re.findall(
                                r"(?:INR|-INR) [\d,]+\.\d{2}", preview["text"]
                            )
                            self.assertEqual(len(payroll), 5)
                            amounts = [
                                paise(
                                    v.replace("INR", "")
                                    .replace(",", "")
                                    .replace(" ", "")
                                )
                                for v in payroll
                            ]
                            self.assertEqual(sum(amounts[:4]), amounts[-1])
                            self.assertEqual(amounts[-1], fact["amountPaise"])
        self.assertEqual(set(balances), set(BANKS))
        for years in balances.values():
            self.assertEqual(len(years), 4)
            self.assertEqual(
                [row[0] for row in years[1:]], [row[1] for row in years[:-1]]
            )
        rebuilt = reconcile(imported)
        compare = lambda state: {
            t["id"]: (
                t["documentId"],
                t["locator"],
                t["documentedCategory"],
                t["evidence"],
            )
            for t in state["transactions"]
        }
        self.assertEqual(compare(rebuilt), compare(seed))
        self.assertEqual(
            Counter(t["documentedCategory"] for t in rebuilt["transactions"]),
            {None: 471, "salary": 12, "gold": 8, "insurance": 4, "repair": 1},
        )

    def test_salary_evidence_requires_a_single_net_amount_reference_and_date(self):
        header = "Payslip\nPayment date: 2025-09-28\nReference: FAM-PAY-2509\nAmount: INR 55000.00\n"
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("server.db._pan_key", return_value=b"fictional-archive-test"),
        ):
            path = Path(directory) / "pay.txt"
            for data in (
                header,
                header + "Net pay: INR 51000\nNet pay: INR 52000",
                header + "Net pay: INR 51000\nReference: FAM-PAY-2510",
                header.replace("Payment date: 2025-09-28", "") + "Net pay: INR 51000",
            ):
                with self.subTest(data=data):
                    path.write_text(data)
                    doc, _ = read_upload(path, path.name, "synthetic")
                    self.assertEqual(doc["status"], "review")
                    self.assertEqual(doc["lines"], [])

    def test_references_and_interpreter_distinguish_payslips_from_bank_clues(self):
        seed = seed_archive()
        for language, question, count, expected in (
            ("en", "Show my payroll", 48, 270240000),
            ("en", "Show documented salary", 12, 67560000),
            ("ta", "என் சம்பளச் சீட்டுகளைக் காட்டு", 12, 67560000),
            ("hi", "वेतन पर्ची दिखाओ", 12, 67560000),
        ):
            with self.subTest(question=question):
                answer = build_answer(seed, question, language, use_model=False)[
                    "sections"
                ][0]
                self.assertEqual(answer["topic"], "salary")
                self.assertEqual(len(answer["countedIds"]), count)
                self.assertEqual(len(answer["transactionIds"]), count)
                self.assertEqual(answer["creditPaise"], expected)
        gold = build_answer(seed, "Show gold scheme payments", use_model=False)[
            "sections"
        ][0]
        self.assertEqual(gold["debitPaise"], 2000000)
        jeweller = [t for t in seed["transactions"] if t["name"] == JEWELLER]
        self.assertEqual(
            Counter(t["documentedCategory"] for t in jeweller),
            {None: 39, "gold": 8, "repair": 1},
        )
        salary = next(
            t for t in seed["transactions"] if t["documentedCategory"] == "salary"
        )
        salary["direction"] = "debit"
        reconcile(seed)
        self.assertIsNone(salary["documentedCategory"])
        self.assertFalse(salary["evidence"])
        self.assertEqual(len(seed_archive()["documents"]), 33)
        with self.assertRaises(KeyError):
            archive_file("../../private")


if __name__ == "__main__":
    unittest.main()
