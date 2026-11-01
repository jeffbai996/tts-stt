"""Tests for speak.py — text-to-speech via Gemini TTS with CJK auto-routing."""
import io
import os
import subprocess
import wave
from types import SimpleNamespace

import pytest
from unittest.mock import MagicMock


def _wav(pcm: bytes = b"\x00\x00" * 240, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class _FakeClient:
    """Stands in for google.genai.Client: records the request, returns one audio part."""

    def __init__(self, data: bytes = None, mime_type: str = "audio/wav", error: Exception = None):
        self.calls = []
        self.models = self
        self._data = _wav() if data is None else data
        self._mime = mime_type
        self._error = error

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        inline = SimpleNamespace(data=self._data, mime_type=self._mime)
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(inline_data=inline)]))])

    def voice(self) -> str:
        return self.calls[-1]["config"].speech_config.voice_config.prebuilt_voice_config.voice_name


@pytest.fixture
def no_ffmpeg(monkeypatch, tmp_path):
    """Route temp files into tmp_path and record ffmpeg calls instead of running them."""
    monkeypatch.setattr("speak.OUTPUT_DIR", str(tmp_path))
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        open(cmd[-1], "wb").write(b"mp3")
        return MagicMock(returncode=0)

    monkeypatch.setattr("speak.subprocess.run", fake_run)
    return calls


def test_cjk_detection_threshold():
    """_is_cjk: pure ASCII False; majority CJK True; minority CJK below threshold; empty False."""
    from speak import _is_cjk

    assert _is_cjk("hello world") is False
    assert _is_cjk("你好世界") is True
    # "hi 你" = 3 non-space chars, 1 CJK → 1/3 ≈ 0.33 > 0.3 default threshold → True
    assert _is_cjk("hi 你") is True
    # Drop just below threshold: "hii 你" = 4 non-space chars, 1 CJK = 0.25 < 0.3 → False
    assert _is_cjk("hii 你") is False
    assert _is_cjk("") is False


def test_cjk_text_routes_to_zh_voice(monkeypatch, no_ffmpeg):
    import speak
    monkeypatch.setattr("speak.DEFAULT_VOICE_ZH", "zh-cn-concierge-1")
    client = _FakeClient()
    speak.synthesize("你好世界,这是一个测试", client=client)
    assert client.voice() == "zh-cn-concierge-1"


def test_cjk_text_without_zh_voice_keeps_the_default(monkeypatch, no_ffmpeg):
    import speak
    monkeypatch.setattr("speak.DEFAULT_VOICE_ZH", None)
    client = _FakeClient()
    speak.synthesize("你好世界,这是一个测试", client=client)
    assert client.voice() == speak.DEFAULT_VOICE


def test_explicit_voice_override_wins_over_cjk_routing(monkeypatch, no_ffmpeg):
    import speak
    monkeypatch.setattr("speak.DEFAULT_VOICE_ZH", "zh-cn-concierge-1")
    client = _FakeClient()
    speak.synthesize("你好世界", voice="sulafat", client=client)
    assert client.voice() == "sulafat"


def test_text_and_model_reach_the_request():
    import speak
    client = _FakeClient()
    speak.synthesize_wav("hello there", model="gemini-3.8-flash-lite-tts", client=client)
    assert client.calls[-1]["contents"] == "hello there"
    assert client.calls[-1]["model"] == "gemini-3.8-flash-lite-tts"


def test_wav_output_passes_through_unchanged():
    import speak
    wav = _wav()
    assert speak.synthesize_wav("hi", client=_FakeClient(data=wav)) == wav


def test_bare_pcm_is_wrapped_as_wav_at_the_reported_rate():
    import speak
    pcm = b"\x01\x00" * 100
    out = speak.synthesize_wav("hi", client=_FakeClient(data=pcm, mime_type="audio/L16;codec=pcm;rate=16000"))
    with wave.open(io.BytesIO(out)) as w:
        assert (w.getframerate(), w.getnchannels(), w.readframes(w.getnframes())) == (16000, 1, pcm)


def test_api_error_raises_runtime_error_with_detail():
    import speak
    with pytest.raises(RuntimeError, match="credits are depleted"):
        speak.synthesize_wav("hi", client=_FakeClient(error=Exception("402 credits are depleted")))


def test_missing_api_key_raises(monkeypatch):
    import speak
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        speak.synthesize_wav("hi")


def test_mp3_is_encoded_with_atempo_when_speed_is_not_one(monkeypatch, no_ffmpeg, tmp_path):
    import speak
    monkeypatch.setattr("speak.TTS_SPEED", 1.25)
    path = speak.synthesize("hello world", client=_FakeClient())
    assert path.endswith(".mp3") and open(path, "rb").read() == b"mp3"
    assert "atempo=1.25" in no_ffmpeg[0]
    # The intermediate WAV is removed; only the mp3 remains.
    assert sorted(os.listdir(tmp_path)) == [os.path.basename(path)]


def test_speed_one_encodes_without_atempo(monkeypatch, no_ffmpeg):
    import speak
    monkeypatch.setattr("speak.TTS_SPEED", 1.0)
    speak.synthesize("hello world", client=_FakeClient())
    assert not any("atempo" in arg for arg in no_ffmpeg[0])


def test_ffmpeg_failure_removes_temp_files(monkeypatch, tmp_path):
    import speak
    monkeypatch.setattr("speak.OUTPUT_DIR", str(tmp_path))

    def failing_run(cmd, **kwargs):
        raise subprocess.CalledProcessError(1, cmd, stderr=b"bad input")

    monkeypatch.setattr("speak.subprocess.run", failing_run)
    with pytest.raises(RuntimeError, match="ffmpeg failed"):
        speak.synthesize("hello world", client=_FakeClient())
    assert os.listdir(tmp_path) == []
