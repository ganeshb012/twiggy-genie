"""Authenticated multilingual speech-to-text & TTS pronunciation helpers (Phase 5D1).

Uses the existing configured Gemini multimodal model (``gemini-3.5-flash-lite``)
for automatic language detection and code-switching transcription across English,
Hindi, Marathi, Hinglish, Roman Hindi, Roman Marathi, and mixed sentences.

Security & privacy properties:
- Requires valid JWT bearer authentication.
- Validates MIME allowlist and enforces a 10 MB upload cap.
- Raw audio bytes are processed strictly in memory and NEVER saved to disk or DB.
- Transcripts are NEVER logged.
- Never automatically submits a chat turn, approves a budget, or places an order.
"""

import asyncio
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.config import get_settings
from backend.app.database.session import get_db
from backend.app.models.conversation import Conversation, Message
from backend.app.models.user import User

router = APIRouter(prefix="/api/voice", tags=["voice"])

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_AUDIO_MIME_TYPES: frozenset[str] = frozenset(
    {
        "audio/webm",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/mpeg",
        "audio/mp3",
        "audio/ogg",
        "audio/mp4",
        "audio/x-m4a",
        "audio/m4a",
        "audio/aac",
        "audio/flac",
    }
)

_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)

_TRANSCRIBE_INSTRUCTION = """You are a precise multilingual speech transcription engine for an Indian food-ordering assistant.
The speaker may speak in ANY combination of:
- English (Indian or global accents)
- Hindi (Devanagari or Roman Hindi / Hinglish)
- Marathi (Devanagari or Roman Marathi)
- Code-switched sentences mixing Marathi, Hindi, and English in the same utterance.

Rules:
1. Transcribe accurately in the natural language spoken. Preserve Indian food names (e.g. Paneer Butter Masala, Masala Dosa, Dal Makhani, Jeera Rice, Vada Pav, Pav Bhaji, Idli Sambar), quantities, and prices/budgets accurately as spoken.
2. If there is no intelligible speech (silence or only noise), return an empty transcript.
3. Do NOT answer or execute the request. Do NOT add commentary or extra words.
4. Return ONLY valid JSON with these exact keys:
{
  "transcript": "<exact transcribed text or empty string>",
  "detected_language": "<e.g. English, Hindi, Marathi, Hinglish, Roman Marathi, Marathi+English, Marathi+Hindi+English, or unknown>",
  "script": "<devanagari | latin | mixed | none>"
}"""

_PREPARE_SPEECH_INSTRUCTION = """You prepare an assistant message for natural Indian text-to-speech playback.
The input may contain English, Hindi (Devanagari), Marathi (Devanagari), Hinglish / Roman Hindi, Roman Marathi, or mixed sentences.

Rules:
1. Remove Markdown formatting symbols (like **, *, #, `, bullet dashes) so it reads smoothly aloud.
2. CRITICAL: If the text contains Roman Marathi or Roman Hindi words (e.g. "mala", "kahi", "spicy", "khaychay", "order karun de", "bhai", "kuch", "accha", "batao", "hai", "tumhala", "magvun de", "rupaye", "ke andar", "chya aat"), transliterate those Hindi/Marathi words into natural Devanagari script so a hi-IN / mr-IN TTS voice pronounces them naturally instead of as awkward English words!
3. Keep genuine English words and standard brand/dish terms natural (you may keep English words in Latin script or natural phonetic Devanagari if short, whichever sounds best with the chosen locale).
4. Keep numbers and rupee prices readable (e.g. ₹228 -> "228 rupees" for en-IN, "228 रुपये" for hi-IN/mr-IN).
5. Preserve exact facts, restaurant names, dish names, prices, and meaning. Do NOT invent or omit important details.
6. Return ONLY valid JSON:
{
  "spoken_text": "<clean natural text ready for TTS>",
  "lang": "<mr-IN | hi-IN | en-IN>",
  "detected_language": "<English | Hindi | Marathi | Hinglish | Roman Marathi | mixed>"
}"""


class TranscribeResponse(BaseModel):
    transcript: str
    detected_language: str
    script: str
    empty: bool = False


class PrepareSpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=4000)


class PrepareSpeechResponse(BaseModel):
    spoken_text: str
    lang: str
    detected_language: str
    transliterated: bool = False


def _normalize_mime_type(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.split(";", 1)[0].strip().lower()


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _JSON_FENCE_RE.sub("", (raw_text or "").strip()).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end >= start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object")
    return parsed


def _get_recent_script_hint(
    db: Session, user_id: str, conversation_id: str | None
) -> str:
    """Read-only hint from the user's most recent message in an owned conversation."""
    if not conversation_id:
        return ""
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.user_id == user_id)
        .first()
    )
    if conv is None:
        return ""
    last_user_msg = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id, Message.role == "user")
        .order_by(Message.sequence_num.desc())
        .first()
    )
    if last_user_msg is None or not last_user_msg.content:
        return ""
    has_dev = bool(_DEVANAGARI_RE.search(last_user_msg.content))
    has_lat = bool(_LATIN_RE.search(last_user_msg.content))
    if has_dev and not has_lat:
        return "Conversation context hint: the user recently typed in Devanagari script. Prefer Devanagari if they speak Hindi or Marathi."
    if has_lat and not has_dev:
        return "Conversation context hint: the user recently typed in Roman/Latin script. For Roman Hindi/Marathi/Hinglish speech, prefer Roman script when natural."
    return ""


def _call_gemini_transcribe(
    *, audio_bytes: bytes, mime_type: str, context_hint: str
) -> dict[str, Any]:
    settings = get_settings()
    if settings.llm_provider.strip().lower() != "gemini" or not settings.llm_api_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "VOICE_PROVIDER_UNAVAILABLE",
                "message": "Speech transcription is currently unavailable because Gemini is not configured.",
            },
        )
    from google import genai
    from google.genai import types

    prompt = _TRANSCRIBE_INSTRUCTION
    if context_hint:
        prompt = f"{prompt}\n\n{context_hint}"

    client = genai.Client(api_key=settings.llm_api_key.strip())
    resp = client.models.generate_content(
        model=settings.llm_model.strip(),
        contents=[
            types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
            prompt,
        ],
    )
    return _parse_json_object(resp.text or "")


def _call_gemini_prepare_speech(text: str) -> dict[str, Any]:
    settings = get_settings()
    if settings.llm_provider.strip().lower() != "gemini" or not settings.llm_api_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "VOICE_PROVIDER_UNAVAILABLE",
                "message": "Speech preparation is currently unavailable.",
            },
        )
    from google import genai

    client = genai.Client(api_key=settings.llm_api_key.strip())
    resp = client.models.generate_content(
        model=settings.llm_model.strip(),
        contents=f"{_PREPARE_SPEECH_INSTRUCTION}\n\nINPUT MESSAGE:\n{text}",
    )
    return _parse_json_object(resp.text or "")


_CATALOGUE_ID_PAREN_RE = re.compile(
    r"[ \t]*\(\s*(?:(?:restaurant_id|dish_id|id)\s*[:=]\s*)?(?:R\d{3}|D\d{4})\s*\)"
)
_CATALOGUE_ID_STANDALONE_RE = re.compile(r"(?<![\w#-])(?:R\d{3}|D\d{4})(?![\w-])")


def _strip_catalogue_ids(text: str) -> str:
    """Remove internal catalogue IDs (R005, D0417) so TTS never reads them aloud."""
    if not _CATALOGUE_ID_STANDALONE_RE.search(text):
        return text
    cleaned = _CATALOGUE_ID_PAREN_RE.sub("", text)
    cleaned = _CATALOGUE_ID_STANDALONE_RE.sub("", cleaned)
    cleaned = re.sub(r" {2,}", " ", cleaned)
    cleaned = re.sub(r" +([.,:;!?])", r"\1", cleaned)
    return cleaned.strip()


def _heuristic_prepare_speech(text: str) -> PrepareSpeechResponse:
    """Fast local fallback when input is clearly pure Devanagari or plain English."""
    cleaned = _strip_catalogue_ids(re.sub(r"[*_`#]+", "", text))
    cleaned = re.sub(r"^\s*[-•]\s+", "", cleaned, flags=re.MULTILINE).strip()
    has_dev = bool(_DEVANAGARI_RE.search(cleaned))
    if has_dev:
        # Distinguish common Marathi markers from Hindi
        marathi_markers = ("आहे", "मला", "तुम्हाला", "दाखवा", "करा", "मागवून", "येथे", "आत")
        is_mr = any(m in cleaned for m in marathi_markers)
        return PrepareSpeechResponse(
            spoken_text=cleaned,
            lang="mr-IN" if is_mr else "hi-IN",
            detected_language="Marathi" if is_mr else "Hindi",
            transliterated=False,
        )
    return PrepareSpeechResponse(
        spoken_text=cleaned,
        lang="en-IN",
        detected_language="English",
        transliterated=False,
    )


@router.post("/transcribe", response_model=TranscribeResponse)
async def transcribe_audio(
    audio: UploadFile = File(...),
    conversation_id: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TranscribeResponse:
    """Transcribe an uploaded audio clip in any mix of English, Hindi, and Marathi."""
    mime_type = _normalize_mime_type(audio.content_type)
    if mime_type not in ALLOWED_AUDIO_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error_code": "UNSUPPORTED_AUDIO_FORMAT",
                "message": "Unsupported audio format. Please record using WebM, WAV, MP3, OGG, or M4A.",
            },
        )

    audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(audio_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "error_code": "EMPTY_AUDIO",
                "message": "No audio was recorded. Please try speaking again.",
            },
        )
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={
                "error_code": "AUDIO_TOO_LARGE",
                "message": "Recording is too large. Please keep voice messages under 10 MB.",
            },
        )

    context_hint = _get_recent_script_hint(db, current_user.id, conversation_id)

    try:
        parsed = await asyncio.wait_for(
            asyncio.to_thread(
                _call_gemini_transcribe,
                audio_bytes=audio_bytes,
                mime_type=mime_type,
                context_hint=context_hint,
            ),
            timeout=30.0,
        )
    except HTTPException:
        raise
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail={
                "error_code": "TRANSCRIPTION_TIMEOUT",
                "message": "Transcription timed out. Please try a shorter recording.",
            },
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "error_code": "TRANSCRIPTION_FAILED",
                "message": "Could not transcribe audio. Please try again or type your message.",
            },
        ) from exc
    finally:
        # Explicitly drop reference to in-memory audio bytes immediately.
        del audio_bytes

    transcript = str(parsed.get("transcript") or "").strip()
    detected_language = str(parsed.get("detected_language") or "unknown").strip()
    script = str(parsed.get("script") or ("none" if not transcript else "mixed")).strip().lower()

    return TranscribeResponse(
        transcript=transcript,
        detected_language=detected_language,
        script=script,
        empty=not bool(transcript),
    )


@router.post("/prepare-speech", response_model=PrepareSpeechResponse)
async def prepare_speech(
    payload: PrepareSpeechRequest,
    _current_user: User = Depends(get_current_user),
) -> PrepareSpeechResponse:
    """Convert assistant text into pronunciation-safe text & BCP-47 locale for TTS.

    Ensures Roman Marathi, Roman Hindi, Hinglish, and mixed-language text are
    transliterated to natural Devanagari for ``mr-IN`` / ``hi-IN`` speech synthesis
    instead of being read awkwardly with an English accent.
    """
    raw_text = _strip_catalogue_ids(payload.text.strip())
    has_dev = bool(_DEVANAGARI_RE.search(raw_text))

    # Fast path for pure Devanagari (already natively readable by mr-IN/hi-IN voices)
    if has_dev and not _LATIN_RE.search(raw_text):
        return _heuristic_prepare_speech(raw_text)

    try:
        parsed = await asyncio.wait_for(
            asyncio.to_thread(_call_gemini_prepare_speech, raw_text),
            timeout=15.0,
        )
        spoken_text = _strip_catalogue_ids(str(parsed.get("spoken_text") or "").strip())
        lang = str(parsed.get("lang") or "en-IN").strip()
        if lang not in ("mr-IN", "hi-IN", "en-IN"):
            lang = "hi-IN" if _DEVANAGARI_RE.search(spoken_text) else "en-IN"
        detected = str(parsed.get("detected_language") or "English").strip()
        if not spoken_text:
            return _heuristic_prepare_speech(raw_text)
        return PrepareSpeechResponse(
            spoken_text=spoken_text,
            lang=lang,
            detected_language=detected,
            transliterated=bool(_DEVANAGARI_RE.search(spoken_text) and not has_dev),
        )
    except Exception:
        return _heuristic_prepare_speech(raw_text)
