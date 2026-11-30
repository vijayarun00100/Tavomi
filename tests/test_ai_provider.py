"""Verify text provider routing without sending records or credentials upstream."""

import json
import os
import unittest
from unittest.mock import patch

from PIL import Image
from requests import Response, Timeout

from server import services
from server.finance import build_answer, seed_case

TOPIC_TEXT = json.dumps(
    {"topics": [None, {"key": "other", "heading": "Other"}, {"key": "gold", "heading": "Gold"}]}
)
MASKED_INPUT = {"question": "Gold for [PAN hidden]?", "previous": "[email hidden]"}


class AIProviderTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, clear=True))

    def capture_topic_request(self, provider, payload):
        response = Response()
        response.status_code = 200
        response._content = json.dumps(payload).encode()
        with (
            patch.dict(
                os.environ,
                AI_PROVIDER=provider,
                GLOO_API_KEY="fictional-gloo",
                GROQ_API_KEY="fictional-groq",
            ),
            patch("requests.adapters.HTTPAdapter.send", return_value=response) as send,
        ):
            self.assertEqual(services.features()["aiProvider"], provider)
            topics = services.plan_topics("Gold for ABCDE1234F?", ["gold"], "me@example.com")
        self.assertEqual(topics, [("gold", "Gold")])
        send.assert_called_once()
        request = send.call_args.args[0]
        self.assertEqual(request.headers["Authorization"], f"Bearer fictional-{provider}")
        return request

    def test_gloo_reads_the_final_responses_message(self):
        payload = {
            "status": "completed",
            "output": [
                {"type": "reasoning"},
                {
                    "type": "message",
                    "phase": "commentary",
                    "content": [{"type": "output_text", "text": "Checking the topic."}],
                },
                {
                    "type": "message",
                    "phase": "final_answer",
                    "content": [{"type": "output_text", "text": TOPIC_TEXT}],
                },
            ],
        }
        request = self.capture_topic_request("gloo", payload)
        self.assertEqual(request.url, "https://platform.ai.gloo.com/ai/v2/direct/responses")
        body = json.loads(request.body)
        self.assertEqual(body["model"], "gloo-openai-gpt-6-luna")
        self.assertIn("Identify the requested finance topics", body["instructions"])
        self.assertEqual(json.loads(body["input"]), MASKED_INPUT)
        output_format = body["text"]["format"]
        self.assertEqual(output_format["type"], "json_schema")
        self.assertTrue(output_format["strict"])
        self.assertNotIn("response_format", body)

    def test_groq_uses_chat_completions(self):
        payload = {"choices": [{"message": {"content": TOPIC_TEXT}}]}
        request = self.capture_topic_request("groq", payload)
        self.assertEqual(request.url, "https://api.groq.com/openai/v1/chat/completions")
        body = json.loads(request.body)
        self.assertEqual(body["model"], "openai/gpt-oss-20b")
        self.assertEqual(json.loads(body["messages"][1]["content"]), MASKED_INPUT)
        output_format = body["response_format"]
        self.assertEqual(output_format["type"], "json_schema")
        self.assertTrue(output_format["json_schema"]["strict"])

    def test_gloo_ignores_an_incomplete_response(self):
        os.environ["GLOO_API_KEY"] = "fictional-gloo"
        part = {
            "type": "output_text",
            "text": TOPIC_TEXT,
        }
        output = [{"type": "message", "content": [part]}]
        with patch(
            "server.services.post_json",
            return_value={"status": "incomplete", "output": output},
        ):
            self.assertEqual(services.plan_topics("Gold?", ["gold"]), [])

    def test_vision_uses_configured_model_and_preserves_unreadable_result(self):
        config = ("gloo", "test-url", "fictional-gloo", "configured-vision-model")
        response = {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": "UNREADABLE"}],
                }
            ],
        }
        with (
            patch("server.services.gloo_vision_models", return_value={config[3]}),
            patch("server.services.post_json", return_value=response) as post,
        ):
            self.assertEqual(
                services.read_hosted_image(config, Image.new("RGB", (10, 10))), ""
            )
        body = post.call_args.args[2]
        self.assertEqual(body["model"], config[3])
        image = body["input"][0]["content"][1]
        self.assertEqual(image["type"], "input_image")
        self.assertTrue(image["image_url"].startswith("data:image/jpeg;base64,"))

    def test_automatic_selection_and_explicit_local_mode(self):
        self.assertIsNone(services.features()["aiProvider"])
        os.environ["GLOO_API_KEY"] = "fictional-gloo"
        self.assertEqual(services.features()["aiProvider"], "gloo")
        os.environ["GROQ_API_KEY"] = "fictional-groq"
        self.assertEqual(services.features()["aiProvider"], "groq")
        with (
            patch.dict(os.environ, AI_PROVIDER="local"),
            patch("server.services.post_json") as send,
        ):
            self.assertIsNone(services.features()["aiProvider"])
            self.assertEqual(services.plan_topics("Gold?", ["gold"]), [])
            send.assert_not_called()

    def test_planned_headings_never_use_the_model_wording(self):
        os.environ["GROQ_API_KEY"] = "fictional-groq"
        planned = json.dumps(
            {
                "topics": [
                    {"key": "gold", "heading": "paisa"},
                    {"key": "recurring", "heading": "har mahine"},
                ]
            }
        )
        reply = {"choices": [{"message": {"content": planned}}]}
        with patch("server.services.post_json", return_value=reply) as send:
            answer = build_answer(
                seed_case(), "Appa ne gold scheme ka paisa har mahine diya kya?"
            )
        send.assert_called_once()
        self.assertEqual(
            [s["title"] for s in answer["sections"]],
            ["Gold scheme", "Har mahine"],  # the person's own words, never the model's "paisa"
        )

    def test_unavailable_provider_uses_the_local_finance_answer(self):
        question = "Show the jeweller payments breakdown"
        expected = build_answer(seed_case(), question, use_model=False)
        with (
            patch.dict(os.environ, GLOO_API_KEY="fictional-gloo", GLOO_MODEL="test-model"),
            patch("server.services.post_json", side_effect=Timeout()) as send,
        ):
            answer = build_answer(seed_case(), question)
        send.assert_called_once()
        self.assertEqual(send.call_args.args[2]["model"], "test-model")
        self.assertEqual(answer["sections"], expected["sections"])
