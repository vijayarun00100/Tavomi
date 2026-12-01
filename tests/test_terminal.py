"""The AI's terminal reaches only the scoped, masked case and computes every number itself."""

import json
import time
import unittest

from server.evidence_agent import Investigation
from server.finance import case_for_selection, seed_case
from server.terminal import Terminal


def terminal_for(case):
    return Terminal(Investigation(case, "en", lambda *_: ([], False)))


class TerminalTest(unittest.TestCase):
    def setUp(self):
        self.case = seed_case()
        self.terminal = terminal_for(self.case)
        self.debits = [row for row in self.case["transactions"] if row["direction"] == "debit"]

    def test_sql_reads_the_case_and_help_names_the_commands(self):
        result = self.terminal.run("sql SELECT COUNT(*) AS n FROM payments")
        self.assertEqual(result["rows"], [[len(self.case["transactions"])]])
        self.assertIn("cite", json.dumps(self.terminal.run("help")))

    def test_every_way_out_of_the_case_is_refused(self):
        for statement in (
            "DELETE FROM payments",
            "SELECT * FROM sqlite_master",
            "PRAGMA table_info(payments)",
            "ATTACH DATABASE 'x.db' AS x",
            "SELECT 1; SELECT 2",
            "SELECT load_extension('x')",
            "SELECT randomblob(1000000000)",
            "SELECT readfile('/etc/passwd')",
            "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT n FROM r",
            "SELECT * FROM payments, payments, payments, payments, payments, payments, payments",
        ):
            started = time.monotonic()
            self.assertIn("error", self.terminal.run("sql " + statement), statement)
            self.assertLess(time.monotonic() - started, 3, statement)

    def test_a_runaway_query_is_stopped_within_a_few_seconds(self):
        base = self.case["transactions"][0]
        self.case["transactions"] = [{**base, "id": f"row-{number}"} for number in range(3000)]
        started = time.monotonic()
        result = terminal_for(self.case).run("sql SELECT COUNT(*) FROM payments a, payments b, payments c")
        self.assertIn("error", result)
        self.assertLess(time.monotonic() - started, 3)

    def test_a_mistake_names_the_valid_choices(self):
        for line in ("sql SELECT nope FROM payments", "rm -rf /", "cite SELECT id FROM payments --by year"):
            error = self.terminal.run(line)["error"]
            self.assertIn("payments(id,date", error)
            self.assertIn("Commands:", error)

    def test_cite_computes_the_numbers_from_the_records(self):
        fact = self.terminal.run("cite SELECT id FROM payments WHERE direction='debit'")
        stored = self.terminal.investigation.facts[fact["fact"]]
        amounts = [row["amountPaise"] for row in self.debits]
        self.assertEqual(stored["stats"]["paidPaise"], sum(amounts))
        self.assertEqual(stored["stats"]["averagePaise"], round(sum(amounts) / len(amounts)))
        self.assertEqual((stored["stats"]["smallestPaise"], stored["stats"]["largestPaise"]), (min(amounts), max(amounts)))
        self.assertEqual(set(stored["transactionIds"]), {row["id"] for row in self.debits})
        self.assertIn("Average", stored["text"])

    def test_cite_by_month_gives_one_fact_whose_groups_add_up(self):
        fact = self.terminal.run("cite SELECT id FROM payments WHERE direction='debit' --by month")
        stored = self.terminal.investigation.facts[fact["fact"]]
        self.assertEqual([group["label"] for group in stored["groups"]], ["May 2026", "Jun 2026", "Jul 2026"])
        self.assertEqual(sum(group["paidPaise"] for group in stored["groups"]), sum(row["amountPaise"] for row in self.debits))

    def test_money_received_is_never_described_as_paid(self):
        fact = self.terminal.run("cite SELECT id FROM payments --by payee")["fact"]
        text = self.terminal.investigation.facts[fact]["text"]
        self.assertIn("DEMO INDUSTRIES DIV: ₹860 received in 1 payment.", text)
        self.assertNotIn("₹0", text)

    def test_an_unselected_payment_is_not_in_the_terminal(self):
        chosen = self.debits[0]["id"]
        terminal = terminal_for(case_for_selection(self.case, [chosen]))
        self.assertEqual(terminal.run("sql SELECT COUNT(*) FROM payments")["rows"], [[1]])

    def test_identifiers_are_masked_in_the_tables(self):
        self.case["transactions"][0]["name"] = "Fictional ABCDE1234F payee"
        output = json.dumps(terminal_for(self.case).run("sql SELECT * FROM payments"))
        self.assertNotIn("ABCDE1234F", output)
        columns = terminal_for(self.case).run("sql SELECT * FROM payments")["columns"]
        self.assertNotIn("reference", columns)

    def test_pipes_filter_text_like_a_shell_and_keep_sql_concatenation(self):
        self.assertEqual(self.terminal.run("sql SELECT payee FROM payments | grep -ic malligai"), {"lines": ["3"], "count": 1, "more": False})
        joined = self.terminal.run("sql SELECT month || '/' || payee FROM payments | head -n 2")
        self.assertRegex(joined["lines"][1], r"^2026-\d\d/")
        largest = self.terminal.run("sql SELECT amount_paise FROM payments | sort -n -r | head -n 1")["lines"]
        self.assertEqual(largest, [str(max(row["amountPaise"] for row in self.case["transactions"]))])
        self.assertEqual(self.terminal.run("sql SELECT payee FROM payments | sort | uniq -c | wc -l")["lines"], ["9"])  # eight payees and the heading

    def test_a_pattern_that_could_run_away_is_refused(self):
        self.assertIn("error", self.terminal.run("sql SELECT payee FROM payments | grep -E '(a+)+$'"))

    def test_a_payment_id_from_sql_opens_that_payment(self):
        result = self.terminal.run("cat t1")
        self.assertTrue(result[0]["fact"].startswith("f"))


class RowsOfAnyFileTest(unittest.TestCase):
    """A file with no payment layout is still searchable and can be added up, with the sums done in code."""

    def setUp(self):
        case = seed_case()
        self.document = case["documents"][0]["id"]
        rows = ["EMI debited 2025-04-10 21,450.00 outstanding 19,80,000.00", "EMI debited 2025-05-10 21,450.00 outstanding 19,60,000.00",
                "Interest note MJ-2504 Rs. 5,000/- paid", "Heading row with no amount"]
        lines = [{"document_id": self.document, "locator": f"Sheet 1 · row {n}", "text": text} for n, text in enumerate(rows, 1)]
        self.terminal = Terminal(Investigation(case, "en", lambda *_: ([], False), lambda: lines))

    def test_amount_at_skips_dates_and_references(self):
        from server.terminal import amount_at

        self.assertEqual(amount_at("EMI 2025-04-10 21,450.00 outstanding 19,80,000.00", 1), 2145000)
        self.assertEqual(amount_at("EMI 2025-04-10 21,450.00 outstanding 19,80,000.00", -1), 198000000)
        self.assertEqual(amount_at("Interest note MJ-2504 Rs. 5,000/- paid", 1), 500000)
        self.assertIsNone(amount_at("Heading row with no amount", 1))

    def test_the_ai_can_preview_and_then_cite_a_sum_with_sources(self):
        preview = self.terminal.run("sql SELECT locator, amount_at(text, 1) FROM lines WHERE text LIKE '%EMI%'")
        self.assertEqual([row[1] for row in preview["rows"]], [2145000, 2145000])
        fact = self.terminal.run("cite SELECT id FROM lines WHERE text LIKE '%EMI%' --amount 1")
        stored = self.terminal.investigation.facts[fact["fact"]]
        self.assertEqual((stored["stats"]["count"], stored["stats"]["paidPaise"]), (2, 4290000))
        self.assertEqual([c["locator"] for c in stored["citations"]], ["Sheet 1 · row 1", "Sheet 1 · row 2"])

    def test_cite_adds_up_the_same_numbers_the_preview_showed(self):
        case = seed_case()
        document = case["documents"][0]["id"]
        text = "Ref 7303887 UTR 99887766 charge 120.00 " + "padding " * 60 + "closing 950.00"
        lines = [{"document_id": document, "locator": "row 1", "text": text}]
        terminal = Terminal(Investigation(case, "en", lambda *_: ([], False), lambda: lines))
        for position in (1, -1):
            shown = terminal.run(f"sql SELECT amount_at(text, {position}) FROM lines")["rows"][0][0]
            fact = terminal.run(f"cite SELECT id FROM lines --amount {position}")["fact"]
            self.assertEqual(terminal.investigation.facts[fact]["stats"]["paidPaise"], shown, position)

    def test_rows_need_to_say_which_number_to_add_up(self):
        self.assertIn("--amount", self.terminal.run("cite SELECT id FROM lines")["error"])

    def test_no_selected_rows_means_no_lines_when_the_loop_gives_none(self):
        empty = terminal_for(seed_case())
        self.assertEqual(empty.run("sql SELECT COUNT(*) FROM lines")["rows"], [[0]])


if __name__ == "__main__":
    unittest.main()
