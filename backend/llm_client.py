"""LLM access without Emergent Pro.

Priority: GEMINI_API_KEY (or GOOGLE_API_KEY) → OPENAI_API_KEY → EMERGENT_LLM_KEY.
Photo-to-bill images/PDFs and voice need one of these. CSV/Excel/DOCX do not.
"""
from __future__ import annotations

import base64
import json
import logging
import os
import re
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

NO_KEY_MSG = (
    "No LLM API key configured. Set GEMINI_API_KEY from https://aistudio.google.com/apikey "
    "(or OPENAI_API_KEY). EMERGENT_LLM_KEY is an optional fallback if you still have one."
)

_GEMINI_DEFAULTS = (
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-flash-latest",
    "gemini-1.5-flash",
)


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def gemini_key() -> str:
    return _env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY") or _env("GOOGLE_GEMINI_API_KEY")


def openai_key() -> str:
    return _env("OPENAI_API_KEY")


def emergent_key() -> str:
    return _env("EMERGENT_LLM_KEY")


def provider() -> str:
    """Active provider id: gemini | openai | emergent | ''."""
    if gemini_key():
        return "gemini"
    if openai_key():
        return "openai"
    if emergent_key():
        return "emergent"
    return ""


def engine_label() -> str:
    p = provider()
    if p == "gemini":
        return "gemini"
    if p == "openai":
        return "openai"
    if p == "emergent":
        return "gemini-3.1-pro"
    return "none"


def require_llm() -> str:
    p = provider()
    if not p:
        raise RuntimeError(NO_KEY_MSG)
    return p


def extract_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {}
    except Exception:
        m = re.search(r"\{.*\}", text, re.DOTALL)
        if m:
            data = json.loads(m.group(0))
            return data if isinstance(data, dict) else {}
        raise RuntimeError("AI reader returned unparseable response")


def _pdf_text(file_path: str) -> str:
    try:
        from pypdf import PdfReader
        reader = PdfReader(file_path)
        return "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    except Exception as e:
        logger.warning("PDF text extract failed: %s", e)
        return ""


async def generate_json(
    system: str,
    user: str,
    *,
    file_path: Optional[str] = None,
    mime_type: Optional[str] = None,
    session_id: str = "kirana",
) -> dict:
    """Chat completion that must return a JSON object. Optional image/PDF/audio file."""
    p = require_llm()
    if p == "gemini":
        text = await _gemini_generate(system, user, file_path, mime_type)
    elif p == "openai":
        text = await _openai_generate(system, user, file_path, mime_type)
    else:
        text = await _emergent_generate(system, user, file_path, mime_type, session_id)
    try:
        return extract_json(text)
    except Exception as e:
        logger.error("JSON parse failed: %s\nRaw: %s", e, (text or "")[:500])
        raise


async def transcribe_audio(file_path: str, mime_type: str = "audio/webm") -> str:
    p = require_llm()
    if p == "gemini":
        data = await generate_json(
            "You transcribe spoken audio. Return STRICT JSON only: {\"transcript\": \"<full text>\"}. "
            "Keep Gujarati and English as spoken. If silent or unintelligible, use an empty transcript.",
            "Transcribe this audio.",
            file_path=file_path,
            mime_type=mime_type or "audio/webm",
        )
        return (data.get("transcript") or "").strip()
    if p == "openai":
        return await _openai_transcribe(file_path)
    return await _emergent_transcribe(file_path)


async def _gemini_generate(
    system: str, user: str, file_path: Optional[str], mime_type: Optional[str]
) -> str:
    key = gemini_key()
    parts = []
    if file_path:
        with open(file_path, "rb") as f:
            raw = f.read()
        parts.append({
            "inlineData": {
                "mimeType": mime_type or "application/octet-stream",
                "data": base64.b64encode(raw).decode("ascii"),
            }
        })
    parts.append({"text": user})
    body_base = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": parts}],
    }
    preferred = _env("GEMINI_MODEL")
    models = [preferred] if preferred else []
    models.extend(m for m in _GEMINI_DEFAULTS if m not in models)
    last_err = None
    async with httpx.AsyncClient(timeout=90.0) as client:
        for model in models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            for use_json_mime in (True, False):
                body = dict(body_base)
                if use_json_mime:
                    body["generationConfig"] = {
                        "responseMimeType": "application/json",
                        "temperature": 0.2,
                    }
                else:
                    body["generationConfig"] = {"temperature": 0.2}
                r = await client.post(url, params={"key": key}, json=body)
                if r.status_code == 404:
                    last_err = f"{model} not found"
                    break
                if r.status_code >= 400:
                    last_err = r.text[:400]
                    logger.warning("Gemini %s failed (%s): %s", model, r.status_code, last_err)
                    if use_json_mime and r.status_code == 400:
                        continue
                    break
                data = r.json()
                try:
                    return data["candidates"][0]["content"]["parts"][0]["text"]
                except (KeyError, IndexError) as e:
                    last_err = f"unexpected Gemini payload: {e}"
                    break
    raise RuntimeError(f"Gemini request failed: {last_err}")


async def _openai_generate(
    system: str, user: str, file_path: Optional[str], mime_type: Optional[str]
) -> str:
    from openai import AsyncOpenAI

    model = _env("OPENAI_MODEL") or "gpt-4o-mini"
    client = AsyncOpenAI(api_key=openai_key())
    user_content: list | str
    if file_path and mime_type and mime_type.startswith("image/"):
        with open(file_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        user_content = [
            {"type": "text", "text": user},
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
        ]
    elif file_path and (mime_type == "application/pdf" or (file_path.lower().endswith(".pdf"))):
        extracted = _pdf_text(file_path)
        if not extracted:
            raise RuntimeError(
                "This PDF has no extractable text. Set GEMINI_API_KEY to read scanned/handwritten PDFs."
            )
        user_content = f"{user}\n\nPDF text:\n{extracted[:12000]}"
    elif file_path and mime_type and mime_type.startswith("audio/"):
        transcript = await _openai_transcribe(file_path)
        user_content = f"{user}\n\nTranscript:\n{transcript}"
    else:
        user_content = user

    resp = await client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    return resp.choices[0].message.content or ""


async def _openai_transcribe(file_path: str) -> str:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=openai_key())
    with open(file_path, "rb") as f:
        resp = await client.audio.transcriptions.create(model="whisper-1", file=f)
    return getattr(resp, "text", "") or ""


async def _emergent_generate(
    system: str,
    user: str,
    file_path: Optional[str],
    mime_type: Optional[str],
    session_id: str,
) -> str:
    # Lazy import: not in production requirements (private PyPI package).
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage, FileContentWithMimeType
    except ImportError as e:
        raise RuntimeError("EMERGENT_LLM_KEY is set but emergentintegrations is not installed") from e

    chat = LlmChat(
        api_key=emergent_key(),
        session_id=session_id,
        system_message=system,
    ).with_model("gemini", "gemini-3.1-pro-preview")
    if file_path:
        file_obj = FileContentWithMimeType(file_path=file_path, mime_type=mime_type or "application/octet-stream")
        msg = UserMessage(text=user, file_contents=[file_obj])
    else:
        msg = UserMessage(text=user)
    response = await chat.send_message(msg)
    return response if isinstance(response, str) else str(response)


async def _emergent_transcribe(file_path: str) -> str:
    try:
        from emergentintegrations.llm.openai import OpenAISpeechToText
    except ImportError as e:
        raise RuntimeError("EMERGENT_LLM_KEY is set but emergentintegrations is not installed") from e

    stt = OpenAISpeechToText(api_key=emergent_key())
    with open(file_path, "rb") as f:
        resp = await stt.transcribe(file=f, model="whisper-1", response_format="json")
    return getattr(resp, "text", "") or ""
