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
