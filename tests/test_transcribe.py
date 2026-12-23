from __future__ import annotations

from pathlib import Path

import pytest

import cm.transcribe as transcribe_mod
from cm.sources import parse_source
from cm.transcribe import (
    Transcription,
    TranscriptionError,
    TranscriptLine,
    suggest_source_id,
    transcribe_to_source,
    transcript_markdown,
)


def test_transcript_markdown_is_valid_lecture_input():
    md = transcript_markdown(
        source_id="lecture-16",
        title="第16讲 定积分的应用",
        course="高等数学",
        date="2026-12-23",
        lines=[
            TranscriptLine(start_ms=65000, text="第二段。"),
            TranscriptLine(start_ms=0, text="第一段。"),
        ],
    )
    parsed = parse_source(md)
    assert parsed.source_id == "lecture-16"
    assert parsed.title == "第16讲 定积分的应用"
    assert [s["start_ms"] for s in parsed.segments] == [0, 65000]
    assert parsed.segments[0]["text"] == "第一段。"


def test_suggest_source_id_handles_chinese_and_collisions():
    assert suggest_source_id("/tmp/第16讲 定积分.m4a") == "lecture-16"
    assert suggest_source_id("/tmp/lecture-13.m4a", {"lecture-13"}) == "lecture-13-2"
    assert suggest_source_id("/tmp/lecture-13.m4a", {"lecture-13", "lecture-13-2"}) == "lecture-13-3"
    weird = suggest_source_id("/tmp/录音.m4a")
    assert weird and weird.startswith("lecture-")


def test_transcribe_to_source_creates_pending_source(monkeypatch, store, cfg, tmp_path: Path):
    audio = tmp_path / "lecture-16 定积分.m4a"
    audio.write_bytes(b"fake audio")

    def fake_transcribe(path, *, model, language="Chinese", on_progress=None):
        assert Path(path) == audio.resolve()
        assert language == "Chinese"
        return Transcription(
            text="大家好。今天我们讲定积分。",
            language="Chinese",
            lines=[TranscriptLine(0, "大家好。"), TranscriptLine(15000, "今天我们讲定积分。")],
            duration_sec=24.0,
        )

    monkeypatch.setattr(transcribe_mod, "transcribe_audio", fake_transcribe)
    out = transcribe_to_source(store, cfg, audio, title="第16讲 定积分", course="高等数学", date_str="2026-12-23")
    assert out["source_id"] == "lecture-16"
    assert out["status"] == "new"
    assert out["line_count"] == 2
    assert out["duration_sec"] == 24.0
    src = store.get_source("lecture-16")
    assert src["status"] == "pending"
    assert out["audio_path"] == "recordings/lecture-16.m4a"
    assert (cfg.recordings_dir / "lecture-16.m4a").exists()
    assert "今天我们讲定积分" in (cfg.inbox / "lecture-16.md").read_text(encoding="utf-8")

    with pytest.raises(TranscriptionError):
        transcribe_to_source(store, cfg, audio, source_id="lecture-16")
