"""Check the Wispr-only voice API without transmitting any audio or credentials."""

import base64
import io
import json
import os
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import requests
from fastapi.testclient import TestClient

from server import db, services
from server.app import app


def wav(frames=160, rate=16000, sample=b"\x01\0"):
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, rate, frames, "NONE", "not compressed"))
        audio.writeframes(sample * frames)
    return output.getvalue()


def upstream(status=200, body=None):
    response = requests.Response()
    response.status_code = status
    response.request = requests.Request("POST", services.WISPR_URL).prepare()
    response._content = json.dumps(
        {"text": "Test dictation."} if body is None else body
    ).encode()
    return response


class VoiceProviderTest(unittest.TestCase):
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
                    "WISPR_API_KEY": "fictional-wispr",
                    "AI_PROVIDER": "groq",
                    "GROQ_API_KEY": "fictional-text",
                    "SARVAM_API_KEY": "fictional-alternate",
                    "TAVOMI_VOICE_PROVIDER": "groq",
                },
            )
        )
        self.send = self.enterContext(
            patch("requests.adapters.HTTPAdapter.send", return_value=upstream())
        )
        self.text_service = self.enterContext(patch("server.services.post_json"))
        self.client = self.enterContext(TestClient(app))
        token = self.client.post("/api/session/demo").json()["token"]
        self.headers = {"Authorization": "Bearer " + token, "Content-Type": "audio/wav"}

    def record(self, clip=None, language="en", provider="wispr"):
        params = {"language": language}
        if provider is not None:
            params["provider"] = provider
        return self.client.post(
            "/api/voice",
            params=params,
            headers=self.headers,
            content=wav() if clip is None else clip,
        )

    def test_only_a_wispr_key_enables_dictation(self):
        for key in ("", "  ", "fictional-wispr"):
            for stale_setting in ("auto", "groq", "sarvam", "wispr"):
                with (
                    self.subTest(key_present=bool(key.strip()), setting=stale_setting),
                    patch.dict(
                        os.environ,
                        WISPR_API_KEY=key,
                        TAVOMI_VOICE_PROVIDER=stale_setting,
                    ),
                ):
                    public = self.client.get("/api/features")
                    enabled = bool(key.strip())
                    self.assertEqual(public.json()["wispr"], enabled)
                    self.assertEqual(
                        public.json()["voiceProvider"], "wispr" if enabled else None
                    )
                    self.assertEqual(
                        public.json()["voiceMaxSeconds"], 360 if enabled else None
                    )
                    self.assertTrue(public.json()["groq"])
                    self.assertFalse(public.json().get("sarvam"))
                    self.assertNotIn("fictional-wispr", public.text)
                    if not enabled:
                        self.assertEqual(self.record().status_code, 503)
        self.send.assert_not_called()
        self.text_service.assert_not_called()

    def test_wispr_rest_contract_preserves_wav_header_and_language(self):
        clip = wav(1600)
        self.send.return_value = upstream(
            200, {"text": "  நகை scheme  ", "detected_language": "ta"}
        )
        for language, provider in (("ta", "wispr"), ("hi", "wispr"), ("en", None)):
            with self.subTest(language=language):
                reply = self.record(clip, language, provider)
                self.assertEqual(
                    reply.json(), {"text": "நகை scheme", "provider": "wispr"}
                )
                req = self.send.call_args.args[0]
                self.assertEqual(
                    req.url, "https://platform-api.wisprflow.ai/api/v1/dash/api"
                )
                self.assertEqual(req.method, "POST")
                self.assertEqual(req.headers["Content-Type"], "application/json")
                self.assertEqual(req.headers["Authorization"], "Bearer fictional-wispr")
                body = json.loads(req.body)
                self.assertEqual(set(body), {"audio", "language"})
                self.assertEqual(body["language"], [language])
                self.assertEqual(base64.b64decode(body["audio"], validate=True), clip)
        self.text_service.assert_not_called()

    def test_stale_provider_pins_and_invalid_recordings_never_leave_the_api(self):
        for other in ("groq", "sarvam", "browser", "device"):
            self.assertEqual(self.record(provider=other).status_code, 409)
        self.assertEqual(self.client.post("/api/voice", content=wav()).status_code, 401)
        for clip in (
            b"",
            b"bad",
            wav(0),
            wav(rate=8000),
            wav(360 * 16000 + 1),
            wav()[:-2],
            wav(sample=b"\0\0"),
        ):
            self.assertEqual(self.record(clip).status_code, 422)
        self.assertEqual(self.record(language="unsupported").status_code, 422)
        self.send.assert_not_called()
        self.text_service.assert_not_called()

    def test_upstream_errors_are_sanitized_without_redirects_or_fallback(self):
        for remote, expected in (
            (307, 503),
            (400, 422),
            (401, 503),
            (402, 402),
            (403, 503),
            (413, 413),
            (429, 429),
            (500, 503),
        ):
            with self.subTest(remote=remote):
                response = upstream(remote, {"detail": "fictional-private-error"})
                response.headers["Location"] = "https://example.invalid/alternate"
                self.send.return_value = response
                self.send.reset_mock()
                reply = self.record()
                self.assertEqual(reply.status_code, expected)
                self.assertNotIn("fictional-private", reply.text)
                self.assertNotIn("fictional-wispr", reply.text)
                self.send.assert_called_once()
        for exc, expected in (
            (requests.Timeout(), 504),
            (requests.ConnectionError(), 503),
        ):
            self.send.side_effect = exc
            self.assertEqual(self.record().status_code, expected)
        self.text_service.assert_not_called()

    def test_unreadable_responses_and_empty_transcripts(self):
        self.send.return_value = upstream(200, {"text": "  "})
        self.assertEqual(self.record().status_code, 422)
        for payload in (b"invalid", b"[]", b"{}", b'{"text":false}'):
            self.send.return_value = upstream()
            self.send.return_value._content = payload
            self.assertEqual(self.record().status_code, 502)
        self.text_service.assert_not_called()

    def test_groq_text_interpretation_still_uses_its_chat_endpoint(self):
        self.text_service.return_value = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {"topics": [{"key": "gold", "heading": "Gold"}]}
                        )
                    }
                }
            ]
        }
        self.assertEqual(
            services.plan_topics("Show fictional gold records", ["gold"]),
            [("gold", "Gold")],
        )
        self.assertEqual(
            self.text_service.call_args.args[0],
            "https://api.groq.com/openai/v1/chat/completions",
        )
        self.send.assert_not_called()
