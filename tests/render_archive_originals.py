"""Regenerate the fictional PDFs using ReportLab: python -m tests.render_archive_originals."""

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

from server.family_archive import _ORIGINALS, BANKS, _month


def render(voucher):
    payment = voucher.payment
    salary = voucher.category == "salary"
    header = "Payslip" if salary else "Payment receipt"
    accent = "#473899" if salary else "#226158"
    ink, muted, rule = "#17263C", "#4A5668", "#CBD2D9"
    w, h = A4
    pdf = Canvas(str(_ORIGINALS / voucher.filename), pagesize=A4, invariant=1)
    pdf.setTitle(f"{header} | {voucher.issuer} | {payment.date:%B %Y}")
    pdf.setAuthor("Tavomi fictional archive")

    def text(x, y, message, size=12, color=ink, bold=False, right=False):
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        pdf.setFillColor(HexColor(color))
        (pdf.drawRightString if right else pdf.drawString)(x, h - y, message)

    def line(y):
        pdf.setStrokeColor(HexColor(rule))
        pdf.line(50, h - y, w - 50, h - y)

    def rupees(value):
        return f"{'-' if value < 0 else ''}INR {abs(value):,.2f}"

    pdf.setFillColor(HexColor(accent))
    pdf.rect(50, h - 60, 26, 6, fill=1, stroke=0)
    text(50, 90, voucher.issuer, 16, bold=True)
    text(w - 50, 90, "FICTIONAL RECORD", 9, muted, bold=True, right=True)
    line(109)
    text(50, 165, header, 33, bold=True)
    text(
        50, 195, payment.date.strftime("%B %Y") if salary else voucher.title, 17, accent
    )
    text(50, 250, "PAYMENT DETAILS", 10, muted, bold=True)
    text(50, 281, f"Payment date: {payment.date.isoformat()}")
    text(50, 308, f"Reference: {payment.reference}")
    text(50, 335, f"Bank: {BANKS[0 if salary else 1]}")
    text(
        50,
        362,
        "Paid to: A. Vaan, fictional employee"
        if salary
        else "Paid by: A. Vaan, fictional customer",
    )
    line(393)
    if salary:
        text(50, 426, "EARNINGS AND DEDUCTIONS", 10, muted, bold=True)
        for i, (label, value) in enumerate(voucher.breakdown):
            y = 458 + 34 * i
            text(50, y, label)
            text(w - 50, y, rupees(value), right=True)
        summary_y = 635
        label = "Net pay"
    else:
        text(50, 428, "PURPOSE OF PAYMENT", 10, muted, bold=True)
        text(50, 462, voucher.title)
        summary_y = 548
        label = "Amount paid"
    pdf.setFillColor(HexColor("#F0F3F6"))
    pdf.roundRect(50, h - summary_y - 17, w - 100, 55, 6, fill=1, stroke=0)
    text(66, summary_y, f"{label}: {rupees(payment.paise / 100)}", 18, bold=True)
    line(747)
    text(
        50,
        771,
        "Prepared for the fictional family archive. All amounts are in Indian rupees.",
        9,
        muted,
    )
    text(w - 50, 797, "Page 1 of 1", 9, muted, right=True)
    pdf.showPage()
    pdf.save()


if __name__ == "__main__":
    _ORIGINALS.mkdir(exist_ok=True)
    for fy in range(2022, 2026):
        for index in range(12):
            for source in _month(fy, index)[2]:
                render(source)
