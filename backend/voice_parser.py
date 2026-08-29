"""Voice → order lines. Gemini (preferred) or OpenAI Whisper + chat; Emergent optional fallback."""
import logging

from llm_client import generate_json, transcribe_audio

logger = logging.getLogger(__name__)

GU_DIGITS = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")


def gu_to_latin(s: str) -> str:
    return (s or "").translate(GU_DIGITS)


PARSE_PROMPT = """You extract kirana (Indian grocery) order items from a spoken sentence.
Input can be in English, Gujarati, or a mix. Common items and Gujarati names:
rice/ચોખા, dal/દાળ, oil/તેલ, sugar/ખાંડ, wheat flour/ઘઉંનો લોટ, tea/ચા, salt/મીઠું, ghee/ઘી,
jaggery/ગોળ, turmeric/હળદર, chili/મરચું, cumin/જીરું, mustard/રાઈ, coriander/ધાણા,
onion/ડુંગળી, potato/બટાકા, garlic/લસણ, ginger/આદુ, milk/દૂધ, curd/દહીં, biscuit/બિસ્કીટ, soap/સાબુ.
Units (return code in Latin): kg, gm, L, ml, pcs, pack, dozen, bag, box, bundle.

Return STRICT JSON only, no markdown:
{
  "language_detected": "en" | "gu" | "mixed",
  "lines": [
    {"name_en": "<english>", "name_gu": "<gujarati or empty>", "quantity": <number>, "unit": "<unit code>"}
  ]
}

Rules:
- ALWAYS return quantity as a plain Latin number. "half" → 0.5, "quarter" → 0.25, "one and a half" → 1.5.
- If unit missing, guess the most likely one (rice/dal/sugar → kg, oil/milk → L, biscuit → pack, egg → pcs).
- If nothing parseable, return {"language_detected":"en","lines":[]}."""


async def transcribe(file_path: str, mime_type: str = "audio/webm") -> str:
    """Transcribe audio file to text."""
    return await transcribe_audio(file_path, mime_type)


async def parse_transcript(transcript: str, session_id: str) -> dict:
    """Parse transcript into structured lines using the configured LLM."""
    if not transcript.strip():
        return {"language_detected": "en", "lines": []}

    data = await generate_json(
        PARSE_PROMPT,
        f"Sentence: {transcript}",
        session_id=session_id,
    )

    for l in data.get("lines", []):
        q = l.get("quantity")
        if isinstance(q, str):
            q = gu_to_latin(q).strip()
            try:
                l["quantity"] = float(q)
            except Exception:
                l["quantity"] = None
        l.setdefault("name_en", "")
        l.setdefault("name_gu", "")
        l.setdefault("unit", "")
    data.setdefault("language_detected", "en")
    data.setdefault("lines", [])
    return data


async def match_to_catalog(lines: list, catalog: list) -> list:
    """Best-effort match extracted lines to catalog items."""
    for l in lines:
        name = (l.get("name_en") or "").strip().lower()
        gu = (l.get("name_gu") or "").strip()
        matched = None
        for it in catalog:
            if name and it["name_en"].lower() == name:
                matched = it
                break
            if gu and it.get("name_gu") == gu:
                matched = it
                break
        if not matched:
            for it in catalog:
                if name and (name in it["name_en"].lower() or it["name_en"].lower() in name):
                    matched = it
                    break
        if matched:
            l["matched_item_id"] = matched["id"]
            if not l.get("name_en"):
                l["name_en"] = matched["name_en"]
            if not l.get("name_gu"):
                l["name_gu"] = matched.get("name_gu", "")
            if not l.get("unit"):
                l["unit"] = matched.get("unit", "pcs")
    return lines
