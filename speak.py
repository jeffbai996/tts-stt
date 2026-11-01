"""
tts-stt — text → Gemini TTS → mp3 file path.

Usage:
    python speak.py "Hello there"
    python speak.py "Some text" --voice <voice_name>

Returns the path to the generated mp3 on stdout (so callers can grab it).
"""
import io
import os
import sys
import wave
import argparse
import tempfile
import subprocess
import logging
from dotenv import load_dotenv

load_dotenv()

# Voice config via .env — different instances can have different voices.
# Names come from `python list_voices.py`; prebuilt voices speak any language.
DEFAULT_VOICE    = os.getenv("TTS_VOICE", "puck")
# Optional Chinese voice — auto-selected when text is majority-CJK
DEFAULT_VOICE_ZH = os.getenv("TTS_VOICE_ZH")
DEFAULT_MODEL    = os.getenv("TTS_MODEL", "gemini-3.8-flash-tts")
# Playback speed multiplier applied via ffmpeg after generation (1.0 = no change)
TTS_SPEED        = float(os.getenv("TTS_SPEED", "1.05"))
# Gemini TTS returns 24 kHz mono 16-bit audio; the MIME type names the rate
# when the body is bare PCM.
DEFAULT_RATE     = 24000


def _is_cjk(text: str, threshold: float = 0.3) -> bool:
    """Return True if >threshold fraction of non-whitespace chars are CJK."""
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return False
    # CJK Unified Ideographs + common CJK ranges
    cjk = sum(1 for c in chars if '一' <= c <= '鿿' or '㐀' <= c <= '䶿')
    return (cjk / len(chars)) > threshold

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

logging.basicConfig(level=logging.WARNING)
log = logging.getLogger(__name__)


def as_wav(data: bytes, mime_type: str | None) -> bytes:
    """Return the audio as a WAV file. The 3.8 models already send WAV; older
    ones sent bare 16-bit PCM with the rate in the MIME type, which ffmpeg
    cannot identify without a header."""
    if data[:4] == b"RIFF":
        return data
    rate = DEFAULT_RATE
    for param in (mime_type or "").split(";"):
        key, _, value = param.strip().partition("=")
        if key == "rate" and value.isdigit():
            rate = int(value)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(data)
    return buf.getvalue()


def _client():
    from google import genai
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY not set in .env")
    return genai.Client(api_key=api_key)


def synthesize_wav(text: str, voice: str = DEFAULT_VOICE, model: str = DEFAULT_MODEL, client=None) -> bytes:
    """Convert text to speech. Returns the audio as WAV bytes."""
    from google.genai import types
    client = client or _client()
    try:
        resp = client.models.generate_content(
            model=model,
            contents=text,
            config=types.GenerateContentConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
            ),
        )
        inline = resp.candidates[0].content.parts[0].inline_data
    except Exception as e:
        raise RuntimeError(f"Gemini TTS error: {e}") from e
    return as_wav(inline.data, getattr(inline, "mime_type", None))


def synthesize(text: str, voice: str = DEFAULT_VOICE, model: str = DEFAULT_MODEL, client=None) -> str:
    """Convert text to speech. Returns absolute path to the mp3 file."""
    # Auto-swap to Chinese voice if text is majority-CJK and caller didn't override
    if _is_cjk(text) and voice == DEFAULT_VOICE and DEFAULT_VOICE_ZH:
        voice = DEFAULT_VOICE_ZH

    wav = synthesize_wav(text, voice=voice, model=model, client=client)

    fd, wav_path = tempfile.mkstemp(suffix=".wav", dir=OUTPUT_DIR)
    with os.fdopen(fd, "wb") as f:
        f.write(wav)
    fd2, mp3_path = tempfile.mkstemp(suffix=".mp3", dir=OUTPUT_DIR)
    os.close(fd2)
    # Encode to mp3 for Discord attachments, applying the tempo in the same
    # pass (atempo preserves pitch).
    tempo = ["-filter:a", f"atempo={TTS_SPEED}"] if TTS_SPEED != 1.0 else []
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", wav_path, *tempo, "-codec:a", "libmp3lame", "-q:a", "4", mp3_path],
            check=True, capture_output=True,
        )
    except subprocess.CalledProcessError as e:
        if os.path.exists(mp3_path):
            os.remove(mp3_path)
        raise RuntimeError(f"ffmpeg failed: {e.stderr.decode()}") from e
    finally:
        os.remove(wav_path)
    return mp3_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="tts-stt speak")
    parser.add_argument("text", nargs="+", help="Text to synthesize")
    parser.add_argument("--voice", default=DEFAULT_VOICE, help="Gemini voice name")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Gemini TTS model")
    args = parser.parse_args()

    text = " ".join(args.text)
    path = synthesize(text, voice=args.voice, model=args.model)
    # Print ONLY the path — callers can capture this cleanly
    print(path)
