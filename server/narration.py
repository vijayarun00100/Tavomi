"""Speak the verified findings with short, model-selected transitions."""

OPENINGS = {
    "plain": {"en": "", "ta": "", "hi": ""},
    "findings": {
        "en": "Here’s what your records show.",
        "ta": "உங்கள் பதிவுகளில் உள்ள தகவல் இதுதான்.",
        "hi": "आपके रिकॉर्ड में यह जानकारी मिली है।",
    },
    "another": {
        "en": "There’s another detail to look at.",
        "ta": "இன்னொரு தகவலையும் பார்க்கலாம்.",
        "hi": "एक और बात भी देख लेते हैं।",
    },
}


def valid_openings(value, count):
    return (
        isinstance(value, list)
        and len(value) == count
        and all(isinstance(item, str) and item in OPENINGS for item in value)
        and "another" not in value[:1]
        and "findings" not in value[1:]
    )


def narration(answer):
    language = answer.get("language", "en")
    sections = answer.get("sections", [])
    openings = answer.get("_narration")
    if not valid_openings(openings, len(sections)):
        if not any(section.get("_spoken") for section in sections):
            return ""
        openings = ["plain"] * len(sections)
    lines = []
    for opening, section in zip(openings, sections):
        lines.extend((OPENINGS[opening].get(language, ""), section.get("_spoken") or section.get("text")))
    return " ".join(filter(None, lines))
