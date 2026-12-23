from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from .sources import ParsedSource, fmt_ms


SCHEMA = r"""
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    course TEXT NOT NULL DEFAULT '',
    date TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    digest TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    processed_at TEXT
);

CREATE TABLE IF NOT EXISTS segments (
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    start_ms INTEGER NOT NULL,
    end_ms INTEGER NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (source_id, seq)
);

CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY,
    course TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'concept',
    summary TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS edges (
    from_id TEXT NOT NULL,
    to_id TEXT NOT NULL,
    relation TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    patch_id INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (from_id, to_id, relation)
);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id TEXT NOT NULL,
    source_id TEXT,
    start_ms INTEGER,
    end_ms INTEGER,
    attachment_id TEXT,
    locator TEXT,
    quote TEXT NOT NULL,
    patch_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conflicts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id TEXT NOT NULL,
    claim_a TEXT NOT NULL,
    claim_b TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    patch_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    note_id TEXT,
    source_id TEXT,
    origin TEXT NOT NULL DEFAULT 'curator',
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    UNIQUE (text)
);

CREATE TABLE IF NOT EXISTS aliases (
    old_id TEXT PRIMARY KEY,
    new_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS patches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT,
    summary TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'applied',
    created_at TEXT NOT NULL,
    applied_at TEXT,
    undone_at TEXT,
    before_state_json TEXT
);

CREATE TABLE IF NOT EXISTS attachments (
    id TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL CHECK (owner_type IN ('source', 'note')),
    owner_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    title TEXT NOT NULL,
    path TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT '',
    file_type TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL,
    page_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ready',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attachment_blocks (
    attachment_id TEXT NOT NULL REFERENCES attachments(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    locator TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (attachment_id, seq)
);

CREATE TABLE IF NOT EXISTS source_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    time_ms INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_source_notes_source ON source_notes(source_id, time_ms);

CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
    note_id UNINDEXED,
    title,
    body,
    tokenize='trigram'
);
"""

STATE_TABLES = ("notes", "edges", "evidence", "conflicts", "questions", "aliases")
DELETE_ORDER = ("evidence", "conflicts", "edges", "questions", "aliases", "notes")
INSERT_ORDER = ("notes", "edges", "evidence", "conflicts", "questions", "aliases")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _norm_loose(s: str) -> str:
    """Keep letters and numbers only, for robust quote lookup."""
    return "".join(
        ch.casefold() for ch in s if unicodedata.category(ch)[0] in ("L", "N")
    )


def _clip(s: str, n: int = 90) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA busy_timeout = 3000")
        self.conn.executescript(SCHEMA)
        self._migrate_evidence()
        self._ensure_indexes()
        self._ensure_meta()

    def _ensure_meta(self) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', '0.3')"
        )

    def _migrate_evidence(self) -> None:
        """v0.2 → v0.3: evidence may point at a source transcript or attachment block."""
        cols = [r[1] for r in self.conn.execute("PRAGMA table_info(evidence)").fetchall()]
        if "attachment_id" in cols:
            return
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute("ALTER TABLE evidence RENAME TO _evidence_old")
            self.conn.execute(
                """CREATE TABLE evidence (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    note_id TEXT NOT NULL,
                    source_id TEXT,
                    start_ms INTEGER,
                    end_ms INTEGER,
                    attachment_id TEXT,
                    locator TEXT,
                    quote TEXT NOT NULL,
                    patch_id INTEGER,
                    created_at TEXT NOT NULL
                )"""
            )
            self.conn.execute(
                """INSERT INTO evidence
                   (id, note_id, source_id, start_ms, end_ms, quote, patch_id, created_at)
                   SELECT id, note_id, source_id, start_ms, end_ms, quote, patch_id, created_at
                   FROM _evidence_old"""
            )
            self.conn.execute("DROP TABLE _evidence_old")
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        finally:
            self.conn.execute("PRAGMA foreign_keys = ON")

    def _ensure_indexes(self) -> None:
        self.conn.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS uq_evidence_source
               ON evidence(note_id, source_id, quote)
               WHERE source_id IS NOT NULL"""
        )
        self.conn.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS uq_evidence_attachment
               ON evidence(note_id, attachment_id, locator, quote)
               WHERE attachment_id IS NOT NULL"""
        )
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_attachments_owner ON attachments(owner_type, owner_id)"
        )
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_attachments_owner_sha ON attachments(owner_type, owner_id, sha256)"
        )

    def close(self) -> None:
        self.conn.close()

    # ---------- tiny query helpers ----------
    def query(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        r = self.conn.execute(sql, tuple(args)).fetchone()
        return dict(r) if r is not None else None

    # ---------- sources ----------
    def get_source(self, source_id: str) -> dict | None:
        return self.one("SELECT * FROM sources WHERE id = ?", (source_id,))

    def find_source_by_sha(self, sha256: str) -> dict | None:
        return self.one("SELECT * FROM sources WHERE sha256 = ?", (sha256,))

    def insert_source(self, parsed: ParsedSource, sha256: str, relpath: str) -> None:
        now = now_iso()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute(
                """INSERT INTO sources
                   (id, course, date, title, path, sha256, digest, status, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
                (
                    parsed.source_id,
                    parsed.course,
                    parsed.date,
                    parsed.title,
                    relpath,
                    sha256,
                    parsed.digest,
                    now,
                ),
            )
            self.conn.executemany(
                """INSERT INTO segments (source_id, seq, start_ms, end_ms, text)
                   VALUES (?, ?, ?, ?, ?)""",
                [
                    (parsed.source_id, s["seq"], s["start_ms"], s["end_ms"], s["text"])
                    for s in parsed.segments
                ],
            )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def set_source_status(self, source_id: str, status: str) -> None:
        self.conn.execute(
            "UPDATE sources SET status = ?, processed_at = ? WHERE id = ?",
            (status, now_iso(), source_id),
        )

    def list_sources(self, status: str | None = None) -> list[dict]:
        if status:
            return self.query(
                "SELECT * FROM sources WHERE status = ? ORDER BY created_at, id", (status,)
            )
        return self.query("SELECT * FROM sources ORDER BY created_at, id")

    def get_segments(self, source_id: str) -> list[dict]:
        return self.query(
            "SELECT seq, start_ms, end_ms, text FROM segments WHERE source_id = ? ORDER BY seq",
            (source_id,),
        )

    # ---------- 随心记: personal timestamped notes attached to a lecture ----------
    def list_source_notes(self, source_id: str) -> list[dict]:
        return self.query(
            "SELECT id, source_id, time_ms, text, created_at FROM source_notes "
            "WHERE source_id = ? ORDER BY time_ms, id",
            (source_id,),
        )

    def add_source_note(self, source_id: str, time_ms: int, text: str) -> dict:
        cur = self.conn.execute(
            "INSERT INTO source_notes (source_id, time_ms, text, created_at) VALUES (?, ?, ?, ?)",
            (source_id, int(time_ms), text, now_iso()),
        )
        return self.one(
            "SELECT id, source_id, time_ms, text, created_at FROM source_notes WHERE id = ?",
            (cur.lastrowid,),
        )

    def delete_source_note(self, note_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM source_notes WHERE id = ?", (int(note_id),))
        return cur.rowcount > 0

    # ---------- attachments (courseware etc.) ----------
    def get_attachment(self, attachment_id: str) -> dict | None:
        return self.one("SELECT * FROM attachments WHERE id = ?", (attachment_id,))

    def attachments_for(self, owner_type: str | None = None, owner_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM attachments WHERE 1=1"
        args: list[Any] = []
        if owner_type:
            sql += " AND owner_type = ?"
            args.append(owner_type)
        if owner_id:
            sql += " AND owner_id = ?"
            args.append(owner_id)
        sql += " ORDER BY created_at, id"
        return self.query(sql, args)

    def blocks_for_attachment(self, attachment_id: str) -> list[dict]:
        return self.query(
            "SELECT seq, locator, text FROM attachment_blocks WHERE attachment_id = ? ORDER BY seq",
            (attachment_id,),
        )

    def locate_quote_in_attachment(self, attachment_id: str, quote: str) -> dict | None:
        """Find a quote in extracted attachment blocks; return its locator (slide/page/...)."""
        blocks = self.blocks_for_attachment(attachment_id)
        if not blocks:
            return None
        norm_chars: list[str] = []
        block_of_char: list[int] = []
        for i, b in enumerate(blocks):
            for ch in b["text"]:
                if unicodedata.category(ch)[0] in ("L", "N"):
                    norm_chars.append(ch.casefold())
                    block_of_char.append(i)
        q = _norm_loose(quote)
        if len(q) < 3:
            return None
        pos = "".join(norm_chars).find(q)
        if pos < 0:
            return None
        i0 = block_of_char[pos]
        i1 = block_of_char[pos + len(q) - 1]
        locator = blocks[i0]["locator"]
        if i1 != i0:
            locator = f"{locator}–{blocks[i1]['locator']}"
        return {
            "attachment_id": attachment_id,
            "locator": locator,
            "quote": re.sub(r"\s+", " ", quote).strip(),
        }

    def insert_attachment(self, att: dict, blocks: list[dict]) -> None:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            cols = ["id", "owner_type", "owner_id", "filename", "title", "path", "mime",
                    "file_type", "sha256", "page_count", "status", "error", "created_at"]
            self.conn.execute(
                f"INSERT INTO attachments ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                [att.get(c, "") for c in cols],
            )
            self.conn.executemany(
                "INSERT INTO attachment_blocks (attachment_id, seq, locator, text) VALUES (?, ?, ?, ?)",
                [(att["id"], b["seq"], b["locator"], b["text"]) for b in blocks],
            )
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def locate_quote(self, source_id: str, quote: str) -> dict | None:
        """Find a quote in the source transcript, ignoring punctuation/whitespace."""
        segs = self.get_segments(source_id)
        if not segs:
            return None
        norm_chars: list[str] = []
        seg_of_char: list[int] = []
        for i, seg in enumerate(segs):
            for ch in seg["text"]:
                if unicodedata.category(ch)[0] in ("L", "N"):
                    norm_chars.append(ch.casefold())
                    seg_of_char.append(i)
        q = _norm_loose(quote)
        if len(q) < 3:
            return None
        hay = "".join(norm_chars)
        pos = hay.find(q)
        if pos < 0:
            return None
        i0 = seg_of_char[pos]
        i1 = seg_of_char[pos + len(q) - 1]
        clean = re.sub(r"\s+", " ", quote).strip()
        return {
            "source_id": source_id,
            "start_ms": segs[i0]["start_ms"],
            "end_ms": segs[i1]["end_ms"],
            "quote": clean,
        }

    # ---------- notes / edges / evidence ----------
    def resolve_id(self, note_id: str) -> str:
        """Follow merged-note aliases."""
        seen = set()
        cur = note_id
        while cur not in seen:
            seen.add(cur)
            row = self.one("SELECT new_id FROM aliases WHERE old_id = ?", (cur,))
            if row is None:
                return cur
            cur = row["new_id"]
        return cur

    def get_note(self, note_id: str) -> dict | None:
        rid = self.resolve_id(note_id)
        return self.one("SELECT * FROM notes WHERE id = ?", (rid,))

    def list_notes(self, status: str = "active") -> list[dict]:
        if status == "all":
            return self.query("SELECT * FROM notes ORDER BY course, kind, title")
        return self.query(
            "SELECT * FROM notes WHERE status = ? ORDER BY course, kind, title", (status,)
        )

    def evidence_for(self, note_id: str) -> list[dict]:
        return self.query(
            """SELECT id, note_id, source_id, start_ms, end_ms, attachment_id, locator,
                      quote, patch_id, created_at
               FROM evidence WHERE note_id = ? ORDER BY COALESCE(start_ms, 0), id""",
            (note_id,),
        )

    def edges_for(self, note_id: str) -> tuple[list[dict], list[dict]]:
        out = self.query(
            "SELECT * FROM edges WHERE from_id = ? ORDER BY relation, to_id", (note_id,)
        )
        inc = self.query(
            "SELECT * FROM edges WHERE to_id = ? ORDER BY relation, from_id", (note_id,)
        )
        return out, inc

    def conflicts_for(self, note_id: str) -> list[dict]:
        return self.query(
            "SELECT * FROM conflicts WHERE note_id = ? ORDER BY id", (note_id,)
        )

    def questions_for(self, note_id: str | None = None) -> list[dict]:
        if note_id is None:
            return self.query("SELECT * FROM questions ORDER BY id DESC")
        return self.query(
            "SELECT * FROM questions WHERE note_id = ? ORDER BY id DESC", (note_id,)
        )

    def get_evidence(self, note_id: str) -> list[dict]:
        return self.evidence_for(self.resolve_id(note_id))

    def rebuild_fts(self) -> None:
        self.conn.execute("DELETE FROM notes_fts")
        rows = self.query("SELECT id, title, body FROM notes WHERE status = 'active'")
        self.conn.executemany(
            "INSERT INTO notes_fts(note_id, title, body) VALUES (?, ?, ?)",
            [(r["id"], r["title"], r["body"]) for r in rows],
        )

    def fts_upsert(self, note_id: str) -> None:
        self.conn.execute("DELETE FROM notes_fts WHERE note_id = ?", (note_id,))
        row = self.one("SELECT id, title, body FROM notes WHERE id = ?", (note_id,))
        if row and self.one("SELECT status FROM notes WHERE id = ?", (note_id,))["status"] == "active":
            self.conn.execute(
                "INSERT INTO notes_fts(note_id, title, body) VALUES (?, ?, ?)",
                (row["id"], row["title"], row["body"]),
            )

    def fts_delete(self, note_id: str) -> None:
        self.conn.execute("DELETE FROM notes_fts WHERE note_id = ?", (note_id,))

    def search_notes(self, query: str, limit: int | None = None) -> list[dict]:
        """Keyword search over active cards.

        Whitespace-separated terms are OR-ed with weights (title > summary > body),
        so Chinese queries like "圆盘法 定积分" work without assuming a tokenizer.
        The FTS5 table is kept as an index for future scale; for one semester of
        notes this Python-side scoring is tiny and much more predictable.
        """
        q = (query or "").strip()
        if not q:
            return []
        limit = limit or 6
        terms = [t.casefold() for t in re.split(r"\s+", q) if t.strip()]
        rows = self.query(
            "SELECT id,title,kind,version,summary,body,updated_at FROM notes WHERE status = 'active'"
        )
        scored: list[tuple[int, dict]] = []
        for r in rows:
            title = (r["title"] or "").casefold()
            summary = (r["summary"] or "").casefold()
            body = (r["body"] or "").casefold()
            score = 0
            matched = 0
            for t in terms:
                hit = False
                if t in title:
                    score += 10
                    hit = True
                if t in summary:
                    score += 4
                    hit = True
                if t in body:
                    score += 1
                    hit = True
                matched += int(hit)
            if score:
                scored.append((matched * 100 + score, r))
        scored.sort(key=lambda x: (-x[0], x[1]["title"]))
        out: list[dict] = []
        for _, r in scored[:limit]:
            body = r["body"] or ""
            pos = body.lower().find(terms[0])
            if pos >= 0:
                snippet = body[max(0, pos - 45) : pos + len(terms[0]) + 70].replace("\n", " ")
            else:
                snippet = _clip(body.replace("\n", " "), 130)
            out.append(
                {
                    "id": r["id"],
                    "title": r["title"],
                    "kind": r["kind"],
                    "version": r["version"],
                    "summary": r["summary"],
                    "snippet": " ".join(snippet.split()),
                }
            )
        return out

    def note_detail(self, note_id: str) -> dict | None:
        """What read_note gives the model: note + evidence + links + conflicts."""
        rid = self.resolve_id(note_id)
        n = self.one("SELECT * FROM notes WHERE id = ?", (rid,))
        if n is None:
            return None
        out, inc = self.edges_for(rid)
        return {
            "id": n["id"],
            "title": n["title"],
            "kind": n["kind"],
            "course": n["course"],
            "summary": n["summary"],
            "version": n["version"],
            "status": n["status"],
            "body": n["body"],
            "evidence": [
                (
                    {
                        "source_id": e["source_id"],
                        "start_ms": e["start_ms"],
                        "end_ms": e["end_ms"],
                        "time": fmt_ms(e["start_ms"]),
                        "quote": e["quote"],
                    }
                    if e.get("source_id")
                    else {
                        "attachment_id": e["attachment_id"],
                        "locator": e["locator"],
                        "quote": e["quote"],
                    }
                )
                for e in self.evidence_for(rid)
            ],
            "attachments": [
                {
                    "id": a["id"],
                    "title": a["title"],
                    "filename": a["filename"],
                    "file_type": a["file_type"],
                    "page_count": a["page_count"],
                    "status": a["status"],
                }
                for a in self.attachments_for("note", rid)
            ],
            "links_out": [
                {
                    "to": e["to_id"],
                    "to_title": (self.get_note(e["to_id"]) or {}).get("title", e["to_id"]),
                    "relation": e["relation"],
                    "reason": e["reason"],
                }
                for e in out
            ],
            "links_in": [
                {
                    "from": e["from_id"],
                    "from_title": (self.get_note(e["from_id"]) or {}).get("title", e["from_id"]),
                    "relation": e["relation"],
                    "reason": e["reason"],
                }
                for e in inc
            ],
            "conflicts": [
                {
                    "id": c["id"],
                    "claim_a": c["claim_a"],
                    "claim_b": c["claim_b"],
                    "reason": c["reason"],
                    "status": c["status"],
                }
                for c in self.conflicts_for(rid)
            ],
            "open_questions": [
                {"id": q["id"], "text": q["text"]}
                for q in self.questions_for(rid)
                if q["status"] == "open"
            ],
        }

    def get_notes_by_ids(self, ids: Iterable[str]) -> list[dict]:
        out = []
        for i in ids:
            n = self.get_note(i)
            if n:
                out.append(n)
        return out

    # ---------- catalogs / status ----------
    def catalog(self, max_notes: int = 200) -> str:
        notes = self.query(
            "SELECT id, course, title, kind, version, summary FROM notes "
            "WHERE status = 'active' ORDER BY course, kind, title LIMIT ?",
            (max_notes,),
        )
        if not notes:
            return "（知识库目前还没有卡片）"
        lines: list[str] = []
        cur_course = None
        for n in notes:
            if n["course"] != cur_course:
                cur_course = n["course"]
                lines.append(f"\n## {cur_course or '未分类'}")
            lines.append(
                f"- [{n['id']}] {n['title']} · {n['kind']} · v{n['version']} — {_clip(n['summary'], 80)}"
            )
            outs = self.query(
                "SELECT to_id, relation FROM edges WHERE from_id = ? ORDER BY relation LIMIT 4",
                (n["id"],),
            )
            if outs:
                lines.append(
                    "    → " + "；".join(f"[{o['to_id']}]（{o['relation']}）" for o in outs)
                )
        qs = self.query("SELECT id, text, note_id FROM questions WHERE status = 'open' ORDER BY id LIMIT 10")
        if qs:
            lines.append("\n## 未答问题")
            for q in qs:
                lines.append(f"- Q{q['id']}: {_clip(q['text'], 100)}")
        if len(notes) >= max_notes:
            lines.append(f"\n（目录只显示前 {max_notes} 张卡；请用 search_notes）")
        return "\n".join(lines).strip()

    def stats(self) -> dict:
        def count(sql: str, args: Iterable[Any] = ()) -> int:
            return int(self.one(sql, args)["n"])

        return {
            "sources": count("SELECT COUNT(*) n FROM sources"),
            "sources_pending": count("SELECT COUNT(*) n FROM sources WHERE status = 'pending'"),
            "notes": count("SELECT COUNT(*) n FROM notes WHERE status = 'active'"),
            "notes_all": count("SELECT COUNT(*) n FROM notes"),
            "edges": count("SELECT COUNT(*) n FROM edges"),
            "evidence": count("SELECT COUNT(*) n FROM evidence"),
            "attachments": count("SELECT COUNT(*) n FROM attachments"),
            "attachment_pages": count("SELECT COUNT(*) n FROM attachment_blocks"),
            "questions_open": count("SELECT COUNT(*) n FROM questions WHERE status = 'open'"),
            "conflicts_open": count("SELECT COUNT(*) n FROM conflicts WHERE status = 'open'"),
            "patches": count("SELECT COUNT(*) n FROM patches"),
            "patches_applied": count("SELECT COUNT(*) n FROM patches WHERE status = 'applied'"),
            "merged": count("SELECT COUNT(*) n FROM notes WHERE status = 'merged'"),
        }

    def list_patches(self, limit: int = 20) -> list[dict]:
        return self.query(
            "SELECT id, source_id, summary, status, created_at, applied_at, undone_at "
            "FROM patches ORDER BY id DESC LIMIT ?",
            (limit,),
        )

    def get_patch(self, patch_id: int) -> dict | None:
        return self.one("SELECT * FROM patches WHERE id = ?", (patch_id,))

    # ---------- snapshot / restore (for undo) ----------
    def snapshot_state(self) -> dict[str, list[dict]]:
        snap: dict[str, list[dict]] = {}
        for t in STATE_TABLES:
            snap[t] = [dict(r) for r in self.conn.execute(f"SELECT * FROM {t}").fetchall()]
        return snap

    def restore_state(self, snap: dict[str, list[dict]]) -> None:
        """Restore mutable knowledge tables. Caller owns the transaction."""
        for t in DELETE_ORDER:
            self.conn.execute(f"DELETE FROM {t}")
        for t in INSERT_ORDER:
            rows = snap.get(t) or []
            if not rows:
                continue
            cols = list(rows[0].keys())
            qmarks = ",".join("?" for _ in cols)
            sql = f"INSERT INTO {t} ({','.join(cols)}) VALUES ({qmarks})"
            for r in rows:
                self.conn.execute(sql, [r.get(c) for c in cols])
        self.rebuild_fts()
