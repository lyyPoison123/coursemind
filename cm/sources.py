from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .config import Config
    from .store import Store


TS_RE = re.compile(r"^\s*(?:[-*]\s*)?\[(\d{1,2}):(\d{2})(?::(\d{2}))?\]\s*(.*)$")


class SourceError(ValueError):
    pass


@dataclass
class ParsedSource:
    source_id: str
    course: str
    title: str
    date: str
    digest: str
    segments: list[dict] = field(default_factory=list)


def parse_timestamp(text: str) -> int | None:
    """Parse HH:MM:SS, MM:SS or a raw number of seconds. Return milliseconds."""
    s = str(text).strip().strip("[]")
    if not s:
        return None
    if s.isdigit():
        return int(s) * 1000
    parts = s.split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        m, sec = nums
        return (m * 60 + sec) * 1000
    if len(nums) == 3:
        h, m, sec = nums
        return (h * 3600 + m * 60 + sec) * 1000
    return None


def fmt_ms(ms: int | float | None) -> str:
    if ms is None:
        return "??:??:??"
    ms = max(0, int(ms))
    s = ms // 1000
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.startswith("---"):
        raise SourceError("讲次文件必须以 YAML 风格 front matter 开始（---）")
    lines = text.split("\n")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise SourceError("front matter 没有结束的 ---")
    meta: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise SourceError(f"无法解析 front matter 行: {line!r}")
        k, v = line.split(":", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        meta[k.strip()] = v
    return meta, "\n".join(lines[end + 1 :]).lstrip("\n")


def parse_source(text: str, fallback_id: str | None = None) -> ParsedSource:
    meta, body = _parse_frontmatter(text)
    sid = meta.get("source_id") or meta.get("id") or fallback_id
    if not sid:
        raise SourceError("front matter 缺少 source_id")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,80}", sid):
        raise SourceError(f"source_id 只能使用字母数字 . _ -：{sid!r}")
    title = meta.get("title") or "未命名讲次"
    course = meta.get("course") or "未分类"
    date = meta.get("date") or ""

    digest_lines: list[str] = []
    segments: list[dict] = []
    section = None
    saw_transcript_heading = False

    def push_segment(start_ms: int, text_: str) -> None:
        segments.append({"start_ms": start_ms, "text": text_.strip()})

    for raw in body.split("\n"):
        line = raw.rstrip()
        stripped = line.strip()
        if stripped.startswith("## "):
            head = stripped[3:].strip().lower()
            if "逐字稿" in head or "transcript" in head:
                section = "transcript"
                saw_transcript_heading = True
            elif "摘要" in head or "总结" in head or "digest" in head or "summary" in head:
                section = "digest"
            else:
                section = "other"
            continue

        if section == "digest":
            digest_lines.append(line)
            continue

        if section == "transcript" or (not saw_transcript_heading and section is None):
            m = TS_RE.match(line)
            if m:
                a, b, c, rest = m.groups()
                if c is None:
                    start = (int(a) * 60 + int(b)) * 1000
                else:
                    start = (int(a) * 3600 + int(b) * 60 + int(c)) * 1000
                push_segment(start, rest)
            elif stripped and segments:
                # continuation line of the previous segment
                segments[-1]["text"] = (segments[-1]["text"] + " " + stripped).strip()
            continue

    if not segments:
        raise SourceError("没有找到带 [HH:MM:SS] 时间戳的逐字稿内容")

    # Normalise order + end times. End = next segment's start; for the last one
    # use a rough speech-rate estimate (only for display/evidence spans).
    segments.sort(key=lambda s: s["start_ms"])
    for i, seg in enumerate(segments):
        seg["seq"] = i + 1
        if i + 1 < len(segments):
            seg["end_ms"] = max(seg["start_ms"] + 500, segments[i + 1]["start_ms"])
        else:
            seg["end_ms"] = seg["start_ms"] + max(3000, min(120000, len(seg["text"]) * 220))

    return ParsedSource(
        source_id=sid,
        course=course,
        title=title,
        date=date,
        digest="\n".join(digest_lines).strip(),
        segments=segments,
    )


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def import_source_file(store: "Store", cfg: "Config", path: str | Path) -> tuple[str, str]:
    """Parse + ingest one source markdown. Returns (source_id, 'new'|'exists')."""
    path = Path(path).expanduser()
    text = path.read_text(encoding="utf-8")
    sha = text_sha256(text)
    existing = store.find_source_by_sha(sha)
    if existing is not None:
        return existing["id"], "exists"

    parsed = parse_source(text, fallback_id="lecture-" + sha[:8])
    old = store.get_source(parsed.source_id)
    if old is not None:
        raise SourceError(
            f"source_id {parsed.source_id!r} 已存在但内容不同；请换一个 source_id，不要覆盖证据。"
        )

    # Keep a private copy in sources/ so the knowledge base is self-contained.
    dest = cfg.sources_dir / f"{parsed.source_id}.md"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    rel = cfg.rel(dest)
    store.insert_source(parsed, sha, rel)
    return parsed.source_id, "new"
