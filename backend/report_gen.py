"""Z-Report (end-of-day summary) PDF generator + JSON aggregator.

Also holds return-bill PDF generation.
"""
import io
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

FONT_DIR = Path(__file__).parent / "fonts"
_FONT_REG = False


def _register_fonts():
    global _FONT_REG
    if _FONT_REG: return
    pdfmetrics.registerFont(TTFont("NotoGuj", str(FONT_DIR / "NotoSansGujarati-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("NotoGuj-Bold", str(FONT_DIR / "NotoSansGujarati-Bold.ttf")))
    _FONT_REG = True


def generate_z_report_pdf(z: dict, shop_name: str = "Kirana Store") -> bytes:
    """Render a Z-Report from a dict returned by the aggregator."""
    _register_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)

    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=22, textColor=colors.HexColor("#B45309"), spaceAfter=6, leading=26)
    h2 = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor("#166534"), spaceBefore=6, spaceAfter=4)
    sub = ParagraphStyle("sub", fontName="Helvetica", fontSize=10, textColor=colors.HexColor("#57534E"))
    small = ParagraphStyle("small", fontName="Helvetica", fontSize=9, textColor=colors.HexColor("#78716C"))

    story = []
    story.append(Paragraph(shop_name, h1))
    story.append(Paragraph(f"Z-Report — End-of-Day Summary  ·  {z['date']}", sub))
    story.append(Spacer(1, 5 * mm))

    def _money(v): return f"Rs. {float(v or 0):,.2f}"

    # Section 1: Sales
    story.append(Paragraph("Sales", h2))
    sales_data = [
        ["Bills issued", str(z["bill_count"])],
        ["Total sales", _money(z["total_sales"])],
        ["Paid bills", str(z["paid_count"])],
        ["Partial bills", str(z["partial_count"])],
        ["Credit bills", str(z["credit_count"])],
        ["Returns", f"{z['return_count']}  ({_money(z['return_amount'])})"],
        ["Net sales (after returns)", _money(z["net_sales"])],
    ]
    t = Table(sales_data, colWidths=[95 * mm, 85 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTNAME", (0, 6), (-1, 6), "Helvetica-Bold"),
        ("BACKGROUND", (0, 6), (-1, 6), colors.HexColor("#FFF7ED")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E7E5E4")),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t)

    # Section 2: Cash
    story.append(Paragraph("Cash Drawer", h2))
    cash_data = [
        ["Cash in", _money(z["cash_in"])],
        ["Cash out", _money(z["cash_out"])],
        ["Net cash", _money(z["net_cash"])],
    ]
    t = Table(cash_data, colWidths=[95 * mm, 85 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
        ("BACKGROUND", (0, 2), (-1, 2), colors.HexColor("#FFF7ED")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E7E5E4")),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t)

    # Section 3: Purchases + Credit
    story.append(Paragraph("Purchases & Credit", h2))
    pc_data = [
        ["Total purchases", _money(z["total_purchases"])],
        ["Purchase count", str(z["purchase_count"])],
        ["Credit outstanding (all time)", _money(z["pending_credit"])],
    ]
    t = Table(pc_data, colWidths=[95 * mm, 85 * mm])
    t.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E7E5E4")),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(t)

    # Section 4: Top items by quantity
    if z["top_by_qty"]:
        story.append(Paragraph("Top Items by Quantity Sold", h2))
        rows = [["#", "Item", "Qty", "Amount"]]
        for i, it in enumerate(z["top_by_qty"], 1):
            rows.append([str(i), it["name_en"], f"{it['quantity']:g} {it.get('unit','')}", _money(it["amount"])])
        t = Table(rows, colWidths=[10 * mm, 100 * mm, 30 * mm, 40 * mm])
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FFF7ED")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#B45309")),
            ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E7E5E4")),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t)

    # Section 5: Top items by amount
    if z["top_by_amount"]:
        story.append(Paragraph("Top Items by Revenue", h2))
        rows = [["#", "Item", "Qty", "Amount"]]
        for i, it in enumerate(z["top_by_amount"], 1):
            rows.append([str(i), it["name_en"], f"{it['quantity']:g} {it.get('unit','')}", _money(it["amount"])])
        t = Table(rows, colWidths=[10 * mm, 100 * mm, 30 * mm, 40 * mm])
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FFF7ED")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#B45309")),
            ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E7E5E4")),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(t)

    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph("Signature: _______________________________", small))
    story.append(Paragraph(f"Generated: {z.get('generated_at','')}", small))

    doc.build(story)
    return buf.getvalue()


LABELS_RET = {
    "en": {
        "return_receipt": "RETURN RECEIPT",
        "return_no": "Return No",
        "bill_no": "Original Bill No",
        "date": "Date",
        "customer": "Customer",
        "item": "Item",
        "qty": "Qty",
        "unit": "Unit",
        "rate": "Rate",
        "amount": "Amount",
        "total_return": "Total return value",
        "refund_paid": "Refund paid",
        "notes": "Notes",
    },
    "gu": {
        "return_receipt": "રિટર્ન રસીદ",
        "return_no": "રિટર્ન નં.",
        "bill_no": "મૂળ બિલ નં.",
        "date": "તારીખ",
        "customer": "ગ્રાહક",
        "item": "વસ્તુ",
        "qty": "જથ્થો",
        "unit": "એકમ",
        "rate": "ભાવ",
        "amount": "રકમ",
        "total_return": "કુલ પરત મૂલ્ય",
        "refund_paid": "પરત ચૂકવણી",
        "notes": "નોંધ",
    },
}


def generate_return_pdf(ret: dict, shop_name: str = "Kirana Store") -> bytes:
    """PDF for a return receipt (mirrors bill PDF style)."""
    _register_fonts()
    lang = ret.get("language", "en")
    L = LABELS_RET.get(lang, LABELS_RET["en"])
    font = "NotoGuj"
    font_b = "NotoGuj-Bold"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)

    styles = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=styles["Heading1"], fontName=font_b, fontSize=22, textColor=colors.HexColor("#B45309"))
    sub = ParagraphStyle("sub", parent=styles["Normal"], fontName=font, fontSize=10, textColor=colors.HexColor("#57534E"))
    normal = ParagraphStyle("n", parent=styles["Normal"], fontName=font, fontSize=10)
    right = ParagraphStyle("r", parent=normal, alignment=2)

    story = []
    story.append(Paragraph(shop_name, h))
    story.append(Paragraph(L["return_receipt"], ParagraphStyle("t", fontName=font_b, fontSize=14, textColor=colors.HexColor("#B91C1C"))))
    story.append(Spacer(1, 6 * mm))

    meta = Table([
        [Paragraph(f"<b>{L['return_no']}:</b> {ret.get('return_no','')}", normal),
         Paragraph(f"<b>{L['date']}:</b> {ret.get('created_at','')[:10]}", right)],
        [Paragraph(f"<b>{L['bill_no']}:</b> {ret.get('bill_no','')}", normal),
         Paragraph(f"<b>{L['customer']}:</b> {ret.get('customer_name','')}", right)],
    ], colWidths=[95 * mm, 85 * mm])
    meta.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), font), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(meta)
    story.append(Spacer(1, 6 * mm))

    header = [L["item"], L["qty"], L["unit"], L["rate"], L["amount"]]
    data = [header]
    for line in ret.get("lines", []):
        name = line.get("name_gu") if lang == "gu" and line.get("name_gu") else line.get("name_en", "")
        data.append([name, f"{line.get('quantity', 0):g}", line.get("unit", ""),
                     f"{line.get('rate', 0):.2f}", f"{line.get('total', 0):.2f}"])
    tbl = Table(data, colWidths=[75 * mm, 20 * mm, 20 * mm, 30 * mm, 35 * mm])
    tbl.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTNAME", (0, 0), (-1, 0), font_b),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FEE2E2")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#B91C1C")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E7E5E4")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 6 * mm))

    tot_data = [
        [L["total_return"], f"{ret.get('total', 0):.2f}"],
        [L["refund_paid"], f"{ret.get('refund_amount', 0):.2f}"],
    ]
    tot = Table(tot_data, colWidths=[135 * mm, 45 * mm])
    tot.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font_b),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tot)
    if ret.get("notes"):
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph(f"<b>{L['notes']}:</b> {ret['notes']}", sub))

    doc.build(story)
    return buf.getvalue()
