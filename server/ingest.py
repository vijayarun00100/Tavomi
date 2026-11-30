"""Bounded, local extraction. A source locator accompanies each usable fact."""

import csv
from collections import Counter
import io
import re
import subprocess
import unicodedata
import zipfile
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .services import PAN, identity_document, mask

CATEGORIES = {
    "dividend": r"\bdividend\b|ஈவுத்தொகை|लाभांश",
    "internal": r"own[- ]account transfer|self[- ]transfer|transfer between (?:my|own) accounts|சொந்த கணக்குகளுக்கு|अपने खातों के बीच",
    "repair": r"repair|பழுது|मरम्मत",
    "gold": r"gold\s+(?:saving|scheme|chit)|scheme\s+instal|தங்கச் சீட்டு|स्वर्ण योजना|gold\s+instal",
    "lent": r"\bhand[- ]?loan\b|kai maathu|udhaar diya|கைமாத்து|उधार दिया",
    "debt": r"\bemi\b|loan (?:repayment|instal)|கடன் தவணை|किस्त",
    "deposit": r"\b(?:fixed|term) deposit\b|\bFD (?:deposit|renewal|interest)\b|வைப்புத்தொகை|सावधि जमा",
    "retirement": r"\b(?:PPF|EPF|NPS|provident fund|pension)\b|ஓய்வூதியம்|पेंशन",
    "investment": r"\b(?:SIP|mutual fund)\b|மியூச்சுவல் ஃபண்ட்|म्यूचुअल फंड",
    "locker": r"\blocker\b|லாக்கர்|लॉकर",
    "subscription": r"\bsubscription\b|சந்தா|सदस्यता",
    "insurance": r"\bpremium\b|\binsurance\b|\blic\b|காப்பீடு|बीमा",
    "salary": r"\bsalary\b|\bpay ?slip\b|சம்பளம்|ஊதியம்|वेतन|तनख्वाह",
    "stocks": r"\bdiv(?:idend)?\b|zerodha|demat|broker|பங்கு|लाभांश",
    "tax": r"income tax|tax refund|tax paid|\bitr\b|आयकर|வருமானவரி",
    "transfer": r"\bupi\b|personal transfer",
}


def infer(text):
    return next(
        (k for k, p in CATEGORIES.items() if re.search(p, text, re.IGNORECASE)),
        "unknown",
    )


def cents(value):
    if isinstance(value, float):
        value = f"{value:.2f}"
    if value is None or str(value).strip() in ("", "-", "—"):
        return 0
    text = re.sub(r"(?i)^(?:₹|INR\b|Rs\.?)\s*", "", str(value).strip()).removesuffix("/-")
    text = re.sub(r"(?i)\s+(?:cr|dr)\.?$", "", text).strip()
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1].strip()
    elif text.endswith("-"):
        text = "-" + text[:-1].strip()
    if not re.fullmatch(r"[+-]?(?:\d{1,15}|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?:\.\d{1,2})?", text):
        raise ValueError("Unrecognised amount")
    text = text.replace(",", "")
    if len(text.split(".")[0].lstrip("+-")) > 15:
        raise ValueError("Unrecognised amount")
    try:
        return int(Decimal(text) * 100)
    except InvalidOperation as exc:
        raise ValueError("Unrecognised amount") from exc


def signed_balance(value):
    """A running balance in paise. Dr marks an overdrawn balance. Cr and no suffix are positive."""
    paise = cents(value)
    return -paise if re.search(r"(?i)\s+dr\.?$", str(value).strip()) else paise


def balance_follows(previous, current, change):
    """True when the balance column agrees with the entry, for oldest-first or newest-first statements."""
    previous_balance, previous_change = previous
    return current == previous_balance + change or previous_balance == current + previous_change


def day(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    value = re.sub(r"[ T]\d{1,2}:\d{2}(?::\d{2})?$", "", str(value).strip())
    value = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in value)
    for fmt in (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%d %b %Y",
        "%d-%b-%Y",
        "%d/%m/%y",
        "%d-%b-%y",
        "%d-%m-%y",
        "%d.%m.%y",
        "%d %b %y",
        "%b %d, %Y",
        "%b %d %Y",
        "%d-%B-%Y",
        "%d %B %Y",
    ):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def field(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = re.sub(r"\s*\((?:inr|rs\.?|₹)\)\s*$", "", value)
    return "".join(c for c in value if unicodedata.category(c)[0] in "LMN")


ALIASES = {
    "date": ("date", "txndate", "trandate", "transactiondate", "valuedate", "postingdate", "time", "datetime", "dateandtime", "தேதி", "दिनांक", "तारीख"),
    "name": (
        "name",
        "description",
        "narration",
        "particulars",
        "merchant",
        "recipient",
        "payee",
        "sender",
        "details",
        "paidto",
        "receivedfrom",
        "transactiondetails",
        "விவரம்",
        "विवरण",
    ),
    "debit": (
        "debit",
        "debitinr",
        "withdrawal",
        "withdrawals",
        "withdrawalamt",
        "withdrawalamount",
        "debitamount",
        "paidout",
        "பற்று",
        "नामे",
    ),
    "credit": (
        "credit",
        "creditinr",
        "deposit",
        "deposits",
        "depositamt",
        "depositamount",
        "creditamount",
        "paidin",
        "வரவு",
        "जमा",
    ),
    "amount": ("amount", "amountinr", "transactionamount", "தொகை", "राशि", "रकम"),
    "direction": ("direction", "type", "crdr", "drcr", "transactiontype"),
    "reference": (
        "reference",
        "ref",
        "referenceid",
        "transactionid",
        "utr",
        "referenceno",
        "chqrefno",
        "refno",
    ),
    "party": ("payeeidentifier", "vpa", "upiid", "merchantid"),
    "holder": ("holder", "accountholder", "accountholdername", "recordholder"),
    "purpose": ("purpose", "category"),
    "balance": ("balance", "runningbalance", "availablebalance", "ledgerbalance", "closingbalance", "இருப்பு", "शेष", "बैलेंस", "शेषराशि"),
}


BALANCE_LABEL = re.compile(
    r"^(opening|closing)\s+balance(?:\s*\((?:INR|Rs\.?|₹)\))?\s*(?::\s*(.*))?$",
    re.IGNORECASE,
)
SCOPE_COLUMNS = {
    "account": ("account", "accountno", "accountnumber", "accountid", "acno", "acctno"),
    "period": ("statementperiod", "period"),
    "start": ("statementfrom", "periodfrom"),
    "end": ("statementto", "periodto"),
    "currency": ("currency", "ccy", "accountcurrency", "statementcurrency"),
}
BALANCE_AMOUNT = re.compile(
    r"^(?:(?:₹|INR|Rs\.?)\s*)?(-?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d{1,2})?)"
    r"(?:\s*(Cr|Dr)\.?)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class BalanceMarker:
    row: int
    paise: int
    date: str


@dataclass
class StatementBalances:
    # All metadata is transient. Only masked sheet names and row locators enter document detail.
    markers: dict = dataclass_field(default_factory=dict)
    scopes: dict = dataclass_field(default_factory=dict)
    ambiguous: bool = False
    headers: int = 0
    first_entry: int = 0
    last_entry: int = 0

    def scope(self, key, raw):
        value = str(raw if raw is not None else "").strip().casefold()
        if not value or self.scopes.setdefault(key, value) != value:
            self.ambiguous = True
        if key == "currency" and value not in {"inr", "rs", "rs.", "₹"}:
            self.ambiguous = True

    def capture(self, row, index):
        cells = [v for v in row if v is not None and str(v).strip()]
        for position, cell in enumerate(cells):
            match = BALANCE_LABEL.fullmatch(str(cell).strip())
            if not match:
                continue
            kind = match[1].lower()
            values = cells[:position] + cells[position + 1 :]
            if match[2]:
                values.append(match[2])
            dates, amounts = [], []
            for value in values:
                parsed_date = day(value)
                if parsed_date:
                    dates.append(parsed_date)
                else:
                    amounts.append(str(value).strip())
            parsed = BALANCE_AMOUNT.fullmatch(amounts[0]) if len(amounts) == 1 else None
            if not parsed or kind in self.markers or len(dates) > 1:
                self.ambiguous = True
                self.markers[kind] = None
                return True
            try:
                amount = cents(parsed[1])
            except ValueError:
                self.ambiguous = True
                self.markers[kind] = None
                return True
            sign = (parsed[2] or "").casefold()
            if sign == "cr" and amount < 0:
                self.ambiguous = True
            self.markers[kind] = BalanceMarker(
                index,
                -abs(amount) if sign == "dr" else amount,
                dates[0] if dates else "",
            )
            return True
        return False

    def result(self, sheet, txns, failures):
        if not self.markers:
            return "", False
        source = mask(sheet)
        unavailable = (
            f"Balance check unavailable. Review the original statement ({source}).",
            False,
        )
        if (
            self.ambiguous
            or failures
            or self.headers != 1
            or not txns
            or self.markers.keys() != {"opening", "closing"}
        ):
            return unavailable
        opening, closing = self.markers["opening"], self.markers["closing"]
        dates = [t["date"] for t in txns]
        start = day(self.scopes["start"]) if "start" in self.scopes else ""
        end = day(self.scopes["end"]) if "end" in self.scopes else ""
        if ("start" in self.scopes and not start) or ("end" in self.scopes and not end):
            return unavailable
        if (opening.date and min(dates) < opening.date) or (
            closing.date and max(dates) > closing.date
        ):
            return unavailable
        if (start and min(dates) < start) or (end and max(dates) > end):
            return unavailable
        # Support endpoint rows in either order and summary pairs before/after the ledger.
        if any(
            self.first_entry < row < self.last_entry
            for row in (opening.row, closing.row)
        ):
            return unavailable
        expected = opening.paise + sum(
            t["amountPaise"] if t["direction"] == "credit" else -t["amountPaise"]
            for t in txns
        )
        locations = f"{source} · opening row {opening.row}, closing row {closing.row}"
        if expected == closing.paise:
            return (
                f"Closing balance agrees with the opening balance and extracted entries ({locations}).",
                False,
            )
        from .finance import inr

        return (
            f"Balance mismatch: expected {inr(expected)}, statement shows {inr(closing.paise)}. "
            f"Review the original ({locations})."
        ), True


SUMMARY_ROW = re.compile(r"^(?:grand\s+total|sub\s*total|total|(?:opening|closing) balance|balance\s+(?:b/f|c/f|brought forward|carried forward)|(?:brought|carried) forward)\s*[:.]?$", re.I)
NUMERIC_DAY = re.compile(r"^(\d{1,2})([/.-])(\d{1,2})\2(\d{2}|\d{4})(?:[ T]\d{1,2}:\d{2}(?::\d{2})?)?$")
FOREIGN_MONEY = re.compile(r"\b(?:USD|EUR|GBP|JPY|AED|SGD|CAD|AUD|CHF|CNY)\b|[$€£¥]", re.I)


def date_order(rows, column):
    choices = set()
    for row in rows:
        match = NUMERIC_DAY.fullmatch(str(row[column]).strip()) if column < len(row) else None
        if match:
            d, m = int(match[1]), int(match[3])
            if d > 12 >= m:
                choices.add("day")
            elif m > 12 >= d:
                choices.add("month")
    return next(iter(choices)) if len(choices) == 1 else None


def ledger_day(value, order):
    match = NUMERIC_DAY.fullmatch(str(value).strip())
    if not match:
        return day(value)
    one, two = int(match[1]), int(match[3])
    if order == "month" or order is None and two > 12 >= one:
        value = f"{two}/{one}/{match[4]}"
    return day(value)


def date_order_assumed(value, order):
    """Whether a numeric date such as 05/06/2026 was read day-first only because nothing showed the order."""
    match = NUMERIC_DAY.fullmatch(str(value).strip())
    return bool(match) and order is None and int(match[1]) != int(match[3]) and max(int(match[1]), int(match[3])) <= 12


MAX_REVIEW_ROWS = 200


def scope_label(row):
    """The statement's own period or account line, such as "Statement from", which is not an entry."""
    label = str(row[0] or "").partition(":")[0]
    return any(field(label) in names for names in SCOPE_COLUMNS.values())


def check_balance(cell, prior, change, flag):
    """Flag a balance that cannot be read or disagrees with the entry. Returns what the next row is checked against."""
    if not str(cell).strip():
        return None
    try:
        current = signed_balance(cell)
    except ValueError:
        flag("The balance could not be read")
        return None
    if prior and not balance_follows(prior, current, change):
        flag("The balance does not follow from the previous row")
    return current, change


def join_split_headings(rows):
    """Merged heading cells leave the column names on two rows. Join them into the first and blank the second, so row numbers stay true."""
    rows = [list(row) for row in rows]
    sides = {name for key in ("debit", "credit") for name in ALIASES[key]}
    for index in range(len(rows) - 1):
        top, below = rows[index], rows[index + 1]
        names, lower = {field(cell) for cell in top}, {field(cell) for cell in below}
        if (names & set(ALIASES["date"]) and not names & sides and lower & sides and not lower & set(ALIASES["date"])
                and not any(char.isdigit() for cell in below for char in str(cell or ""))):
            width = max(len(top), len(below))
            top, below = top + [None] * (width - len(top)), below + [None] * (width - len(below))
            rows[index], rows[index + 1] = [lower_cell if str(lower_cell or "").strip() else top_cell for top_cell, lower_cell in zip(top, below)], []
    return rows


def parse_tables(tables, doc_id, *, balances=None, notes=None):
    """Read ledger rows. Returns the entries and the rows that need a person's check, each with its location and reason."""
    data, failures = [], []
    previous_page = None
    for sheet, rows in tables:
        rows = join_split_headings(rows)
        cols = {}
        column_order = None
        last = None
        prior = None
        page = re.fullmatch(r"Page (\d+), table (\d+)", sheet)
        if page and previous_page and rows:
            number, table, width, prior_cols, prior_order = previous_page
            first = rows[0]
            if int(page[1]) == number + 1 and int(page[2]) == table and len(first) == width:
                if prior_cols["date"] < width and ledger_day(first[prior_cols["date"]], prior_order):
                    cols, column_order = prior_cols.copy(), prior_order
        previous_page = None
        for index, row in enumerate(rows, 1):
            if index > 25000:
                raise ValueError(
                    "A worksheet exceeds 25,000 rows. Split it before importing."
                )
            def flag(reason, index=index, sheet=sheet):
                if len(failures) < MAX_REVIEW_ROWS:
                    failures.append({"locator": f"{sheet} · row {index}", "reason": reason,
                                     "text": mask(" ".join(str(cell) for cell in row if cell is not None))[:160]})

            headers = [field(cell) for cell in row]
            positions = {
                key: [j for j, h in enumerate(headers) if h in a]
                for key, a in ALIASES.items()
            }
            candidate = {key: matches[0] if matches else None for key, matches in positions.items()}
            if candidate["date"] is not None and any(
                candidate[k] is not None for k in ("amount", "credit", "debit")
            ):
                if any(len(positions[k]) > 1 for k in ("date", "debit", "credit", "amount", "direction")):
                    flag("The same column appears twice")
                    cols = {}
                    continue
                cols = candidate
                prior = None
                cols["currency"] = next((j for j, h in enumerate(headers) if h in SCOPE_COLUMNS["currency"]), None)
                column_order = date_order(rows[index:], cols["date"])
                if balances is not None:
                    balances.headers += 1
                    for key, names in SCOPE_COLUMNS.items():
                        positions = [
                            i for i, name in enumerate(headers) if name in names
                        ]
                        if len(positions) > 1:
                            balances.ambiguous = True
                        cols[key] = positions[0] if positions else None
                continue
            if balances is not None and balances.capture(row, index):
                continue
            if balances is not None and not cols and headers:
                label, _, attached = str(row[0] or "").partition(":")
                for key, names in SCOPE_COLUMNS.items():
                    if field(label) in names:
                        balances.scope(
                            key,
                            " ".join(
                                [attached, *(str(v) for v in row[1:] if v is not None)]
                            ).strip(),
                        )
            if not any(str(v or "").strip() for v in row) or any(SUMMARY_ROW.fullmatch(str(cell or "").strip()) for cell in row):
                continue
            if not cols:
                if not scope_label(row) and any(day(cell) for cell in row if isinstance(cell, (str, date))):
                    flag("A dated row appears before any column headings")
                continue

            def get(k, cols=cols, row=row):
                i = cols.get(k)
                return (
                    row[i]
                    if i is not None and i < len(row) and row[i] is not None
                    else ""
                )

            if balances is not None:
                for key in SCOPE_COLUMNS:
                    if cols.get(key) is not None:
                        balances.scope(key, get(key))
            rawday = ledger_day(get("date"), column_order)
            if rawday and notes is not None and date_order_assumed(get("date"), column_order):
                notes.add("Dates such as 05/06/2026 were read day first")
            if not rawday:
                if last and not get("date") and get("name") and not any(get(k) for k in ("credit", "debit", "amount", "reference")):
                    last["description"] = (last["description"] + " " + mask(get("name")))[:400]
                    continue
                flag("The date could not be read")
                prior = None
                continue
            try:
                currency = str(get("currency")).strip().casefold()
                if (currency and currency not in {"inr", "rs", "rs.", "₹"}) or any(FOREIGN_MONEY.search(str(get(k))) for k in ("credit", "debit", "amount")):
                    raise ValueError("Currency requires review")
                dr, cr = cents(get("debit")), cents(get("credit"))
                if balances is not None and (dr < 0 or cr < 0):
                    balances.ambiguous = True
                if dr < 0 or cr < 0:
                    raise ValueError("Reversal direction requires review")
                if dr and cr:
                    raise ValueError("Both sides set")
                if dr or cr:
                    amount = dr or cr
                    direction = "debit" if dr else "credit"
                else:
                    amount = cents(get("amount"))
                    code = str(get("direction")).strip().casefold()
                    suffix = re.search(r"\s+(cr|dr)\.?$", str(get("amount")).strip(), re.I)
                    if suffix and not code:
                        code = suffix[1].casefold()
                    if not amount:
                        if balances is not None:
                            balances.ambiguous = True
                        continue
                    if code in ("credit", "cr", "in", "deposit", "income", "refund"):
                        direction = "credit"
                        if balances is not None and amount < 0:
                            balances.ambiguous = True
                    elif (
                        code in ("debit", "dr", "out", "withdrawal", "expense")
                        or amount < 0
                    ):
                        direction = "debit"
                    else:
                        raise ValueError("Unsigned amount with no direction")
                if amount == 0:
                    continue
                prior = check_balance(get("balance"), prior, abs(amount) if direction == "credit" else -abs(amount), flag)
            except ValueError as error:
                flag(str(error))
                prior = None
                continue
            name = mask(get("name")).strip() or "Unnamed entry"
            category = infer(name + " " + str(get("purpose")))
            locator = f"{sheet} · row {index}"
            raw_ref = str(get("reference")).strip()
            from .db import pan_fingerprint

            txn = {
                "id": str(uuid5(NAMESPACE_URL, doc_id + "/" + locator)),
                "date": rawday,
                "name": name[:220],
                "holder": mask(get("holder")).strip()[:120],
                "description": name[:400],
                "amountPaise": abs(amount),
                "direction": direction,
                "category": category,
                "baseCategory": category,
                "status": "possible",
                "reference": mask(raw_ref)[:120],
                "referenceKey": pan_fingerprint(raw_ref.upper()) if raw_ref else "",
                "partyId": mask(get("party"))[:100],
                "documentId": doc_id,
                "locator": locator,
                "evidence": [],
            }
            data.append(txn)
            last = txn
            if balances is not None:
                balances.first_entry = balances.first_entry or index
                balances.last_entry = index
        if page and cols and rows and last:
            previous_page = (int(page[1]), int(page[2]), len(rows[-1]), cols, column_order)
    return data, failures


def check_archive(path):
    with zipfile.ZipFile(path) as archive:
        parts = archive.infolist()
        if len(parts) > 3500 or sum(p.file_size for p in parts) > 80_000_000:
            raise ValueError("This office document is too large to extract safely.")


def recognize(image):
    import pytesseract

    if image.width * image.height > 24_000_000:
        raise ValueError("Choose a smaller scan.")
    available = set(pytesseract.get_languages(config=""))
    languages = "+".join(l for l in ("eng", "tam", "hin") if l in available)
    if not languages:
        raise ValueError("OCR language data is unavailable.")
    return pytesseract.image_to_string(image, lang=languages, timeout=20)


# A date followed by an amount on one line: a payment row.
PAYMENT_ROW = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[-/. ](?:\d{1,2}|[A-Za-z]{3,9})[-/. ]\d{2,4})\b.*?\b\d[\d,]*(?:\.\d{2})?\b"
)


def scanned_region(page):
    """Find a substantial raster region even when the page has a text header."""
    regions = []
    for image in page.images:
        left, top = max(0, image["x0"]), max(0, image["top"])
        right, bottom = min(page.width, image["x1"]), min(page.height, image["bottom"])
        if (
            left < right
            and top < bottom
            and (right - left) * (bottom - top) >= page.width * page.height / 8
        ):
            regions.append((left, top, right, bottom))
    if regions:
        left, top, right, bottom = zip(*regions)
        return min(left), min(top), max(right), max(bottom)
    return None


def read_pdf_image(path, number, page, region, read_image):
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(str(path)) as document:
        size = max(page.width, page.height)
        image = document[number - 1].render(scale=min(1.7, 3500 / size)).to_pil()
        if region:
            image = image.crop(
                tuple(
                    round(value * scale)
                    for value, scale in zip(
                        region,
                        (image.width / page.width, image.height / page.height) * 2,
                    )
                )
            )
        return read_image(image, f"Page {number}")


def spreadsheet_dates(rows, parse):
    column = None
    result = []
    for row in rows:
        headers = [i for i, cell in enumerate(row) if field(cell) in ALIASES["date"]]
        if len(headers) == 1:
            column = headers[0]
        elif column is not None and column < len(row) and type(row[column]) in (int, float) and 20000 <= row[column] <= 80000:
            row = list(row)
            row[column] = parse(row[column])
        result.append(row)
    return result


def csv_dialect(text, extension):
    """The delimiter that splits most lines into the same number of columns, so 1,234.50 inside a semicolon file stays whole."""
    if extension == ".tsv":
        return csv.excel_tab
    sample = text[:8000].splitlines()[:40]
    best = (0, 0, ",")
    for delimiter in ",;\t|":
        counts = Counter(len(row) for row in csv.reader(sample, delimiter=delimiter) if row)
        columns, lines = counts.most_common(1)[0] if counts else (1, 0)
        best = max(best, (lines if columns > 1 else 0, columns, delimiter), key=lambda item: item[:2])
    return type("Dialect", (csv.excel,), {"delimiter": best[2]})


def content(path, extension, read_image=None, unreadable=None):
    read_image = read_image or (lambda image, _locator: recognize(image))
    tables, pieces = [], []
    if extension in (".ods", ".odt", ".pptx"):
        from .office import read_office

        return read_office(path, extension, unreadable)
    if extension in (".xlsx", ".xlsm"):
        import openpyxl

        check_archive(path)
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            if unreadable is not None:
                unreadable.extend(f"Sheet {i} (import limit)" for i in range(31, min(len(workbook.worksheets), 60) + 1))
                if len(workbook.worksheets) > 60:
                    unreadable.append(f"Sheets 61–{len(workbook.worksheets)} (import limit)")
            for sheet in workbook.worksheets[:30]:
                if (sheet.max_row or 0) > 25000 or (sheet.max_column or 0) > 250:
                    raise ValueError("Split this large worksheet before importing.")
                from openpyxl.utils.datetime import from_excel

                tables.append((sheet.title, spreadsheet_dates(list(sheet.values), lambda value: from_excel(value, workbook.epoch))))
        finally:
            workbook.close()
    elif extension == ".xls":
        import xlrd

        book = xlrd.open_workbook(path)
        if unreadable is not None and book.nsheets > 30:
            unreadable.append(f"Sheets 31–{book.nsheets} (import limit)")
        for sheet in book.sheets()[:30]:
            if sheet.nrows > 25000 or sheet.ncols > 250:
                raise ValueError("Split this large worksheet before importing.")
            rows = []
            for i in range(sheet.nrows):
                rows.append(
                    [
                        xlrd.xldate_as_datetime(c.value, book.datemode)
                        if c.ctype == xlrd.XL_CELL_DATE
                        else c.value
                        for c in sheet.row(i)
                    ]
                )
            tables.append((sheet.name, spreadsheet_dates(rows, lambda value: xlrd.xldate_as_datetime(value, book.datemode))))
    elif extension in (".csv", ".tsv"):
        from .preview import source_text

        text = source_text(path)
        tables = [("Sheet 1", list(csv.reader(io.StringIO(text), dialect=csv_dialect(text, extension))))]
    elif extension == ".pdf":
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages) > 60:
                if unreadable is None:
                    raise ValueError("Split PDFs into at most 60 pages per upload.")
                unreadable.append(f"Pages 61–{len(pdf.pages)} (import limit)")
            for i, page in enumerate(pdf.pages[:60], 1):
                text = page.extract_text() or ""
                region = scanned_region(page)
                # When the text layer over a picture already holds the payment rows (a
                # searchable scan, a watermark), reading the picture would count them twice.
                if region and PAYMENT_ROW.search(page.crop(region).extract_text() or ""):
                    region = None
                if region or len(text.strip()) < 12:
                    try:
                        extracted = read_pdf_image(path, i, page, region, read_image)
                    except (OSError, RuntimeError, ValueError):
                        if unreadable is None:
                            raise
                        extracted = ""
                    if extracted.strip():
                        text = "\n".join(
                            part for part in (text, extracted) if part.strip()
                        )
                    elif unreadable is not None:
                        unreadable.append(f"Page {i}")
                pieces.append((f"Page {i}", text))
                for j, t in enumerate(page.extract_tables(), 1):
                    tables.append((f"Page {i}, table {j}", t))
    elif extension == ".docx":
        from docx import Document

        check_archive(path)
        doc = Document(path)
        pieces = [
            (f"Paragraph {n}", p.text)
            for n, p in enumerate(doc.paragraphs, 1)
            if p.text.strip()
        ]
        tables = [
            (f"Table {i}", [[c.text for c in row.cells] for row in t.rows])
            for i, t in enumerate(doc.tables, 1)
        ]
    elif extension == ".doc":
        try:
            result = subprocess.run(
                ["antiword", str(path)], capture_output=True, check=True, timeout=20
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(
                "Save this older Word document as DOCX and upload it again."
            ) from exc
        pieces = [("Document", result.stdout.decode("utf-8", errors="replace"))]
    elif extension in (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".heic", ".heif"):
        from PIL import Image
        from .preview import enable_photo

        enable_photo(extension)
        with Image.open(path) as image:
            for frame in range(min(getattr(image, "n_frames", 1), 60)):
                image.seek(frame)
                locator = f"Image {frame + 1}"
                try:
                    text = read_image(image, locator)
                except (OSError, RuntimeError, ValueError):
                    if unreadable is None:
                        raise
                    text = ""
                if not text.strip() and unreadable is not None:
                    unreadable.append(locator)
                pieces.append((locator, text))
    elif extension in {".txt", ".md", ".json", ".xml", ".ofx", ".eml", ".html", ".rtf"}:
        from .preview import source_text

        pieces = [("Document", source_text(path))]
    else:
        raise ValueError("Choose a PDF, Excel, CSV, Word, image or text file.")
    return tables, pieces


def sole_amount(text):
    """The one currency amount on a receipt that never says "Amount", such as "INR 5,000.00". Two different amounts need a person."""
    found = list(re.finditer(r"(?i)(?:INR|Rs\.?|₹)\s*([0-9][0-9,]*(?:\.\d{1,2})?)", text))
    return found[0] if found and len({cents(match[1]) for match in found}) == 1 else None


def verified_layout(tables, doc_id, propose):
    if not propose or len(tables) != 1 or len(tables[0][1]) < 4:
        return [], None
    title, rows = tables[0]
    headers = [str(value or "").strip() for value in rows[0]]
    if not 4 <= len(headers) <= 40 or any(day(value) for value in headers) or sum(any(c.isalpha() for c in value) for value in headers) < 4:
        return [], None
    columns = propose(headers)
    if not {"date","balance"} <= set(columns) or not ({"debit","credit"} & columns.keys() or {"amount","direction"} <= columns.keys()):
        return [], None
    candidate = list(headers)
    for key, index in columns.items():
        candidate[index] = ALIASES.get(key, SCOPE_COLUMNS.get(key, (key,)))[0]
    for row in rows[1:]:
        if any(str(value or "").strip() for value in row) and (columns["balance"] >= len(row) or not str(row[columns["balance"]] or "").strip()):
            return [], None
    transactions, rejected = parse_tables([(title, [candidate, *rows[1:]])],doc_id)
    if rejected or len(transactions) < 3:
        return [], None
    return transactions, {key:headers[index] for key,index in columns.items()}


def read_upload(path, name, document_id, *, index=None, read_image=None, case_id=None, propose_columns=None):
    path = Path(path)
    if path.stat().st_size > 20_000_000:
        raise ValueError("The maximum document size is 20 MB.")
    unreadable = [] if index is not None else None
    tables, pieces = content(path, Path(name).suffix.lower(), read_image, unreadable)
    complete_index = True
    if index is not None:
        from .evidence import masked_units

        complete_index = masked_units(tables, pieces, index)
    # PDF statements with text columns but no drawn grid can still contain a delimited table.
    for loc, text in pieces:
        lines = [l for l in text.splitlines() if l.strip()]
        if lines:
            if any("\t" in l for l in lines):
                tables.append((loc, [l.split("\t") for l in lines]))
            elif any("," in l and "date" in l.lower() for l in lines[:10]):
                tables.append((loc, list(csv.reader(lines))))
            elif any(re.search(r"\s{2,}", l) for l in lines):
                tables.append((loc, [re.split(r"\s{2,}", l.strip()) for l in lines]))
    tabular_statement = Path(name).suffix.lower() in {".csv", ".tsv", ".xls", ".xlsx", ".xlsm", ".ods"}
    balances = (
        StatementBalances(ambiguous=len(tables) != 1) if tabular_statement else None
    )
    notes = set()
    txns, failures = parse_tables(tables, document_id, balances=balances, notes=notes)
    column_map = None
    if not txns and not identity_document(name) and not any(identity_document(text) for _, text in pieces):
        txns, column_map = verified_layout(tables,document_id,propose_columns)
        if column_map:
            failures = []
    cells = "\n".join(
        " ".join(str(c or "") for c in row) for _, rows in tables for row in rows
    )
    all_text = "\n".join(text for _, text in pieces) + "\n" + cells
    from .db import pan_fingerprint

    pan_keys = sorted(
        {pan_fingerprint(m.group().upper()) for m in PAN.finditer(all_text)}
    )
    doc = {
        "id": document_id,
        "name": mask(Path(name).name),
        "kind": "statement" if txns else "document",
        "status": "ready" if txns else "review",
        "detail": f"{len(txns)} transaction(s) extracted",
        "panFingerprints": pan_keys,
        "lines": [],
    }
    if column_map:
        doc["layout"] = {"columns":{key:mask(value) for key,value in column_map.items()}, "checkedAgainstRunningBalance":True}
        doc["detail"] += " · inferred columns checked against the running balance"
    if identity_document(name) or identity_document(all_text) and not txns:
        if index is not None:
            index.clear()
        doc.update(kind="identity", localOnly=True, searchCoverage="private", status="ready",
                   detail="Identity document kept for local matching.")
        return doc, []
    if case_id:
        from .document_facts import extract

        doc["typedRecords"] = extract(case_id, pieces, tables)
    if failures:
        doc["detail"] += f" · {len(failures)} row(s) need review"
        doc["reviewRows"] = failures
    doc["detail"] += "".join(f" · {note}" for note in sorted(notes))
    if unreadable is not None:
        doc["searchCoverage"] = (
            "partial"
            if unreadable or not complete_index or failures
            else "ready" if index else "review"
        )
        if unreadable:
            doc["unreadableLocations"] = unreadable
    if balances and balances.headers and balances.markers:
        detail, mismatch = balances.result(tables[0][0], txns, failures)
        doc["detail"] += " · " + detail
        doc["balances"] = [
            {"kind": kind, "date": entry.date, "amountPaise": entry.paise,
             "locator": f"{tables[0][0]} · row {entry.row}"}
            for kind, entry in balances.markers.items() if entry and entry.date and balances.headers == 1
        ] if not balances.ambiguous else []
        if mismatch:
            doc["status"] = "review"
        return doc, txns
    if not txns:
        # Extract receipts conservatively. A plausible category alone never establishes a match.
        lines = [
            (loc, line.strip())
            for loc, text in pieces
            for line in text.splitlines()
            if line.strip()
        ]
        if not lines:
            lines = [
                (sheet, " ".join(str(v or "") for v in row))
                for sheet, rows in tables
                for row in rows
            ]
        reference = re.search(
            r"(?im)\b(?:UTR|ref(?:erence)?(?:\s+(?:no|id))?|order(?:\s+(?:no|id|number))?|transaction\s*(?:id|ref))\b\s*[:#-]?\s*((?=[\w/-]*\d)[\w/-]{4,60})",
            all_text,
        )
        amount = re.search(
            r"(?im)(?:grand total|amount paid|amount|total|paid amount)\s*[:=]?\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
            all_text,
        ) or sole_amount(all_text)
        purpose = infer(all_text)
        is_payslip = bool(re.search(r"(?i)\bpay[ -]?slip\b", all_text))
        if is_payslip:
            # Gross earnings and deductions must never be matched as the net bank credit.
            purpose = "salary"
            net_pay = list(
                re.finditer(
                    r"(?im)^\s*net (?:pay|salary)(?: paid)?\s*[:=]?\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d{1,2})?)(?=\s|$)",
                    all_text,
                )
            )
            # Table/line extraction can repeat the same text. Conflicting net totals or references require review.
            amounts = {cents(match[1]) for match in net_pay}
            amount = net_pay[0] if len(amounts) == 1 and min(amounts) > 0 else None
            if (
                reference
                and len({m[1].upper() for m in reference.re.finditer(all_text)}) != 1
            ):
                reference = None
        elif purpose == "salary":
            amount = None
        if reference and amount and purpose != "unknown":
            raw_ref = reference[1].upper()
            locator = next(
                (loc for loc, line in lines if infer(line) == purpose), "Document"
            )
            typed_date = re.search(
                r"(?im)^\s*(?:payment\s+date|transaction\s+date|paid\s+on|date\s+paid|receipt\s+date|date)\s*[:=]\s*([^\n\r]+)",
                all_text,
            )
            payment_day = day(typed_date[1].strip()) if typed_date else ""
            if (typed_date or is_payslip) and not payment_day:
                doc["detail"] = (
                    "Check the payment date on this receipt before matching."
                )
                return doc, txns
            doc["lines"] = [
                {
                    "reference": mask(raw_ref),
                    "referenceKey": pan_fingerprint(raw_ref),
                    "amountPaise": cents(amount[1]),
                    "date": payment_day,
                    "category": purpose,
                    "locator": locator,
                    "description": next(
                        (
                            mask(line)[:200]
                            for _, line in lines
                            if infer(line) == purpose
                        ),
                        purpose,
                    ),
                }
            ]
            doc.update(
                kind="payslip" if is_payslip else "receipt",
                status="ready",
                detail="Payment reference and purpose extracted",
            )
            holder = re.search(
                r"(?im)^\s*(?:account holder|record holder|policyholder)\s*:\s*(.+)$",
                all_text,
            )
            if holder:
                doc["lines"][0]["holder"] = mask(holder[1].strip())[:120]
        else:
            doc["detail"] = (
                "Review the original. A reliable transaction or receipt match could not be extracted."
            )
        doc["preview"] = mask(" ".join(x[1] for x in lines))[:300]
    return doc, txns
