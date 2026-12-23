"""Recordings → timestamped lecture transcripts.

The optional ASR dependency is ``mlx-qwen3-asr`` (Qwen3-ASR, Apache-2.0).
It runs on Apple Silicon through MLX; nothing is sent to a remote service.
Keep this module importable without the optional dependency: the import is
lazy so ``cm status`` / ``cm ask`` continue to work in a minimal install.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import date as date_cls
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from .sources import SourceError, fmt_ms, import_source_file

if TYPE_CHECKING:  # pragma: no cover
    from .config import Config
    from .store import Store


class TranscriptionError(RuntimeError):
    """A user-facing transcription failure (audio decode, missing model, ...)."""


# Audio / video containers that can be decoded locally. Actual availability of
# a codec depends on ffmpeg (or the built-in afconvert fallback on macOS).
AUDIO_EXTENSIONS = {
    ".wav", ".mp3", ".m4a", ".m4b", ".aac", ".flac", ".ogg", ".oga", ".opus",
    ".aiff", ".aif", ".caf", ".mp4", ".mov", ".m4v", ".webm",
}

SOURCE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,80}")


@dataclass(frozen=True)
class TranscriptLine:
    start_ms: int
    text: str


@dataclass
class Transcription:
    text: str
    language: str
    lines: list[TranscriptLine]
    finish_reason: str | None = None
    truncated: bool = False
    duration_sec: float = 0.0


def _clean_meta(value: str) -> str:
    """One-line front matter value; the source parser is line based."""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _source_id_base(stem: str) -> str:
    """Derive a valid ASCII source id from an audio file name."""
    m = re.search(r"(?i)(?:lecture|lec|第)\s*[-_ ]*(\d+)", stem)
    if m:
        return f"lecture-{int(m.group(1))}"
    base = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-_.")
    if not base or not re.match(r"[A-Za-z0-9]", base):
        base = "lecture-" + hashlib.sha1(stem.encode("utf-8")).hexdigest()[:8]
    return base[:72].rstrip("-_.") or ("lecture-" + hashlib.sha1(stem.encode("utf-8")).hexdigest()[:8])


def suggest_source_id(audio_path: str | Path, existing_ids: set[str] | None = None) -> str:
    """Return a valid, as-yet-unused source id derived from the audio name."""
    existing = set(existing_ids or set())
    base = _source_id_base(Path(audio_path).stem)
    if len(base) < 2:
        base = "lecture-" + hashlib.sha1(str(audio_path).encode("utf-8")).hexdigest()[:8]
    sid = base
    n = 2
    while sid in existing:
        sid = f"{base}-{n}"
        n += 1
    return sid


def transcript_markdown(
    *,
    source_id: str,
    title: str,
    course: str,
    date: str,
    lines: list[TranscriptLine],
) -> str:
    """Render the exact Markdown shape consumed by ``cm.sources.parse_source``."""
    if not SOURCE_ID_RE.fullmatch(source_id):
        raise TranscriptionError(
            "source_id 只能使用字母数字 . _ -（首字符必须是字母或数字，长度 2–81）"
        )
    if not lines:
        raise TranscriptionError("没有识别到可用的语音文本")
    title = _clean_meta(title) or "未命名讲次"
    course = _clean_meta(course) or "未分类"
    date = _clean_meta(date)
    # Avoid a line that would accidentally look like front matter.
    if title == "---" or course == "---":
        title = title.replace("---", "—")
        course = course.replace("---", "—")
    parts = [
        "---",
        f"source_id: {source_id}",
        f"course: {course}",
        f"title: {title}",
        f"date: {date}",
        "---",
        "",
        "## 逐字稿",
        "",
    ]
    for line in sorted(lines, key=lambda x: x.start_ms):
        text = _clean_meta(line.text)
        if text:
            parts.append(f"[{fmt_ms(line.start_ms)}] {text}")
    return "\n".join(parts).rstrip() + "\n"


def _ffmpeg_exe() -> str | None:
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _to_wav(source: Path, dest: Path) -> None:
    """Decode any supported container to mono 16 kHz PCM WAV via local tools."""
    errors: list[str] = []
    ffmpeg = _ffmpeg_exe()
    if ffmpeg:
        cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
            "-i", str(source), "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(dest),
        ]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
            if p.returncode == 0 and dest.exists() and dest.stat().st_size > 44:
                return
            errors.append((p.stderr or "ffmpeg failed")[-500:])
        except (OSError, subprocess.TimeoutExpired) as e:
            errors.append(f"ffmpeg: {e}")
    # macOS ships afconvert; it can decode m4a/mp3/wav even without ffmpeg.
    if shutil.which("afconvert"):
        cmd = ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(source), str(dest)]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
            if p.returncode == 0 and dest.exists() and dest.stat().st_size > 44:
                return
            errors.append((p.stderr or "afconvert failed")[-500:])
        except (OSError, subprocess.TimeoutExpired) as e:
            errors.append(f"afconvert: {e}")
    if not errors:
        raise TranscriptionError(
            "没有找到音频解码器。请安装 ffmpeg（推荐）或重建含 imageio-ffmpeg 的环境："
            ".venv/bin/pip install -e '.[asr]'"
        )
    raise TranscriptionError("读不出这个音频文件：" + " | ".join(e.strip() for e in errors)[-700:])


def _lines_from_chunks(chunks: list[dict[str, Any]] | None, fallback_text: str) -> list[TranscriptLine]:
    """Use Qwen3-ASR's low-energy ~30 s chunk boundaries as transcript anchors."""
    lines: list[TranscriptLine] = []
    for c in chunks or []:
        text = _clean_meta(str(c.get("text") or ""))
        if not text:
            continue
        try:
            start_ms = max(0, int(round(float(c.get("start", 0.0)) * 1000)))
        except (TypeError, ValueError):
            start_ms = 0
        lines.append(TranscriptLine(start_ms=start_ms, text=text))
    if not lines and fallback_text.strip():
        lines.append(TranscriptLine(start_ms=0, text=_clean_meta(fallback_text)))
    lines.sort(key=lambda x: x.start_ms)
    return lines


def transcribe_audio(
    audio_path: str | Path,
    *,
    model: str = "Qwen/Qwen3-ASR-1.7B",
    language: str | None = "Chinese",
    on_progress: Callable[[dict], None] | None = None,
) -> Transcription:
    """Run local Qwen3-ASR on an audio/video file and return timestamped text."""
    path = Path(audio_path).expanduser().resolve()
    if not path.is_file():
        raise TranscriptionError(f"找不到录音文件：{path}")
    if path.suffix.lower() not in AUDIO_EXTENSIONS:
        raise TranscriptionError(f"不支持的录音格式：{path.suffix or '无扩展名'}")
    try:
        import mlx_qwen3_asr  # type: ignore  # noqa: F401
    except ImportError as e:  # pragma: no cover - exercised only without extras
        raise TranscriptionError(
            "还没有安装录音转写依赖。请运行：.venv/bin/pip install -e '.[asr]'"
        ) from e

    with tempfile.TemporaryDirectory(prefix="cm-asr-") as tmpdir:
        wav = Path(tmpdir) / "audio.wav"
        _to_wav(path, wav)
        try:
            res = mlx_qwen3_asr.transcribe(
                str(wav),
                model=model,
                language=(language or None),
                return_chunks=True,
                on_progress=on_progress,
            )
        except Exception as e:  # noqa: BLE001 - surface a short, actionable message
            raise TranscriptionError(f"Qwen3-ASR 转写失败：{type(e).__name__}: {e}") from e

    chunks = getattr(res, "chunks", None)
    lines = _lines_from_chunks(chunks, str(getattr(res, "text", "") or ""))
    if not lines:
        raise TranscriptionError("转写结束，但没有识别到任何语音；请确认录音不是静音。")
    duration = 0.0
    for c in chunks or []:
        try:
            duration = max(duration, float(c.get("end", 0.0)))
        except (TypeError, ValueError):
            pass
    if duration <= 0:
        duration = lines[-1].start_ms / 1000
    return Transcription(
        text=str(getattr(res, "text", "") or ""),
        language=str(getattr(res, "language", "") or ""),
        lines=lines,
        finish_reason=getattr(res, "finish_reason", None),
        truncated=bool(getattr(res, "truncated", False)),
        duration_sec=duration,
    )


def resolve_asr_model(cfg: "Config", model: str | None = None) -> str:
    """Turn a config path into an absolute path; keep Hub ids as-is."""
    raw = (model or getattr(cfg, "asr_model", "") or "Qwen/Qwen3-ASR-1.7B").strip()
    p = Path(raw).expanduser()
    if not p.is_absolute():
        candidate = (cfg.root / p).resolve()
        if candidate.exists():
            return str(candidate)
    elif p.exists():
        return str(p)
    return raw


def transcribe_to_source(
    store: "Store",
    cfg: "Config",
    audio_path: str | Path,
    *,
    title: str | None = None,
    course: str | None = None,
    date_str: str | None = None,
    source_id: str | None = None,
    model: str | None = None,
    language: str | None = None,
    on_progress: Callable[[dict], None] | None = None,
) -> dict:
    """Transcribe → write inbox/<id>.md → import as a pending source.

    Returns a JSON-friendly dict: source_id, title, course, date, language,
    duration_sec, model, transcript_path, line_count, truncated.
    """
    p = Path(audio_path).expanduser().resolve()
    if not p.is_file():
        raise TranscriptionError(f"找不到录音文件：{p}")
    if getattr(cfg, "asr_provider", "qwen3-asr") != "qwen3-asr":
        raise TranscriptionError(f"不支持的 asr.provider：{getattr(cfg, 'asr_provider', '')!r}（目前支持 qwen3-asr）")
    existing_ids = {str(r["id"]) for r in store.query("SELECT id FROM sources")}
    inbox_ids = {x.stem for x in cfg.inbox.glob("*.md")} if cfg.inbox.exists() else set()
    if source_id:
        if not SOURCE_ID_RE.fullmatch(source_id):
            raise TranscriptionError("source_id 只能使用字母数字 . _ -（首字符必须是字母或数字，长度 2–81）")
        if source_id in existing_ids or source_id in inbox_ids:
            raise TranscriptionError(f"source_id 已存在：{source_id}；请换一个 --id 或删除旧文件")
        sid = source_id
    else:
        sid = suggest_source_id(p, existing_ids | inbox_ids)

    chosen_model = resolve_asr_model(cfg, model)
    lang = cfg.asr_language if language is None else language
    if (lang or "").strip().lower() in ("", "auto", "none"):
        lang = None
    tr = transcribe_audio(p, model=chosen_model, language=lang, on_progress=on_progress)
    title = _clean_meta(title or p.stem) or p.stem
    course = _clean_meta(course or "未分类") or "未分类"
    date_str = _clean_meta(date_str or date_cls.today().isoformat())
    md = transcript_markdown(source_id=sid, title=title, course=course, date=date_str, lines=tr.lines)

    cfg.inbox.mkdir(parents=True, exist_ok=True)
    dest = cfg.inbox / f"{sid}.md"
    if dest.exists():
        # The unique id should make this rare; still never overwrite a transcript.
        raise TranscriptionError(f"inbox 里已经有同名文件：{dest}")
    dest.write_text(md, encoding="utf-8")

    # Keep a private copy of the recording so the app can play it back and
    # anchor 随心记 notes to its timeline. It is local data (git-ignored).
    audio_rel: str | None = None
    try:
        cfg.recordings_dir.mkdir(parents=True, exist_ok=True)
        audio_dest = cfg.recordings_dir / f"{sid}{p.suffix.lower()}"
        if p.resolve() != audio_dest.resolve():
            shutil.copyfile(p, audio_dest)
        audio_rel = cfg.rel(audio_dest)
    except OSError:
        audio_rel = None
    try:
        imported_id, status = import_source_file(store, cfg, dest)
    except (SourceError, OSError):
        # Avoid leaving a half-imported markdown file in the inbox on failure.
        dest.unlink(missing_ok=True)
        raise
    try:
        from .vault import write_views

        write_views(cfg, store)
    except Exception:  # noqa: BLE001 - DB insert already succeeded
        pass
    return {
        "source_id": imported_id,
        "status": status,
        "title": title,
        "course": course,
        "date": date_str,
        "language": tr.language,
        "duration_sec": tr.duration_sec,
        "model": chosen_model,
        "transcript_path": cfg.rel(dest),
        "audio_path": audio_rel,
        "line_count": len(tr.lines),
        "truncated": tr.truncated,
    }
