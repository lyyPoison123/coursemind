from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from .store import Store, now_iso


MAX_OPS = 8
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


class PatchError(ValueError):
    """A proposed knowledge patch is invalid; the message goes back to the LLM."""


@dataclass
class Preview:
    summary: str
    ops: list[dict]
    changes: list[dict] = field(default_factory=list)


def _need(cond: bool, message: str) -> None:
    if not cond:
        raise PatchError(message)


def _s(op: dict, key: str, *, allow_empty: bool = False) -> str:
    v = op.get(key)
    if v is None and allow_empty:
        return ""
    _need(isinstance(v, str), f"字段 {key!r} 必须是字符串")
    v = v.strip()
    if not allow_empty:
        _need(bool(v), f"字段 {key!r} 不能为空")
    return v


def _body_of(op: dict, key: str = "new_body") -> str:
    v = op.get(key)
    if v is None and key == "new_body":
        v = op.get("body")
    _need(isinstance(v, str) and v.strip() != "", f"字段 {key!r} 必须是非空 markdown 字符串")
    return v.strip()


def _clip(s: str, n: int = 160) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def _auto_summary(body: str) -> str:
    for line in body.splitlines():
        t = line.strip().lstrip("#-* ").strip()
        if t:
            return _clip(t, 120)
    return ""


def _strip_title_heading(body: str, title: str) -> str:
    lines = body.strip().splitlines()
    if lines and lines[0].strip() == f"# {title.strip()}":
        lines = lines[1:]
        while lines and not lines[0].strip():
            lines = lines[1:]
    return "\n".join(lines).strip()


def _active_note(store: Store, note_id: str, *, what: str = "note") -> dict:
    _need(isinstance(note_id, str) and bool(note_id.strip()), f"{what} 的 id 不能为空")
    rid = store.resolve_id(note_id.strip())
    row = store.one("SELECT * FROM notes WHERE id = ?", (rid,))
    _need(row is not None, f"找不到 {what}: {note_id!r}")
    _need(row["status"] == "active", f"{what} {note_id!r} 当前状态是 {row['status']}，不能修改")
    return row


def _prepare_evidence(store: Store, raw: Any, default_source_id: str | None) -> list[dict]:
    """Validate quote evidence against an immutable source transcript or an attachment."""
    if raw is None:
        return []
    if isinstance(raw, dict):
        raw = [raw]
    _need(isinstance(raw, list), "evidence 必须是数组，每项是 {source_id, quote} 或 {attachment_id, quote}")
    out: list[dict] = []
    for i, e in enumerate(raw):
        _need(isinstance(e, dict), f"evidence[{i}] 必须是对象")
        quote = e.get("quote")
        _need(isinstance(quote, str) and quote.strip(), f"evidence[{i}] 缺少 quote")
        _need(len(quote.strip()) >= 3, f"evidence[{i}].quote 太短")
        _need("…" not in quote and "..." not in quote, f"evidence[{i}].quote 不能用省略号，请直接复制原文")
        aid = e.get("attachment_id")
        sid = e.get("source_id")
        _need(not (aid and sid), f"evidence[{i}] 的 source_id 和 attachment_id 只能给一个")
        if aid:
            _need(isinstance(aid, str) and bool(aid.strip()), f"evidence[{i}].attachment_id 无效")
            att = store.get_attachment(aid)
            _need(att is not None, f"evidence[{i}] 引用了不存在的 attachment_id: {aid!r}")
            span = store.locate_quote_in_attachment(aid, quote)
            _need(
                span is not None,
                f"evidence[{i}].quote 在附件 {aid} 里找不到。请从课件原文里原样复制一段（不要改写、不要加省略号）。",
            )
            assert span is not None
            out.append(span)
        else:
            sid = sid or default_source_id
            _need(isinstance(sid, str) and bool(sid), f"evidence[{i}] 缺少 source_id（或 attachment_id）")
            _need(store.get_source(sid) is not None, f"evidence[{i}] 引用了不存在的 source_id: {sid!r}")
            span = store.locate_quote(sid, quote)
            if span is None:
                # Common slip: the model copies a slide quote but keeps source_id.
                # If that exact sentence exists in an attachment owned by this source,
                # route it to the attachment evidence instead of rejecting a valid quote.
                for att in store.attachments_for("source", sid):
                    sp = store.locate_quote_in_attachment(att["id"], quote)
                    if sp is not None:
                        span = sp
                        break
            if span is None:
                atts = store.attachments_for("source", sid)
                hint = (
                    " 若这句话来自课件，请改用 attachment_id："
                    + "、".join(a["id"] for a in atts)
                    + "。"
                    if atts
                    else ""
                )
                raise PatchError(
                    f"evidence[{i}].quote 在 {sid} 的逐字稿里找不到。请把逐字稿中的一段原话原样复制过来（不要改写、不要加省略号）。" + hint
                )
            out.append(span)
    return out


def _insert_evidence(store: Store, note_id: str, evs: list[dict], patch_id: int | None) -> list[dict]:
    inserted: list[dict] = []
    now = now_iso()
    for e in evs:
        cur = store.conn.execute(
            """INSERT OR IGNORE INTO evidence
               (note_id, source_id, start_ms, end_ms, attachment_id, locator, quote, patch_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                note_id,
                e.get("source_id"),
                e.get("start_ms"),
                e.get("end_ms"),
                e.get("attachment_id"),
                e.get("locator"),
                e["quote"],
                patch_id,
                now,
            ),
        )
        if cur.rowcount:
            inserted.append({**e, "note_id": note_id})
    return inserted


def _evidence_change(evs: list[dict], inserted: list[dict]) -> list[dict]:
    """Show what the model proposed (for review) even if it already existed."""
    keys = ("source_id", "start_ms", "end_ms", "attachment_id", "locator", "quote")
    return [{k: e[k] for k in keys if e.get(k) is not None} for e in evs]


# --------------------------- individual ops ---------------------------

def _apply_create(store: Store, op: dict, source_id: str | None, patch_id: int | None) -> dict:
    nid = _s(op, "id")
    _need(bool(SLUG_RE.fullmatch(nid)), "create_note.id 必须是小写 ascii slug（字母数字 _ -，2–64 位）")
    _need(store.one("SELECT 1 x FROM notes WHERE id = ?", (nid,)) is None, f"id {nid!r} 已存在；请用 update_note 修改它")
    _need(store.one("SELECT 1 x FROM aliases WHERE old_id = ?", (nid,)) is None, f"id {nid!r} 是已合并笔记的别名")
    title = _s(op, "title")
    body = _strip_title_heading(_body_of(op, "body" if "body" in op else "new_body"), title)
    _need(bool(body), "create_note.body 不能为空")
    kind = _s(op, "kind", allow_empty=True).lower() or "concept"
    summary = _s(op, "summary", allow_empty=True) or _auto_summary(body)
    course = _s(op, "course", allow_empty=True) or (
        (store.get_source(source_id) or {}).get("course", "") if source_id else ""
    )
    raw_ev = op.get("evidence")
    evs = _prepare_evidence(store, raw_ev, source_id)
    _need(bool(evs), "create_note 必须提供至少一条 evidence（逐字稿原话）")
    now = now_iso()
    store.conn.execute(
        """INSERT INTO notes (id, course, title, kind, summary, body, version, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, 1, 'active', ?, ?)""",
        (nid, course, title, kind, summary, body, now, now),
    )
    inserted = _insert_evidence(store, nid, evs, patch_id)
    store.fts_upsert(nid)
    return {
        "kind": "create",
        "id": nid,
        "title": title,
        "summary": summary,
        "body": body,
        "evidence": _evidence_change(evs, inserted),
        "reason": _s(op, "reason", allow_empty=True),
    }


def _apply_update(store: Store, op: dict, source_id: str | None, patch_id: int | None) -> dict:
    old = _active_note(store, op.get("id"))
    nid = old["id"]
    base_version = op.get("base_version")
    _need(base_version is not None, "update_note 必须带 base_version（read_note 返回的 version）")
    try:
        base_version = int(base_version)
    except (TypeError, ValueError):
        raise PatchError("base_version 必须是整数")
    _need(
        base_version == old["version"],
        f"版本不一致：{nid} 当前是 v{old['version']}，你给的 base_version 是 v{base_version}。"
        "请重新 read_note 后再更新。",
    )
    title = _s(op, "title", allow_empty=True) or old["title"]
    body = _strip_title_heading(_body_of(op, "new_body"), title)
    _need(bool(body), "update_note.new_body 不能为空")
    summary = _s(op, "summary", allow_empty=True) or old["summary"] or _auto_summary(body)
    kind = _s(op, "kind", allow_empty=True).lower() or old["kind"]
    evs = _prepare_evidence(store, op.get("evidence"), source_id)
    _need(bool(evs), "update_note 必须提供至少一条新的 evidence 来支持这次修改")
    now = now_iso()
    store.conn.execute(
        """UPDATE notes SET title=?, kind=?, summary=?, body=?, version=?, updated_at=?
           WHERE id = ?""",
        (title, kind, summary, body, old["version"] + 1, now, nid),
    )
    inserted = _insert_evidence(store, nid, evs, patch_id)
    store.fts_upsert(nid)
    return {
        "kind": "update",
        "id": nid,
        "title": title,
        "old_version": old["version"],
        "new_version": old["version"] + 1,
        "old_body": old["body"],
        "new_body": body,
        "evidence": _evidence_change(evs, inserted),
        "reason": _s(op, "reason", allow_empty=True),
    }


def _apply_link(store: Store, op: dict, source_id: str | None, patch_id: int | None) -> dict:
    a = _active_note(store, op.get("from") or op.get("from_id"), what="link.from")
    b = _active_note(store, op.get("to") or op.get("to_id"), what="link.to")
    _need(a["id"] != b["id"], "link 的 from 和 to 不能是同一张卡")
    relation = _s(op, "relation", allow_empty=True) or "相关"
    reason = _s(op, "reason", allow_empty=True)
    cur = store.conn.execute(
        """INSERT OR IGNORE INTO edges (from_id, to_id, relation, reason, patch_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (a["id"], b["id"], relation, reason, patch_id, now_iso()),
    )
    return {
        "kind": "link",
        "from": a["id"],
        "to": b["id"],
        "from_title": a["title"],
        "to_title": b["title"],
        "relation": relation,
        "reason": reason,
        "duplicate": cur.rowcount == 0,
    }


def _apply_conflict(store: Store, op: dict, source_id: str | None, patch_id: int | None) -> dict:
    n = _active_note(store, op.get("note") or op.get("note_id"))
    claim_a = _s(op, "claim_a")
    claim_b = _s(op, "claim_b")
    evs = _prepare_evidence(store, op.get("evidence"), source_id)
    _need(len(evs) >= 2, "flag_conflict 至少需要两条 evidence（两方说法各一条）")
    reason = _s(op, "reason", allow_empty=True)
    store.conn.execute(
        """INSERT INTO conflicts (note_id, claim_a, claim_b, reason, status, patch_id, created_at)
           VALUES (?, ?, ?, ?, 'open', ?, ?)""",
        (n["id"], claim_a, claim_b, reason, patch_id, now_iso()),
    )
    _insert_evidence(store, n["id"], evs, patch_id)
    return {
        "kind": "conflict",
        "note": n["id"],
        "note_title": n["title"],
        "claim_a": claim_a,
        "claim_b": claim_b,
        "reason": reason,
        "evidence": _evidence_change(evs, []),
    }


def _apply_question(store: Store, op: dict, source_id: str | None, patch_id: int | None) -> dict:
    text = _s(op, "text")
    nid = None
    if op.get("note_id") or op.get("note"):
        n = store.get_note(op.get("note_id") or op.get("note"))
        _need(n is not None, f"add_question 引用了不存在的 note: {op.get('note_id') or op.get('note')!r}")
        nid = n["id"]
    sid = op.get("source_id") or source_id
    cur = store.conn.execute(
        """INSERT OR IGNORE INTO questions (text, note_id, source_id, origin, status, created_at)
           VALUES (?, ?, ?, 'curator', 'open', ?)""",
        (text.strip(), nid, sid, now_iso()),
    )
    return {"kind": "question", "text": text.strip(), "note_id": nid, "duplicate": cur.rowcount == 0}


def _apply_merge(store: Store, op: dict, source_id: str | None, patch_id: int | None) -> dict:
    target = _active_note(store, op.get("into"), what="merge_notes.into")
    into_id = target["id"]
    froms = op.get("from")
    if isinstance(froms, str):
        froms = [froms]
    _need(isinstance(froms, list) and froms, "merge_notes.from 必须是非空数组（要并掉的卡片 id）")
    from_ids: list[str] = []
    for f in froms:
        r = _active_note(store, f, what="merge_notes.from")
        _need(r["id"] != into_id, "不能把一张卡合并进自己")
        _need(r["id"] not in from_ids, "merge_notes.from 有重复 id")
        from_ids.append(r["id"])

    base_version = op.get("base_version")
    _need(base_version is not None, "merge_notes 必须带 base_version")
    try:
        base_version = int(base_version)
    except (TypeError, ValueError):
        raise PatchError("base_version 必须是整数")
    _need(
        base_version == target["version"],
        f"版本不一致：{into_id} 当前是 v{target['version']}，你给的 base_version 是 v{base_version}。",
    )

    title = _s(op, "title", allow_empty=True) or target["title"]
    new_body = _strip_title_heading(_body_of(op, "new_body"), title)
    _need(bool(new_body), "merge_notes.new_body 不能为空")
    summary = _s(op, "summary", allow_empty=True) or target["summary"] or _auto_summary(new_body)
    evs = _prepare_evidence(store, op.get("evidence"), source_id)
    now = now_iso()

    store.conn.execute(
        "UPDATE notes SET title=?, summary=?, body=?, version=?, updated_at=? WHERE id=?",
        (title, summary, new_body, target["version"] + 1, now, into_id),
    )
    _insert_evidence(store, into_id, evs, patch_id)

    moved_notes: list[dict] = []
    for old_id in from_ids:
        old = store.one("SELECT * FROM notes WHERE id=?", (old_id,))
        # Move evidence (ignore duplicates already in the target)
        for e in store.evidence_for(old_id):
            store.conn.execute(
                """INSERT OR IGNORE INTO evidence
                   (note_id, source_id, start_ms, end_ms, attachment_id, locator, quote, patch_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    into_id, e.get("source_id"), e.get("start_ms"), e.get("end_ms"),
                    e.get("attachment_id"), e.get("locator"), e["quote"], patch_id, now,
                ),
            )
        store.conn.execute("DELETE FROM evidence WHERE note_id=?", (old_id,))
        # Re-point edges
        e_rows = store.query(
            "SELECT from_id, to_id, relation, reason, patch_id, created_at FROM edges "
            "WHERE from_id=? OR to_id=?",
            (old_id, old_id),
        )
        store.conn.execute("DELETE FROM edges WHERE from_id=? OR to_id=?", (old_id, old_id))
        for e in e_rows:
            nf = into_id if e["from_id"] == old_id else e["from_id"]
            nt = into_id if e["to_id"] == old_id else e["to_id"]
            if nf == nt:
                continue
            store.conn.execute(
                """INSERT OR IGNORE INTO edges
                   (from_id, to_id, relation, reason, patch_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (nf, nt, e["relation"], e["reason"], patch_id, now),
            )
        store.conn.execute("UPDATE conflicts SET note_id=? WHERE note_id=?", (into_id, old_id))
        store.conn.execute("UPDATE questions SET note_id=? WHERE note_id=?", (into_id, old_id))
        store.conn.execute("INSERT OR REPLACE INTO aliases (old_id, new_id) VALUES (?, ?)", (old_id, into_id))
        store.conn.execute("UPDATE aliases SET new_id=? WHERE new_id=?", (into_id, old_id))
        store.conn.execute(
            "UPDATE notes SET status='merged', updated_at=? WHERE id=?", (now, old_id)
        )
        store.fts_delete(old_id)
        moved_notes.append({"id": old_id, "title": old["title"]})

    store.fts_upsert(into_id)
    return {
        "kind": "merge",
        "into": into_id,
        "into_title": title,
        "from": moved_notes,
        "old_version": target["version"],
        "new_version": target["version"] + 1,
        "old_body": target["body"],
        "new_body": new_body,
        "evidence": _evidence_change(evs, []),
        "reason": _s(op, "reason", allow_empty=True),
    }


HANDLERS = {
    "create_note": _apply_create,
    "update_note": _apply_update,
    "link": _apply_link,
    "flag_conflict": _apply_conflict,
    "add_question": _apply_question,
    "merge_notes": _apply_merge,
}


def apply_ops(store: Store, ops: list[dict], source_id: str | None, patch_id: int | None = None) -> list[dict]:
    """Apply ops to an already-open transaction. Raises PatchError on invalid data."""
    _need(isinstance(ops, list), "ops 必须是数组")
    _need(1 <= len(ops) <= MAX_OPS, f"一次 patch 需要 1–{MAX_OPS} 个 op")
    changes: list[dict] = []
    for i, op in enumerate(ops):
        _need(isinstance(op, dict), f"ops[{i}] 必须是对象")
        typ = op.get("op")
        _need(isinstance(typ, str) and typ in HANDLERS, f"未知 op: {typ!r}（可用：{', '.join(HANDLERS)}）")
        try:
            changes.append(HANDLERS[typ](store, op, source_id, patch_id))
        except PatchError as e:
            raise PatchError(f"第 {i + 1} 个 op（{typ}）无效：{e}") from e
    return changes


def preview_ops(store: Store, ops: list[dict], source_id: str | None, summary: str = "") -> Preview:
    """Apply in a transaction, collect the diff, then roll back. Raises PatchError."""
    conn = store.conn
    conn.execute("BEGIN IMMEDIATE")
    try:
        changes = apply_ops(store, ops, source_id, patch_id=None)
    except Exception:
        conn.execute("ROLLBACK")
        raise
    conn.execute("ROLLBACK")
    return Preview(summary=summary, ops=ops, changes=changes)


def commit_ops(store: Store, ops: list[dict], source_id: str | None, summary: str = "") -> tuple[int, list[dict]]:
    """Validate and permanently apply a patch, keeping a snapshot for undo."""
    before = store.snapshot_state()
    conn = store.conn
    conn.execute("BEGIN IMMEDIATE")
    try:
        cur = conn.execute(
            """INSERT INTO patches (source_id, summary, payload_json, status, created_at, applied_at, before_state_json)
               VALUES (?, ?, ?, 'applied', ?, ?, ?)""",
            (
                source_id,
                summary.strip(),
                json.dumps({"ops": ops}, ensure_ascii=False),
                now_iso(),
                now_iso(),
                json.dumps(before, ensure_ascii=False),
            ),
        )
        patch_id = int(cur.lastrowid)
        changes = apply_ops(store, ops, source_id, patch_id=patch_id)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return patch_id, changes


def undo_last(store: Store, patch_id: int | None = None) -> dict:
    """Restore the snapshot before the most recent applied patch."""
    last = store.one(
        "SELECT * FROM patches WHERE status='applied' ORDER BY id DESC LIMIT 1"
    )
    _need(last is not None, "没有可撤销的 patch")
    if patch_id is not None:
        _need(int(patch_id) == last["id"], f"只能撤销最近一次 applied patch（#{last['id']}）")
    _need(bool(last.get("before_state_json")), "这个 patch 没有快照，无法撤销")
    snap = json.loads(last["before_state_json"])
    conn = store.conn
    conn.execute("BEGIN IMMEDIATE")
    try:
        store.restore_state(snap)
        conn.execute(
            "UPDATE patches SET status='undone', undone_at=? WHERE id=?",
            (now_iso(), last["id"]),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return last
