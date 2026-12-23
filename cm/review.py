from __future__ import annotations

import difflib
from typing import Iterable

from .ops import Preview
from .sources import fmt_ms


def _quote(e: dict) -> str:
    q = e.get("quote", "")
    if len(q) > 140:
        q = q[:137] + "…"
    if e.get("attachment_id"):
        label = f"{e['attachment_id']} {e.get('locator') or ''}".strip()
    else:
        label = f"{e.get('source_id', '?')} {fmt_ms(e.get('start_ms'))}"
    return f"[{label}] “{q}”"


def _body_lines(text: str, prefix: str = "  + ") -> list[str]:
    return [prefix + line for line in (text or "").splitlines()] or [prefix]


def _diff(old: str, new: str, id_: str, va: int, vb: int) -> list[str]:
    d = difflib.unified_diff(
        (old or "").splitlines(),
        (new or "").splitlines(),
        fromfile=f"{id_} v{va}",
        tofile=f"{id_} v{vb}",
        lineterm="",
        n=2,
    )
    out = ["  " + line for line in d]
    return out or ["  （正文没有变化）"]


def render_review(p: Preview) -> str:
    lines: list[str] = []
    lines.append("")
    if p.summary:
        lines.append("LLM 说明：" + p.summary)
    if not p.changes:
        lines.append("（没有提出任何改动）")
        return "\n".join(lines)
    for i, c in enumerate(p.changes, 1):
        k = c.get("kind")
        lines.append("")
        if k == "create":
            lines.append(f"[{i}] 新建卡片  {c['title']}  (id={c['id']}, v1)")
            lines.extend(_body_lines(c.get("body", "")))
            for e in c.get("evidence", []):
                lines.append("     证据 " + _quote(e))
            if c.get("reason"):
                lines.append("     理由：" + c["reason"])
        elif k == "update":
            lines.append(
                f"[{i}] 改写卡片  {c['title']}  (id={c['id']})  v{c['old_version']} → v{c['new_version']}"
            )
            lines.extend(_diff(c["old_body"], c["new_body"], c["id"], c["old_version"], c["new_version"]))
            for e in c.get("evidence", []):
                lines.append("     证据 " + _quote(e))
            if c.get("reason"):
                lines.append("     理由：" + c["reason"])
        elif k == "merge":
            moved = "、".join(f"{m['title']} ({m['id']})" for m in c.get("from", []))
            lines.append(
                f"[{i}] 合并卡片  {moved}  →  {c['into_title']} ({c['into']})  "
                f"v{c['old_version']} → v{c['new_version']}"
            )
            lines.extend(_diff(c["old_body"], c["new_body"], c["into"], c["old_version"], c["new_version"]))
            for e in c.get("evidence", []):
                lines.append("     证据 " + _quote(e))
            if c.get("reason"):
                lines.append("     理由：" + c["reason"])
        elif k == "link":
            dup = "（已存在，跳过）" if c.get("duplicate") else ""
            lines.append(
                f"[{i}] 加链接  {c['from_title']} ({c['from']})  →  {c['to_title']} ({c['to']})"
                f"  [{c.get('relation') or '相关'}] {dup}"
            )
            if c.get("reason"):
                lines.append("     理由：" + c["reason"])
        elif k == "conflict":
            lines.append(f"[{i}] 标冲突  {c['note_title']} ({c['note']})")
            lines.append("     A：" + c.get("claim_a", ""))
            lines.append("     B：" + c.get("claim_b", ""))
            for e in c.get("evidence", []):
                lines.append("     证据 " + _quote(e))
            if c.get("reason"):
                lines.append("     理由：" + c["reason"])
        elif k == "question":
            lines.append(f"[{i}] 新问题  {c.get('text', '')}")
        else:
            lines.append(f"[{i}] {k}")
    lines.append("")
    lines.append(_counts(p.changes))
    return "\n".join(lines)


def _counts(changes: Iterable[dict]) -> str:
    order = [("create", "新建"), ("update", "改写"), ("merge", "合并"), ("link", "链接"), ("conflict", "冲突"), ("question", "问题")]
    counts: dict[str, int] = {}
    for c in changes:
        counts[c.get("kind", "?")] = counts.get(c.get("kind", "?"), 0) + 1
    return "合计：" + "，".join(f"{label} {counts.get(k, 0)}" for k, label in order if counts.get(k))
