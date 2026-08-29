"""Generate a bilingual PDF bill with Gujarati Unicode support (Noto Sans Gujarati)."""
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
    if _FONT_REG:
        return
    pdfmetrics.registerFont(TTFont("NotoGuj", str(FONT_DIR / "NotoSansGujarati-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("NotoGuj-Bold", str(FONT_DIR / "NotoSansGujarati-Bold.ttf")))
    _FONT_REG = True


LABELS = {
    "en": {
        "invoice": "INVOICE",
        "bill_no": "Bill No",
        "date": "Date",
        "customer": "Customer",
        "item": "Item",
        "qty": "Qty",
        "unit": "Unit",
        "rate": "Rate",
        "amount": "Amount",
        "subtotal": "Subtotal",
        "discount": "Discount",
        "total": "Total",
        "paid": "Paid",
        "balance": "Balance",
        "status": "Status",
        "thankyou": "Thank you for your business.",
    },
    "gu": {
        "invoice": "બિલ",
        "bill_no": "બિલ નં.",
        "date": "તારીખ",
        "customer": "ગ્રાહક",
        "item": "વસ્તુ",
        "qty": "જથ્થો",
        "unit": "એકમ",
        "rate": "ભાવ",
        "amount": "રકમ",
        "subtotal": "કુલ",
        "discount": "કપાત",
        "total": "કુલ ચૂકવવાનું",
        "paid": "ચૂકવેલ",
        "balance": "બાકી",
        "status": "સ્થિતિ",
        "thankyou": "આપની ખરીદી બદલ આભાર.",
    },
}


def generate_bill_pdf(bill: dict, shop_name: str = "Kirana Store") -> bytes:
    _register_fonts()
    lang = bill.get("language", "en")
    L = LABELS.get(lang, LABELS["en"])

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)

    font = "NotoGuj"
    font_b = "NotoGuj-Bold"

    styles = getSampleStyleSheet()
    h_style = ParagraphStyle("h", parent=styles["Heading1"], fontName=font_b, fontSize=22, textColor=colors.HexColor("#B45309"))
    sub_style = ParagraphStyle("sub", parent=styles["Normal"], fontName=font, fontSize=10, textColor=colors.HexColor("#57534E"))
    normal = ParagraphStyle("n", parent=styles["Normal"], fontName=font, fontSize=10)
    right = ParagraphStyle("r", parent=normal, alignment=2)

    story = []
    story.append(Paragraph(shop_name, h_style))
    story.append(Paragraph(L["invoice"], ParagraphStyle("t", fontName=font_b, fontSize=14, textColor=colors.HexColor("#166534"))))
    story.append(Spacer(1, 6 * mm))

    meta = Table(
        [
            [Paragraph(f"<b>{L['bill_no']}:</b> {bill.get('bill_no','')}", normal),
             Paragraph(f"<b>{L['date']}:</b> {bill.get('created_at','')[:10]}", right)],
            [Paragraph(f"<b>{L['customer']}:</b> {bill.get('customer_name','')}", normal),
             Paragraph(f"<b>{L['status']}:</b> {bill.get('status','')}", right)],
        ],
        colWidths=[95 * mm, 85 * mm],
    )
    meta.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), font), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(meta)
    story.append(Spacer(1, 6 * mm))

    # Item table
    header = [L["item"], L["qty"], L["unit"], L["rate"], L["amount"]]
    data = [header]
    for line in bill.get("lines", []):
        name = line.get("name_gu") if lang == "gu" and line.get("name_gu") else line.get("name_en", "")
        data.append([
            name,
            f"{line.get('quantity', 0):g}",
            line.get("unit", ""),
            f"{line.get('rate', 0):.2f}",
            f"{line.get('total', 0):.2f}",
        ])

    tbl = Table(data, colWidths=[75 * mm, 20 * mm, 20 * mm, 30 * mm, 35 * mm])
    tbl.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTNAME", (0, 0), (-1, 0), font_b),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FFF7ED")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#B45309")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E7E5E4")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 6 * mm))

    subtotal = bill.get("subtotal", 0)
    disc = bill.get("discount", 0)
    total = bill.get("total", 0)
    paid = bill.get("amount_paid", 0)
    bal = total - paid

    tot_data = [
        [L["subtotal"], f"{subtotal:.2f}"],
        [L["discount"], f"{disc:.2f}"],
        [L["total"], f"{total:.2f}"],
        [L["paid"], f"{paid:.2f}"],
        [L["balance"], f"{bal:.2f}"],
    ]
    tot = Table(tot_data, colWidths=[135 * mm, 45 * mm])
    tot.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTNAME", (0, 2), (-1, 2), font_b),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("LINEABOVE", (0, 2), (-1, 2), 0.6, colors.HexColor("#B45309")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tot)
    story.append(Spacer(1, 10 * mm))
    story.append(Paragraph(L["thankyou"], sub_style))

    doc.build(story)
    return buf.getvalue()


PURCHASE_LABELS = {
    "en": {
        "title": "PURCHASE",
        "no": "Purchase No",
        "date": "Date",
        "supplier": "Supplier",
        "status": "Status",
        "item": "Item",
        "qty": "Qty",
        "unit": "Unit",
        "cost": "Cost",
        "amount": "Amount",
        "total": "Total",
        "paid": "Paid",
        "balance": "Balance",
    },
    "gu": {
        "title": "ખરીદી",
        "no": "ખરીદી નં.",
        "date": "તારીખ",
        "supplier": "સપ્લાયર",
        "status": "સ્થિતિ",
        "item": "વસ્તુ",
        "qty": "જથ્થો",
        "unit": "એકમ",
        "cost": "ખર્ચ",
        "amount": "રકમ",
        "total": "કુલ",
        "paid": "ચૂકવેલ",
        "balance": "બાકી",
    },
}


def generate_purchase_pdf(purchase: dict, shop_name: str = "Kirana Store", lang: str = "en") -> bytes:
    _register_fonts()
    L = PURCHASE_LABELS.get(lang, PURCHASE_LABELS["en"])

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)

    font = "NotoGuj"
    font_b = "NotoGuj-Bold"

    styles = getSampleStyleSheet()
    h_style = ParagraphStyle("h", parent=styles["Heading1"], fontName=font_b, fontSize=22, textColor=colors.HexColor("#166534"))
    normal = ParagraphStyle("n", parent=styles["Normal"], fontName=font, fontSize=10)
    right = ParagraphStyle("r", parent=normal, alignment=2)

    story = []
    story.append(Paragraph(shop_name, h_style))
    story.append(Paragraph(L["title"], ParagraphStyle("t", fontName=font_b, fontSize=14, textColor=colors.HexColor("#B45309"))))
    story.append(Spacer(1, 6 * mm))

    meta = Table(
        [
            [Paragraph(f"<b>{L['no']}:</b> {purchase.get('purchase_no','')}", normal),
             Paragraph(f"<b>{L['date']}:</b> {str(purchase.get('created_at',''))[:10]}", right)],
            [Paragraph(f"<b>{L['supplier']}:</b> {purchase.get('supplier_name','')}", normal),
             Paragraph(f"<b>{L['status']}:</b> {purchase.get('status','')}", right)],
        ],
        colWidths=[95 * mm, 85 * mm],
    )
    meta.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), font), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(meta)
    story.append(Spacer(1, 6 * mm))

    header = [L["item"], L["qty"], L["unit"], L["cost"], L["amount"]]
    data = [header]
    for line in purchase.get("lines", []):
        name = line.get("name_gu") if lang == "gu" and line.get("name_gu") else line.get("name_en", "")
        data.append([
            name,
            f"{line.get('quantity', 0):g}",
            line.get("unit", ""),
            f"{float(line.get('cost', 0)):.2f}",
            f"{float(line.get('total', 0)):.2f}",
        ])

    tbl = Table(data, colWidths=[75 * mm, 20 * mm, 20 * mm, 30 * mm, 35 * mm])
    tbl.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTNAME", (0, 0), (-1, 0), font_b),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F0FDF4")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#166534")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#E7E5E4")),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "LEFT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 6 * mm))

    total = float(purchase.get("total", 0) or 0)
    paid = float(purchase.get("amount_paid", 0) or 0)
    tot = Table(
        [[L["total"], f"{total:.2f}"], [L["paid"], f"{paid:.2f}"], [L["balance"], f"{total - paid:.2f}"]],
        colWidths=[135 * mm, 45 * mm],
    )
    tot.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), font),
        ("FONTNAME", (0, 0), (-1, 0), font_b),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("ALIGN", (0, 0), (0, -1), "RIGHT"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("LINEABOVE", (0, 0), (-1, 0), 0.6, colors.HexColor("#166534")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tot)
    doc.build(story)
    return buf.getvalue()
