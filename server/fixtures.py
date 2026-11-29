"""Fictional records for an isolated, resettable family case."""

import csv
import io
from uuid import UUID, uuid5

NS = UUID("cfd6c8aa-62ab-459b-aac1-180af29c6dbc")


def ident(name):
    return str(uuid5(NS, name))


BANK = ident("sample-statement")
SHOP = "Malligai Jewellers"
SHOP_VPA = "malligai.example@demo"
SEED_ROWS = [
    ("2026-05-05", SHOP, 200000, "debit", "TVM-G0505", SHOP_VPA),
    ("2026-05-17", "R. Kumar", 75000, "debit", "TVM-U0517", ""),
    ("2026-06-05", SHOP, 200000, "debit", "TVM-G0605", SHOP_VPA),
    ("2026-06-17", "R. Kumar", 75000, "debit", "TVM-U0617", ""),
    ("2026-07-05", SHOP, 200000, "debit", "TVM-G0705", SHOP_VPA),
    ("2026-07-12", "DEMO INDUSTRIES DIV", 86000, "credit", "TVM-D0712", ""),
]
RECEIPTS = [
    ("May scheme receipt", "2026-05-05", "TVM-G0505", "Gold scheme instalment", "gold"),
    (
        "June scheme receipt",
        "2026-06-05",
        "TVM-G0605",
        "Gold scheme instalment",
        "gold",
    ),
    ("July repair receipt", "2026-07-05", "TVM-G0705", "Chain clasp repair", "repair"),
    (
        "July receipt with another reference",
        "2026-07-05",
        "TVM-R0705",
        "Gold scheme instalment",
        "gold",
    ),
]


def receipt(i):
    title, date, ref, purpose, cat = RECEIPTS[i]
    return {
        "id": ident(title),
        "name": title + ".txt",
        "kind": "receipt",
        "status": "ready",
        "detail": SHOP + " · " + date,
        "recordType": "receipt",
        "lines": [
            {
                "reference": ref,
                "amountPaise": 200000,
                "category": cat,
                "name": SHOP,
                "partyId": SHOP_VPA,
                "locator": "Line 6",
                "date": date,
                "description": purpose,
            }
        ],
        "sourceLabel": "Fictional receipt",
    }


def seed_case():
    documents = [
        {
            "id": BANK,
            "name": "Family current account.csv",
            "kind": "statement",
            "status": "ready",
            "detail": "May – July 2026 · 6 entries",
            "sourceLabel": "Fictional statement",
        },
        receipt(0),
        receipt(1),
    ]
    transactions = []
    for i, (date, name, paise, direction, ref, party) in enumerate(SEED_ROWS, 2):
        category = (
            "stocks"
            if direction == "credit"
            else ("unknown" if name == SHOP else "transfer")
        )
        transactions.append(
            {
                "id": ident(ref),
                "date": date,
                "name": name,
                "amountPaise": paise,
                "direction": direction,
                "category": category,
                "baseCategory": category,
                "status": "possible",
                "reference": ref,
                "documentId": BANK,
                "locator": f"Sheet 1 · row {i}",
                "evidence": [],
                "partyId": party,
                "description": name,
            }
        )
    return {"documents": documents, "transactions": transactions}


def demo_file(doc_id):
    if doc_id == BANK:
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(
            ["Date", "Name", "Debit", "Credit", "Reference", "Payee identifier"]
        )
        for date, name, paise, direction, ref, party in SEED_ROWS:
            amount = f"{paise / 100:.2f}"
            writer.writerow(
                [
                    date,
                    name,
                    amount if direction == "debit" else "",
                    amount if direction == "credit" else "",
                    ref,
                    party,
                ]
            )
        return stream.getvalue().encode(), "Family current account.csv", "text/csv"
    for i, (title, date, ref, purpose, cat) in enumerate(RECEIPTS):
        if doc_id == ident(title):
            text = f"FICTIONAL DEMO RECORD\n{SHOP}\nReceipt date: {date}\nReference: {ref}\nAmount: INR 2,000.00\nPurpose: {purpose}\nPayee identifier: {SHOP_VPA}\n"
            return text.encode(), title + ".txt", "text/plain"
    raise FileNotFoundError("Unknown sample document")
