"""Bounded XML readers for open document text, spreadsheets and presentations."""

import re
import xml.etree.ElementTree as ET
import zipfile

NS = {"table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
      "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
      "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0"}


def attribute(node, namespace, name, default=None):
    return node.get(f"{{{NS[namespace]}}}{name}", default)


def xml_part(archive, name):
    info = archive.getinfo(name)
    if info.file_size > 24_000_000:
        raise ValueError("An office document part is too large.")
    raw = archive.read(info)
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", raw.replace(b"\0", b""), re.I):
        raise ValueError("External document definitions are unsupported.")
    return ET.fromstring(raw)


def read_office(source, extension, skipped=None):
    with zipfile.ZipFile(source) as archive:
        entries = archive.infolist()
        if len(entries) > 6000 or sum(entry.file_size for entry in entries) > 100_000_000:
            raise ValueError("The office document is too large to unpack.")
        if extension == ".pptx":
            slides = sorted((name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)),
                            key=lambda name: int(re.search(r"(\d+)\.xml$", name)[1]))
            if skipped is not None and len(slides) > 60:
                skipped.append(f"Slides 61–{len(slides)} (import limit)")
            return [], [(f"Slide {i}", "\n".join(node.text or "" for node in xml_part(archive, name).iter()
                        if node.tag.endswith("}t"))) for i, name in enumerate(slides[:60], 1)]
        root = xml_part(archive, "content.xml")
        if extension == ".odt":
            return [], [(f"Paragraph {i}", "".join(node.itertext()))
                        for i, node in enumerate(root.findall(".//text:p", NS), 1)]
        sheets = root.findall(".//office:spreadsheet/table:table", NS)
        if skipped is not None and len(sheets) > 30:
            skipped.append(f"Sheets 31–{len(sheets)} (import limit)")
        tables = []
        expanded = 0
        for sheet in sheets[:30]:
            rows = []
            for node in sheet.findall(".//table:table-row", NS):
                row = []
                for cell in node:
                    if cell.tag.rsplit("}", 1)[-1] not in {"table-cell", "covered-table-cell"}:
                        continue
                    value = attribute(cell, "office", "date-value") or attribute(cell, "office", "value")
                    if value is None:
                        value = " ".join("".join(p.itertext()) for p in cell.findall("text:p", NS))
                    repeat = int(attribute(cell, "table", "number-columns-repeated", "1"))
                    if not 1 <= repeat <= 250 - len(row):
                        if value:
                            raise ValueError("Split this large worksheet before importing.")
                        break
                    row.extend([value] * repeat)
                repeat = int(attribute(node, "table", "number-rows-repeated", "1"))
                if not 1 <= repeat <= 25000 - len(rows):
                    if any(row):
                        raise ValueError("Split this large worksheet before importing.")
                    break
                expanded += repeat * sum(1 + len(str(cell)) for cell in row)
                if expanded > 8_000_000:
                    raise ValueError("Split this large worksheet before importing.")
                rows.extend([row] * repeat)
            tables.append((attribute(sheet, "table", "name", "Sheet"), rows))
        return tables, []
