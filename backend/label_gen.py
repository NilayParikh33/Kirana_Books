"""Generate a PDF sheet of barcode labels for an item.

Layout: A4 portrait, 3 columns × 8 rows = 24 labels per page.
Each label shows item name (bilingual), barcode (Code128/EAN13), and price.
"""
import io
from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.graphics.barcode import code128, eanbc
from reportlab.graphics.shapes import Drawing
from reportlab.graphics import renderPDF

FONT_DIR = Path(__file__).parent / "fonts"
_FONT_REG = False


def _register_fonts():
    global _FONT_REG
    if _FONT_REG: return
    pdfmetrics.registerFont(TTFont("NotoGuj", str(FONT_DIR / "NotoSansGujarati-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("NotoGuj-Bold", str(FONT_DIR / "NotoSansGujarati-Bold.ttf")))
    _FONT_REG = True


COLS, ROWS = 3, 8
PER_PAGE = COLS * ROWS
LABEL_W = 63 * mm
LABEL_H = 33 * mm
LEFT = (A4[0] - COLS * LABEL_W) / 2
TOP = A4[1] - 15 * mm


def _draw_label(c: Canvas, x: float, y: float, item: dict, shop_name: str):
    """Draw one label at bottom-left (x, y). Height LABEL_H, width LABEL_W."""
    # Shop name (small, top). Use Helvetica for Latin; Gujarati font wouldn't have Latin glyphs.
    c.setFillColor(colors.HexColor("#57534E"))
    c.setFont("Helvetica", 7)
    c.drawString(x + 3 * mm, y + LABEL_H - 4.5 * mm, shop_name[:35])

    # Item name English (bold Helvetica)
    c.setFillColor(colors.HexColor("#1C1917"))
    c.setFont("Helvetica-Bold", 10)
    en = (item.get("name_en") or "")[:24]
    c.drawString(x + 3 * mm, y + LABEL_H - 9 * mm, en)

    # Item name Gujarati (use Gujarati font)
    gu = (item.get("name_gu") or "")[:24]
    if gu:
        c.setFont("NotoGuj", 9)
        c.setFillColor(colors.HexColor("#44403C"))
        c.drawString(x + 3 * mm, y + LABEL_H - 13.5 * mm, gu)

    # Price (right, bold Helvetica so "Rs." + digits render)
    price = float(item.get("selling_price") or 0)
    c.setFillColor(colors.HexColor("#B45309"))
    c.setFont("Helvetica-Bold", 13)
    c.drawRightString(x + LABEL_W - 3 * mm, y + LABEL_H - 9 * mm, f"Rs.{price:.0f}")
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.HexColor("#78716C"))
    c.drawRightString(x + LABEL_W - 3 * mm, y + LABEL_H - 13.5 * mm, f"/ {item.get('unit') or 'pcs'}")

    # Barcode
    code = (item.get("barcode") or "").strip()
    if code:
        try:
            if len(code) == 13 and code.isdigit():
                bc = eanbc.Ean13BarcodeWidget(code, barHeight=11 * mm, humanReadable=True)
            else:
                bc = code128.Code128(code, barHeight=11 * mm, humanReadable=True)
            d = Drawing()
            d.add(bc)
            bw = bc.width if hasattr(bc, "width") else 40 * mm
            bx = x + (LABEL_W - bw) / 2
            renderPDF.draw(d, c, bx, y + 3 * mm)
        except Exception:
            c.setFont("Helvetica", 8)
            c.drawCentredString(x + LABEL_W / 2, y + 5 * mm, code)
    else:
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#A8A29E"))
        c.drawCentredString(x + LABEL_W / 2, y + 5 * mm, "no barcode")

    # Border
    c.setStrokeColor(colors.HexColor("#E7E5E4"))
    c.setLineWidth(0.4)
    c.rect(x, y, LABEL_W, LABEL_H)


def generate_labels_pdf(item: dict, count: int, shop_name: str = "Kirana Store") -> bytes:
    _register_fonts()
    count = max(1, min(count, 240))  # cap at 10 pages
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=A4)

    for i in range(count):
        page_idx = i // PER_PAGE
        local = i % PER_PAGE
        row = local // COLS
        col = local % COLS
        if local == 0 and page_idx > 0:
            c.showPage()
        x = LEFT + col * LABEL_W
        y = TOP - (row + 1) * LABEL_H
        _draw_label(c, x, y, item, shop_name)

    c.save()
    return buf.getvalue()
