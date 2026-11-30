"""Spell the numbers in Tavomi's answers for speech."""

import re
from datetime import date

from indic_numtowords import num2words

MONTHS = {
    "en": "January February March April May June July August September October November December".split(),
    "ta": "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split(),
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
}
WORDS = {
    "en": ("minus", "point", "last digits", "one", "rupee", "rupees", "paisa", "paise"),
    "ta": ("மைனஸ்", "புள்ளி", "கடைசி இலக்கங்கள்", "ஒரு", "ரூபாய்", "ரூபாய்", "பைசா", "பைசா"),
    "hi": ("माइनस", "दशमलव", "आखिरी अंक", "एक", "रुपया", "रुपये", "पैसा", "पैसे"),
}
MONTH_NUMBERS = {name: number for number, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
ISO_DATE = re.compile(r"(?<![\w/-])(\d{4})-(\d{2})-(\d{2})(?![\w/-])")
SHORT_DATE = re.compile(r"(?<![\w/-])(\d{1,2}) (" + "|".join(MONTH_NUMBERS) + r") (\d{4})(?![\w/-])", re.I)
RUPEES = re.compile(r"(?<!\w)([-−]?)(?:₹|INR\b|Rs\.?)\s*(\d+(?:,\d{2,3})*)(?:\.(\d{1,2}))?(?!\d|[.,]\d)", re.I)
MASKED = re.compile(r"•{2,}(\d{2,4})(?!\d)")
NUMBER = re.compile(r"(?<![₹\w./−-])([-−]?)(\d+(?:,\d{2,3})*)(?:\.(\d+))?(?![\w/-]|[.,]\d)")


def digits(value, language):
    return " ".join(integer(int(char), language) for char in value)


def integer(value, language):
    if value >= 1_000_000_000:
        return digits(str(value), language)
    return num2words(value, lang=language).replace("\u200c", "")


def spoken_date(match, year, month, day, language):
    try:
        value = date(int(year), int(month), int(day))
    except ValueError:
        return match[0]
    day_words = integer(value.day, language)
    month_name = MONTHS[language][value.month - 1]
    year_words = integer(value.year, language)
    if language == "ta":
        ordinal = day_words.removesuffix("ு") + "ாம்"
        return f"{month_name} {ordinal} தேதி, {year_words}"
    return f"{day_words} {month_name} {year_words}"


def currency(match, language):
    minus, whole, fraction = match.groups()
    rupees = int(whole.replace(",", ""))
    paise = int((fraction or "").ljust(2, "0"))
    negative, _, _, one, rupee, rupee_plural, paisa, paisa_plural = WORDS[language]
    units = []
    if rupees or not paise:
        units.append(f"{one} {rupee}" if rupees == 1 else f"{integer(rupees, language)} {rupee_plural}")
    if paise:
        units.append(f"{one} {paisa}" if paise == 1 else f"{integer(paise, language)} {paisa_plural}")
    return (negative + " " if minus else "") + " ".join(units)


def quantity(match, language):
    minus, whole, fraction = match.groups()
    value = whole.replace(",", "")
    negative, point, *_ = WORDS[language]
    words = digits(value, language) if value.startswith("0") and len(value) > 1 else integer(int(value), language)
    if fraction:
        words += f" {point} " + digits(fraction, language)
    return (negative + " " if minus else "") + words


def spoken_numbers(text, language):
    # Replace dates and masked tails before treating other standalone digits as quantities.
    text = ISO_DATE.sub(lambda m: spoken_date(m, m[1], m[2], m[3], language), text)
    text = SHORT_DATE.sub(lambda m: spoken_date(m, m[3], MONTH_NUMBERS[m[2].lower()], m[1], language), text)
    text = RUPEES.sub(lambda m: currency(m, language), text)
    text = MASKED.sub(lambda m: f"{WORDS[language][2]} {digits(m[1], language)}", text)
    return NUMBER.sub(lambda m: quantity(m, language), text)
