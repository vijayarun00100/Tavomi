"""Case-scoped evidence matching and reproducible financial answers."""

import json
import os
import re
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from . import first_steps, fixtures
from .catalog import BRANDS, GUIDES, LABELS, TOPICS
from .ingest import read_upload
from .services import mask, plan_topics

demo_file = fixtures.demo_file
# Answers spell out individual payments only while there are this few of them.
NOTED_ROWS = 3
# The sample receipts a guest can add, by their position in fixtures.RECEIPTS.
DEMO_RECEIPTS = {"july": 2, "mismatch": 3}
# Someone with no particular question yet gets an overview instead of a search.
UNSURE_WHERE_TO_START = r"(?:don[’']?t|do not) know where to start|not sure where to start|where (?:do|should) I (?:start|begin)|enga start|enga arambikka|எங்கே தொடங்க|எங்கிருந்து ஆரம்பிக்க|कहाँ से शुरू|कहां से शुरू"
EVIDENCE_REQUEST = r"(?:missing|need(?:s)?|lacks?) (?:an? |the )?(?:supporting |itemised )?(?:receipt|evidence|proof)|(?:receipt|evidence|record|proof).*?(?:missing|to look for|look for next)|what (?:would|could) (?:confirm|prove)|(?:ரசீது|ரசீதை|ஆதாரம்).*?(?:இல்லை|தேட|காணவில்லை)|(?:रसीद|सबूत|प्रमाण).*?(?:गायब|नहीं|ढूंढ|ढूँढ|खोज)"
GUIDE_REQUEST = r"(?:what|which).*\b(?:take|need|documents?)\b|\bdocuments? (?:for|required|needed)\b|bring|claim|how (?:to|do I).*file|complain|file a case|contact|next step|checklist|prepare.*note|visit note|whom|என்ன.*எடு|ஆவணங்கள்|யாரை|எப்படி|எடுத்து|புகார்|दावा|दस्तावेज|शिकायत|किससे|क्या ले"
CATEGORY_COMMAND = r"categori[sz]e|classify|(?:label|mark|tag).+\bas\b|வகைப்படுத்த|வகை மாற்ற|श्रेणी बदल|श्रेणी में"
# Questions about what a file holds, answered from its extracted fields.
DOCUMENT_NOUN = r"document|file|statement|receipt|payslip|notice|letter|upload|ஆவண|கோப்பு|ரசீது|அறிக்கை|दस्तावे|फ़ाइल|फाइल|रसीद|स्टेटमेंट"
CONTENT_ASK = r"contain|what (?:kind of |type of |sort of )?(?:document|file) (?:is|was|did)|what(?:'s| is) (?:this|that|the) (?:document|file|statement|receipt)|என்ன ஆவணம்|என்ன கோப்பு|कौन ?सा दस्तावे|क्या दस्तावे|what(?:'s| is| are)? (?:in|inside)|what (?:does|do) .{0,60}(?:say|show|include|have)|summar|what did i (?:upload|add)|tell me about|என்ன இருக்க|என்ன உள்ள|சுருக்க|क्या (?:है|लिखा)|सारांश"
LARGEST_ASK = r"\b(?:biggest|largest|highest|maximum)\b|மிகப்பெரிய|அதிக தொகை|सबसे बड़|सबसे ज़्यादा|सबसे ज्यादा"
CHECK_ASK = r"worr|should (?:i|we) (?:check|look|follow)|what (?:to|should (?:i|we)) check|needs? (?:attention|checking|following)|unexplained|suspicious|எதைச் சரிபார்க்க|கவனிக்க வேண்ட|किसकी जाँच|क्या जाँच"
REFERS_TO_RECORD = r"\b(?:this|that|it)\b|இந்த|இது|அந்த|यह|इस|वह"
__all__ = [
    "DEMO_RECEIPTS",
    "add_demo_receipt",
    "build_answer",
    "demo_file",
    "mask",
    "read_upload",
    "reconcile",
    "seed_case",
]


def inr(paise):
    number, fraction = divmod(abs(int(paise)), 100)
    last = str(number)[-3:]
    prefix = str(number)[:-3]
    while prefix:
        last = prefix[-2:] + "," + last
        prefix = prefix[:-2]
    return (
        ("−" if paise < 0 else "")
        + "₹"
        + last
        + (f".{fraction:02d}" if fraction else "")
    )


def badge(label, reason, next_step=None):
    return {"label": label, "reason": reason, "next": next_step or ""}


def strong_ref(row):
    key = row.get("referenceKey") or ""
    raw = str(row.get("reference", "")).strip().upper()
    return {v for v in (key, raw if len(raw) >= 6 and "•" not in raw else "") if v}


def directory(state):
    result = []
    if state.get("isSampleCase") or any(
        d.get("id") == fixtures.BANK for d in state.get("documents", [])
    ):
        result.append(
            {
                "identifier": fixtures.SHOP_VPA,
                "name": fixtures.SHOP,
                "source": "Fictional merchant register",
                "verified": False,
                "reviewed": "2026-11-27",
            }
        )
    path = os.getenv("TAVOMI_DIRECTORY")
    if path:
        try:
            entries = json.loads(Path(path).read_text())
            for entry in entries:
                if all(
                    isinstance(entry.get(k), str) and entry[k]
                    for k in ("identifier", "name", "source", "reviewed")
                ) and entry["source"].startswith("https://"):
                    result.append(entry)
        except (ValueError, OSError, TypeError, AttributeError):
            pass
    return result


def same_payee(doc, item, row):
    if item.get("partyId") and row.get("partyId"):
        return item["partyId"].casefold() == row["partyId"].casefold()
    if item.get("name"):
        return item["name"].casefold() == row["name"].casefold()
    # Uploaded receipts have no payee field, so look for the name in their text.
    return row["name"].casefold() in doc.get("preview", "").casefold()


def near_misses(row, documents):
    """Receipt lines that look like this payment but carry another reference."""
    refs = strong_ref(row)
    return [
        (doc, item)
        for doc in documents
        for item in doc.get("lines", [])
        if refs
        and strong_ref(item)
        and not refs & strong_ref(item)
        and item["amountPaise"] == row["amountPaise"]
        and (not item.get("date") or item["date"] == row["date"])
        and same_payee(doc, item, row)
        and compatible_identity(row, item)
    ]


def compatible_identity(row, item):
    return all(
        not row.get(key)
        or not item.get(key)
        or row[key].casefold() == item[key].casefold()
        for key in ("holder", "partyId", "name")
    )


def case_for_selection(case, selected):
    """Keep selected ledger rows and the structured evidence tied to those rows."""
    if not selected or case.get("_selectionScoped"):
        return case
    chosen = set(selected)
    rows = [row for row in case.get("transactions", []) if row["id"] in chosen]
    documents = {doc["id"]: doc for doc in case.get("documents", [])}
    source_ids, receipt_lines = set(), set()
    for row in rows:
        source_ids.add(row.get("documentId"))
        for source in row.get("evidence", []):
            doc_id = source["documentId"]
            source_ids.add(doc_id)
            for line in documents.get(doc_id, {}).get("lines", []):
                if (
                    line.get("locator") == source.get("locator")
                    and line["amountPaise"] == row["amountPaise"]
                    and strong_ref(line) & strong_ref(row)
                    and (not line.get("date") or line["date"] == row["date"])
                    and compatible_identity(row, line)
                ):
                    receipt_lines.add(id(line))
        candidates = [documents[source["documentId"]] for source in row.get("nearMisses", [])
                      if source["documentId"] in documents]
        for doc, line in near_misses(row, candidates):
            source_ids.add(doc["id"])
            receipt_lines.add(id(line))
    return {
        **case,
        "_selectionScoped": True,
        "transactions": rows,
        "documents": [
            {**doc, "_selectionScoped": True,
             "lines": [line for line in doc.get("lines", []) if id(line) in receipt_lines]}
            for doc in documents.values() if doc["id"] in source_ids
        ],
        "answers": [a for a in case.get("answers", []) if set(a.get("selectedIds") or ()) == chosen],
    }


def reconcile(state):
    documents = state.get("documents", [])
    txs = state.get("transactions", [])
    # Different uploads can include the same payment. A date and amount alone
    # are not a unique payment key, even when the recipient is the same.
    known, unique = {}, []
    for row in txs:
        ref = row.get("referenceKey") or (
            row.get("reference") if "•" not in row.get("reference", "") else ""
        )
        key = (
            ref,
            row["direction"],
            row["amountPaise"],
            row["date"],
            row["name"].casefold(),
            row.get("holder", "").casefold(),
        )
        if (
            ref
            and len(ref) >= 6
            and key in known
            and row["documentId"] != known[key]["documentId"]
        ):
            target = known[key]
            extra = {
                "documentId": row["documentId"],
                "locator": row["locator"],
                "label": "Overlapping statement",
            }
            others = target.setdefault("additionalSources", [])
            if extra not in others:
                others.append(extra)
            continue
        known[key] = row
        unique.append(row)
    txs = state["transactions"] = unique
    parties = directory(state)
    evidence = {t["id"]: [] for t in txs}
    for doc in documents:
        for item in doc.get("lines", []):
            refs = strong_ref(item)
            matches = [
                t
                for t in txs
                if refs.intersection(strong_ref(t))
                and (item.get("category") != "salary" or t["direction"] == "credit")
                and t["amountPaise"] == item["amountPaise"]
                and (not item.get("date") or t["date"] == item["date"])
                and compatible_identity(t, item)
            ]
            if len(matches) == 1 and item.get("category") in LABELS:
                t = matches[0]
                evidence[t["id"]].append(
                    {
                        "documentId": doc["id"],
                        "locator": item["locator"],
                        "label": doc["name"],
                        "category": item["category"],
                    }
                )
    known_instalments = {
        (t["name"], t["amountPaise"], t["direction"])
        for t in txs
        if any(e["category"] == "gold" for e in evidence[t["id"]])
    }
    for t in txs:
        t["evidence"] = evidence[t["id"]] + t.get("additionalSources", [])
        categories = {s["category"] for s in evidence[t["id"]]}
        base = t.get("baseCategory", t.get("category", "unknown"))
        t.setdefault("baseCategory", base)
        badges = []
        candidates = [
            p
            for p in parties
            if p["identifier"].casefold() == (t.get("partyId") or "").casefold()
        ]
        if len(candidates) == 1:
            p = candidates[0]
            verified = (
                p.get("verified") is True
                and p.get("validUntil", "") >= date.today().isoformat()
            )
            badges.append(
                badge(
                    "Recipient verified"
                    if verified and t["direction"] == "debit"
                    else ("Sender verified" if verified else "Directory match"),
                    f"{p['name']} · {p['source']} · checked {p['reviewed']}. Exact payment identifier matched.",
                )
            )
        elif not candidates:
            for pattern, brand, source in BRANDS:
                if re.search(pattern, t["name"], re.IGNORECASE):
                    badges.append(
                        badge(
                            "Possible directory match",
                            f"The wording resembles {brand}. Brand directory source: {source} (checked 27 Nov 2026). Confirm the payment identifier with the institution.",
                        )
                    )
                    break
        t["documentedCategory"] = (
            next(iter(categories)) if len(categories) == 1 else None
        )
        if len(categories) > 1:
            t.update(category="unknown", status="conflict")
            badges.append(
                badge(
                    "Conflicting records",
                    "Linked records disagree about this payment. Review each original.",
                )
            )
        elif categories:
            cat = t["documentedCategory"]
            t.update(category=cat, status="documented")
            badges.append(
                badge(
                    LABELS[cat] + " documented",
                    "The linked record describes the purpose and matches this payment reference and amount.",
                )
            )
        elif t.get("familyCategory") in LABELS:
            t.update(category=t["familyCategory"], status="family")
        else:
            t.update(category=base, status="possible")
            label = (
                "Might be a dividend"
                if base == "dividend"
                or (
                    base == "stocks"
                    and re.search(r"\bdiv(?:idend)?\b", t["name"], re.IGNORECASE)
                )
                else (
                    "Purpose unknown"
                    if base == "unknown"
                    else {"debt": "Might be a loan payment", "transfer": "Might be a personal transfer"}.get(base, "Might be " + LABELS.get(base, base).lower())
                )
            )
            if (
                base == "unknown"
                and (t["name"], t["amountPaise"], t["direction"]) in known_instalments
            ):
                label = "Might be a scheme instalment"
            badges.append(
                badge(
                    label,
                    "The statement wording is a clue. A supporting document can establish the purpose.",
                )
            )
        misses = [] if evidence[t["id"]] else near_misses(t, documents)
        for doc, item in misses:
            badges.append(
                badge(
                    "Reference differs",
                    f"{doc['name']} shows the same amount, but its reference ({item['reference']}) differs from this payment's ({t['reference']}). It can't be confirmed as the same payment.",
                )
            )
        t["nearMisses"] = [
            {"documentId": doc["id"], "locator": item["locator"], "label": doc["name"]}
            for doc, item in misses
        ]
        if t.get("familyCategory"):
            badges.append(
                badge(
                    "Family note",
                    "Family category: "
                    + LABELS.get(t["familyCategory"], t["familyCategory"]),
                )
            )
        t["badges"] = badges
    return state


def seed_case():
    return reconcile(fixtures.seed_case())


def add_demo_receipt(state, which="july"):
    receipt = fixtures.receipt(DEMO_RECEIPTS[which])
    if all(d["id"] != receipt["id"] for d in state["documents"]):
        state["documents"].append(receipt)
    return reconcile(state)


def ordered_topics(q):
    hits = []
    for key, (title, pattern) in TOPICS.items():
        m = re.search(pattern, q, re.IGNORECASE)
        if m:
            heading = m[0].strip()
            verbs = ("div", "owe", "owed", "owes", "owing", "borrow", "borrowed")
            if len(heading) < 3 or heading.casefold() in verbs:
                heading = title
            hits.append((m.start(), key, heading[:1].upper() + heading[1:]))
    return [(k, h) for _, k, h in sorted(hits)]


MONTHS = {
    i + 1: re.compile(s, re.IGNORECASE)
    for i, s in enumerate(
        (
            r"\bjan(?:uary)?\b|ஜனவரி|जनवरी",
            r"\bfeb(?:ruary)?\b|பிப்ரவரி|फरवरी",
            r"\bmar(?:ch)?\b|மார்ச்|मार्च",
            r"\bapr(?:il)?\b|ஏப்ரல்|अप्रैल",
            r"\bmay\b|மே மாத|मई",
            r"\bjun(?:e)?\b|ஜூன்|जून",
            r"\bjul(?:y)?\b|ஜூலை|जुलाई",
            r"\baug(?:ust)?\b|ஆகஸ்ட்|अगस्त",
            r"\bsep(?:tember)?\b|செப்டம்பர்|सितंबर",
            r"\boct(?:ober)?\b|அக்டோபர்|अक्टूबर",
            r"\bnov(?:ember)?\b|நவம்பர்|नवंबर",
            r"\bdec(?:ember)?\b|டிசம்பர்|दिसंबर",
        )
    )
}


def date_filter(q, rows):
    months = sorted((p.search(q).start(), m) for m, p in MONTHS.items() if p.search(q))
    years = re.findall(r"\b(?:19|20)\d{2}\b", q)
    today = date.today()
    if re.search(r"last month|கடந்த மாத|पिछले महीने", q, re.IGNORECASE):
        prev = date.fromordinal(today.replace(day=1).toordinal() - 1)
        return [t for t in rows if t["date"].startswith(prev.strftime("%Y-%m"))]
    if re.search(r"last year|கடந்த ஆண்டு|पिछले साल", q, re.IGNORECASE):
        years = [str(today.year - 1)]
    if years:
        rows = [t for t in rows if t["date"][:4] in years]
    if months:
        allowed = {m for _, m in months}
        if len(months) == 2 and re.search(
            r"\b(?:to|through|between|until)\b|முதல்|से", q, re.IGNORECASE
        ):
            a, b = months[0][1], months[1][1]
            allowed = {((a - 1 + i) % 12) + 1 for i in range((b - a) % 12 + 1)}
        rows = [
            t
            for t in rows
            if t["date"][5:7].isdigit() and int(t["date"][5:7]) in allowed
        ]
    return rows


def repeated(rows):
    periods = {}
    for t in rows:
        key = (t["name"].casefold(), t["amountPaise"], t["direction"])
        periods.setdefault(key, set()).add(t["date"][:7])
    return {
        t["id"]
        for t in rows
        if len(periods[(t["name"].casefold(), t["amountPaise"], t["direction"])]) >= 2
    }


def local_text(lang, en, ta, hi):
    return {"ta": ta, "hi": hi}.get(lang, en)


def format_result(lang, rows, total, scope):
    count = len(rows)
    if not rows:
        return local_text(
            lang,
            "No matching entries in the records reviewed.",
            "பார்த்த ஆவணங்களில் பொருந்தும் பதிவுகள் இல்லை.",
            "देखे गए दस्तावेज़ों में मिलती हुई प्रविष्टि नहीं मिली।",
        )
    value = inr(total)
    if scope == "documented":
        return local_text(
            lang,
            f"{count} linked payment{'s' if count != 1 else ''} document {value} in instalments. The provider still needs to confirm the current balance.",
            f"{count} பதிவுகளின்படி தவணையாகச் செலுத்தியது {value}. தற்போதைய இருப்பை நிறுவனத்திடம் உறுதிப்படுத்தவும்.",
            f"{count} रिकॉर्ड के अनुसार किस्तों में {value} चुकाए गए। मौजूदा शेष राशि संस्था से पूछें।",
        )
    if scope == "clues":
        return local_text(
            lang,
            f"{count} matching entr{'ies' if count != 1 else 'y'} totalling {value}. Open the source records to see the evidence.",
            f"{count} பொருந்தும் பதிவுகளின் மொத்தம் {value}. ஆதாரத்தின் நிலையைச் சரிபார்க்கவும்.",
            f"{count} मिलती हुई प्रविष्टियों का कुल {value} है। प्रमाण की स्थिति देखें।",
        )
    return local_text(
        lang,
        f"{count} selected entr{'ies' if count != 1 else 'y'} · {value}.",
        f"{count} தேர்ந்தெடுத்த பதிவுகள் · {value}.",
        f"{count} चुनी गई प्रविष्टियाँ · {value}।",
    )


def short_date(value):
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return value
    return f"{day.day} {day:%b %Y}"


def might_be_instalment(row):
    return any(b["label"] == "Might be a scheme instalment" for b in row.get("badges", []))


def conflict_tip(lang):
    return local_text(
        lang,
        "The linked sources disagree. Compare their references and descriptions and ask the issuer which applies.",
        "இணைக்கப்பட்ட ஆவணங்களில் முரண்பாடு உள்ளது. குறிப்பெண்களையும் விவரங்களையும் ஒப்பிட்டு, சரியான பதிவை வழங்குநரிடம் கேளுங்கள்.",
        "जुड़े दस्तावेज़ों में अंतर है। संदर्भ और विवरण मिलाकर जारीकर्ता से पुष्टि लें।",
    )


def purpose_phrase(category):
    return "a repair" if category == "repair" else LABELS[category].lower()


def reference_differs(row, lang):
    value = inr(row["amountPaise"])
    return local_text(
        lang,
        f"Both show {value}, but the payment references differ. I can't confirm this is the same payment.",
        f"இரண்டிலும் {value} உள்ளது, ஆனால் பரிவர்த்தனைக் குறிப்பெண்கள் வேறுபடுகின்றன. இது அதே பரிவர்த்தனை என்று உறுதிப்படுத்த முடியவில்லை.",
        f"दोनों में {value} है, लेकिन भुगतान संदर्भ अलग हैं। यह वही भुगतान है, इसकी पुष्टि नहीं हो सकती।",
    )


def row_purpose(row, lang):
    """Say what one payment was for, or which record would show it."""
    details = f"{short_date(row['date'])} · {inr(row['amountPaise'])}"
    if row.get("status") == "conflict":
        return f"{details}: {conflict_tip(lang)}"
    category = row.get("documentedCategory")
    if category:
        label = LABELS[category]
        source = next(
            mask(e["label"]) for e in row["evidence"] if e.get("category") == category
        )
        return local_text(
            lang,
            f"{details}: {label}, documented by {source}.",
            f"{details}: {label}. ஆதாரம்: {source}.",
            f"{details}: {label}। प्रमाण: {source}।",
        )
    if row.get("nearMisses"):
        return f"{details}: {reference_differs(row, lang)}"
    text = local_text(
        lang,
        f"{details}: purpose not documented yet.",
        f"{details}: இந்தப் பணம் எதற்காக என்பதற்கு இன்னும் ஆவணம் இல்லை.",
        f"{details}: इस भुगतान के उद्देश्य का अभी कोई दस्तावेज़ नहीं है।",
    )
    reference = mask(row.get("reference", ""))
    if reference and row["direction"] == "debit":
        text += local_text(
            lang,
            f" A receipt with reference {reference} would confirm it.",
            f" {reference} குறிப்பெண் உள்ள ரசீது இதை உறுதிப்படுத்தும்.",
            f" संदर्भ {reference} वाली रसीद से इसकी पुष्टि होगी।",
        )
    return text


def change_note(row, change, lang):
    """Say what newer evidence did to one payment a saved answer cites."""
    name, value = mask(row["name"]), inr(row["amountPaise"])
    day = short_date(row["date"])
    paid = row["direction"] == "debit"
    # Tamil case endings attach to the name without a space.
    tamil_party = f"{name}-க்குச் செலுத்திய" if paid else f"{name} இடமிருந்து வந்த"
    category = change["category"]
    if not category:
        return local_text(
            lang,
            f"New evidence: records now disagree about the {day} {value} payment {'to' if paid else 'from'} {name}.",
            f"புதிய ஆதாரம்: {day} அன்று {tamil_party} {value} குறித்து ஆவணங்கள் முரண்படுகின்றன.",
            f"नया प्रमाण: {day} को {name} {'को किए गए' if paid else 'से मिले'} {value} पर दस्तावेज़ों में अब अंतर है।",
        )
    source, label = mask(change["documentName"]), LABELS[category]
    return local_text(
        lang,
        f"New evidence: {source} documents the {day} {value} payment {'to' if paid else 'from'} {name} as {purpose_phrase(category)}.",
        f"புதிய ஆதாரம்: {day} அன்று {tamil_party} {value} “{label}” என {source} ஆவணத்தில் உள்ளது.",
        f"नया प्रमाण: {source} के अनुसार {day} को {name} {'को किया गया' if paid else 'से मिला'} {value} “{label}” है।",
    )


def gold_related(rows, all_rows):
    """Payments that bear on the gold scheme without counting towards it."""
    payees = {
        t["name"].casefold()
        for t in all_rows
        if t.get("documentedCategory") == "gold"
    }
    return [
        t
        for t in rows
        if might_be_instalment(t)
        or (
            t.get("documentedCategory") not in (None, "gold")
            and t["name"].casefold() in payees
        )
    ]


def instalment_note(row, lang):
    name, value = mask(row["name"]), inr(row["amountPaise"])
    day = short_date(row["date"])
    category = row.get("documentedCategory")
    if not category:
        return local_text(
            lang,
            f"A {value} payment to {name} on {day} might be an instalment. Its receipt would confirm it.",
            f"{day} அன்று {name}-க்குச் செலுத்திய {value} தவணையாக இருக்கலாம். அதன் ரசீது அதை உறுதிப்படுத்தும்.",
            f"{day} को {name} को किया गया {value} का भुगतान किस्त हो सकता है। इसकी रसीद से पुष्टि होगी।",
        )
    return local_text(
        lang,
        f"The {value} payment to {name} on {day} is documented as {purpose_phrase(category)}, not an instalment.",
        f"{day} அன்று {name}-க்குச் செலுத்திய {value} “{LABELS[category]}” என ஆவணத்தில் உள்ளது; அது தவணை அல்ல.",
        f"{day} को {name} को किया गया {value} का भुगतान “{LABELS[category]}” के रूप में दर्ज है, किस्त नहीं।",
    )


def recipient_summary(rows, lang):
    """One sentence per recipient: how many payments, how much, and whether any is explained."""
    groups = {}
    for t in rows:
        groups.setdefault((t["name"].casefold(), t["direction"]), []).append(t)
    result = []
    for group in groups.values():
        name, count = mask(group[0]["name"]), len(group)
        value = inr(sum(t["amountPaise"] for t in group))
        text = local_text(
            lang,
            f"{name}: {count} payment{'s' if count != 1 else ''}, {value}",
            f"{name}: {count} பரிவர்த்தனை{'கள்' if count != 1 else ''}, {value}",
            f"{name}: {count} भुगतान, {value}",
        )
        if not any(t.get("documentedCategory") for t in group):
            text += local_text(
                lang, ", purpose unknown", ", நோக்கம் தெரியவில்லை", ", उद्देश्य अज्ञात"
            )
        result.append(text + local_text(lang, ".", ".", "।"))
    return result


def next_to_check(rows):
    """The unresolved payment most worth looking into, or None."""
    return min(
        (t for t in rows if t.get("status") in ("possible", "conflict", "family")
         and (t["direction"] == "debit" or t.get("status") == "conflict")),
        key=lambda t: (
            t.get("status") != "conflict",
            not might_be_instalment(t),
            -t["amountPaise"],
            t.get("date", ""),
            t["id"],
        ),
        default=None,
    )


def sample_receipt_fits(row, documents):
    """Whether the July sample receipt would explain this payment and is not yet added."""
    receipt = fixtures.receipt(DEMO_RECEIPTS["july"])
    return row.get("reference") == receipt["lines"][0]["reference"] and all(
        d["id"] != receipt["id"] for d in documents
    )


def next_evidence_section(matches, key, heading, lang, documents):
    row = next_to_check(matches)
    if row:
        name = mask(row["name"])
        details = f"{short_date(row['date'])} · {name} · {inr(row['amountPaise'])}"
        category = row["category"]
        if row["status"] == "conflict":
            tip = conflict_tip(lang)
        elif (
            key in ("gold", "jeweller", "repair")
            or category in ("gold", "repair")
            or re.search(r"jewel|நகை|ज्वेल", name, re.IGNORECASE)
        ):
            tip = local_text(
                lang,
                "Look for the jeweller’s itemised receipt with this amount and payment reference. Its description can distinguish a scheme instalment from a purchase or repair.",
                "இந்தத் தொகையும் பரிவர்த்தனைக் குறிப்பெண்ணும் உள்ள நகைக்கடை ரசீதைத் தேடுங்கள். அது திட்டத் தவணையா, பொருள் வாங்கியதா, பழுதுபார்ப்புக்கான செலவா என்று ரசீதின் விவரம் காட்டும்.",
                "इस राशि और भुगतान संदर्भ वाली जौहरी की रसीद खोजें। विवरण से पता चल सकता है कि यह किस्त, खरीद या मरम्मत थी।",
            )
        elif category in ("stocks", "dividend"):
            tip = local_text(
                lang,
                "Look for a dividend advice or broker statement with the same date, amount and reference.",
                "இதே தேதி, தொகை, குறிப்பெண் உள்ள ஈவுத்தொகை அறிவிப்பையோ தரகர் அறிக்கையையோ தேடுங்கள்.",
                "इसी तारीख, राशि और संदर्भ वाली लाभांश सूचना या ब्रोकर का विवरण खोजें।",
            )
        elif category == "debt":
            tip = local_text(
                lang,
                "Look for the lender’s repayment statement showing this payment and the loan reference.",
                "இந்தப் பரிவர்த்தனையும் கடன் குறிப்பெண்ணும் உள்ள கடன் வழங்குநரின் அறிக்கையைத் தேடுங்கள்.",
                "ऋणदाता का विवरण खोजें जिसमें यह भुगतान और ऋण संदर्भ दोनों हों।",
            )
        elif category == "insurance":
            tip = local_text(
                lang,
                "Look for the insurer’s premium receipt linking this payment to a policy number.",
                "இந்தத் தொகையையும் பாலிசி எண்ணையும் இணைக்கும் காப்பீட்டு ரசீதைத் தேடுங்கள்.",
                "बीमा कंपनी की ऐसी प्रीमियम रसीद खोजें जो इस भुगतान को पॉलिसी नंबर से जोड़ती हो।",
            )
        else:
            tip = local_text(
                lang,
                "Look for a receipt or a written acknowledgement explaining the payment and carrying the same reference.",
                "இந்தக் குறிப்பெண்ணும் பணம் செலுத்திய காரணமும் உள்ள ரசீது அல்லது எழுத்துப்பூர்வ ஒப்புதலைத் தேடுங்கள்.",
                "इसी संदर्भ और भुगतान का उद्देश्य बताने वाली रसीद या लिखित पुष्टि खोजें।",
            )
        text = f"{details}. {tip}"
        if row.get("nearMisses"):
            text += " " + reference_differs(row, lang)
    elif matches:
        text = local_text(
            lang,
            "The matching payment purposes already have supporting records in this case.",
            "பொருந்தும் பரிவர்த்தனைகளின் நோக்கத்துக்கு இந்த வழக்கில் ஆவண ஆதாரம் உள்ளது.",
            "मिलते भुगतानों के उद्देश्य के लिए इस केस में दस्तावेज़ उपलब्ध हैं।",
        )
    else:
        text = local_text(
            lang,
            "No matching payment appears in the available records.",
            "கிடைத்த ஆவணங்களில் பொருந்தும் பரிவர்த்தனை இல்லை.",
            "उपलब्ध रिकॉर्ड में मिलता हुआ भुगतान नहीं मिला।",
        )
    section = {
        "topic": key,
        "title": heading,
        "text": text,
        "transactionIds": [row["id"]] if row else [],
        "countedIds": [],
        "totalPaise": 0,
    }
    if row and sample_receipt_fits(row, documents):
        section["offerSampleReceipt"] = True
    return section


def dividend_note(lang):
    return local_text(
        lang,
        "This includes a possible dividend. A dividend advice or holdings statement would confirm the lead.",
        "இது ஈவுத்தொகையாக இருக்கலாம். நிறுவனத்தின் பதிவைச் சரிபாருங்கள்.",
        "यह संभावित लाभांश है। कंपनी की सूचना से इसकी पुष्टि करें।",
    )


def overview_section(topic, title, rows, lang, notes):
    paid = sum(t["amountPaise"] for t in rows if t["direction"] == "debit")
    received = sum(t["amountPaise"] for t in rows if t["direction"] == "credit")
    total = paid - received if paid else received
    ids = [t["id"] for t in rows]
    return {
        "topic": topic,
        "title": title,
        "text": " ".join([format_result(lang, rows, total, "clues"), *notes]),
        "transactionIds": ids,
        "countedIds": ids,
        "totalPaise": total,
        "debitPaise": paid,
        "creditPaise": received,
    }


def starting_sections(rows, documents, lang):
    """Offer three places to begin: the first open payment, regular ones and money in."""
    repeating = repeated(rows)
    regular = [t for t in rows if t["id"] in repeating]
    received = [t for t in rows if t["direction"] == "credit"]
    possible_dividend = any(
        "dividend" in b["label"] for t in received for b in t.get("badges", [])
    )
    return [
        next_evidence_section(rows, "all", "Start here", lang, documents),
        overview_section(
            "recurring",
            "Regular payments",
            regular,
            lang,
            recipient_summary(regular, lang),
        ),
        overview_section(
            "all",
            "Money received",
            received,
            lang,
            [dividend_note(lang)] if possible_dividend else [],
        ),
    ]


def spoken_summary(texts):
    """The findings as one passage, which is what read-aloud says."""
    return " ".join(texts)[:1650]


def new_answer(question, lang, summary, sections):
    return {
        "id": str(uuid4()),
        "question": question,
        "language": lang,
        "summary": summary,
        "sections": sections,
        "rating": 0,
        "createdAt": datetime.now(UTC).isoformat(),
    }


def entry_count(lang, count):
    return local_text(
        lang,
        f"{count} entr{'y' if count == 1 else 'ies'}",
        f"{count} பதிவு{'' if count == 1 else 'கள்'}",
        f"{count} प्रविष्टि{'' if count == 1 else 'याँ'}",
    )


def money_flow(lang, rows, *, spoken=False):
    """Paid and received amounts, leaving out whichever side is empty."""
    paid = sum(t["amountPaise"] for t in rows if t["direction"] == "debit")
    received = sum(t["amountPaise"] for t in rows if t["direction"] == "credit")
    parts = []
    if paid:
        value = inr(paid)
        parts.append(
            local_text(lang, f"Total payments were {value}.", f"மொத்தமாக {value} செலுத்தப்பட்டுள்ளது.", f"कुल {value} का भुगतान हुआ।")
            if spoken else local_text(lang, f"Paid {value}.", f"செலுத்தியது {value}.", f"भुगतान {value}।")
        )
    if received:
        value = inr(received)
        parts.append(
            local_text(lang, f"The account received {value}.", f"கணக்கில் {value} வரவு வந்துள்ளது.", f"खाते में {value} आए।")
            if spoken else local_text(lang, f"Received {value}.", f"வரவு {value}.", f"प्राप्त {value}।")
        )
    return " ".join(parts)


def finding(topic, title, text, rows=(), **extra):
    return {
        "topic": topic,
        "title": title,
        "text": text,
        "transactionIds": [t["id"] for t in rows][:30],
        "countedIds": [],
        "totalPaise": 0,
        **extra,
    }


def asked_documents(q, documents, focused=None):
    """The files a question is about: named ones, else the open one, else all."""
    generic = {"receipt", "statement", "document", "file", "txt", "csv", "pdf", "the"}
    words = set(re.findall(r"\w+", q.casefold()))
    named = [
        d
        for d in documents
        if words & (set(re.findall(r"[^\W_]+", d.get("name", "").casefold())) - generic)
    ]
    if named:
        return named
    if focused and re.search(REFERS_TO_RECORD, q, re.IGNORECASE):
        return [d for d in documents if d["id"] == focused]
    return documents


def has_fields(doc, rows):
    return bool(doc.get("lines")) or any(t["documentId"] == doc["id"] for t in rows)


def document_finding(doc, rows, lang):
    """Describe one file from what was extracted, with a link to the original."""
    own = sorted((t for t in rows if t["documentId"] == doc["id"]), key=lambda t: t["date"])
    locator = ""
    spoken = ""
    if own:
        locator = own[0]["locator"]
        first, last = short_date(own[0]["date"]), short_date(own[-1]["date"])
        names = list(dict.fromkeys(mask(t["name"]) for t in own))
        listed = ", ".join(names[:4]) + (" …" if len(names) > 4 else "")
        count = entry_count(lang, len(own))
        scoped = doc.get("_selectionScoped")
        description = local_text(
            lang, f"Selected entries in the statement, {first} – {last}.",
            f"அறிக்கையில் தேர்ந்தெடுத்த பதிவுகள், {first} – {last}.",
            f"स्टेटमेंट की चुनी हुई प्रविष्टियाँ, {first} – {last}।",
        ) if scoped else local_text(lang, f"Statement with {count}, {first} – {last}.", f"{count} உள்ள அறிக்கை, {first} – {last}.", f"स्टेटमेंट: {count}, {first} – {last}।")
        text = " ".join(
            [
                description,
                money_flow(lang, own),
                local_text(lang, f"Names: {listed}.", f"பெயர்கள்: {listed}.", f"नाम: {listed}।"),
            ]
        )
        spoken = " ".join(filter(None, (
            description if scoped else local_text(
                lang,
                f"This statement has {count}. It covers {first} to {last}.",
                f"இந்த அறிக்கையில் {count} உள்ளன. இது {first} முதல் {last} வரையிலான பதிவு.",
                f"इस स्टेटमेंट में {count} हैं। ये {first} से {last} तक की हैं।",
            ),
            money_flow(lang, own, spoken=True),
            local_text(lang, f"The names shown include {listed}.", f"இதில் {listed} ஆகிய பெயர்கள் உள்ளன.", f"इसमें {listed} जैसे नाम दिखते हैं।"),
        )))
    elif doc.get("lines"):
        line = doc["lines"][0]
        locator = line.get("locator", "")
        value = inr(line["amountPaise"])
        day = short_date(line.get("date", "")) or "–"
        reference = mask(line.get("reference", ""))
        label = LABELS.get(line.get("category"), LABELS["unknown"])
        text = local_text(
            lang,
            f"Receipt for {value}, dated {day}, reference {reference}. Purpose: {label}.",
            f"{value} ரசீது, தேதி {day}, குறிப்பெண் {reference}. நோக்கம்: {label}.",
            f"{value} की रसीद, तारीख {day}, संदर्भ {reference}। उद्देश्य: {label}।",
        )
        description = mask(line.get("description", ""))
        if description and description.casefold() != str(line.get("category")):
            text += f" “{description}”"
    else:
        text = local_text(
            lang,
            "No payments could be picked out of this file. Open the original to read it.",
            "இந்தக் கோப்பிலிருந்து பரிவர்த்தனைகளைப் பிரிக்க முடியவில்லை. மூலக் கோப்பைத் திறந்து பாருங்கள்.",
            "इस फ़ाइल से भुगतान अलग नहीं हो सके। मूल फ़ाइल खोलकर देखें।",
        )
        if doc.get("preview") and not doc.get("_selectionScoped"):
            text += f" “{mask(doc['preview'])[:200]}”"
    name = mask(doc.get("name", "Source record"))
    return finding(
        "documents",
        name,
        text,
        own,
        _spoken=spoken,
        citations=[{"documentId": doc["id"], "locator": locator, "label": name}],
    )


def is_document_question(q):
    return bool(
        re.search(DOCUMENT_NOUN, q, re.IGNORECASE)
        and re.search(CONTENT_ASK, q, re.IGNORECASE)
    )


def referenced_rows(q, rows):
    folded = q.casefold()
    return [
        t
        for t in rows
        if len(t.get("reference", "")) >= 4 and t["reference"].casefold() in folded
    ]


def largest_finding(q, rows, lang):
    direction = "credit" if re.search(r"received|income|credit|வரவு|जमा|प्राप्त", q, re.IGNORECASE) else "debit"
    keys = {key for key, _ in ordered_topics(q) if key in LABELS}
    pool = [t for t in rows if t["direction"] == direction and (not keys or t["category"] in keys)]
    title = local_text(lang, "Largest amount", "மிகப்பெரிய தொகை", "सबसे बड़ी रकम")
    if not pool:
        return finding("largest", title, format_result(lang, [], 0, "clues"))
    top = max(t["amountPaise"] for t in pool)
    tied = [t for t in pool if t["amountPaise"] == top]
    value = inr(top)
    listed = "; ".join(f"{short_date(t['date'])} · {mask(t['name'])}" for t in tied[:NOTED_ROWS])
    if len(tied) > 1:
        text = local_text(
            lang,
            f"{len(tied)} entries share the largest amount, {value}: {listed}.",
            f"{len(tied)} பதிவுகள் மிகப்பெரிய தொகையான {value}: {listed}.",
            f"{len(tied)} प्रविष्टियों में सबसे बड़ी रकम {value} है: {listed}।",
        )
    else:
        text = local_text(lang, f"{value}: {listed}.", f"{value}: {listed}.", f"{value}: {listed}।")
    return finding("largest", title, text, tied)


def direct_findings(state, q, lang, focused=None):
    """Answer the questions that need no topic search, or return None."""
    documents = state.get("documents", [])
    rows = state.get("transactions", [])
    if not state.get("_selectionScoped") and re.search(r"\bbalance\b|இருப்பு|शेष|बैलेंस", q, re.I):
        candidates = [{**item, "doc": doc} for doc in documents
                      if not focused or doc["id"] == focused for item in doc.get("balances", []) if item.get("date")]
        candidates = date_filter(q, candidates)
        exact_day = re.search(r"\b([0-3]?\d)\s+[A-Za-z]{3,9}\b", q)
        if exact_day:
            candidates = [item for item in candidates if int(item["date"][8:]) == int(exact_day[1])]
        if candidates:
            return [finding("balance", doc["name"], local_text(
                lang, f"Statement balance on {short_date(item['date'])}: {inr(item['amountPaise'])}.",
                f"{short_date(item['date'])} அன்று அறிக்கையில் உள்ள இருப்பு {inr(item['amountPaise'])}.",
                f"{short_date(item['date'])} को स्टेटमेंट का बैलेंस {inr(item['amountPaise'])} था।",
            ), citations=[{"documentId": doc["id"], "locator": item["locator"], "label": doc["name"]}])
                    for item in candidates[:NOTED_ROWS] for doc in [item["doc"]]]
    cited = referenced_rows(q, rows)
    if cited:
        return [finding("reference", mask(t["name"]), row_purpose(t, lang), [t]) for t in cited[:NOTED_ROWS]]
    with_reference = [
        d
        for d in documents
        if any(len(i.get("reference", "")) >= 4 and i["reference"].casefold() in q.casefold() for i in d.get("lines", []))
    ]
    if with_reference:
        return [document_finding(d, rows, lang) for d in with_reference[:NOTED_ROWS]]
    if documents and is_document_question(q):
        chosen = asked_documents(q, documents, focused)
        result = [document_finding(d, rows, lang) for d in chosen[:5]]
        if len(chosen) > 5:
            more = len(chosen) - 5
            result.append(finding("documents", local_text(lang, "More files", "மேலும் கோப்புகள்", "और फ़ाइलें"), local_text(lang, f"{more} more files are in Documents.", f"மேலும் {more} கோப்புகள் Documents பகுதியில் உள்ளன.", f"{more} और फ़ाइलें Documents में हैं।")))
        return result
    if re.search(LARGEST_ASK, q, re.IGNORECASE):
        return [largest_finding(q, date_filter(q, rows), lang)]
    if re.search(CHECK_ASK, q, re.IGNORECASE):
        heading = local_text(lang, "Check first", "முதலில் சரிபார்க்க", "पहले जाँचें")
        return [next_evidence_section(rows, "all", heading, lang, documents)]
    return None


def build_answer(state, question, language="en", selected_ids=None, use_model=True, focused=None):
    state = case_for_selection(state, selected_ids)
    q = mask(question).strip()[:2000]
    lang = language if language in ("en", "ta", "hi") else "en"
    if first_steps.requested(q):
        intro = local_text(lang, "I’m sorry for your loss. Here are a few practical first steps.",
                           "உங்கள் இழப்புக்கு வருந்துகிறேன். முதலில் இவற்றைச் செய்யலாம்.",
                           "आपके नुकसान का दुख है। शुरुआत के लिए ये कदम मदद कर सकते हैं।")
        answer = new_answer(q, lang, intro, first_steps.sections(lang))
        answer["generalGuidance"] = True
        return answer
    all_rows = state.get("transactions", [])
    rows = date_filter(q, all_rows)
    last = next(
        (a for a in reversed(state.get("answers", [])) if a.get("sections")), {}
    )
    previous = [s for s in last.get("sections", []) if s.get("topic") in TOPICS]
    topics = ordered_topics(q)
    if any(key == "lent" for key, _ in topics):
        topics = [(key, title) for key, title in topics if key != "debt"]
    direct = None if re.search(CATEGORY_COMMAND, q, re.IGNORECASE) else direct_findings(state, q, lang, focused)
    if direct:
        return new_answer(q, lang, spoken_summary(s["text"] for s in direct), direct)
    if (
        re.search(UNSURE_WHERE_TO_START, q, re.IGNORECASE)
        and not topics
        and not re.search(r"\bbank\b|\bSBI\b|வங்கி|बैंक", q, re.IGNORECASE)
    ):
        intro = local_text(
            lang,
            "Start with the first finding. Ask about any payment to see its record.",
            "முதல் தகவலிலிருந்து தொடங்குங்கள். எந்தப் பரிவர்த்தனையின் பதிவையும் பார்க்கக் கேளுங்கள்.",
            "पहली जानकारी से शुरू करें। किसी भी भुगतान का रिकॉर्ड देखने के लिए पूछें।",
        )
        sections = starting_sections(all_rows, state.get("documents", []), lang)
        summary = spoken_summary([intro, *(s["text"] for s in sections)])
        return new_answer(q, lang, summary, sections)
    evidence_request = bool(re.search(EVIDENCE_REQUEST, q, re.IGNORECASE))
    if use_model and not evidence_request:
        memory = state.get("memory", {})
        remembered = [
            topic["title"]
            for group in (
                memory.get("groups", [])
                + memory.get("blocks", [])
                + memory.get("recent", [])
            )
            for topic in group.get("topics", [])
        ]
        planned = plan_topics(
            q,
            TOPICS.keys(),
            ", ".join(
                list(dict.fromkeys(remembered + [s["title"] for s in previous]))[-20:]
            ),
        )
        if planned:
            # The model only picks topics. Headings stay the person's words or ours.
            own_words = dict(topics)
            topics = [(key, own_words.get(key, TOPICS[key][0])) for key, _ in planned]
    ordinal = re.search(
        r"\b(first|second|third) (?:one|topic|section)|இரண்டாவது|दूसरा", q, re.IGNORECASE
    )
    if ordinal and previous:
        i = {"first": 0, "second": 1, "third": 2}.get(
            (ordinal.group(1) or "second").lower(), 1
        )
        if i < len(previous):
            topics = [(previous[i].get("topic", "all"), previous[i]["title"])]
    guides = not evidence_request and bool(re.search(GUIDE_REQUEST, q, re.IGNORECASE))
    bank_guidance = guides and re.search(
        r"bank (?:account|deposit|balance)|(?:at|the) bank|\bSBI\b|State Bank of India|வங்கி|बैंक",
        q,
        re.IGNORECASE,
    )
    if not topics and not bank_guidance:
        parties = [
            t
            for t in rows
            if len(t["name"]) > 2 and t["name"].casefold() in q.casefold()
        ]
        if parties:
            ids = {t["id"] for t in parties}
            rows = [t for t in rows if t["id"] in ids]
            topics = [("all", parties[0]["name"])]
        elif previous and (
            guides
            or evidence_request
            or ordinal
            or any(p.search(q) for p in MONTHS.values())
            or re.search(
                r"these|those|that|same|this|split|why|balance|which|receipt|prove|next|இதில்|அதில்|இதற்கு|इसका|इनका",
                q,
                re.IGNORECASE,
            )
        ):
            topics = [(s.get("topic", "all"), s["title"]) for s in previous][:3]
        elif (
            evidence_request
            or selected_ids
            or re.search(
                r"total|sum|amount|spend|payment|paid|deposit|received|outflow|income|categor|chart|breakdown|show.*transaction|மொத்தம்|செலவு|கட்டணம்|कुल|भुगतान|खर्च",
                q,
                re.IGNORECASE,
            )
        ):
            topics = [
                (
                    "all",
                    local_text(
                        lang,
                        "Selected transactions" if selected_ids else "Transactions",
                        "பரிவர்த்தனைகள்",
                        "लेनदेन",
                    ),
                )
            ]
    if selected_ids:
        chosen = set(selected_ids)
        rows = [t for t in rows if t["id"] in chosen]
    if (
        re.search(
            r"recurring\s+(?:gold|loan|insurance)|(?:regular|monthly)\s+(?:gold|loan|insurance)",
            q,
            re.IGNORECASE,
        )
        and len(topics) > 1
        and not re.search(r"\band\b|,", q, re.IGNORECASE)
    ):
        keys = repeated(all_rows)
        rows = [t for t in rows if t["id"] in keys]
        topics = [t for t in topics if t[0] != "recurring"]
    if re.search(r"\bcredits?\b|money received|income only", q, re.IGNORECASE):
        rows = [t for t in rows if t["direction"] == "credit"]
    expenses = re.search(r"\bspend(?:ing)?\b|\bexpenses?\b|செலவு|खर्च", q, re.IGNORECASE)
    if expenses:
        rows = [
            t for t in rows if t["direction"] == "debit" and t["category"] != "internal"
        ]
    elif re.search(r"\bdebits?\b|money paid|outgoing", q, re.IGNORECASE):
        rows = [t for t in rows if t["direction"] == "debit"]
    sections = []
    seen = set()
    recurring = repeated(all_rows)
    asks_combined = re.search(
        r"combined|altogether|grand total|total (?:of |for )?(?:all |both|those|them|these)|together|சேர்த்து|ஒன்றாக|मिलाकर|कुल जोड़",
        q,
        re.IGNORECASE,
    )
    for key, heading in topics:
        if key in seen:
            continue
        seen.add(key)
        if key == "all":
            matches = rows
        elif key == "jeweller":
            matches = [
                t
                for t in rows
                if re.search(r"jewel|நகை|ज्वेल", t["name"], re.IGNORECASE)
                or t["category"] in ("gold", "repair")
            ]
        elif key == "recurring":
            matches = [t for t in rows if t["id"] in recurring]
        elif key == "stocks":
            matches = [t for t in rows if t["category"] in ("stocks", "dividend")]
        elif key == "unknown":
            matches = [
                t
                for t in rows
                if t["status"] in ("possible", "conflict")
                and t["category"] == "unknown"
            ]
        else:
            matches = [t for t in rows if t["category"] == key]
        if evidence_request:
            if key == "gold":
                matches = [
                    t
                    for t in rows
                    if t["category"] == "gold" or might_be_instalment(t)
                ]
            sections.append(
                next_evidence_section(
                    matches, key, heading, lang, state.get("documents", [])
                )
            )
            continue
        if key == "lent":
            matches = [t for t in matches if t["direction"] == "debit"]
        if key == "locker" and len(matches) == 1:
            heading = mask(matches[0]["name"])
        documented = key == "gold"
        counted = (
            [t for t in matches if t.get("documentedCategory") == "gold"]
            if documented
            else matches
        )
        asks_dividend = key == "stocks" and re.search(
            r"dividends?|ஈவுத்தொகை|लाभांश", q, re.IGNORECASE
        )
        dividend_total = asks_dividend and re.search(
            r"documented|verified|confirmed|proved|ஆவண|உறுதி|पुष्ट|प्रमाणित",
            q,
            re.IGNORECASE,
        )
        if dividend_total:
            counted = [
                t
                for t in matches
                if t.get("documentedCategory") == "dividend"
                and t["direction"] == "credit"
            ]
            matches = counted
        salary_proof = key == "salary" and re.search(
            r"documented|confirmed|verified|pay[ -]?slips?|ஆவண|சீட்டு|உறுதி|प्रमाणित|पुष्ट|पर्ची|पेस्लिप",
            q,
            re.IGNORECASE,
        )
        if salary_proof:
            counted = [
                t
                for t in matches
                if t.get("documentedCategory") == "salary"
                and t["direction"] == "credit"
            ]
            matches = counted
        out = sum(t["amountPaise"] for t in counted if t["direction"] == "debit")
        incoming = sum(t["amountPaise"] for t in counted if t["direction"] == "credit")
        net = out - incoming if out else incoming
        text = format_result(
            lang, counted, net, "documented" if documented else "clues"
        )
        if salary_proof:
            text = local_text(
                lang,
                f"Payslips support {len(counted)} salary credits totalling {inr(incoming)}.",
                f"{len(counted)} சம்பள வரவுகளுக்குச் சம்பளச் சீட்டுகள் உள்ளன. மொத்தம் {inr(incoming)}.",
                f"{len(counted)} वेतन जमा की पुष्टि वेतन पर्चियों से होती है। कुल {inr(incoming)}।",
            )
        if dividend_total:
            text = local_text(
                lang,
                f"Linked records document {inr(incoming)} in dividend credits across {len(counted)} entries.",
                f"இணைக்கப்பட்ட ஆவணங்களின்படி {len(counted)} பதிவுகளில் உறுதிப்படுத்தப்பட்ட ஈவுத்தொகை {inr(incoming)}.",
                f"जुड़े हुए दस्तावेज़ों में {len(counted)} प्रविष्टियों से {inr(incoming)} का लाभांश प्रमाणित है।",
            )
        if out and incoming:
            text = local_text(
                lang,
                f"Paid {inr(out)} and received {inr(incoming)}. Net outflow {inr(net)}.",
                f"செலுத்தியது {inr(out)}, வரவு {inr(incoming)}. நிகர செலவு {inr(net)}.",
                f"भुगतान {inr(out)}, प्राप्त {inr(incoming)}। शुद्ध निकासी {inr(net)}।",
            )
        if documented and matches and len(matches) != len(counted):
            text += local_text(
                lang,
                " Additional leads need supporting records.",
                " மேலும் சில பதிவுகளுக்கு ஆதாரம் தேவை.",
                " कुछ अन्य प्रविष्टियों का प्रमाण चाहिए।",
            )
        labels = list(
            dict.fromkeys(
                b["label"]
                for t in matches
                for b in t.get("badges", [])
                if b["label"].startswith("Might be")
            )
        )
        if key == "stocks" and any("dividend" in l for l in labels):
            text += " " + dividend_note(lang)
        notes = []
        if not asks_combined and 1 <= len(matches) <= NOTED_ROWS:
            notes = [row_purpose(t, lang) for t in matches]
        if key == "recurring":
            notes += recipient_summary(matches, lang)
        related = gold_related(rows, all_rows) if key == "gold" else []
        if len(related) > NOTED_ROWS:
            related = []
        if related and not counted:
            text = ""
        notes += [instalment_note(t, lang) for t in related]
        text = " ".join(filter(None, [text, *notes]))
        sections.append(
            {
                "topic": key,
                "title": heading,
                "text": text,
                "badges": labels,
                "transactionIds": list(
                    dict.fromkeys(t["id"] for t in matches + related)
                ),
                "countedIds": [t["id"] for t in counted],
                "totalPaise": net,
                "debitPaise": out,
                "creditPaise": incoming,
            }
        )
    if asks_combined and not evidence_request and len(sections) > 1:
        ids = {i for section in sections for i in section["countedIds"]}
        unique = [t for t in all_rows if t["id"] in ids]
        paid = sum(t["amountPaise"] for t in unique if t["direction"] == "debit")
        received = sum(t["amountPaise"] for t in unique if t["direction"] == "credit")
        sections.append(
            {
                "title": local_text(lang, "Combined total", "சேர்த்த மொத்தம்", "संयुक्त कुल"),
                "topic": "combined",
                "text": local_text(
                    lang,
                    f"{len(unique)} distinct entries. Paid {inr(paid)} and received {inr(received)}.",
                    f"{len(unique)} தனிப் பதிவுகள். செலுத்தியது {inr(paid)}, வரவு {inr(received)}.",
                    f"{len(unique)} अलग प्रविष्टियाँ। भुगतान {inr(paid)}, प्राप्त {inr(received)}।",
                ),
                "transactionIds": [t["id"] for t in unique],
                "countedIds": [t["id"] for t in unique],
                "totalPaise": paid - received if paid else received,
                "debitPaise": paid,
                "creditPaise": received,
            }
        )
    if guides:
        is_complaint = bool(
            re.search(r"complain|file a case|புகார்|शिकायत", q, re.IGNORECASE)
        )
        guide_keys = (
            ["insuranceComplaint" if "insurance" in seen else "complaint"]
            if is_complaint
            else [key for key, _ in topics if key in GUIDES]
        )
        if not is_complaint and bank_guidance:
            guide_keys.append(
                "sbiBank"
                if re.search(r"\bSBI\b|State Bank of India", q, re.IGNORECASE)
                else "bank"
            )
        for key in dict.fromkeys(guide_keys):
            office, action, link = GUIDES[key]
            if key == "insurance" and re.search(
                r"\bLIC\b|Life Insurance Corporation", q, re.IGNORECASE
            ):
                link = "https://licindia.in/web/guest/help-us-to-serve-you-better"
            body = guide_translation(key, lang, action)
            sections.append(
                {
                    "title": office,
                    "topic": "guide",
                    "text": body,
                    "transactionIds": [],
                    "totalPaise": 0,
                    "sourceUrl": link,
                }
            )
    if sections:
        summary = spoken_summary(s["text"] for s in sections)
    else:
        summary = local_text(
            lang,
            "Which payment would you like to trace? Try a recipient, a date, or a category such as gold, debt or dividends.",
            "எந்தப் பரிவர்த்தனையைப் பார்க்க விரும்புகிறீர்கள்? பெயர், தேதி அல்லது தங்கம், கடன், பங்கு போன்ற வகையைச் சொல்லுங்கள்.",
            "किस भुगतान की जानकारी चाहिए? नाम, तारीख या सोना, कर्ज या लाभांश जैसी श्रेणी बताइए।",
        )
    answer = new_answer(q, lang, summary, sections)
    category_command = re.search(CATEGORY_COMMAND, q, re.IGNORECASE)
    if category_command:
        ids = set(selected_ids or [])
        target = next((k for k, _ in reversed(topics) if k in LABELS), None)
        found = [t["id"] for t in all_rows if t["id"] in ids]
        if found and target:
            answer["proposedAction"] = {
                "type": "categorize",
                "ids": found,
                "category": target,
            }
            answer["summary"] = local_text(
                lang,
                f"Apply the family label “{LABELS[target]}” to {len(found)} selected entries? The original evidence will stay linked.",
                f"தேர்ந்தெடுத்த {len(found)} பதிவுகளின் குடும்ப வகையை மாற்றலாமா?",
                f"क्या {len(found)} चुनी हुई प्रविष्टियों की पारिवारिक श्रेणी बदलें?",
            )
        else:
            answer["summary"] = local_text(
                lang,
                "Select the transactions and name their new category. I’ll show the change for confirmation.",
                "பதிவுகளைத் தேர்ந்தெடுத்து புதிய வகையைக் கூறுங்கள்.",
                "प्रविष्टियाँ चुनें और उनकी नई श्रेणी बताइए।",
            )
    return answer


def guide_translation(key, lang, en):
    per_topic = {
        "bank": (
            "வங்கிக் கணக்கு விவரம், இறப்புச் சான்றிதழ், உங்கள் அடையாள ஆவணம் ஆகியவற்றைக் கிளைக்கு எடுத்துச் செல்லுங்கள். இந்தக் கணக்கிற்கான படிவத்தையும் தேவையான ஆவணங்களையும் கேளுங்கள்.",
            "खाते का विवरण, मृत्यु प्रमाणपत्र और अपना पहचान पत्र शाखा ले जाएँ। इस खाते के लिए लागू दावा फ़ॉर्म और आवश्यक दस्तावेज़ पूछें।",
        ),
        "gold": (
            "பணம் செலுத்திய ரசீதுகளையும் வங்கிப் பதிவுகளையும் கடைக்கு எடுத்துச் செல்லுங்கள். திட்டத்தின் தற்போதைய இருப்பையும் தேவையான ஆவணங்களையும் எழுத்தில் கேளுங்கள்.",
            "रसीदें और बैंक प्रविष्टियाँ लेकर जौहरी से मौजूदा योजना शेष और ज़रूरी दस्तावेज़ लिखित में पूछें।",
        ),
        "debt": (
            "கடன் ஒப்பந்தம் மற்றும் தவணைப் பதிவுகளுடன் கடன் நிறுவனத்திடம் தற்போதைய கடன் அறிக்கையைக் கேளுங்கள்.",
            "ऋण समझौता और भुगतान रिकॉर्ड लेकर ऋणदाता से नवीनतम बकाया विवरण माँगें।",
        ),
        "stocks": (
            "டீமேட் கணக்கை நிர்வகிக்கும் நிறுவனத்திடம் பங்குகளை வாரிசுக்கு மாற்றும் முறையைக் கேளுங்கள். டீமேட் அறிக்கை மற்றும் இறப்புச் சான்றுடன் தேவையான ஆவணப் பட்டியலை உறுதி செய்யுங்கள்.",
            "डीमैट स्टेटमेंट और मृत्यु प्रमाणपत्र लेकर डिपॉजिटरी पार्टिसिपेंट से उत्तराधिकार के लिए दस्तावेज़ सूची माँगें।",
        ),
        "insurance": (
            "பாலிசி எண் மற்றும் இறப்புச் சான்றுடன் காப்பீட்டு நிறுவனத்தின் சேவைக் கிளையில் உரிய படிவத்தைக் கேளுங்கள்.",
            "पॉलिसी नंबर और मृत्यु प्रमाणपत्र के साथ बीमा कंपनी से दावा फॉर्म और दस्तावेज़ सूची माँगें।",
        ),
        "tax": (
            "வரி ஆண்டையும் பணம் திரும்பிய பதிவையும் சரிபார்த்து அதிகாரப்பூர்வ வருமான வரி உதவி மையத்தை அணுகுங்கள்.",
            "कर वर्ष और रिफंड संदर्भ जाँचकर आधिकारिक आयकर सहायता केंद्र से संपर्क करें।",
        ),
        "complaint": (
            "தேதிகள், ஆதாரங்கள் மற்றும் நீங்கள் எதிர்பார்க்கும் தீர்வை எழுதி, புகார் கொடுத்ததற்கான ஒப்புதலைப் பெறுங்கள்.",
            "घटनाओं की तारीख, दस्तावेज़ और अपेक्षित समाधान लिखें और शिकायत की पावती लें।",
        ),
    }
    ta, hi = per_topic.get(
        {"jeweller": "gold", "insuranceComplaint": "complaint", "sbiBank": "bank"}.get(
            key, key
        ),
        ("", ""),
    )
    return local_text(lang, en, ta or en, hi or en)
