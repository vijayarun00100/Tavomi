"""The agent loop: it gathers where money is, remembers the chat, and never throws away checked facts."""

import json
import unittest
from unittest.mock import patch

from server.evidence_agent import Investigation, investigate, parse_action
from server.finance import seed_case
from server.terminal import Terminal


def reply(action="terminal", **values):
    base = {"action": action, "ids": [], "offset": 0, "commands": [], "blocks": [], "followUps": [], "narration": [],
            **dict.fromkeys(("query", "document", "category", "direction", "start", "end", "holder"), "")}
    return json.dumps({**base, **values})


def run(replies, case=None, question="How much did we pay?"):
    seen = []

    def model(_config, _instructions, state, *_args, **_kwargs):
        seen.append(json.loads(state))
        return replies[min(len(seen), len(replies)) - 1]

    with patch("server.evidence_agent.request_topic_text", side_effect=model):
        answer = investigate({}, case or seed_case(), question, "en", {"payments": [], "document": None},
                             lambda *_: ([], False), lambda: True)
    return answer, seen


class MoneyMapTest(unittest.TestCase):
    def setUp(self):
        case = seed_case()
        document = case["documents"][0]["id"]
        base = case["transactions"][0]
        case["transactions"] += [
            {**base, "id": "lent", "name": "IMPS TO CHELLAM IYER", "amountPaise": 5000000, "direction": "debit", "category": "transfer", "status": "possible", "documentId": document},
            {**base, "id": "back", "name": "IMPS FROM CHELLAM IYER", "amountPaise": 1500000, "direction": "credit", "category": "transfer", "status": "possible", "documentId": document},
        ]
        self.terminal = Terminal(Investigation(case, "en", lambda *_: ([], False)))

    def items(self, command):
        fact = self.terminal.run(command)["fact"]
        return self.terminal.investigation.facts[fact]["items"]

    def test_money_given_to_a_person_shows_both_directions_with_a_next_step(self):
        item = next(item for item in self.items("estate") if item["title"] == "CHELLAM IYER")
        self.assertIn("₹50,000 paid, ₹15,000 received", item["detail"])
        self.assertIn("whether this was a loan", item["next"])
        self.assertEqual(sorted(item["transactionIds"]), ["back", "lent"])

    def test_words_narrow_the_list(self):
        groups = {item["group"] for item in self.items("estate person")}
        self.assertEqual(groups, {"Money sent to or received from a person"})
        self.assertGreater(len({item["group"] for item in self.items("estate")}), 1)

    def test_every_item_has_a_group_and_a_next_step(self):
        for item in self.items("estate"):
            self.assertTrue(item["group"] and item["next"] and item["title"])


class LoopTest(unittest.TestCase):
    def test_a_gathered_list_is_shown_even_if_the_answer_forgets_it(self):
        text = [{"type": "text", "text": "Here is what the records show: {f1.text}", "fact": "f1", "chart": ""}]
        answer, _ = run([reply(commands=["estate"]), reply("answer", blocks=text, ids=["f1"])])
        self.assertEqual([block["type"] for block in answer["blocks"]], ["text", "list"])

    def test_a_later_narrower_look_never_hides_what_the_full_list_found(self):
        text = [{"type": "text", "text": "Here is what the records show: {f1.text}", "fact": "f1", "chart": ""}]
        answer, _ = run([reply(commands=["estate", "estate gold"]), reply("answer", blocks=text, ids=["f1", "f2"])])
        listed = next(block for block in answer["blocks"] if block["type"] == "list")
        self.assertIn("Bank accounts", {item["group"] for item in listed["items"]})
        self.assertEqual(sum(bool(section.get("items")) for section in answer["sections"]), 1)

    def test_checked_facts_are_shown_instead_of_failing_when_the_model_loops(self):
        cite = reply(commands=["cite SELECT id FROM payments WHERE direction='debit'"])
        answer, _ = run([cite, cite, cite, cite])
        self.assertNotIn("_failure", answer)
        self.assertIn("₹43,980", answer["summary"])

    def test_a_sentence_inside_a_stats_block_is_still_an_answer(self):
        stats = [{"type": "stats", "text": "You paid {f1.total} in all", "fact": "f1", "chart": ""}]
        answer, _ = run([reply(commands=["cite SELECT id FROM payments WHERE direction='debit'"]), reply("answer", blocks=stats, ids=["f1", "p9"])])
        self.assertEqual([block["type"] for block in answer["blocks"]], ["text", "stats"])

    def test_the_sample_receipt_offer_stays_with_an_answer_about_that_payment(self):
        cite = reply(commands=["cite SELECT id FROM payments WHERE date='2026-07-05'"])
        text = [{"type": "text", "text": "This payment of {f1.total} has no receipt", "fact": "f1", "chart": ""}]
        answer, _ = run([cite, reply("answer", blocks=text, ids=["f1"])], question="Which payment needs a receipt?")
        self.assertTrue(any(section.get("offerSampleReceipt") for section in answer["sections"]))

    def test_a_lending_question_is_given_the_money_sent_to_people_before_the_model_starts(self):
        case = seed_case()
        base = case["transactions"][0]
        case["transactions"].append({**base, "id": "lent", "name": "IMPS TO CHELLAM IYER", "amountPaise": 5000000,
                                     "direction": "debit", "category": "transfer", "status": "possible"})
        for question in ("Did he lend money to anyone?", "Kisi ko udhaar diya tha kya?", "ஏதாவது கடன் இருக்கிறதா?"):
            _, seen = run([reply("clarify", query="date")], case, question)
            self.assertIn("CHELLAM IYER", json.dumps(seen[0]["history"]), question)

    def test_an_ordinary_question_gathers_nothing_in_advance(self):
        _, seen = run([reply("clarify", query="date")], question="Which payment needs a receipt?")
        self.assertEqual(seen[0]["history"], [])

    def test_identity_numbers_are_refused_without_asking_the_model(self):
        answer, seen = run([reply("clarify", query="date")], question="What is dad's PAN and Aadhaar number?")
        self.assertEqual(seen, [])
        self.assertIn("keeps PAN and Aadhaar numbers hidden", answer["summary"])

    def test_facts_survive_a_provider_that_stops_answering(self):
        cite = reply(commands=["cite SELECT id FROM payments WHERE direction='debit'"])
        answer, _ = run([cite, "", "", "", ""])
        self.assertIn("₹43,980", answer["summary"])

    def test_earlier_turns_of_the_chat_are_given_to_the_model(self):
        case = {**seed_case(), "answers": [{"question": "How much to the jeweller?", "summary": "You paid ₹6,000."}]}
        _, seen = run([reply("clarify", query="date")], case, "Which of those months has no receipt?")
        self.assertEqual(seen[0]["conversation"], [{"question": "How much to the jeweller?", "answer": "You paid ₹6,000."}])

    def test_a_tool_call_shaped_reply_is_understood(self):
        text = '<invoke:terminal> <parameter name="commands">["ls", "estate loan"]</parameter> </invoke>'
        self.assertEqual(parse_action(text)["commands"], ["ls", "estate loan"])


if __name__ == "__main__":
    unittest.main()
