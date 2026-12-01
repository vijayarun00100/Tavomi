"""Fictional records for a large, messy case. Run from the Tavomi folder: python samples/complex/generate.py

Writes about eighty documents next to this file: statements as CSV, spreadsheets with merged cells and
multi-page PDFs, text receipts, simulated photocopies and photographs, image-only PDFs, Word documents and
identity cards, plus expected.json holding the totals a reader should find. Every name, number and
institution is invented. Needs reportlab, Pillow, openpyxl and python-docx.
"""

import csv
import json
import random
from datetime import date, timedelta
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).parent
RNG = random.Random(7)
STYLES = getSampleStyleSheet()
MONTHS = [date(2025 + (3 + n) // 12, (3 + n) % 12 + 1, 1) for n in range(15)]  # Apr 2025 to Jun 2026
MISSING_GOLD_RECEIPTS = {date(2025, 12, 1), date(2026, 2, 1), date(2026, 5, 1)}
FAMILY = "Ramesh Iyer"  # fictional account holder who has died
EXPECTED = {}


def rupees(value):
    return f"{value:,.2f}"


def put(subfolder, name):
    folder = OUT / subfolder
    folder.mkdir(exist_ok=True)
    return folder / name


# ---------------------------------------------------------------- the money that moved

def ledger():
    """Savings account entries for fifteen months."""
    rows = []

    def add(day, text, debit=0, credit=0, ref=""):
        rows.append({"date": day, "text": text, "debit": debit, "credit": credit, "ref": ref or f"UTR{RNG.randint(10**9, 10**10 - 1)}"})

    for number, month in enumerate(MONTHS):
        add(month.replace(day=1), "SALARY CREDIT HARBORVIEW TEXTILES", credit=62500) if number < 12 else add(month.replace(day=1), "PENSION CREDIT HARBORVIEW TRUST", credit=31800)
        add(month.replace(day=5), "MALLIGAI JEWELLERS GOLD SCHEME", debit=5000, ref=f"MJ-{month:%y%m}")
        add(month.replace(day=7), "HOUSE RENT SRINIVASAN", debit=16000)
        add(month.replace(day=10), "HOME LOAN EMI SANDALWOOD HFC", debit=21450)
        add(month.replace(day=12), "BANYAN MUTUAL FUND SIP", debit=5000)
        add(month.replace(day=15), "KAVERI POWER BILL", debit=RNG.randint(900, 2600))
        add(month.replace(day=18), "METRO BROADBAND", debit=849)
        for _ in range(RNG.randint(5, 9)):
            add(month.replace(day=RNG.randint(2, 27)), RNG.choice(["UPI GREEN BASKET GROCERY", "UPI SAGAR PHARMACY", "UPI AUTO FARE", "UPI SPICE ROUTE RESTAURANT", "ATM WITHDRAWAL"]),
                debit=RNG.choice([180, 240, 365, 520, 780, 1500, 2000, 3000]))
        add(month.replace(day=28), "INTEREST CREDIT", credit=RNG.randint(140, 410))
    add(date(2025, 6, 20), "NEFT COBALT ADVISORY SERVICES", debit=24500, ref="COB-8841")  # a broker, not the insurer
    add(date(2026, 4, 20), "NEFT COBALT ADVISORY SERVICES", debit=24500, ref="COB-9312")
    add(date(2025, 9, 9), "NEFT ZEPHYR TRADERS", debit=12000, ref="ZT-5521")  # nothing explains this payment
    add(date(2025, 11, 3), "IMPS TO CHELLAM IYER", debit=50000, ref="IMPS-77120")  # money lent to a relative
    add(date(2026, 1, 14), "IMPS FROM CHELLAM IYER", credit=15000, ref="IMPS-80331")
    return sorted(rows, key=lambda row: (row["date"], row["ref"]))


def running(rows, opening):
    balance, result = opening, []
    for row in rows:
        balance = round(balance + row["credit"] - row["debit"], 2)
        result.append({**row, "balance": balance})
    return result


LEDGER = running(ledger(), 184300.00)


def total(text, rows=None):
    return sum(row["debit"] for row in (rows or LEDGER) if text in row["text"])


# ---------------------------------------------------------------- statements

def monthly_csvs():
    """One CSV per month. The first uses days under thirteen, so its date order has to be assumed."""
    for month in MONTHS:
        rows = [r for r in LEDGER if r["date"].replace(day=1) == month]
        newest_first = month.month % 2 == 0
        shown = list(reversed(rows)) if newest_first else rows
        with put("01-savings-monthly-csv", f"sandalwood-savings-{month:%Y-%m}.csv").open("w", newline="", encoding="utf-8-sig") as stream:
            out = csv.writer(stream)
            out.writerow(["Sandalwood Cooperative Bank", "Savings account 0091 2234 5567 (fictional)"])
            out.writerow([f"Statement from {month:%d/%m/%Y}", f"to {(month + timedelta(days=31)).replace(day=1) - timedelta(days=1):%d/%m/%Y}"])
            out.writerow(["Txn Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance", "Chq/Ref No."])
            for r in shown:
                out.writerow([f"{r['date']:%d/%m/%Y}", r["text"], rupees(r["debit"]) if r["debit"] else "", rupees(r["credit"]) if r["credit"] else "",
                              rupees(r["balance"]), r["ref"]])


def quarterly_workbook():
    """Merged title cells, one sheet per quarter, floating-point balances and Dr/Cr marks."""
    book = Workbook()
    book.remove(book.active)
    quarters = [MONTHS[i:i + 3] for i in range(0, 15, 3)]
    for number, quarter in enumerate(quarters, 1):
        sheet = book.create_sheet(f"Quarter {number}")
        sheet.merge_cells("A1:G1")
        sheet["A1"] = "SANDALWOOD COOPERATIVE BANK - ACCOUNT STATEMENT (fictional)"
        sheet["A1"].font, sheet["A1"].alignment = Font(bold=True, size=14), Alignment(horizontal="center")
        sheet.merge_cells("A2:D2")
        sheet["A2"] = f"Account holder: {FAMILY}"
        sheet["E2"] = "Branch: Mylapore (fictional)"
        sheet.append([])
        sheet.merge_cells("A4:A5"), sheet.merge_cells("B4:C4"), sheet.merge_cells("D4:E4"), sheet.merge_cells("F4:G4")
        sheet["A4"], sheet["B4"], sheet["D4"], sheet["F4"] = "Date", "Particulars", "Amount (INR)", "Balance"
        sheet.append(["", "Narration", "Reference", "Debit", "Credit", "Balance (INR)", "Dr/Cr"])
        for r in (r for r in LEDGER if r["date"].replace(day=1) in quarter):
            sheet.append([r["date"], r["text"], r["ref"], r["debit"] or None, r["credit"] or None, r["balance"] + 1e-9 * RNG.randint(1, 9), "Cr"])
        sheet.append(["", "Total", "", sum(r["debit"] for r in LEDGER if r["date"].replace(day=1) in quarter), "", "", ""])
        for cell in sheet["A"]:
            cell.number_format = "dd-mmm-yyyy"
    book.save(put("02-savings-spreadsheets", "sandalwood-savings-quarterly.xlsx"))


def small_ledgers():
    """Current account with signed text amounts and Tamil headings, loan account, UPI export, passbook."""
    book = Workbook()
    sheet = book.active
    sheet.append(["தேதி", "விவரம்", "தொகை (INR)", "இருப்பு"])
    balance = 90000.0
    for number, month in enumerate(MONTHS[:12]):
        for label, amount, sign in (("RENT RECEIVED TENANT KAVITHA", 9500, "Cr"), ("PROPERTY TAX CORPORATION", 3200, "Dr"), ("WATER CHARGES METRO", 540, "Dr")):
            balance += amount if sign == "Cr" else -amount
            sheet.append([month.replace(day=3 + number % 3).strftime("%d-%m-%Y"), label, f"{amount:,.2f} {sign}", f"{balance:,.2f} Cr"])
    book.save(put("03-other-accounts", "harbor-lantern-current-account.xlsx"))
    with put("03-other-accounts", "home-loan-account-emi.csv").open("w", newline="", encoding="cp1252") as stream:
        out = csv.writer(stream, delimiter=";")
        out.writerow(["Loan account", "HL-5530-2291 (fictional)"])
        out.writerow(["Due date", "Particulars", "Instalment", "Principal", "Interest", "Outstanding principal"])
        outstanding = 1980000.0
        for month in MONTHS:
            interest = round(outstanding * 0.085 / 12, 2)
            principal = round(21450 - interest, 2)
            outstanding = round(outstanding - principal, 2)
            out.writerow([month.replace(day=10).isoformat(), "EMI debited", rupees(21450), rupees(principal), rupees(interest), rupees(outstanding)])
    with put("03-other-accounts", "upi-app-export.csv").open("w", newline="", encoding="utf-8") as stream:
        out = csv.writer(stream)
        out.writerow(["Time", "Paid to", "Amount", "Type", "Status", "UPI Ref"])
        for r in (r for r in LEDGER if r["text"].startswith("UPI")):
            out.writerow([f"{r['date']:%Y-%m-%d} 1{RNG.randint(0, 9)}:{RNG.randint(10, 59)}", r["text"][4:].title(), r["debit"], "DEBIT", "Completed", r["ref"]])
    book = Workbook()
    sheet = book.active
    sheet.append(["PPF passbook - Harbor Lantern Bank (fictional)"])
    sheet.append(["Year", "Deposit date", "Deposit", "Interest", "Closing balance"])
    balance = 410000.0
    for year in (2022, 2023, 2024, 2025):
        balance = round(balance + 150000 + balance * 0.071, 2)
        sheet.append([f"{year}-{str(year + 1)[2:]}", date(year + 1, 3, 28), 150000, round(balance * 0.0662, 2), balance])
    book.save(put("03-other-accounts", "ppf-passbook.xlsx"))


# ---------------------------------------------------------------- PDFs that carry real text

def pdf(path, story, title):
    SimpleDocTemplate(str(path), pagesize=A4, title=title, author="Tavomi fictional records", invariant=1,
                      topMargin=36, bottomMargin=36).build(story)


def grid(rows, widths=None, head=1):
    table = Table(rows, colWidths=widths, repeatRows=head)
    table.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 7.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                               ("BACKGROUND", (0, 0), (-1, head - 1), colors.HexColor("#e8ecf4"))]))
    return table


def long_statement():
    """A 25-page statement with the heading repeated on every page and rows that wrap."""
    rows = [["Date", "Particulars", "Chq No", "Withdrawals", "Deposits", "Balance"]]
    balance = 120000.0
    for month in MONTHS:
        for number in range(34):
            day = month.replace(day=min(28, 1 + number))
            credit = 38000 if number == 0 else 0
            debit = 0 if credit else RNG.choice([0, 0, 180, 420, 950, 1300, 2750, 6400])
            if not (debit or credit):
                continue
            balance = round(balance + credit - debit, 2)
            text = "SALARY HARBORVIEW" if credit else RNG.choice(["POS SUPER MART CHENNAI", "UPI SAGAR PHARMACY REF " + str(RNG.randint(10**8, 10**9)), "ATM CASH WDL MYLAPORE", "ECOM ONLINE BOOKS AND STATIONERY WITH A LONGER DESCRIPTION THAT WRAPS"])
            rows.append([f"{day:%d-%m-%Y}", Paragraph(text, STYLES["BodyText"]), "", rupees(debit) if debit else "", rupees(credit) if credit else "", rupees(balance)])
    EXPECTED["harbor_lantern_pdf_rows"] = len(rows) - 1
    pdf(put("04-statement-pdfs", "harbor-lantern-savings-fy2025-26-long.pdf"),
        [Paragraph("Harbor Lantern Bank - Statement of account (fictional)", STYLES["Title"]), Paragraph(f"Account holder: {FAMILY}. Account 7710-3321-908.", STYLES["BodyText"]),
         Spacer(1, 8), grid(rows, [60, 190, 40, 70, 70, 80])], "Long statement")


def card_statements():
    for month in MONTHS[9:12]:
        rows = [["Date", "Merchant", "Amount (INR)"]]
        for _ in range(48):
            rows.append([f"{month.replace(day=RNG.randint(1, 28)):%d %b %Y}", RNG.choice(["STAR BAZAAR", "FLIGHT BOOKING COMPANY", "CITY HOSPITAL", "ONLINE SHOP"]), rupees(RNG.randint(200, 24000)) + " Dr"])
        pdf(put("04-statement-pdfs", f"evergreen-card-{month:%Y-%m}.pdf"),
            [Paragraph(f"Evergreen Card statement {month:%B %Y} (fictional)", STYLES["Title"]), grid(rows, [90, 250, 100])], "Card statement")


def gold_receipts():
    for month in MONTHS:
        if month in MISSING_GOLD_RECEIPTS:
            continue
        pdf(put("05-receipts", f"malligai-gold-receipt-{month:%Y-%m}.pdf"),
            [Paragraph("Malligai Jewellers - receipt (fictional)", STYLES["Title"]),
             Paragraph(f"Receipt no MJ/{month:%y%m}/0{RNG.randint(10, 99)}<br/>Date: {month.replace(day=5):%d %B %Y}<br/>Customer: {FAMILY}<br/>"
                       f"Gold scheme instalment 11-month plan: INR 5,000.00<br/>Payment reference: MJ-{month:%y%m}", STYLES["BodyText"])], "Gold receipt")
    EXPECTED["gold_receipt_missing_months"] = sorted(f"{m:%Y-%m}" for m in MISSING_GOLD_RECEIPTS)


def bills():
    for month in MONTHS[::2]:
        amount = total("KAVERI POWER", [r for r in LEDGER if r["date"].replace(day=1) == month])
        pdf(put("05-receipts", f"kaveri-power-bill-{month:%Y-%m}.pdf"),
            [Paragraph("Kaveri Power Distribution - bill (fictional)", STYLES["Title"]), grid([["Consumer", "Units", "Amount due"], [FAMILY, RNG.randint(140, 410), rupees(amount)]], [200, 100, 120])], "Bill")


def long_documents():
    paragraph = ("The insured person shall give written notice to the insurer as soon as reasonably possible. A nominee named in the schedule may claim "
                 "the sum assured on production of the policy document and a death certificate. Surrender value depends on the policy year. ")
    story = [Paragraph("Evergreen Mutual Life - Policy schedule and terms (fictional)", STYLES["Title"]),
             grid([["Policy number", "EML-4417-2020-0093"], ["Life insured", FAMILY], ["Sum assured", "INR 25,00,000"], ["Annual premium", "INR 24,500"], ["Nominee", "Lakshmi Iyer"]], [140, 300], 0)]
    for clause in range(1, 40):
        story += [Paragraph(f"Clause {clause}. " + paragraph * 6, STYLES["BodyText"]), Spacer(1, 6)] + ([PageBreak()] if clause % 2 == 0 else [])
    pdf(put("06-long-documents", "evergreen-policy-terms-24-pages.pdf"), story, "Policy")
    funds = [["Folio", "Scheme", "Units", "NAV", "Value (INR)"]] + [[f"4410{n}", f"Banyan {name} Fund", rupees(RNG.randint(100, 9000)), rupees(RNG.uniform(20, 300)), rupees(RNG.randint(20000, 400000))]
                                                                      for n, name in enumerate(["Equity", "Balanced", "Bond", "Index", "Small Cap", "Gilt"] * 6)]
    pdf(put("06-long-documents", "banyan-consolidated-statement.pdf"), [Paragraph("Banyan Mutual Fund consolidated account statement (fictional)", STYLES["Title"]), grid(funds)], "Funds")
    epf = [["Month", "Wages", "Employee share", "Employer share", "Balance"]] + [[f"{m:%b %Y}", "52,000", "6,240", "6,240", rupees(300000 + n * 12480)] for n, m in enumerate(MONTHS * 4)]
    pdf(put("06-long-documents", "provident-fund-passbook.pdf"), [Paragraph("Provident fund passbook (fictional)", STYLES["Title"]), grid(epf)], "EPF")
    deed = [Paragraph("Sale deed - Plot 14, Lantern Street (fictional)", STYLES["Title"])]
    for page in range(22):
        deed += [Paragraph(f"Page {page + 1}. This deed records the sale of the plot by Mr Suresh Pillai to {FAMILY} for INR 48,00,000. " * 14, STYLES["BodyText"]), PageBreak()]
    pdf(put("06-long-documents", "sale-deed-22-pages.pdf"), deed, "Sale deed")
    pdf(put("06-long-documents", "form16-fy2025-26.pdf"), [Paragraph("Form 16 part B (fictional)", STYLES["Title"]), grid([["Gross salary", "7,50,000"], ["Tax deducted", "41,200"], ["PAN", "FICTX1234Z"]], [200, 200], 0)], "Form 16")
    for name in ("fixed-deposit-certificate-1", "fixed-deposit-certificate-2"):
        pdf(put("06-long-documents", name + ".pdf"), [Paragraph("Fixed deposit certificate (fictional)", STYLES["Title"]), Paragraph("Deposit INR 3,00,000 for 36 months at 7.1% in the name of Ramesh Iyer or survivor Lakshmi Iyer.", STYLES["BodyText"])], "FD")


# ---------------------------------------------------------------- photocopies and photographs

FONT = ImageFont.load_default(size=22)


def page_image(lines, width=900, height=1200, tilt=1.4, grain=26, blur=0.7):
    """A simulated photocopy: off-white paper, tilt, speckle and a soft edge."""
    paper = Image.new("L", (width, height), 238)
    draw = ImageDraw.Draw(paper)
    for number, text in enumerate(lines):
        draw.text((60, 70 + number * 34), text, fill=25, font=FONT)
    paper = paper.rotate(tilt, expand=False, fillcolor=210).filter(ImageFilter.GaussianBlur(blur))
    pixels = paper.load()
    for _ in range(width * height // 18):
        x, y = RNG.randrange(width), RNG.randrange(height)
        pixels[x, y] = max(0, min(255, pixels[x, y] + RNG.randint(-grain, grain)))
    return paper.convert("RGB")


def photocopies():
    for month in MONTHS[:8]:
        image = page_image(["MALLIGAI JEWELLERS (fictional)", f"Receipt  MJ/{month:%y%m}", f"Date {month.replace(day=5):%d-%m-%Y}", f"Received from {FAMILY}", "Gold scheme instalment", "Rs. 5,000/-", "Ref MJ-" + f"{month:%y%m}"],
                           height=520, tilt=RNG.uniform(-2.5, 2.5))
        image.save(put("07-photocopies-and-photos", f"gold-receipt-photocopy-{month:%Y-%m}." + ("jpg" if month.month % 2 else "png")))
    page_image(["EVERGREEN MUTUAL LIFE (fictional)", "Premium receipt", "Policy EML-4417-2020-0093", "Amount Rs. 24,500.00", "Reference EML-PR-2025-0620", "Date 20 June 2025"], height=520).save(
        put("07-photocopies-and-photos", "insurer-premium-receipt-2025-scan.png"))
    page_image(["EVERGREEN MUTUAL LIFE (fictional)", "Premium receipt", "Policy EML-4417-2020-0093", "Amount Rs. 24,500.00", "Reference EML-PR-2026-0331", "Date 31 March 2026"], height=520).save(
        put("07-photocopies-and-photos", "insurer-premium-receipt-wrong-reference.png"))
    for name, lines in {"pan-card-photo": ["INCOME TAX DEPARTMENT (fictional)", "PERMANENT ACCOUNT NUMBER CARD", "FICTX1234Z", "RAMESH IYER", "Date of birth 02/03/1958"],
                        "aadhaar-style-card-photo": ["Fictional identity card", "Ramesh Iyer", "1234 5678 9012", "Address: 14 Lantern Street, Chennai"],
                        "death-certificate-photo": ["Government of Tamil Nadu (fictional)", "Certificate of death", "Name: Ramesh Iyer", "Date of death: 11 June 2026", "Registration no D/2026/0142"],
                        "cheque-book-leaf": ["Harbor Lantern Bank (fictional)", "Pay Malligai Jewellers", "Rupees five thousand only", "Rs. 5,000/-", "Cheque no 004417"]}.items():
        page_image(lines, height=440, tilt=RNG.uniform(-2, 2)).save(put("07-photocopies-and-photos", name + ".jpg"), quality=80)
    pages = [page_image([f"Sale of plot (scanned page {n})", FAMILY, "Registered sale deed - fictional"] + [f"Line {i} of clause text about boundaries and payment" for i in range(26)]) for n in range(1, 9)]
    pages[0].save(put("08-image-only-pdfs", "registered-deed-scan-8-pages.pdf"), save_all=True, append_images=pages[1:])
    bond = [page_image([f"Evergreen Mutual Life policy bond - page {n}", "Scanned copy (fictional)", "Sum assured Rs. 25,00,000"]) for n in range(1, 4)]
    bond[0].save(put("08-image-only-pdfs", "policy-bond-scan.pdf"), save_all=True, append_images=bond[1:])


def online_receipts():
    for name, merchant, amount in (("pharmacy-order", "Sagar Pharmacy online", 1840), ("school-fee", "Lantern Public School fee portal", 38500), ("hospital-bill", "City Hospital billing", 126400), ("book-shop", "Online Books", 2290)):
        pdf(put("05-receipts", f"online-receipt-{name}.pdf"), [Paragraph(f"{merchant} - order confirmation (fictional)", STYLES["Title"]),
                                                              Paragraph(f"Order {RNG.randint(10**6, 10**7)}<br/>Paid by UPI. Total INR {amount:,.2f}<br/>Thank you for your order.", STYLES["BodyText"])], "Online receipt")


# ---------------------------------------------------------------- Word documents

def word_documents():
    for name, heading, body in (
        ("will-10-pages", "Last will and testament (fictional)", "I, Ramesh Iyer, being of sound mind, leave my home loan liability and the Evergreen policy proceeds to my wife Lakshmi Iyer. " * 40),
        ("rent-agreement", "Rental agreement (fictional)", "Tenant Kavitha pays INR 9,500 each month for the ground floor of 14 Lantern Street. " * 12),
        ("locker-agreement", "Bank locker agreement (fictional)", "Locker 214 at the Mylapore branch of Harbor Lantern Bank is held jointly. " * 12),
        ("nominee-form", "Nomination form (fictional)", "Nominee: Lakshmi Iyer, wife. Share 100 percent. " * 6),
    ):
        document = Document()
        document.add_heading(heading, 1)
        for part in range(10 if "will" in name else 2):
            document.add_paragraph(body)
        table = document.add_table(rows=3, cols=3)
        for r, values in enumerate((["Item", "Reference", "Amount"], ["Policy", "EML-4417-2020-0093", "25,00,000"], ["Locker", "214", "-"])):
            for c, value in enumerate(values):
                table.cell(r, c).text = value
        document.save(put("09-word-documents", name + ".docx"))


def edge_cases():
    put("10-edge-cases", "empty.csv").write_text("", encoding="utf-8")
    note = "Ramesh told me he lent Chellam fifty thousand last November. He also kept a locker."
    put("10-edge-cases", "notes-from-a-neighbour.txt").write_text(" ".join([note] * 40) + "\n", encoding="utf-8")
    shutil_copy = (OUT / "01-savings-monthly-csv" / "sandalwood-savings-2025-04.csv").read_bytes()
    put("10-edge-cases", "duplicate-of-april-statement.csv").write_bytes(shutil_copy)
    with put("10-edge-cases", "ambiguous-dates-june.csv").open("w", newline="", encoding="utf-8") as stream:
        out = csv.writer(stream)
        out.writerow(["Date", "Details", "Debit", "Credit", "Balance"])
        for number, (day, debit) in enumerate(((5, 1200), (6, 800), (7, 450)), 1):
            out.writerow([f"{day:02d}/06/2026", "Corner shop", debit, "", 90000 - sum(d for _, d in ((5, 1200), (6, 800), (7, 450))[:number])])


def expectations():
    EXPECTED.update({
        "gold_scheme_paid": total("MALLIGAI"), "gold_scheme_payments": sum("MALLIGAI" in r["text"] for r in LEDGER),
        "insurance_broker_paid": total("COBALT"), "unexplained_payment": 12000, "lent_to_relative": 50000,
        "emi_paid": total("HOME LOAN"), "rent_paid": total("HOUSE RENT"), "months": len(MONTHS),
        "same_amount_wrong_reference": "EML-PR-2026-0331", "matching_reference": "EML-PR-2025-0620",
        "identity_documents": ["pan-card-photo.jpg", "aadhaar-style-card-photo.jpg"],
    })
    (OUT / "expected.json").write_text(json.dumps(EXPECTED, indent=2, default=str), encoding="utf-8")


if __name__ == "__main__":
    for step in (monthly_csvs, quarterly_workbook, small_ledgers, long_statement, card_statements, gold_receipts, bills, long_documents,
                 photocopies, online_receipts, word_documents, edge_cases, expectations):
        step()
    print(sum(1 for path in OUT.rglob("*") if path.is_file() and path.name not in ("generate.py", "expected.json")), "documents")
