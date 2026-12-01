"""Where the money is: what the records show the family may need to claim, close, repay or ask about.

The AI cannot be relied on to find all of it by searching, so code gathers the list the same way every time.
It only reports what the uploaded records say. A payment is a lead to check, never proof of a holding.
"""

import re

from .catalog import GUIDES
from .finance import guide_translation, inr, local_text, short_date
from .services import mask

MAX_ITEMS_PER_GROUP = 6
SHOWN_PER_GROUP = 2  # documents or payees listed before the rest are summed up in one line
ONE_OFF = 3  # a payee paid more often than this is routine spending, not an unexplained payment
EXCERPT = 150
PERSON = "Money sent to or received from a person"
OTHER = "Other large payments with no record yet"
HEAD_CHARACTERS = 400  # a document is classified by its name and opening lines, not by every word in it

# heading, words naming such a document, words naming such a payment, guide for the next step
GROUPS = (
    ("Bank accounts", r"statement|passbook|savings|current account", None, "bank"),
    ("Fixed deposits", r"fixed deposit|term deposit", r"\bFD\b|fixed deposit|term deposit", "bank"),
    ("Insurance", r"policy|insurance|assurance|premium receipt", r"insurance|premium|\bLIC\b", "insurance"),
    ("Mutual funds and shares", r"mutual fund|folio|demat", r"mutual fund|\bSIP\b|demat|dividend", "stocks"),
    ("Provident fund and pension", r"provident fund|\bPPF\b|\bEPF\b", r"provident|\bPPF\b|\bEPF\b|pension", "bank"),
    ("Gold or jewellery scheme", r"gold|jewell", r"gold|jewell", "gold"),
    ("Bank locker", r"locker", r"locker", "bank"),
    ("Property and rent", r"sale deed|rental agreement|rent agreement|property tax", r"property tax|rent received", None),
    ("Will and nomination", r"last will|testament|nomination|nominee form", None, None),
    ("Loans to repay", r"loan account|home loan|loan statement", r"\bEMI\b|home loan|loan repay", "debt"),
)
OWN_STATEMENT = r"statement|passbook|savings|current account"
# A statement belongs under a more specific heading when its words say so.
SPECIFIC = r"card statement|mutual fund|folio|provident|\bPPF\b|\bEPF\b|loan"
TO_A_PERSON = re.compile(r"^(?:imps|neft|rtgs|upi|transfer)?\s*(?:to|from)\s+(.+)$", re.I)
LARGE_PAISE = 10_000_00


# Questions where a missed search would mislead the family. Code gathers these before the AI starts.
ASKS = (
    (r"where.{0,40}money|money.{0,20}where|all (?:his|her|the) money|get (?:it|the money) back|retrieve|what did \w+ (?:own|have|leave)"
     r"|(?:list|find).{0,40}(?:account|polic|deposit|asset)|paisa kahan|panam.{0,30}enga|पैसा.{0,30}कहाँ|कहाँ.{0,30}पैसा|பணம்.{0,30}எங்க", []),
    (r"\b(?:owe[ds]?|owing|lent|lend|borrow\w*|debts?|loans?|udhaar|udhar|karz|kadan)\b|கடன்|कर्ज|कर्ज़|उधार", ["loan", "person"]),
    (r"insurance|\bpolicy\b|nominee|\bbima\b|காப்பீ|बीमा", ["insurance", "will"]),
    (r"locker|லாக்கர்|लॉकर", ["locker"]),
)


def asked_about(question):
    """The estate words a question calls for: [] for everything, or None when the AI should simply investigate."""
    return next((words for pattern, words in ASKS if re.search(pattern, question, re.I)), None)


def wanted_groups(words):
    """The headings a request such as "loan person" names. No words, or none that match, means all of them."""
    headings = [group[0] for group in GROUPS] + [PERSON, OTHER]
    asked = [word.lower().rstrip("s") for word in words if len(word) > 2 and not word.startswith("-")]
    found = [heading for heading in headings if any(word in heading.lower() for word in asked)]
    return set(found or headings)


def build(investigation, words=()):
    """A fact listing every lead with its source and next step. Never a total of what the family owns."""
    texts = {}
    for line in investigation.read_lines():
        texts.setdefault(line["document_id"], []).append(line)
    rows = sorted(investigation.rows.values(), key=lambda row: row["date"])
    language = investigation.language
    items, used_documents = [], set()
    wanted = wanted_groups(words)
    for heading, document_words, payment_words, guide in GROUPS:
        found = []
        for key, doc in investigation.documents.items():
            head = doc.get("name", "") + " " + " ".join(line["text"] for line in texts.get(key, ())[:3])[:HEAD_CHARACTERS]
            if key in used_documents or not document_words or not re.search(document_words, head, re.I):
                continue
            specific = re.search(SPECIFIC, head, re.I)
            if document_words == OWN_STATEMENT and specific or doc.get("kind") == "statement" and heading != "Bank accounts" and not specific:
                continue
            used_documents.add(key)
            found.append(document_item(doc, texts.get(key, ())))
        if heading == "Bank accounts" and found:
            found = [statements_item(found, rows, language)]
        found = summed(found, language)
        if payment_words:
            found += payment_items([row for row in rows if re.search(payment_words, row["name"], re.I)], language)[:SHOWN_PER_GROUP + 1]
        if heading in wanted:
            items += [{**item, "group": heading, "next": next_step(guide, language)} for item in found[:MAX_ITEMS_PER_GROUP]]
    people = person_items(rows, language)
    items += [{**item, "group": PERSON, "next": local_text(
        language, "Ask the family whether this was a loan, and look for a written note or messages.",
        "இது கடனா என்று குடும்பத்தில் கேளுங்கள். எழுத்துக் குறிப்பு அல்லது செய்திகளைத் தேடுங்கள்.",
        "परिवार से पूछें कि क्या यह उधार था। कोई लिखित नोट या संदेश ढूँढें।")} for item in people if PERSON in wanted]
    items += [{**item, "group": OTHER, "next": local_text(
        language, "Find the receipt or ask the payee what this was for.",
        "ரசீதைத் தேடுங்கள் அல்லது பணம் பெற்றவரிடம் காரணம் கேளுங்கள்.",
        "रसीद ढूँढें या पाने वाले से पूछें कि यह किस लिए था।")} for item in unexplained_items(rows, items + people, language) if OTHER in wanted]
    return fact(investigation, items, len(wanted) < len(GROUPS) + 2)


def excerpt(lines):
    """The opening words that carry a figure or a name, each sentence once."""
    interesting = [line["text"] for line in lines if re.search(r"INR|Rs\.?|₹|nominee|sum assured|deposit|policy|locker", line["text"], re.I)]
    if not interesting and len(lines) > 2:
        interesting = [lines[0]["text"], lines[-1]["text"]]  # a table: its headings and latest row
    sentences = dict.fromkeys(part.strip() for part in re.split(r"(?<=\.)\s+|\n", " ".join((interesting or [l["text"] for l in lines])[:3])) if part.strip())
    text = mask(" ".join(sentences))
    return text if len(text) <= EXCERPT else text[:EXCERPT].rsplit(" ", 1)[0] + " …"


def document_item(doc, lines):
    return {"title": mask(doc.get("name", "Record")), "detail": excerpt(lines),
            "documentId": doc["id"], "locator": lines[0]["locator"] if lines else "", "transactionIds": []}


def statements_item(found, rows, language):
    covered = [row for row in rows if row["documentId"] in {item["documentId"] for item in found}]
    names = ", ".join(item["title"] for item in found[:3]) + (" …" if len(found) > 3 else "")
    detail = f"{names} · {money_line(covered, language)}" if covered else names
    count = len(found)
    return {**found[0], "detail": detail, "title": local_text(
        language, f"{count} statement file{'s' if count != 1 else ''}", f"{count} அறிக்கைக் கோப்புகள்", f"{count} स्टेटमेंट फ़ाइलें")}


def summed(found, language):
    """Show a couple of files of a kind and sum up the rest, so twelve receipts do not bury the policy."""
    rest = found[SHOWN_PER_GROUP:]
    if len(rest) < 2:
        return found
    names = ", ".join(item["title"] for item in rest[:3])
    return found[:SHOWN_PER_GROUP] + [{**rest[0], "title": local_text(
        language, f"{len(rest)} more files", f"மேலும் {len(rest)} கோப்புகள்", f"{len(rest)} और फ़ाइलें"), "detail": names + " …"}]


def money_line(rows, language):
    paid = sum(row["amountPaise"] for row in rows if row["direction"] == "debit")
    received = sum(row["amountPaise"] for row in rows if row["direction"] == "credit")
    parts = []
    if paid:
        parts.append(local_text(language, f"{inr(paid)} paid", f"{inr(paid)} செலுத்தப்பட்டது", f"{inr(paid)} भुगतान"))
    if received:
        parts.append(local_text(language, f"{inr(received)} received", f"{inr(received)} பெறப்பட்டது", f"{inr(received)} प्राप्त"))
    span = short_date(rows[0]["date"])
    if len(rows) > 1:
        span += " – " + short_date(rows[-1]["date"])
    return f"{', '.join(parts)} · {len(rows)}× · {span}"


def payment_item(name, rows, language):
    return {"title": mask(name), "detail": money_line(rows, language), "documentId": rows[-1]["documentId"],
            "locator": rows[-1]["locator"], "transactionIds": [row["id"] for row in rows]}


def payment_items(rows, language):
    by_name = {}
    for row in rows:
        by_name.setdefault(row["name"], []).append(row)
    ordered = sorted(by_name.items(), key=lambda item: -sum(row["amountPaise"] for row in item[1]))
    return [payment_item(name, found, language) for name, found in ordered]


def person_items(rows, language):
    """Transfers to or from a named person, both directions together, so money that came back is visible."""
    people = {}
    for row in rows:
        match = TO_A_PERSON.match(row["name"])
        if match or row["category"] == "lent":
            people.setdefault((match[1] if match else row["name"]).strip(), []).append(row)
    return [payment_item(name, found, language) for name, found in people.items()][:MAX_ITEMS_PER_GROUP]


def unexplained_items(rows, listed, language):
    seen = {key for item in listed for key in item["transactionIds"]}
    times = {}
    for row in rows:
        times[row["name"]] = times.get(row["name"], 0) + 1
    large = [row for row in rows if row["direction"] == "debit" and row["amountPaise"] >= LARGE_PAISE and row["id"] not in seen
             and times[row["name"]] <= ONE_OFF and row.get("status") != "documented" and row["category"] in ("unknown", "transfer")]
    return payment_items(large, language)[:MAX_ITEMS_PER_GROUP]


def next_step(guide, language):
    if not guide:
        return local_text(language, "Ask a lawyer or the local office which steps apply. Keep the original safe.",
                          "எந்த நடைமுறை பொருந்தும் என்று வழக்கறிஞர் அல்லது அலுவலகத்தில் கேளுங்கள். அசல் ஆவணத்தைப் பாதுகாக்கவும்.",
                          "वकील या स्थानीय दफ़्तर से पूछें कि कौन-से कदम लागू हैं। मूल दस्तावेज़ संभालकर रखें।")
    contact, description, _ = GUIDES[guide]
    return f"{contact}: {guide_translation(guide, language, description)}"


def fact(investigation, items, narrowed):
    language = investigation.language
    groups = list(dict.fromkeys(item["group"] for item in items))
    summary = local_text(
        language, f"{', '.join(groups)}. Only the uploaded records are covered, so there may be more.",
        f"{', '.join(groups)}. பதிவேற்றிய ஆவணங்கள் மட்டுமே பார்க்கப்பட்டன, மேலும் இருக்கலாம்.",
        f"{', '.join(groups)}. केवल अपलोड किए गए रिकॉर्ड देखे गए हैं, और भी हो सकता है।",
    ) if items else local_text(
        language, "Nothing about this appears in the uploaded records yet. Add statements and any papers you find.",
        "பதிவேற்றிய ஆவணங்களில் கணக்கு, காப்பீடு, வைப்பு எதுவும் இல்லை. அறிக்கைகளைச் சேர்க்கவும்.",
        "अपलोड किए गए रिकॉर्ड में कोई खाता, पॉलिसी या जमा नहीं दिखा। स्टेटमेंट जोड़ें।")
    sources = {(item["documentId"], item["locator"]): {"documentId": item["documentId"], "locator": item["locator"], "label": item["title"]}
               for item in items if item["documentId"] in investigation.documents}
    if items and narrowed:
        summary = local_text(language, f"Here is what the records show for: {', '.join(groups)}. Each has its source and next step below. There may be more.",
                             f"{', '.join(groups)} பற்றி ஆவணங்களில் உள்ளவை கீழே, ஒவ்வொன்றுக்கும் ஆதாரமும் அடுத்த படியும் உள்ளது. மேலும் இருக்கலாம்.",
                             f"{', '.join(groups)} के बारे में रिकॉर्ड में यह मिला, हर एक का स्रोत और अगला कदम नीचे है। और भी हो सकता है।")
    return {"title": local_text(language, "Where the money shows up", "பணம் எங்கே தெரிகிறது", "पैसा कहाँ दिखता है"),
            "text": summary, "items": items, "citations": list(sources.values()),
            "transactionIds": list(dict.fromkeys(key for item in items for key in item["transactionIds"][:5]))[:60]}
