"""Spoken answers: only a person's own answer is read, and failures hand back to the device."""

import base64
import os
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import requests
from fastapi.testclient import TestClient

from server import app as server_app
from server import db, speech
from server.app import app


def upstream(status=200, content=b"mp3-bytes"):
    response = requests.Response()
    response.status_code = status
    response._content = content
    return response


class SpeechTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(
            patch.multiple(
                db, DSN=None, SQLITE=root / "db", FILES=root / "uploads", REDIS_URL=None
            )
        )
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "TAVOMI_INLINE_WORKER": "0",
                    "AI_PROVIDER": "local",
                    "SPEECH_PROVIDER": "TheVoice",
                    "THEVOICE_API_KEY": "fictional-speech",
                    "THEVOICE_MODEL": "",
                    "THEVOICE_VOICE": "",
                    "THEVOICE_VOICE_EN": "",
                    "THEVOICE_VOICE_TA": "",
                    "THEVOICE_VOICE_HI": "",
                },
            )
        )
        self.enterContext(patch.object(server_app, "guest_turns", Counter()))
        self.provider = self.enterContext(
            patch("server.speech.requests.post", return_value=upstream())
        )
        self.client = self.enterContext(TestClient(app))
        self.headers = self.guest()
        self.answer = self.ask("Which payment needs a receipt?")

    def guest(self):
        token = self.client.post("/api/session/demo").json()["token"]
        return {"Authorization": "Bearer " + token}

    def ask(self, question, language="en"):
        reply = self.client.post(
            "/api/action",
            headers=self.headers,
            json={"type": "ask", "requestId": str(uuid4()), "question": question, "language": language},
        ).json()
        return next(a for a in reply["answers"] if a["id"] == reply["answerId"])

    def read(self, headers=None, **body):
        return self.client.post(
            "/api/speech",
            headers=headers or self.headers,
            json={"answerId": self.answer["id"], **body},
        )

    def test_the_saved_answer_is_sent_with_the_key_and_returned_as_audio(self):
        reply = self.read()
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(base64.b64decode(reply.json()["audio"]), b"mp3-bytes")
        sent = self.provider.call_args.kwargs
        self.assertEqual(sent["json"]["input"], reply.json()["parts"][0])
        self.assertIn("Malligai Jewellers", sent["json"]["input"])
        self.assertNotIn("·", sent["json"]["input"])
        self.assertEqual(
            (sent["json"]["voice"], sent["json"]["seed"], sent["json"]["language"]),
            ("auto", 7, "en"),
        )
        self.assertEqual(sent["headers"]["Authorization"], "Bearer fictional-speech")
        self.assertFalse(sent["allow_redirects"])
        features = self.client.get("/api/features")
        self.assertEqual(features.json()["speechProvider"], "thevoice")
        self.assertNotIn("fictional-speech", features.text)

    def test_tamil_answer_speaks_the_correct_amount_and_date(self):
        self.answer = self.ask("Which payment needs a receipt?", "ta")
        self.assertIn("₹2,000", self.answer["summary"])
        response = self.read()
        self.assertEqual(response.status_code, 200)
        parts = response.json()["parts"]
        self.assertIn("ஜூலை ஐந்தாம் தேதி", " ".join(parts))
        payment = next(index for index, part in enumerate(parts) if "இரண்டாயிரம் ரூபாய்" in part)
        self.assertEqual(self.read(part=payment).status_code, 200)
        self.assertIn("இரண்டாயிரம் ரூபாய்", self.provider.call_args.kwargs["json"]["input"])

    def test_tamil_speech_preserves_paise_and_identifiers(self):
        text = speech.spoken_text({"language": "ta", "summary": (
            "5 Jul 2026 · ₹12,500.75 · −₹0.05 · 3 பதிவுகள் · TVM-G0705 · ••••4821"
        )})
        self.assertIn("ஜூலை ஐந்தாம் தேதி", text)
        self.assertIn("பன்னிரண்டாயிரத்து ஐநூறு ரூபாய்", text)
        self.assertIn("எழுபத்து ஐந்து பைசா", text)
        self.assertIn("மைனஸ் ஐந்து பைசா", text)
        self.assertIn("மூன்று பதிவுகள்", text)
        self.assertIn("TVM-G0705", text)
        self.assertIn("கடைசி இலக்கங்கள் நான்கு எட்டு இரண்டு ஒன்று", text)

    def test_without_a_key_or_with_device_chosen_nothing_is_sent(self):
        for setting in ({"THEVOICE_API_KEY": ""}, {"SPEECH_PROVIDER": "device"}):
            with self.subTest(setting), patch.dict(os.environ, setting):
                self.assertIsNone(self.client.get("/api/features").json()["speechProvider"])
                self.assertEqual(self.read().status_code, 503)
                text = self.read(textOnly=True)
                self.assertEqual(text.status_code, 200)
                self.assertIn("Malligai Jewellers", " ".join(text.json()["parts"]))
        self.provider.assert_not_called()

    def test_saved_voice_overrides_and_fallback_follow_the_answer_language(self):
        for language in ("en", "ta", "hi"):
            override = f"THEVOICE_VOICE_{language.upper()}"
            self.answer = self.ask("Which payment needs a receipt?", language)
            for setting, expected in ((f"saved-{language}", f"saved-{language}"), (" ", "saved-default")):
                with self.subTest(language=language, setting=setting), patch.dict(
                    os.environ, {"THEVOICE_VOICE": "saved-default", override: setting}
                ):
                    self.assertEqual(self.read().status_code, 200)
                    body = self.provider.call_args.kwargs["json"]
                    self.assertEqual((body["language"], body["voice"]), (language, expected))
                    self.assertNotIn("seed", body)

    def test_only_the_callers_own_answer_can_be_read(self):
        self.assertEqual(self.read(self.guest()).status_code, 404)
        self.assertEqual(self.read(self.guest(), textOnly=True).status_code, 404)
        self.assertEqual(self.read(answerId="not-an-answer").status_code, 404)
        self.assertEqual(self.read(part=99).status_code, 404)
        self.assertEqual(self.read(part=-1).status_code, 422)
        self.assertEqual(self.read({"Authorization": "Bearer none"}).status_code, 401)
        self.provider.assert_not_called()

    def test_provider_failures_hand_back_to_the_device(self):
        for failure in (
            {"return_value": upstream(503)},
            {"return_value": upstream(429)},
            {"return_value": upstream(200, b"")},
            {"side_effect": requests.Timeout()},
        ):
            self.provider.configure_mock(return_value=None, side_effect=None)
            self.provider.configure_mock(**failure)
            self.assertEqual(self.read().status_code, 503, failure)

    def test_guests_have_a_voice_limit(self):
        with patch.object(server_app, "GUEST_SPEECH_PARTS", 2):
            self.assertEqual([self.read().status_code for _ in range(3)], [200, 200, 429])

    def test_text_is_masked_and_split_between_sentences(self):
        sentence = "The payment to the jeweller on 5 July has no receipt yet. "
        answer = {
            "changeNote": "Call 9876543210.",
            "summary": sentence * 12 + "Account number 123456789012.",
        }
        parts = speech.spoken_parts(answer)
        spoken = " ".join(parts)
        self.assertEqual(spoken, speech.spoken_text(answer))
        self.assertNotIn("9876543210", spoken)
        self.assertNotIn("123456789012", spoken)
        self.assertNotIn("•", spoken)
        self.assertLessEqual(len(parts[0]), speech.FIRST_PART)
        self.assertTrue(all(len(part) <= speech.LATER_PART for part in parts))
        self.assertTrue(parts[0].endswith("."))
        run_on = speech.spoken_parts({"summary": "word " * 200})
        self.assertTrue(all(len(part) <= speech.LATER_PART for part in run_on))
        self.assertEqual(" ".join(run_on).split(), ["word"] * 200)


if __name__ == "__main__":
    unittest.main()
