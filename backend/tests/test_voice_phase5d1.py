"""Automated tests for Phase 5D1: multilingual voice transcription & TTS preparation."""

import io
from unittest.mock import patch

from backend.app.api.voice import MAX_AUDIO_BYTES


def _auth_headers(client):
    resp = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Pune", "budget": 500},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def test_voice_endpoints_require_auth(client):
    r1 = client.post(
        "/api/voice/transcribe",
        files={"audio": ("test.webm", io.BytesIO(b"abc"), "audio/webm")},
    )
    assert r1.status_code == 401

    r2 = client.post("/api/voice/prepare-speech", json={"text": "Hello"})
    assert r2.status_code == 401


def test_voice_transcribe_validation_rules(client):
    hdr = _auth_headers(client)

    # Unsupported MIME
    bad_mime = client.post(
        "/api/voice/transcribe",
        files={"audio": ("note.txt", io.BytesIO(b"hello"), "text/plain")},
        headers=hdr,
    )
    assert bad_mime.status_code == 422
    assert bad_mime.json()["detail"]["error_code"] == "UNSUPPORTED_AUDIO_FORMAT"

    # Empty audio
    empty = client.post(
        "/api/voice/transcribe",
        files={"audio": ("empty.webm", io.BytesIO(b""), "audio/webm")},
        headers=hdr,
    )
    assert empty.status_code == 422
    assert empty.json()["detail"]["error_code"] == "EMPTY_AUDIO"

    # Oversized audio (> 10 MB)
    huge = client.post(
        "/api/voice/transcribe",
        files={"audio": ("huge.wav", io.BytesIO(b"\x00" * (MAX_AUDIO_BYTES + 1)), "audio/wav")},
        headers=hdr,
    )
    assert huge.status_code == 413
    assert huge.json()["detail"]["error_code"] == "AUDIO_TOO_LARGE"


def test_voice_transcribe_multilingual_and_codec_stripping(client):
    hdr = _auth_headers(client)
    mock_result = {
        "transcript": "Mala kahi spicy khaychay yaar, kuch accha suggest karo, budget 500 hai.",
        "detected_language": "Marathi+Hindi+English",
        "script": "latin",
    }
    with patch("backend.app.api.voice._call_gemini_transcribe", return_value=mock_result) as mocked:
        resp = client.post(
            "/api/voice/transcribe",
            files={"audio": ("voice.webm", io.BytesIO(b"\x1aE\xdf\xa3fake"), "audio/webm;codecs=opus")},
            headers=hdr,
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["transcript"] == mock_result["transcript"]
    assert body["detected_language"] == "Marathi+Hindi+English"
    assert body["script"] == "latin"
    assert body["empty"] is False
    # Ensures MIME codec suffix stripped before passing to Gemini
    assert mocked.call_args.kwargs["mime_type"] == "audio/webm"


def test_prepare_speech_devanagari_fast_path_and_roman_transliteration(client):
    hdr = _auth_headers(client)

    # Pure Marathi Devanagari skips Gemini call and uses mr-IN
    with patch("backend.app.api.voice._call_gemini_prepare_speech") as mocked:
        r_mr = client.post(
            "/api/voice/prepare-speech",
            json={"text": "मला पनीर बटर मसाला मागवून दे."},
            headers=hdr,
        )
    assert r_mr.status_code == 200
    assert r_mr.json()["lang"] == "mr-IN"
    assert r_mr.json()["detected_language"] == "Marathi"
    mocked.assert_not_called()

    # Roman Marathi invokes Gemini transliteration into Devanagari
    with patch(
        "backend.app.api.voice._call_gemini_prepare_speech",
        return_value={
            "spoken_text": "मला पनीर बटर मसाला ऑर्डर करून दे.",
            "lang": "mr-IN",
            "detected_language": "Roman Marathi",
        },
    ):
        r_roman = client.post(
            "/api/voice/prepare-speech",
            json={"text": "Mala paneer butter masala order karun de."},
            headers=hdr,
        )
    assert r_roman.status_code == 200
    data = r_roman.json()
    assert data["lang"] == "mr-IN"
    assert data["transliterated"] is True
    assert "मला" in data["spoken_text"]


def test_customer_facing_text_and_tts_hide_catalogue_ids():
    from backend.app.agents.confirmation import format_placed_order, format_preview_prompt
    from backend.app.api.voice import _strip_catalogue_ids

    preview_text = format_preview_prompt(
        {
            "restaurant_id": "R005",
            "restaurant_name": "Spice Garden",
            "items": [
                {
                    "dish_id": "D0417",
                    "dish_name": "Paneer Butter Masala",
                    "quantity": 1,
                    "line_total": "286.00",
                }
            ],
            "subtotal": "286.00",
            "delivery_fee": "30.00",
            "tax": "14.30",
            "total": "330.30",
        }
    )
    assert "Spice Garden" in preview_text
    assert "Paneer Butter Masala" in preview_text
    assert "R005" not in preview_text
    assert "D0417" not in preview_text

    placed_text = format_placed_order(
        {
            "order_id": "8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a",
            "status": "PLACED",
            "restaurant_id": "R005",
            "restaurant_name": "Spice Garden",
            "items": [
                {
                    "dish_id": "D0417",
                    "dish_name": "Paneer Butter Masala",
                    "quantity": 1,
                    "line_total": "286.00",
                }
            ],
            "total": "330.30",
        }
    )
    assert "8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a" in placed_text
    assert "Spice Garden" in placed_text
    assert "Paneer Butter Masala" in placed_text
    assert "R005" not in placed_text
    assert "D0417" not in placed_text

    tts_cleaned = _strip_catalogue_ids(
        "Show the menu for Spice Garden (R005). Try Paneer Butter Masala (D0417). Order ID: 8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a"
    )
    assert "R005" not in tts_cleaned
    assert "D0417" not in tts_cleaned
    assert "Spice Garden" in tts_cleaned
    assert "Paneer Butter Masala" in tts_cleaned
    assert "8ef57f93-2398-4e72-ab9f-2bf87c4d2a9a" in tts_cleaned
