"""Answers read aloud by a speech service. Without one the app uses the device's voice."""

import logging
import os
import re

import requests

from .narration import narration
from .services import LANGUAGES, mask
from .spoken_numbers import spoken_numbers

TIMEOUT = (3, 20)  # connect, then read
# A short first part starts playing sooner; the rest is fetched while it plays.
FIRST_PART, LATER_PART = 160, 300
# Reuse a seed for repeat requests with the same input.
SEEDS = {"en": 7, "ta": 7, "hi": 11}
SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


class SpeechError(RuntimeError):
    pass


def spoken_text(answer):
    """Read the current verified findings and any evidence update in the answer's language."""
    findings = narration(answer) or answer.get("summary") or " ".join(
        section.get("text", "") for section in answer.get("sections", [])
    )
    if answer.get("generalGuidance"):
        findings += " " + " ".join(section.get("text", "") for section in answer.get("sections", []))
    coverage = (answer.get("coverage") or {}).get("notice")
    text = mask(" ".join(filter(None, [answer.get("changeNote"), findings, coverage])))
    language = answer.get("language", "en")
    if language in LANGUAGES:
        text = spoken_numbers(text, language)
    text = text.replace(" · ", ", ").replace("•", "")
    return " ".join(text.split())


def split_long(sentence, limit):
    """Break a sentence that is longer than a part, between words."""
    words, piece = sentence.split(), ""
    for word in words:
        if piece and len(piece) + len(word) >= limit:
            yield piece
            piece = ""
        piece = f"{piece} {word}".strip()
    if piece:
        yield piece


def spoken_parts(answer):
    """Whole sentences grouped into parts, the first one short."""
    parts = []
    for sentence in SENTENCE_END.split(spoken_text(answer)):
        for piece in split_long(sentence, FIRST_PART):
            limit = FIRST_PART if len(parts) == 1 else LATER_PART
            if parts and len(parts[-1]) + len(piece) < limit:
                parts[-1] += " " + piece
            else:
                parts.append(piece)
    return parts


def speech_body(name, model, text, language):
    """The OpenAI-style speech request, plus what a provider adds to it."""
    voice = os.getenv(f"{name.upper()}_VOICE", "").strip()
    if name == "thevoice" and language in LANGUAGES:
        voice = os.getenv(f"THEVOICE_VOICE_{language.upper()}", "").strip() or voice
    body = {"model": model, "input": text, "voice": voice or "auto", "response_format": "mp3"}
    if name == "thevoice":
        # num_step 16 is about twice as fast as the default.
        body.update(language=language, num_step=16)
        if not voice:
            body["seed"] = SEEDS.get(language, SEEDS["en"])
    return body


def synthesize(config, text, language):
    name, url, key, model = config
    try:
        response = requests.post(
            url,
            json=speech_body(name, model, text, language),
            headers={"Authorization": f"Bearer {key}", "User-Agent": "Tavomi/1.0"},
            timeout=TIMEOUT,
            allow_redirects=False,
        )
    except requests.RequestException as error:
        logging.warning("Speech request failed (%s)", type(error).__name__)
        raise SpeechError from error
    if response.status_code != 200 or not response.content:
        # The status only: the text being read is the family's.
        logging.warning("Speech request failed with status %s", response.status_code)
        raise SpeechError
    return response.content
