"""Give the Tamil speech provider words for numbers on Tavomi's answers."""

import re
from datetime import date

from indic_numtowords import num2words

MONTHS = "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split()
MONTH_NUMBERS = {name: number for number, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
ISO_DATE = re.compile(r"(?<![\w/-])(\d{4})-(\d{2})-(\d{2})(?![\w/-])")
SHORT_DATE = re.compile(r"(?<![\w/-])(\d{1,2}) (" + "|".join(MONTH_NUMBERS) + r") (\d{4})(?![\w/-])", re.I)
RUPEES = re.compile(r"(?<!\w)([-−]?)(?:₹|INR\b|Rs\.?)\s*(\d+(?:,\d{2,3})*)(?:\.(\d{1,2}))?(?!\d|[.,]\d)", re.I)
MASKED = re.compile(r"•{2,}(\d{2,4})(?!\d)")
NUMBER = re.compile(r"(?<![₹\w./−-])([-−]?)(\d+(?:,\d{2,3})*)(?:\.(\d+))?(?![\w/-]|[.,]\d)")


def digits(value):
    return " ".join(integer(int(char)) for char in value)


def integer(value):
    if value >= 1_000_000_000:
        return digits(str(value))
    return num2words(value, lang="ta").replace("\u200c", "")


def spoken_date(match, year, month, day):
    try:
        value = date(int(year), int(month), int(day))
    except ValueError:
        return match[0]
    ordinal = integer(value.day).removesuffix("ு") + "ாம்"
    return f"{MONTHS[value.month - 1]} {ordinal} தேதி, {integer(value.year)}"


def currency(match):
    minus, whole, fraction = match.groups()
    rupees = int(whole.replace(",", ""))
    paise = int((fraction or "").ljust(2, "0"))
    units = []
    if rupees or not paise:
        units.append(("ஒரு" if rupees == 1 else integer(rupees)) + " ரூபாய்")
    if paise:
        units.append(("ஒரு" if paise == 1 else integer(paise)) + " பைசா")
    return ("மைனஸ் " if minus else "") + " ".join(units)


def quantity(match):
    minus, whole, fraction = match.groups()
    value = whole.replace(",", "")
    words = digits(value) if value.startswith("0") and len(value) > 1 else integer(int(value))
    if fraction:
        words += " புள்ளி " + digits(fraction)
    return ("மைனஸ் " if minus else "") + words


def spoken_numbers(text):
    # Replace dates and masked tails before treating other standalone digits as quantities.
    text = ISO_DATE.sub(lambda m: spoken_date(m, m[1], m[2], m[3]), text)
    text = SHORT_DATE.sub(lambda m: spoken_date(m, m[3], MONTH_NUMBERS[m[2].lower()], m[1]), text)
    text = RUPEES.sub(currency, text)
    text = MASKED.sub(lambda m: f"கடைசி இலக்கங்கள் {digits(m[1])}", text)
    return NUMBER.sub(quantity, text)
