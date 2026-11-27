"""Originals and ledger for a fictional four-year Indian family archive."""

import csv
import io
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

ARCHIVE_NAME = "Family financial archive · FY 2022–26"
BANKS = ("Indigo Canopy Bank", "Meadow Lantern Bank")
EMPLOYER = "Paper Lantern Design Works"
JEWELLER = "Lotus Loom Jewellers"
INSURER = "Moonfern Life Cover"
_NS = UUID("28c729f0-137e-4cbc-a38e-f9a26cd00a62")
_ORIGINALS = Path(__file__).parent / "archive_originals"
_FOLDERS = (*BANKS, "Payslips", "Jeweller receipts", "Insurance receipts")


def _id(key):
    return str(uuid5(_NS, key))


def _money(paise):
    return f"{paise // 100}.{paise % 100:02}"


@dataclass(frozen=True)
class Payment:
    date: date
    name: str
    paise: int
    direction: str
    reference: str
    purpose: str


@dataclass(frozen=True)
class Voucher:
    category: str
    title: str
    issuer: str
    folder: str
    payment: Payment
    breakdown: tuple = ()

    @property
    def filename(self):
        return f"{self.payment.date:%Y-%m} - {self.issuer} - {self.title}.pdf"

    @property
    def document_id(self):
        return _id("original/" + self.filename)


def _month(fy, index):
    year, month = fy + (index >= 9), (index + 3) % 12 + 1
    period = f"{year % 100:02}{month:02}"
    rate_year = fy - 2022

    def entry(day, name, rupees, flow, code, purpose=""):
        return Payment(
            date(year, month, day),
            name,
            rupees * 100,
            flow,
            f"FAM-{code}-{period}",
            purpose,
        )

    basic = 44000 + 3000 * rate_year
    allowance = 13600 + 650 * rate_year
    retirement = 2600 + 150 * rate_year
    withholding = 3200 + 500 * rate_year
    net = basic + allowance - retirement - withholding
    salary = entry(28, EMPLOYER, net, "credit", "PAY", "Monthly salary")
    gold = entry(5, JEWELLER, 2500, "debit", "LOT")
    # The same own-account transfer appears on both sides with the same reference.
    reserve = 12000 + 1000 * rate_year
    current = [
        entry(
            2,
            "Cedar Rooms Housing",
            14000 + 550 * rate_year,
            "debit",
            "RENT",
            "Monthly rent",
        ),
        entry(10, BANKS[1], reserve, "debit", "SELF", "Own-account transfer"),
        entry(
            16,
            "Paper Kite Electricity",
            1030 + ((index * 83) % 510),
            "debit",
            "POWER",
            "Electricity bill",
        ),
        entry(
            23,
            "Marigold Travel Desk",
            540 + ((month * 67) % 380),
            "debit",
            "TRAVEL",
            "Travel pass",
        ),
        salary,
    ]
    savings = [
        gold,
        entry(10, BANKS[0], reserve, "credit", "SELF", "Own-account transfer"),
        entry(
            14,
            "Fern Basket Market",
            2840 + ((index * 193 + rate_year * 37) % 1240),
            "debit",
            "MARKET",
            "Household groceries",
        ),
        entry(18, "E. Sora", 1250, "debit", "TRF"),
        entry(
            25,
            "Cloud Finch Pharmacy",
            520 + ((index * 47) % 420),
            "debit",
            "MED",
            "Pharmacy purchase",
        ),
    ]
    vouchers = []
    if month in (6, 12, 3):
        vouchers.append(
            Voucher(
                "salary",
                "Payslip",
                EMPLOYER,
                "Payslips",
                salary,
                (
                    ("Basic earnings", basic),
                    ("Allowance", allowance),
                    ("Retirement contribution", -retirement),
                    ("Payroll withholding", -withholding),
                ),
            )
        )
    if month in (5, 6):
        vouchers.append(
            Voucher(
                "gold", "Gold scheme instalment", JEWELLER, "Jeweller receipts", gold
            )
        )
    if year == 2024 and month == 7:
        vouchers.append(
            Voucher("repair", "Chain clasp repair", JEWELLER, "Jeweller receipts", gold)
        )
    if month == 9:
        premium = entry(
            19,
            INSURER,
            8100 + 390 * rate_year,
            "debit",
            "COVER",
            "Annual life insurance premium",
        )
        savings.append(premium)
        vouchers.append(
            Voucher(
                "insurance",
                "Life insurance premium",
                INSURER,
                "Insurance receipts",
                premium,
            )
        )
    if month in (6, 12):
        savings.append(
            entry(
                21,
                "Blue Poppy Textiles",
                470 + rate_year * 36,
                "credit",
                "DIV",
                "Dividend",
            )
        )
    if month == 2:
        current.append(
            entry(
                12,
                "Fictional tax clearing desk",
                1840 + rate_year * 160,
                "credit",
                "TAX",
                "Tax refund",
            )
        )
    return current, savings, vouchers


def _statement(bank, fy, opening, payments):
    from .ingest import infer

    period = f"FY {fy}-{str(fy + 1)[-2:]}"
    filename = f"{period} - {bank} - Account statement.csv"
    document_id = _id("original/" + filename)
    start, end = date(fy, 4, 1), date(fy + 1, 3, 31)
    sheet = [
        ["Fictional bank statement", bank],
        [
            "Account",
            "Family current account" if bank == BANKS[0] else "Family savings account",
        ],
        ["Statement from", start.isoformat()],
        ["Statement to", end.isoformat()],
        ["Opening balance", start.isoformat(), _money(opening)],
        ["Date", "Name", "Purpose", "Debit", "Credit", "Reference", "Balance (INR)"],
    ]
    transactions = []
    balance = opening
    for p in sorted(payments, key=lambda item: item.date):
        credit = p.direction == "credit"
        balance += p.paise if credit else -p.paise
        sheet.append(
            [
                p.date.isoformat(),
                p.name,
                p.purpose,
                "" if credit else _money(p.paise),
                _money(p.paise) if credit else "",
                p.reference,
                _money(balance),
            ]
        )
        locator = f"Sheet 1 · row {len(sheet)}"
        category = infer(p.name + " " + p.purpose)
        transactions.append(
            {
                "id": str(uuid5(NAMESPACE_URL, document_id + "/" + locator)),
                "date": p.date.isoformat(),
                "name": p.name,
                "description": p.name,
                "amountPaise": p.paise,
                "direction": p.direction,
                "reference": p.reference,
                "documentId": document_id,
                "locator": locator,
                "baseCategory": category,
                "category": category,
                "status": "possible",
                "evidence": [],
            }
        )
    sheet.append(["Closing balance", end.isoformat(), _money(balance)])
    data = io.StringIO(newline="")
    csv.writer(data).writerows(sheet)
    document = {
        "id": document_id,
        "name": filename,
        "folderId": _id("folder/" + bank),
        "kind": "statement",
        "status": "ready",
        "sourceLabel": "Fictional bank statement",
        "detail": f"{period} · {len(transactions)} entries · Closing balance agrees with the opening balance and extracted entries (Sheet 1 · opening row 5, closing row {len(sheet)}).",
    }
    return document, transactions, data.getvalue().encode("utf-8"), balance


@lru_cache(maxsize=1)
def _manifest():
    documents, transactions, originals, vouchers = [], [], {}, []
    balances = [22500000, 6500000]
    for fy in range(2022, 2026):
        annual = [[], []]
        for index in range(12):
            current, savings, supporting = _month(fy, index)
            annual[0].extend(current)
            annual[1].extend(savings)
            vouchers.extend(supporting)
        for index, bank in enumerate(BANKS):
            doc, rows, data, balances[index] = _statement(
                bank, fy, balances[index], annual[index]
            )
            documents.append(doc)
            transactions.extend(rows)
            originals[doc["id"]] = (data, doc["name"], "text/csv")
    for v in vouchers:
        p = v.payment
        payslip = v.category == "salary"
        documents.append(
            {
                "id": v.document_id,
                "name": v.filename,
                "folderId": _id("folder/" + v.folder),
                "kind": "payslip" if payslip else "receipt",
                "status": "ready",
                "sourceLabel": "Fictional payslip" if payslip else "Fictional receipt",
                "detail": f"{v.issuer} · {p.date.isoformat()} · {v.title}",
                "preview": f"{v.title} · {v.issuer} · {p.date:%B %Y}",
                "lines": [
                    {
                        "reference": p.reference,
                        "date": p.date.isoformat(),
                        "amountPaise": p.paise,
                        "category": v.category,
                        "locator": "Page 1",
                        "description": v.title,
                    }
                ],
            }
        )
        originals[v.document_id] = (
            _ORIGINALS / v.filename,
            v.filename,
            "application/pdf",
        )
    return documents, transactions, originals


def seed_archive():
    """Return independent case data for the account owner's protected workspace."""
    from .finance import reconcile

    documents, transactions, _ = _manifest()
    return reconcile(
        {
            "caseName": ARCHIVE_NAME,
            "isSampleCase": False,
            "folders": [
                {"id": _id("folder/" + name), "name": name} for name in _FOLDERS
            ],
            "documents": deepcopy(documents),
            "transactions": deepcopy(transactions),
        }
    )


def archive_file(document_id):
    """Resolve only predeclared originals; the calling route enforces access."""
    value, name, mime = _manifest()[2][document_id]
    return (value.read_bytes() if isinstance(value, Path) else value), name, mime
