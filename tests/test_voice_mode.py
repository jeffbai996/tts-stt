"""Tests for voice_mode pure logic — config parsing, pairing lookup, presence check."""
import json

import pytest

from voice_mode import VoiceModeConfig, allowlisted_present, resolve_config_path
import voice_mode


def test_resolve_config_explicit_env_wins(monkeypatch, tmp_path):
    agent_cfg = tmp_path / "agent" ; agent_cfg.mkdir()
    (agent_cfg / "voice_mode.json").write_text("{}")
    monkeypatch.setenv("VOICE_MODE_CONFIG", "/explicit/path.json")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(agent_cfg))
    assert resolve_config_path() == "/explicit/path.json"


def test_resolve_config_prefers_agent_dir_when_present(monkeypatch, tmp_path):
    agent_cfg = tmp_path / "agent" ; agent_cfg.mkdir()
    cfg_file = agent_cfg / "voice_mode.json"
    cfg_file.write_text("{}")
    monkeypatch.delenv("VOICE_MODE_CONFIG", raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(agent_cfg))
    assert resolve_config_path() == str(cfg_file)


def test_resolve_config_falls_back_to_repo_default(monkeypatch, tmp_path):
    monkeypatch.delenv("VOICE_MODE_CONFIG", raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))  # no voice_mode.json inside
    assert resolve_config_path() == voice_mode.DEFAULT_CONFIG_PATH
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    assert resolve_config_path() == voice_mode.DEFAULT_CONFIG_PATH


def write_config(tmp_path, data) -> str:
    p = tmp_path / "voice_mode.json"
    p.write_text(json.dumps(data))
    return str(p)


def test_config_loads_pairs_and_allowlist(tmp_path):
    path = write_config(tmp_path, {
        "allow_user_ids": ["111", 222],
        "pairs": {"1000": "2000", "1001": 2001},
    })
    cfg = VoiceModeConfig.load(path)
    assert cfg.allow_user_ids == {111, 222}
    assert cfg.paired_vc(1000) == 2000
    assert cfg.paired_vc(1001) == 2001


def test_config_token_file_optional(tmp_path):
    path = write_config(tmp_path, {"allow_user_ids": [], "pairs": {}})
    assert VoiceModeConfig.load(path).token_file is None
    path = write_config(tmp_path, {"allow_user_ids": [], "pairs": {}, "token_file": "/x/.env"})
    assert VoiceModeConfig.load(path).token_file == "/x/.env"


def test_config_enabled_defaults_true(tmp_path):
    path = write_config(tmp_path, {"allow_user_ids": [], "pairs": {}})
    assert VoiceModeConfig.load(path).enabled is True


def test_config_enabled_false_respected(tmp_path):
    path = write_config(tmp_path, {"allow_user_ids": [], "pairs": {}, "enabled": False})
    assert VoiceModeConfig.load(path).enabled is False


def test_paired_vc_returns_none_for_unmapped_channel(tmp_path):
    path = write_config(tmp_path, {"allow_user_ids": ["111"], "pairs": {"1000": "2000"}})
    cfg = VoiceModeConfig.load(path)
    assert cfg.paired_vc(9999) is None


def test_config_missing_keys_raises(tmp_path):
    path = write_config(tmp_path, {"pairs": {}})
    with pytest.raises(ValueError, match="allow_user_ids"):
        VoiceModeConfig.load(path)
    path = write_config(tmp_path, {"allow_user_ids": []})
    with pytest.raises(ValueError, match="pairs"):
        VoiceModeConfig.load(path)


def test_config_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        VoiceModeConfig.load(str(tmp_path / "nope.json"))


def test_allowlisted_present_true_on_overlap():
    assert allowlisted_present({111, 333}, {111, 222}) is True


def test_allowlisted_present_false_when_no_overlap():
    assert allowlisted_present({333, 444}, {111, 222}) is False


def test_allowlisted_present_false_when_vc_empty():
    assert allowlisted_present(set(), {111, 222}) is False


def test_say_audio_is_synthesized_into_memory():
    calls = []

    def fake_synth(text, voice):
        calls.append((text, voice))
        return b"RIFFwav"

    thread, buf, errors = voice_mode._start_tts_stream("hello", "sulafat", synth=fake_synth)
    thread.join(5)
    assert calls == [("hello", "sulafat")]
    assert buf.getvalue() == b"RIFFwav"
    assert errors == []


def test_failed_synthesis_leaves_an_empty_buffer_and_the_reason():
    def failing_synth(text, voice):
        raise RuntimeError("Gemini TTS error: 402 credits are depleted")

    thread, buf, errors = voice_mode._start_tts_stream("hello", "puck", synth=failing_synth)
    thread.join(5)
    assert buf.tell() == 0
    assert errors == ["Gemini TTS error: 402 credits are depleted"]
