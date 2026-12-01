"""Read one portion of an authorized original. Preview bytes never enter the case ledger."""

import base64
import csv
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from datetime import datetime
from itertools import islice
from pathlib import Path

ROWS = 20
MAX_ROWS = 25000
MAX_COLUMNS = 250
MAX_TEXT = 16000
MAX_IMAGE_SIDE = 1800
MAX_PIXELS = 24_000_000
_render_slots = threading.BoundedSemaphore(2)


def enable_photo(extension):
    if extension in {".heic", ".heif"}:
        from pillow_heif import register_heif_opener

        register_heif_opener(thumbnails=False, depth_images=False, aux_images=False)


def preview_original(original, page, sheet, locator, indexed_text=None):
    """The calling route resolves membership and returns the same source as original download."""
    from fastapi.responses import FileResponse

    if not isinstance(original, FileResponse):
        if original.media_type == "application/pdf":
            # Generated private PDFs use the same isolated renderer as uploaded files.
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as file:
                file.write(original.body)
                temporary = Path(file.name)
            try:
                return preview_file_path(temporary, page, sheet, locator)
            finally:
                temporary.unlink(missing_ok=True)
        extension = ".csv" if original.media_type == "text/csv" else ".txt"
        return read_preview(original.body, extension, page, sheet, locator)
    return preview_file_path(original.path, page, sheet, locator, indexed_text)


def preview_file_path(path, page, sheet, locator, indexed_text=None):
    from fastapi import HTTPException

    # PDFium needs process isolation from other concurrent renders and the ingestion worker.
    # Quit the child on timeout; malformed files never surface parser errors or private paths.
    if not _render_slots.acquire(blocking=False):
        raise HTTPException(429, "Other documents are opening. Try again in a moment.")
    try:
        options = json.dumps(
            {
                "path": str(path),
                "page": page,
                "sheet": sheet,
                "locator": locator,
                "indexedText": indexed_text,
            }
        )
        result = subprocess.run(
            [sys.executable, "-m", "server.preview"],
            input=options.encode(),
            capture_output=True,
            check=False,
            cwd=Path(__file__).resolve().parent.parent,
            timeout=32,
            env={
                k: v
                for k, v in os.environ.items()
                if k in {"PATH", "LANG", "LC_ALL", "TESSDATA_PREFIX", "SYSTEMROOT"}
            }
            | {"OPENBLAS_NUM_THREADS": "1", "OMP_THREAD_LIMIT": "1"},
        )
        if result.returncode:
            raise HTTPException(
                422,
                "This original could not be previewed. For a locked file, upload an unlocked copy.",
            )
        return json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise HTTPException(
            503, "This document took too long to open. Try a smaller copy."
        )
    finally:
        _render_slots.release()


def match_number(locator, kind):
    match = re.search(r"\b" + kind + r"\s+(\d{1,6})\b", locator, re.IGNORECASE)
    return max(1, int(match[1])) if match else None


def choose_sheet(titles, sheet, locator):
    if not titles:
        raise ValueError("Empty workbook")
    wanted = re.split(r"\s+·\s+", locator, maxsplit=1)[0].casefold()
    return next(
        (i for i, t in enumerate(titles, 1) if t.casefold() == wanted),
        min(sheet, len(titles)),
    )


def display_cell(value):
    if value is None:
        return ""
    if isinstance(value, datetime):
        return (
            value.date().isoformat()
            if value.time() == datetime.min.time()
            else value.isoformat(sep=" ")
        )
    return str(value)


def row_page(rows, titles, sheet, page, locator, kind="table", unit="Row"):
    focus = match_number(locator, unit)
    page = min((MAX_ROWS - 1) // ROWS + 1, (focus - 1) // ROWS + 1 if focus else page)
    start = (page - 1) * ROWS
    original = list(islice(rows, start, min(start + ROWS + 1, MAX_ROWS + 1)))
    result = {
        "kind": kind,
        "sheet": sheet,
        "sheets": titles,
        "page": page,
        "unit": unit,
        "hasNext": len(original) > ROWS and start + ROWS < MAX_ROWS,
        "rows": [],
        "focus": focus,
        "notice": "",
    }
    limits = set()
    for number, raw in enumerate(original[:ROWS], start + 1):
        cells = []
        if len(raw) > MAX_COLUMNS:
            limits.add("Only the first 250 columns are shown.")
        for value in raw[:MAX_COLUMNS]:
            cell = display_cell(value)
            limit = MAX_TEXT if kind == "text" else 1000
            if len(cell) > limit:
                cell = cell[:limit] + "…"
                limits.add("Long entries are shortened in this preview.")
            cells.append(cell)
        result["rows"].append({"number": number, "cells": cells})
    if len(original) > ROWS and start + ROWS == MAX_ROWS:
        limits.add("The preview covers the first 25,000 rows.")
    result["notice"] = " ".join(sorted(limits))
    return result


def source_text(source):
    raw = source if isinstance(source, bytes) else source.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def workbook(source, extension, page, sheet, locator):
    if extension in (".xlsx", ".xlsm"):
        import openpyxl

        from .ingest import check_archive

        check_archive(source)
        book = openpyxl.load_workbook(
            source, read_only=True, data_only=True, keep_links=False
        )
        try:
            worksheets = book.worksheets
            titles = [w.title for w in worksheets[:250]]
            sheet = choose_sheet(titles, sheet, locator)
            ws = worksheets[sheet - 1]
            # Some producers omit dimensions or pad every row out to 16K columns.
            rows = ws.iter_rows(
                values_only=True,
                max_col=min(ws.max_column or MAX_COLUMNS, MAX_COLUMNS + 1),
            )
            return row_page(rows, titles, sheet, page, locator)
        finally:
            book.close()

    import xlrd

    book = xlrd.open_workbook(str(source), on_demand=True)
    try:
        titles = book.sheet_names()[:250]
        sheet = choose_sheet(titles, sheet, locator)
        ws = book.sheet_by_index(sheet - 1)

        def rows():
            for i in range(ws.nrows):
                yield [
                    xlrd.xldate_as_datetime(c.value, book.datemode)
                    if c.ctype == xlrd.XL_CELL_DATE
                    else c.value
                    for c in ws.row_slice(i, 0, MAX_COLUMNS + 1)
                ]

        return row_page(rows(), titles, sheet, page, locator)
    finally:
        book.release_resources()


def word(source, extension, page, sheet, locator):
    if extension == ".doc":
        try:
            data = subprocess.run(
                ["antiword", str(source)], capture_output=True, check=True, timeout=10
            )
        except (OSError, subprocess.SubprocessError):
            return {
                "kind": "unavailable",
                "notice": "Save this older Word document as DOCX to read it here.",
            }
        lines = data.stdout.decode("utf-8", errors="replace").splitlines()
        return row_page(
            ([line] for line in lines), [], 1, page, locator, "text", "Line"
        )

    from docx import Document

    from .ingest import check_archive

    check_archive(source)
    doc = Document(source)
    tables = doc.tables
    titles = [
        "Document text",
        *[f"Table {i}" for i in range(1, min(len(tables), 249) + 1)],
    ]
    sheet = choose_sheet(titles, sheet, locator)
    if sheet == 1:
        return row_page(
            ([p.text] for p in doc.paragraphs),
            titles,
            sheet,
            page,
            locator,
            "text",
            "Paragraph",
        )
    table = tables[sheet - 2]
    return row_page(
        ([c.text for c in r.cells[: MAX_COLUMNS + 1]] for r in table.rows),
        titles,
        sheet,
        page,
        locator,
    )


def visual(image, page, count, text="", unit="Page", *, indexed_text=None):
    from PIL import Image

    from .ingest import recognize

    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, "white")
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        image = canvas
    elif image.mode != "RGB":
        image = image.convert("RGB")
    ocr = indexed_text is not None or not text.strip()
    if indexed_text is not None:
        text = indexed_text
    elif ocr:
        try:
            text = recognize(image)
        except (OSError, RuntimeError, ValueError):
            text = ""
    data = io.BytesIO()
    image.save(data, format="JPEG", quality=88, optimize=True)
    return {
        "kind": "image",
        "page": page,
        "pageCount": count,
        "unit": unit,
        "hasNext": page < count,
        "image": base64.b64encode(data.getvalue()).decode("ascii"),
        "width": image.width,
        "height": image.height,
        "text": text[:MAX_TEXT].strip(),
        "ocr": ocr,
        "notice": "The readable text is shortened for this page."
        if len(text) > MAX_TEXT
        else "",
    }


def read_preview(source, extension, page, sheet, locator, indexed_text=None):
    if extension in (".ods", ".odt", ".pptx"):
        from .office import read_office

        tables, pieces = read_office(source, extension)
        if tables:
            titles = [title for title, _ in tables]
            selected = choose_sheet(titles, sheet, locator)
            return row_page(tables[selected - 1][1], titles, selected, page, locator)
        unit = "Slide" if extension == ".pptx" else "Paragraph"
        return row_page(([text] for _, text in pieces), [], 1, page, locator, "text", unit)
    if extension in (".csv", ".tsv"):
        text = source_text(source)
        from .ingest import csv_dialect

        return row_page(
            csv.reader(io.StringIO(text, newline=""), csv_dialect(text, extension)),
            ["Sheet 1"],
            1,
            page,
            locator,
        )
    if extension in {".txt", ".md", ".json", ".xml", ".ofx", ".eml", ".html", ".rtf"}:
        lines = io.StringIO(source_text(source), newline=None)
        return row_page(
            ([l.rstrip("\n")] for l in lines), [], 1, page, locator, "text", "Line"
        )
    if extension in (".xlsx", ".xlsm", ".xls"):
        return workbook(source, extension, page, sheet, locator)
    if extension in (".docx", ".doc"):
        return word(source, extension, page, sheet, locator)
    if extension == ".pdf":
        import pypdfium2 as pdfium

        with pdfium.PdfDocument(str(source)) as doc:
            number = min(match_number(locator, "page") or page, len(doc))
            with closing(doc[number - 1]) as pdf_page:
                w, h = pdf_page.get_size()
                if min(w, h) <= 0:
                    raise ValueError("Invalid page dimensions")
                # Limit bitmap dimensions before allocating or decoding the page.
                bitmap = pdf_page.render(scale=min(2.4, MAX_IMAGE_SIDE / max(w, h)))
                try:
                    textpage = pdf_page.get_textpage()
                    try:
                        text = (
                            textpage.get_text_range(
                                0, min(textpage.count_chars(), MAX_TEXT + 1)
                            )
                            if textpage.count_chars()
                            else ""
                        )
                    finally:
                        textpage.close()
                    return visual(
                        bitmap.to_pil(),
                        number,
                        len(doc),
                        text,
                        indexed_text=indexed_text,
                    )
                finally:
                    bitmap.close()
    if extension in {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".heic", ".heif"}:
        from PIL import Image, ImageOps

        enable_photo(extension)
        with Image.open(source) as image:
            count = getattr(image, "n_frames", 1)
            number = min(match_number(locator, "image") or page, count)
            image.seek(number - 1)
            if image.width * image.height > MAX_PIXELS:
                return {
                    "kind": "unavailable",
                    "notice": "This scan is too large to preview. Upload a smaller image.",
                }
            return visual(
                ImageOps.exif_transpose(image),
                number,
                count,
                unit="Image",
                indexed_text=indexed_text,
            )
    return {"kind": "unavailable", "notice": "This file format has no in-app preview."}


if __name__ == "__main__":
    options = json.load(sys.stdin)
    path = Path(options["path"])
    # Limits apply only to this child, irrespective of the API worker's other requests.
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (1_200_000_000, 1_200_000_000))
        resource.setrlimit(resource.RLIMIT_CPU, (25, 26))
    print(
        json.dumps(
            read_preview(
                path,
                path.suffix.lower(),
                options["page"],
                options["sheet"],
                options["locator"],
                options.get("indexedText"),
            )
        )
    )
