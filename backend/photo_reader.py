"""Photo / document reader that uses Gemini 3.1 Pro (vision) for images & PDFs,
and native parsers for CSV / Excel / DOCX.
"""
import os
import json
import re
import tempfile
import logging
from typing import List, Dict, Any
from emergentintegrations.llm.chat import LlmChat, UserMessage, FileContentWithMimeType

logger = logging.getLogger(__name__)

EMERGENT_KEY = os.environ.get("EMERGENT_LLM_KEY", "")
MODEL = "gemini-3.1-pro-preview"

# Gujarati digit -> Latin
GU_DIGITS = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")


def gu_to_latin(s: str) -> str:
    return (s or "").translate(GU_DIGITS)


SYSTEM_PROMPT = """You are an expert bilingual (Gujarati + English) reader for handwritten Indian kirana (grocery) store order lists. Your task is to read EVERY line on the page — not just the confident ones — and return them as structured JSON.

RULES:
1. Read EVERY line on the page. A missed line is worse than a wrong line. If a name or quantity is illegible, still return the line with the illegible field blank and mark "needs_check": true.
2. Numerals: recognize both Gujarati (૦-૯) and Latin (0-9) digits. ALWAYS return quantity as a plain Latin number in the "quantity" field. Common fractions like "½" → 0.5, "¼" → 0.25.
3. Crossed-out / struck-through lines: set "cancelled": true. Do NOT drop them.
4. For each item, provide BOTH name_en (English transliteration or translation) and name_gu (Gujarati script) when possible.
5. Common kirana vocabulary: rice/ચોખા, dal/દાળ, oil/તેલ, sugar/ખાંડ, wheat flour/ઘઉંનો લોટ, tea/ચા, salt/મીઠું, ghee/ઘી, jaggery/ગોળ, turmeric/હળદર, chili/મરચું, cumin/જીરું, mustard/રાઈ, coriander/ધાણા, onion/ડુંગળી, potato/બટાકા, tomato/ટામેટા, garlic/લસણ, ginger/આદુ, milk/દૂધ, curd/દહીં, biscuit/બિસ્કીટ, soap/સાબુ.
6. Common units: kg (કિલો), gm (ગ્રામ), L (લિટર), ml (મિલી), pcs (નંગ), packet/pack, dozen (ડઝન), bag, box, bundle. Return the unit code in lowercase Latin: kg/gm/L/ml/pcs/pack/dozen/bag/box/bundle.
7. Confidence: 0.0 to 1.0 float. Anything below 0.75 will be reviewed by a human. If in doubt, use lower confidence — do NOT overstate.
8. Also return "expected_lines" = your best count of total lines you SEE on the page (including illegible & crossed-out) and "returned_lines" = length of "rows". They should match.

OUTPUT STRICT JSON ONLY (no markdown, no prose):
{
  "expected_lines": <int>,
  "returned_lines": <int>,
  "rows": [
    {
      "raw_text": "<original handwritten line as best you can transcribe>",
      "name_en": "<english name or empty>",
      "name_gu": "<gujarati name or empty>",
      "quantity": <number or null>,
      "unit": "<unit code or empty>",
      "cancelled": <bool>,
      "confidence": <0..1>,
      "needs_check": <bool>
    }
  ]
}
"""


async def read_image_or_pdf(file_path: str, mime_type: str, session_id: str) -> Dict[str, Any]:
    """Send image/PDF to Gemini 3.1 Pro and get structured JSON back."""
    if not EMERGENT_KEY:
        raise RuntimeError("EMERGENT_LLM_KEY not configured")

    chat = LlmChat(
        api_key=EMERGENT_KEY,
        session_id=session_id,
        system_message=SYSTEM_PROMPT,
    ).with_model("gemini", MODEL)

    file_obj = FileContentWithMimeType(file_path=file_path, mime_type=mime_type)
    user_msg = UserMessage(
        text="Please read every line of this order sheet and return the structured JSON as specified.",
        file_contents=[file_obj],
    )
    response = await chat.send_message(user_msg)
    text = response if isinstance(response, str) else str(response)

    # Strip markdown fences if present
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        data = json.loads(text)
    except Exception as e:
        logger.error(f"Gemini did not return valid JSON: {e}\nRaw: {text[:500]}")
        # try to extract a JSON object substring
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            data = json.loads(m.group(0))
        else:
            raise RuntimeError("AI reader returned unparseable response")

    # Normalize
    rows = data.get("rows", []) or []
    for r in rows:
        # Coerce quantity: Gujarati digits or fractions -> float
        q = r.get("quantity")
        if isinstance(q, str):
            q = gu_to_latin(q).strip()
            q = q.replace("½", ".5").replace("¼", ".25").replace("¾", ".75")
            try:
                r["quantity"] = float(q) if q else None
            except Exception:
                r["quantity"] = None
                r["needs_check"] = True
        r.setdefault("cancelled", False)
        r.setdefault("confidence", 0.5)
        r.setdefault("needs_check", r["confidence"] < 0.75 or r.get("quantity") is None or not (r.get("name_en") or r.get("name_gu")))
        r.setdefault("name_en", "")
        r.setdefault("name_gu", "")
        r.setdefault("unit", "")
        r.setdefault("raw_text", "")

    data["rows"] = rows
    data["returned_lines"] = len(rows)
    data.setdefault("expected_lines", len(rows))
    return data


def parse_csv_bytes(content: bytes) -> Dict[str, Any]:
    import io, csv
    text = content.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    rows_raw = [r for r in reader if any(c.strip() for c in r)]
    if not rows_raw:
        return {"expected_lines": 0, "returned_lines": 0, "rows": []}
    header = [c.strip().lower() for c in rows_raw[0]]
    # Simple format: item, unit, qty (or quantity)
    if any(h in header for h in ("item", "name", "product")) and any(h in ("qty", "quantity") for h in header):
        name_i = next((i for i, h in enumerate(header) if h in ("item", "name", "product")), 0)
        unit_i = next((i for i, h in enumerate(header) if h == "unit"), None)
        qty_i = next((i for i, h in enumerate(header) if h in ("qty", "quantity")), 1)
        rows = []
        for r in rows_raw[1:]:
            name = r[name_i] if name_i < len(r) else ""
            unit = r[unit_i] if unit_i is not None and unit_i < len(r) else ""
            try:
                qty = float(gu_to_latin(r[qty_i])) if qty_i < len(r) and r[qty_i].strip() else None
            except Exception:
                qty = None
            rows.append({
                "raw_text": " | ".join(r),
                "name_en": name.strip(),
                "name_gu": "",
                "quantity": qty,
                "unit": unit.strip().lower(),
                "cancelled": False,
                "confidence": 0.95,
                "needs_check": qty is None or not name.strip(),
            })
        return {"expected_lines": len(rows), "returned_lines": len(rows), "rows": rows}

    # Matrix format: first column = item, remaining columns = customers; sum across
    rows = []
    for r in rows_raw[1:]:
        if not r or not r[0].strip():
            continue
        name = r[0].strip()
        total = 0.0
        found_any = False
        for c in r[1:]:
            c = gu_to_latin((c or "").strip())
            if c:
                try:
                    total += float(c)
                    found_any = True
                except Exception:
                    pass
        rows.append({
            "raw_text": " | ".join(r),
            "name_en": name,
            "name_gu": "",
            "quantity": total if found_any else None,
            "unit": "",
            "cancelled": False,
            "confidence": 0.9,
            "needs_check": not found_any,
        })
    return {"expected_lines": len(rows), "returned_lines": len(rows), "rows": rows}


def parse_excel_bytes(content: bytes) -> Dict[str, Any]:
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), data_only=True)
    ws = wb.active
    rows_raw = []
    for row in ws.iter_rows(values_only=True):
        if any(c is not None and str(c).strip() for c in row):
            rows_raw.append([("" if c is None else str(c)) for c in row])
    # Convert to CSV-like and reuse
    import csv, io as _io
    buf = _io.StringIO()
    w = csv.writer(buf)
    for r in rows_raw:
        w.writerow(r)
    return parse_csv_bytes(buf.getvalue().encode("utf-8"))


def parse_docx_bytes(content: bytes) -> Dict[str, Any]:
    import io
    from docx import Document
    doc = Document(io.BytesIO(content))
    lines = []
    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            lines.append(t)
    for tbl in doc.tables:
        for row in tbl.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                lines.append(" | ".join(cells))
    # Heuristic parse each line: qty unit item
    rows = []
    line_re = re.compile(r"^\s*(?P<qty>[\d૦-૯½¼¾/.]+)\s*(?P<unit>kg|gm|g|l|ml|pcs|pack|dozen|bag|box|bundle|કિલો|ગ્રામ|લિટર|મિલી|નંગ|ડઝન)?\s*(?P<name>.+?)\s*$", re.IGNORECASE)
    for ln in lines:
        m = line_re.match(ln)
        if m:
            q = gu_to_latin(m.group("qty")).replace("½", ".5").replace("¼", ".25").replace("¾", ".75")
            try:
                qty = float(q)
            except Exception:
                qty = None
            rows.append({
                "raw_text": ln,
                "name_en": m.group("name").strip(),
                "name_gu": "",
                "quantity": qty,
                "unit": (m.group("unit") or "").lower(),
                "cancelled": False,
                "confidence": 0.85,
                "needs_check": qty is None,
            })
        else:
            rows.append({
                "raw_text": ln,
                "name_en": ln,
                "name_gu": "",
                "quantity": None,
                "unit": "",
                "cancelled": False,
                "confidence": 0.4,
                "needs_check": True,
            })
    return {"expected_lines": len(rows), "returned_lines": len(rows), "rows": rows}
