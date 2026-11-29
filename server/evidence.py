"""Searchable, case-scoped passages that open in the existing source reader."""

import csv
import io
import re
import unicodedata

from .fixtures import demo_file
from .services import mask

MAX_INDEX_CHARS = 2_000_000
PAGE_SIZE = 12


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


def find_units(connection, case_id, query, document_id=None, offset=0):
    words = terms(query)
    if not words and not document_id:
        return [], False
    params = [case_id]
    scope = "case_id=?"
    if document_id:
        scope += " AND document_id=?"
        params.append(document_id)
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
