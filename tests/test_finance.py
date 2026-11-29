import unittest

from server.finance import build_answer, reconcile, seed_case
from server.ingest import infer


class EvidenceTotalsTest(unittest.TestCase):
    def test_missing_jeweller_receipt_resolves_after_matching_repair_record(self):
        from server.finance import add_demo_receipt

        case = seed_case()
        requests = [
            ("en", "Which jeweller payment still needs a receipt?"),
            ("ta", "நகைக்கடையில் எந்த ரசீது இல்லை?"),
            ("hi", "जौहरी की कौन सी रसीद गायब है?"),
        ]
        for lang, question in requests:
            clue = build_answer(case, question, lang, use_model=False)["sections"][0]
            self.assertEqual(len(clue["transactionIds"]), 1)
            self.assertIn("2026-07-05", clue["text"])
            self.assertIn("₹2,000", clue["text"])
            self.assertTrue(clue["offerSampleReceipt"])
        add_demo_receipt(case)
        resolved = build_answer(case, requests[0][1], use_model=False)["sections"][0]
        self.assertEqual(resolved["transactionIds"], [])
        self.assertIn("already have supporting records", resolved["text"])
        self.assertNotIn("offerSampleReceipt", resolved)

    def test_answers_say_what_the_july_payment_was_for(self):
        from server.finance import add_demo_receipt

        case = seed_case()
        july = next(t for t in case["transactions"] if t["reference"] == "TVM-G0705")

        def ask(question, language="en"):
            return build_answer(case, question, language, use_model=False)["sections"][0]

        purpose = "What was the July jeweller payment for?"
        scheme = "Did Appa pay the gold scheme in July?"
        self.assertIn("purpose not documented", ask(purpose)["text"])
        lead = ask(scheme)
        self.assertIn("might be an instalment", lead["text"])
        self.assertNotIn("No matching entries", lead["text"])
        self.assertIn(july["id"], lead["transactionIds"])
        self.assertEqual((lead["countedIds"], lead["totalPaise"]), ([], 0))
        for language, question, letters in (
            ("ta", "ஜூலையில் அப்பா தங்க சீட்டு பணம் கட்டினாரா?", r"[஀-௿]"),
            ("hi", "क्या पापा ने जुलाई में गोल्ड स्कीम का पैसा दिया था?", r"[ऀ-ॿ]"),
        ):
            text = ask(question, language)["text"]
            self.assertRegex(text, letters)
            self.assertNotIn("might be an instalment", text)

        add_demo_receipt(case)
        after = ask(purpose)["text"]
        self.assertIn("Repair", after)
        self.assertIn("July repair receipt", after)
        other = ask(scheme)
        self.assertIn("repair", other["text"])
        self.assertIn("not an instalment", other["text"])
        self.assertEqual(other["totalPaise"], 0)

    def test_receipt_with_another_reference_stays_unconfirmed(self):
        from server.finance import add_demo_receipt

        case = seed_case()
        add_demo_receipt(case, "mismatch")

        def july():
            return next(t for t in case["transactions"] if t["reference"] == "TVM-G0705")

        def differs():
            return "Reference differs" in [b["label"] for b in july()["badges"]]

        self.assertEqual((july()["status"], july()["evidence"]), ("possible", []))
        self.assertTrue(differs())
        answer = build_answer(case, "Which payment needs a receipt?", use_model=False)
        section = answer["sections"][0]
        self.assertEqual(section["transactionIds"], [july()["id"]])
        self.assertIn("references differ", section["text"])
        add_demo_receipt(case)
        self.assertEqual(
            (july()["status"], july()["documentedCategory"]), ("documented", "repair")
        )
        self.assertFalse(differs())

    def test_uploaded_receipt_without_payee_field_is_matched_by_its_text(self):
        case = seed_case()
        receipt = {
            "id": "upload",
            "name": "upload.txt",
            "preview": "Malligai Jewellers Reference: OTHER-0705",
            "lines": [
                {
                    "reference": "OTHER-0705",
                    "amountPaise": 200000,
                    "date": "2026-07-05",
                    "category": "gold",
                    "locator": "Line 1",
                }
            ],
        }
        case["documents"].append(receipt)
        reconcile(case)
        flagged = [t["reference"] for t in case["transactions"] if t["nearMisses"]]
        self.assertEqual(flagged, ["TVM-G0705"])
        receipt["preview"] = "Another Shop Reference: OTHER-0705"
        reconcile(case)
        self.assertFalse(any(t["nearMisses"] for t in case["transactions"]))

    def test_tamil_change_note_joins_the_case_ending_to_the_name(self):
        from server.finance import change_note

        row = seed_case()["transactions"][4]
        change = {"category": "repair", "documentName": "receipt.txt"}
        self.assertIn("Malligai Jewellers-க்குச்", change_note(row, change, "ta"))

    def test_gold_totals_count_documented_instalments_only(self):
        section = build_answer(
            seed_case(), "Show gold scheme payments", use_model=False
        )["sections"][0]
        self.assertEqual((len(section["countedIds"]), section["totalPaise"]), (2, 400000))

    def test_monthly_payments_name_each_recipient(self):
        section = build_answer(
            seed_case(), "Who received these monthly payments?", use_model=False
        )["sections"][0]
        self.assertEqual(section["topic"], "recurring")
        for words in ("Malligai Jewellers", "R. Kumar", "purpose unknown"):
            self.assertIn(words, section["text"])

    def test_unsure_questions_get_three_places_to_start(self):
        case = seed_case()
        july = next(t for t in case["transactions"] if t["reference"] == "TVM-G0705")
        for language, question in (
            ("en", "I don't know where to start"),
            ("en", "Where should I begin?"),
            ("ta", "எங்கே தொடங்க வேண்டும் என்று தெரியவில்லை"),
            ("hi", "मुझे नहीं पता कहाँ से शुरू करूँ"),
        ):
            answer = build_answer(case, question, language, use_model=False)
            self.assertEqual(
                [s["title"] for s in answer["sections"]],
                ["Start here", "Regular payments", "Money received"],
            )
            self.assertEqual(answer["sections"][0]["transactionIds"], [july["id"]])
            # Read-aloud speaks the summary, so the findings have to be in it.
            for section in answer["sections"]:
                self.assertIn(section["text"], answer["summary"])
        topical = build_answer(
            case, "Where do I start with the insurance claim?", use_model=False
        )
        self.assertEqual(topical["sections"][0]["topic"], "insurance")

    def test_owing_money_is_a_debt_question_but_owning_is_not(self):
        answer = build_answer(
            seed_case(),
            "Did my father own shares, have insurance or owe anyone money?",
            use_model=False,
        )
        self.assertEqual(
            [s["topic"] for s in answer["sections"]], ["stocks", "insurance", "debt"]
        )

    def test_question_about_sbi_documents_starts_a_new_topic(self):
        case = seed_case()
        case["answers"] = [
            build_answer(
                case, "Combined total for jewellers and gold scheme", use_model=False
            )
        ]
        result = build_answer(
            case, "Which documents should I take to the SBI bank?", use_model=False
        )
        self.assertEqual([s["topic"] for s in result["sections"]], ["guide"])
        self.assertTrue(
            result["sections"][0]["sourceUrl"].startswith("https://sbi.bank.in/")
        )

    def test_combined_total_counts_overlapping_entries_once(self):
        case = seed_case()
        result = build_answer(
            case, "Combined total for jewellers and gold scheme", use_model=False
        )
        group = result["sections"][-1]
        self.assertEqual(group["topic"], "combined")
        self.assertEqual(group["totalPaise"], 600000)
        self.assertEqual(len(group["countedIds"]), 3)

    def test_documented_dividends_require_linked_evidence(self):
        case = seed_case()

        def confirmed():
            return build_answer(case, "Show documented dividends", use_model=False)[
                "sections"
            ][0]

        self.assertEqual(confirmed()["creditPaise"], 0)
        payment = next(t for t in case["transactions"] if t["direction"] == "credit")
        case["documents"].append(
            {
                "id": "dividend-advice",
                "name": "Fictional dividend advice",
                "lines": [
                    {
                        "reference": payment["reference"],
                        "amountPaise": payment["amountPaise"],
                        "date": payment["date"],
                        "category": infer("Dividend advice"),
                        "locator": "Page 1",
                    }
                ],
            }
        )
        reconcile(case)
        self.assertEqual(confirmed()["creditPaise"], 86000)
        self.assertEqual(confirmed()["countedIds"], [payment["id"]])

    def test_spending_excludes_own_account_transfer(self):
        case = seed_case()
        personal = next(t for t in case["transactions"] if t["name"] == "R. Kumar")
        personal["category"] = infer("Self-transfer")
        expense = build_answer(case, "Show my spending", use_model=False)["sections"][0]
        all_rows = build_answer(case, "Show all transactions", use_model=False)[
            "sections"
        ][0]
        self.assertNotIn(personal["id"], expense["countedIds"])
        self.assertIn(personal["id"], all_rows["countedIds"])
