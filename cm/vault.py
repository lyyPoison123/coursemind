from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from .config import Config
from .sources import fmt_ms
from .store import Store, now_iso


def _safe_quote(q: str) -> str:
    return q.replace("\n", " ").strip()


def render_note(store: Store, note: dict) -> str:
    out, inc = store.edges_for(note["id"])
    evs = store.evidence_for(note["id"])
    conflicts = store.conflicts_for(note["id"])
    qs = [q for q in store.questions_for(note["id"]) if q["status"] == "open"]

    parts: list[str] = []
    parts.append("---")
    parts.append(f"id: {note['id']}")
    parts.append(f"title: {note['title']}")
    parts.append(f"kind: {note['kind']}")
    parts.append(f"course: {note['course']}")
    parts.append(f"version: {note['version']}")
    parts.append(f"summary: {note['summary']}")
    parts.append(f"updated_at: {note['updated_at']}")
    parts.append("---")
    parts.append("")
    parts.append(f"# {note['title']}")
    parts.append("")
    parts.append(note["body"].strip())
    parts.append("")

    if evs:
        parts.append("## 证据")
        for e in evs:
            if e.get("attachment_id"):
                parts.append(f"- [{e['attachment_id']} {e['locator']}] “{_safe_quote(e['quote'])}”")
            else:
                parts.append(f"- [{e['source_id']} {fmt_ms(e['start_ms'])}] “{_safe_quote(e['quote'])}”")
        parts.append("")

    atts = store.attachments_for("note", note["id"])
    if atts:
        parts.append("## 附件")
        for a in atts:
            link = "../" + quote(a["path"])
            label = f"{a['filename']}（{a['file_type']}，{a['page_count'] or '?'} 页）"
            if a.get("status") != "ready":
                label += "（未提取到文字）"
            parts.append(f"- [{label}]({link})")
        parts.append("")

    if out or inc:
        parts.append("## 相关")
        for e in out:
            other = store.get_note(e["to_id"]) or {}
            parts.append(f"- → [[{e['to_id']}|{other.get('title', e['to_id'])}]] · {e['relation']}")
        for e in inc:
            other = store.get_note(e["from_id"]) or {}
            parts.append(f"- ← [[{e['from_id']}|{other.get('title', e['from_id'])}]] · {e['relation']}")
        parts.append("")

    if conflicts:
        parts.append("## 冲突待确认")
        for c in conflicts:
            parts.append(f"- ⚠️ A：{c['claim_a']}  ↔  B：{c['claim_b']}（{c['status']}）")
        parts.append("")

    if qs:
        parts.append("## 仍待解决")
        for q in qs:
            parts.append(f"- Q{q['id']}：{q['text']}")
        parts.append("")

    return "\n".join(parts).rstrip() + "\n"


def render_map(store: Store) -> str:
    notes = store.list_notes()
    lines = [
        "# 知识地图",
        f"> 自动生成视图 · {now_iso()} · {len(notes)} 张卡片",
        "",
    ]
    if not notes:
        lines.append("（还没有卡片）")
    courses: dict[str, list[dict]] = {}
    for n in notes:
        courses.setdefault(n["course"] or "未分类", []).append(n)
    for course, ns in courses.items():
        lines.append(f"## {course}")
        kinds: dict[str, list[dict]] = {}
        for n in ns:
            kinds.setdefault(n["kind"], []).append(n)
        for kind, knotes in kinds.items():
            lines.append(f"### {kind}")
            for n in knotes:
                lines.append(
                    f"- [[{n['id']}|{n['title']}]] (v{n['version']}) — {n['summary']}"
                )
                out, _ = store.edges_for(n["id"])
                for e in out[:4]:
                    other = store.get_note(e["to_id"]) or {}
                    lines.append(f"    - → [[{e['to_id']}|{other.get('title', e['to_id'])}]] · {e['relation']}")
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_questions(store: Store) -> str:
    qs = store.query("SELECT * FROM questions WHERE status = 'open' ORDER BY id")
    confs = store.query("SELECT * FROM conflicts WHERE status = 'open' ORDER BY id")
    lines = ["# 未答问题", ""]
    if not qs and not confs:
        lines.append("（目前没有问题）")
    for q in qs:
        note = store.get_note(q["note_id"]) if q.get("note_id") else None
        suffix = f" · 关联 [[{note['id']}|{note['title']}]]" if note else ""
        lines.append(f"- Q{q['id']}：{q['text']}{suffix}")
    if confs:
        lines += ["", "## 冲突待确认", ""]
        for c in confs:
            note = store.get_note(c["note_id"])
            label = f"[[{note['id']}|{note['title']}]]" if note else c["note_id"]
            lines.append(f"- C{c['id']}：{label} — A：{c['claim_a']} ↔ B：{c['claim_b']}")
    return "\n".join(lines).rstrip() + "\n"


def _ops_line(payload: str) -> list[str]:
    try:
        ops = json.loads(payload).get("ops", [])
    except Exception:
        return []
    out: list[str] = []
    for o in ops:
        t = o.get("op")
        if t == "create_note":
            out.append(f"  - create_note [{o.get('id')}] {o.get('title')}")
        elif t == "update_note":
            out.append(f"  - update_note [{o.get('id')}] (base v{o.get('base_version')})")
        elif t == "merge_notes":
            out.append(f"  - merge_notes {o.get('from')} → [{o.get('into')}]")
        elif t == "link":
            out.append(f"  - link [{o.get('from')}] → [{o.get('to')}] ({o.get('relation')})")
        elif t == "flag_conflict":
            out.append(f"  - flag_conflict [{o.get('note')}]")
        elif t == "add_question":
            out.append(f"  - add_question: {str(o.get('text', ''))[:80]}")
    return out


def render_changelog(store: Store) -> str:
    rows = store.query("SELECT * FROM patches ORDER BY id DESC LIMIT 100")
    lines = ["# 更改记录（最近 100 条 patch）", ""]
    if not rows:
        lines.append("（还没有改动）")
    for r in rows:
        lines.append(
            f"## #{r['id']} · {r['applied_at'] or r['created_at']} · {r['status']} · source={r['source_id'] or '-'}"
        )
        if r["summary"]:
            lines.append(r["summary"])
        lines += _ops_line(r["payload_json"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def write_views(cfg: Config, store: Store) -> None:
    cfg.notes_dir.mkdir(parents=True, exist_ok=True)
    active = store.list_notes()
    active_ids = {n["id"] for n in active}
    for n in active:
        (cfg.notes_dir / f"{n['id']}.md").write_text(render_note(store, n), encoding="utf-8")
    for f in cfg.notes_dir.glob("*.md"):
        if f.stem not in active_ids:
            f.unlink()
    (cfg.root / "map.md").write_text(render_map(store), encoding="utf-8")
    (cfg.root / "questions.md").write_text(render_questions(store), encoding="utf-8")
    (cfg.root / "changelog.md").write_text(render_changelog(store), encoding="utf-8")
