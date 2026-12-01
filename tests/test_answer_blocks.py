"""Every figure on screen comes from a verified fact, and a bad answer is fixed or replaced by the facts."""

import json
import unittest
from unittest.mock import patch

from server.answer_blocks import BlockProblems, compose
from server.evidence_agent import Investigation, investigate
from server.finance import seed_case
from server.terminal import Terminal


def block(kind, text="", fact="", chart=""):
    return {"type": kind, "text": text, "fact": fact, "chart": chart}


class AnswerBlockTest(unittest.TestCase):
    def setUp(self):
        self.investigation = Investigation(seed_case(), "en", lambda *_: ([], False))
        terminal = Terminal(self.investigation)
        self.all = terminal.run("cite SELECT id FROM payments WHERE direction='debit'")["fact"]
        self.months = terminal.run("cite SELECT id FROM payments WHERE direction='debit' --by month")["fact"]

    def compose(self, blocks, question="How much did we pay?", follow_ups=()):
        return compose(blocks, list(follow_ups), self.investigation, question)

    def rejected(self, blocks, **kwargs):
        with self.assertRaises(BlockProblems) as caught:
            self.compose(blocks, **kwargs)
        return " ".join(caught.exception.problems)

    def test_slots_are_filled_from_the_fact(self):
        rendered, _, spoken, used = self.compose([block("text", f"You paid {{{self.all}.total}} in {{{self.all}.count}} payments, {{{self.all}.average}} on average.")])
        self.assertEqual(rendered[0]["text"], "You paid ₹43,980 in 12 payments, ₹3,665 on average.")
        self.assertEqual((spoken, used), (rendered[0]["text"], [self.all]))

    def test_a_number_amount_or_date_written_outside_a_slot_is_rejected(self):
        for text in ("You paid 7500 in total {%s.total}", "You paid ₹7,500 {%s.total}", "In May {%s.total} went out, 5 Jul too", "You paid Rs 7500 {%s.total}", "The July payment is {%s.total}", "ஜூலை மாதம் {%s.total}"):
            self.assertIn("Never write a number", self.rejected([block("text", text % self.all)]), text)

    def test_a_name_or_count_the_cited_fact_shows_may_be_repeated(self):
        sentence = f"The {{{self.all}.total}} paid across 12 payments includes Malligai Jewellers"
        self.assertEqual(self.compose([block("text", sentence)])[0][0]["text"],
                         "The ₹43,980 paid across 12 payments includes Malligai Jewellers")
        july = Terminal(self.investigation).run("cite SELECT id FROM payments WHERE date='2026-07-05'")["fact"]
        self.assertIn("payee or file name", self.rejected([block("text", f"You paid R. Kumar {{{july}.total}} that day")]))
        self.assertIn("Never write", self.rejected([block("text", f"You paid {{{july}.total}} across 9 payments")]))

    def test_a_payee_or_file_name_must_come_from_a_slot(self):
        self.assertIn("payee or file name", self.rejected([block("text", f"Demo Industries Div got {{{self.all}.total}}")]))
        self.assertIn("payee or file name", self.rejected([block("text", f"See Family current account.csv for {{{self.all}.total}}")]))

    def test_a_sentence_with_no_fact_and_a_fact_from_another_question_are_rejected(self):
        self.assertIn("needs a slot", self.rejected([block("text", "Everything looks fine")]))
        self.assertIn("not a fact from this question", self.rejected([block("text", "You paid {f99.total}")]))
        self.assertIn("is not available", self.rejected([block("text", f"You paid {{{self.all}.salary}}")]))

    def test_a_title_alone_is_not_an_answer_when_the_fact_has_figures(self):
        self.assertIn("State the figure", self.rejected([block("text", f"The biggest was {{{self.all}.title}}")]))

    def test_a_slot_on_its_own_is_not_an_answer(self):
        self.assertIn("short sentence", self.rejected([block("text", f"{{{self.all}.total}}")]))

    def test_the_text_slot_quotes_the_record_and_nothing_the_ai_wrote(self):
        fact = self.investigation.fact({"title": "Policy", "text": "Nominee Lakshmi Iyer, wife", "transactionIds": []})["fact"]
        rendered, *_ = self.compose([block("text", f"The policy says: {{{fact}.text}}")])
        self.assertEqual(rendered[0]["text"], "The policy says: Nominee Lakshmi Iyer, wife")

    def test_certainty_words_need_documented_rows(self):
        self.assertIn("confirmed", self.rejected([block("text", f"The {{{self.all}.count}} payments are confirmed")]))
        self.compose([block("text", f"None of the {{{self.all}.count}} payments is confirmed yet")])

    def test_a_chart_needs_a_grouped_fact_and_the_right_kind(self):
        rendered, *_ = self.compose([block("text", f"Most was paid in one month: {{{self.months}.largest}}"), block("chart", fact=self.months, chart="bars")])
        self.assertEqual([point["label"] for point in rendered[1]["points"]], ["May 2026", "Jun 2026", "Jul 2026"])
        self.assertIn("needs a cite fact", self.rejected([block("text", f"You paid {{{self.all}.total}} in all"), block("chart", fact=self.all, chart="bars")]))
        self.assertIn("Use bars for months", self.rejected([block("text", f"You paid {{{self.months}.total}} in all"), block("chart", fact=self.months, chart="donut")]))

    def test_money_received_has_its_own_figures_and_no_zero_is_ever_offered(self):
        credits = Terminal(self.investigation).run("cite SELECT id FROM payments WHERE direction='credit'")["fact"]
        rendered, *_ = self.compose([block("text", f"You received {{{credits}.average}} on average"), block("stats", fact=credits)])
        self.assertEqual(rendered[0]["text"], "You received ₹1,055 on average")
        self.assertEqual([tile["label"] for tile in rendered[1]["tiles"]], ["Payments", "Received", "Average", "Largest"])
        self.assertIn("is not available", self.rejected([block("text", f"You paid {{{credits}.paid}} then")]))
        nothing = Terminal(self.investigation).run("cite SELECT id FROM payments WHERE payee='nobody'")["fact"]
        self.assertIn("is not available", self.rejected([block("text", f"You paid {{{nothing}.total}} for that")]))

    def test_one_visual_only_and_text_first(self):
        stats, chart = block("stats", fact=self.months), block("chart", fact=self.months, chart="bars")
        rendered, *_ = self.compose([block("text", f"You paid {{{self.all}.total}} in all"), stats, chart])
        self.assertEqual([item["type"] for item in rendered], ["text", "stats"])
        self.assertIn("Start with a short text", self.rejected([stats]))
        rendered, *_ = self.compose([stats, block("text", f"You paid {{{self.all}.total}} in all")])
        self.assertEqual([item["type"] for item in rendered], ["text", "stats"])

    def test_the_persons_own_day_may_be_repeated_but_no_other_number(self):
        sentence = [block("text", f"Nothing came in after 11 June 2026 apart from {{{self.all}.total}}")]
        self.compose(sentence, question="Did anything come in after 11 June 2026?")
        self.assertIn("Never write", self.rejected(sentence, question="Did anything come in lately?"))
        self.assertIn("Never write", self.rejected([block("text", f"You paid 7500 after 11 June, {{{self.all}.total}}")],
                                                   question="After 11 June 2026, what was paid?"))

    def test_a_later_sentence_may_rest_on_a_named_fact_and_a_bad_one_is_left_out(self):
        lead = block("text", f"You paid {{{self.all}.total}} in all")
        rendered, *_ = self.compose([lead, block("text", "Gather the receipts for these", fact=self.all)])
        self.assertEqual(rendered[1]["text"], "Gather the receipts for these")
        for bad in (block("text", "Nothing else was lent"), block("text", "These are confirmed", fact=self.all),
                    block("text", "Another 500 went out", fact=self.all)):
            rendered, *_ = self.compose([lead, bad])
            self.assertEqual([item["text"] for item in rendered], ["You paid ₹43,980 in all"])

    def test_months_the_person_named_may_be_repeated_but_others_may_not(self):
        sentence = block("text", f"Between May and July you paid {{{self.all}.total}}")
        self.compose([sentence], question="Compare May and July")
        self.assertIn("Never write", self.rejected([sentence], question="How much did we pay?"))

    def test_follow_ups_with_numbers_are_dropped(self):
        _, asked, *_ = self.compose([block("text", f"You paid {{{self.all}.total}} in all")],
                                    follow_ups=["Who was paid most?", "Was ₹7,500 right?", "Show May"])
        self.assertEqual(asked, ["Who was paid most?", "Show May"])


def scripted(*actions):
    replies = iter(json.dumps(action) for action in actions)
    return lambda *_args, **_kwargs: next(replies)


def action(**values):
    base = {"action": "terminal", "ids": [], "offset": 0, "commands": [], "blocks": [], "followUps": [], "narration": [],
            **dict.fromkeys(("query", "document", "category", "direction", "start", "end", "holder"), "")}
    return {**base, **values}


class RewriteTest(unittest.TestCase):
    def run_loop(self, *actions):
        with patch("server.evidence_agent.request_topic_text", side_effect=scripted(*actions)):
            return investigate({}, seed_case(), "How much did we pay?", "en", {"payments": [], "document": None},
                               lambda *_: ([], False), lambda: True)

    def cite(self):
        return action(commands=["cite SELECT id FROM payments WHERE direction='debit'"])

    def test_a_rejected_answer_is_rewritten_and_then_shown(self):
        bad = action(action="answer", blocks=[block("text", "You paid 7500")], ids=["f1"])
        good = action(action="answer", blocks=[block("text", "You paid {f1.total} in all")], ids=["f1"])
        answer = self.run_loop(self.cite(), bad, good)
        self.assertEqual(answer["blocks"][0]["text"], "You paid ₹43,980 in all")

    def test_after_two_rewrites_the_chosen_facts_are_shown_in_tavomis_words(self):
        bad = action(action="answer", blocks=[block("text", "You paid 7500")], ids=["f1"])
        answer = self.run_loop(self.cite(), bad, bad, bad)
        self.assertNotIn("blocks", answer)
        self.assertIn("₹43,980", answer["summary"])


if __name__ == "__main__":
    unittest.main()
