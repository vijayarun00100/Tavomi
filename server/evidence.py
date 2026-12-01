"""Searchable, case-scoped passages that open in the existing source reader."""

import csv
import io
import re
import unicodedata

from .fixtures import demo_file
from .services import mask

MAX_INDEX_CHARS = 2_000_000
PAGE_SIZE = 12
COVERAGE_NOTICE = {
    "en": "Some records were unavailable or only partly readable. This answer covers the evidence Tavomi could check.",
    "ta": "சில பதிவுகள் கிடைக்கவில்லை அல்லது ஓரளவு மட்டுமே படிக்க முடிந்தது. சரிபார்க்க முடிந்த ஆதாரங்களின் அடிப்படையில் இந்தப் பதில் தரப்பட்டுள்ளது.",
    "hi": "कुछ रिकॉर्ड उपलब्ध नहीं थे या केवल कुछ हिस्से पढ़े जा सके। यह जवाब उन रिकॉर्ड पर आधारित है जिन्हें जाँचा जा सका।",
}


def answer_coverage(case, answer):
    """Report gaps separately from the sources the answer could use."""
    documents = case.get("documents", [])
    incomplete = []
    for doc in documents:
        status = doc.get("searchCoverage")
        if doc.get("status") in {"queued", "processing", "pending"}:
            status = "pending"
        elif status is None and doc.get("status") == "review":
            status = "review"
        if status in {"partial", "review", "pending"}:
            incomplete.append(
                {
                    "documentId": doc["id"],
                    "status": status,
                    "locations": doc.get("unreadableLocations", []),
                }
            )
    sections = answer.get("sections", [])
    if not incomplete or not sections:
        return None

    checked = set(answer.get("_searchedDocuments", ()))
    payment_ids = {key for section in sections for key in section.get("transactionIds", ())}
    checked.update(
        citation["documentId"] for section in sections for citation in section.get("citations", ())
    )
    rows = case.get("transactions", [])
    checked.update(
        row["documentId"] for row in rows if row["id"] in payment_ids and row.get("documentId")
    )
    totals = [section["_total"][1] for section in sections if "_total" in section]
    checked.update(doc_id for doc_id in totals if doc_id)
    local_search = answer.get("answerMode") == "local" and not all(section.get("sourceUrl") for section in sections)
    if None in totals or (local_search and not checked):
        checked.update(row["documentId"] for row in rows if row.get("documentId"))
    return {
        "checkedDocumentIds": [doc["id"] for doc in documents if doc["id"] in checked],
        "incomplete": incomplete,
        "notice": COVERAGE_NOTICE.get(answer.get("language"), COVERAGE_NOTICE["en"]),
    }


def normalise(text):
    return unicodedata.normalize("NFKC", text).casefold()


def terms(text):
    return list(
        dict.fromkeys(re.findall(r"[\w\u0900-\u097f\u0b80-\u0bff-]+", normalise(text)))
    )[:8]


def document_units(tables, pieces):
    for locator, text in pieces:
        lines = text.splitlines()
        for start in range(0, len(lines), 8):
            excerpt = "\n".join(lines[start : start + 8]).strip()
            if excerpt:
                yield (
                    f"Line {start + 1}" if locator == "Document" else locator
                ), excerpt[:1800]
    for sheet, rows in tables:
        for number, row in enumerate(rows, 1):
            text = " | ".join(str(cell) for cell in row if cell not in (None, ""))
            if text.strip():
                locator = (
                    sheet if sheet.startswith("Page ") else f"{sheet}, row {number}"
                )
                yield locator, text[:1800]


def replace_units(connection, case_id, document_id, units):
    connection.execute(
        "DELETE FROM evidence_units WHERE case_id=? AND document_id=?",
        (case_id, document_id),
    )
    connection.executemany(
        """INSERT INTO evidence_units(case_id,document_id,position,locator,text,search_text)
           VALUES(?,?,?,?,?,?)""",
        (
            (case_id, document_id, position, locator, text, normalise(text))
            for position, (locator, text) in enumerate(units)
        ),
    )


def find_units(connection, case_id, query, document_id=None, offset=0, *, allowed=None, locator=None):
    words = terms(query)
    if not words and not document_id:
        return [], False
    params = [case_id]
    scope = "case_id=?"
    if allowed is not None:
        if not allowed:
            return [], False
        ids = sorted(allowed)
        scope += " AND document_id IN (" + ",".join("?" for _ in ids) + ")"
        params.extend(ids)
    if document_id:
        scope += " AND document_id=?"
        params.append(document_id)
    if locator:
        scope += " AND (LOWER(locator)=? OR LOWER(locator) LIKE ?)"
        params.extend((locator.casefold(), locator.casefold() + ", table %"))
    patterns = ["%" + word.replace("_", "!_") + "%" for word in words]
    expressions = ["search_text LIKE ? ESCAPE '!'" for _ in patterns]
    if expressions:
        scope += " AND (" + " OR ".join(expressions) + ")"
        params.extend(patterns)
        order = " + ".join(
            f"CASE WHEN {expression} THEN 1 ELSE 0 END" for expression in expressions
        )
        order = f"({order}) DESC, "
    else:
        order = ""
    rows = connection.execute(
        "SELECT document_id,position,locator,text FROM evidence_units WHERE "
        + scope
        + " ORDER BY "
        + order
        + "document_id, position LIMIT ? OFFSET ?",
        (*params, *patterns, PAGE_SIZE + 1, offset),
    ).fetchall()
    return [dict(row) for row in rows[:PAGE_SIZE]], len(rows) > PAGE_SIZE


def all_units(connection, case_id, allowed):
    """Every stored row or passage of the allowed documents, in reading order."""
    if not allowed:
        return []
    ids = sorted(allowed)
    rows = connection.execute(
        "SELECT document_id,locator,text FROM evidence_units WHERE case_id=? AND document_id IN ("
        + ",".join("?" for _ in ids) + ") ORDER BY document_id,position LIMIT 20001", (case_id, *ids)).fetchall()  # one past the terminal's cap, so it can say so
    return [dict(row) for row in rows]


def packaged_units(document_ids):
    """Passages of the built-in sample files, which are never uploaded or indexed."""
    for document_id in document_ids:
        contents, name, _ = demo_file(document_id)
        text = contents.decode("utf-8")
        if name.endswith(".csv"):
            tables, pieces = [("Sheet 1", list(csv.reader(io.StringIO(text))))], []
        else:
            tables, pieces = [], [("Document", text)]
        for position, (locator, value) in enumerate(document_units(tables, pieces)):
            yield {
                "document_id": document_id,
                "position": position,
                "locator": locator,
                "text": mask(value),
            }


def matching_units(units, query, document_id=None):
    """The same any-word search as find_units, over passages held in memory."""
    words = terms(query)
    if not words and not document_id:
        return []
    scored = [
        (sum(word in normalise(unit["text"]) for word in words), unit)
        for unit in units
        if not document_id or unit["document_id"] == document_id
    ]
    return [
        unit
        for score, unit in sorted(scored, key=lambda item: -item[0])
        if score or not words
    ]


def masked_units(tables, pieces, target):
    size = 0
    for locator, value in document_units(tables, pieces):
        value = mask(value)
        size += len(value)
        if size > MAX_INDEX_CHARS:
            return False
        target.append((locator, value))
    return True
