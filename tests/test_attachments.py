from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from conftest import ScriptedLLM, j

from cm.attachments import AttachmentError, attach_file, extract_attachment
from cm.curator import run_curator
from cm.ops import PatchError, commit_ops, preview_ops
from cm.store import Store
from cm.vault import write_views


def _make_deck(path: Path) -> None:
    from pptx import Presentation

    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[1])
    s.shapes.title.text = "第15讲 旋转体体积"
    tf = s.placeholders[1].text_frame
    tf.text = "圆盘法：把薄片旋转成半径为 f(x) 的圆盘"
    p = tf.add_paragraph()
    p.text = "公式：V = π∫[f(x)]² dx"
    s.notes_slide.notes_text_frame.text = "备注：先看旋转轴，再写半径"
    prs.save(str(path))


def test_extract_pptx_and_pdf():
    root = Path(__file__).parent / "fixtures"
    e = extract_attachment(root / "mini-slides.pdf")
    assert e.status == "ready" and e.page_count == 1
    assert "第15讲 旋转体体积" in e.blocks[0]["text"]
    assert e.blocks[0]["locator"] == "page 1"

    import tempfile

    with tempfile.TemporaryDirectory() as td:
        deck = Path(td) / "deck.pptx"
        _make_deck(deck)
        e2 = extract_attachment(deck)
        assert e2.status == "ready" and e2.page_count == 1
        t = e2.blocks[0]["text"]
        assert "圆盘法" in t and "备注" in t
        assert e2.blocks[0]["locator"] == "slide 1"


def test_attach_to_source_and_validate_attachment_evidence(store, source_id, seeded, cfg, tmp_path):
    deck = tmp_path / "lecture-15-slides.pptx"
    _make_deck(deck)
    att, created = attach_file(store, cfg, "source", source_id, deck)
    assert created and att["owner_type"] == "source" and att["file_type"] == "pptx"
    assert att["page_count"] == 1
    # idempotent re-upload
    att2, created2 = attach_file(store, cfg, "source", source_id, deck)
    assert not created2 and att2["id"] == att["id"]

    quote = "圆盘法：把薄片旋转成半径为 f(x) 的圆盘"
    span = store.locate_quote_in_attachment(att["id"], quote)
    assert span and span["locator"] == "slide 1"

    before = store.snapshot_state()
    # a bad quote in the attachment is rejected
    bad = [{
        "op": "update_note", "id": "definite-integral", "base_version": 1,
        "new_body": "x", "evidence": [{"attachment_id": att["id"], "quote": "课件里没有这句话"}], "reason": "test",
    }]
    with pytest.raises(PatchError) as ei:
        preview_ops(store, bad, source_id)
    assert "附件" in str(ei.value) and "找不到" in str(ei.value)
    assert store.snapshot_state() == before

    ops = [{
        "op": "update_note", "id": "definite-integral", "base_version": 1,
        "new_body": "## 应用\n圆盘法求旋转体体积。",
        "evidence": [{"attachment_id": att["id"], "quote": quote}],
        "reason": "来自课件",
    }]
    p = preview_ops(store, ops, source_id)
    assert p.changes[0]["kind"] == "update"
    assert p.changes[0]["evidence"][0]["attachment_id"] == att["id"]
    assert p.changes[0]["evidence"][0]["locator"] == "slide 1"
    pid, _ = commit_ops(store, p.ops, source_id)
    d = store.note_detail("definite-integral")
    assert any(e.get("attachment_id") == att["id"] for e in d["evidence"])
    assert store.stats()["attachments"] == 1

    write_views(cfg, store)
    md = (cfg.notes_dir / "definite-integral.md").read_text(encoding="utf-8")
    assert att["id"] in md and "slide 1" in md
    # undo also handles attachment evidence via snapshot
    from cm.ops import undo_last
    undo_last(store)
    assert all(e.get("attachment_id") is None for e in store.evidence_for("definite-integral"))


def test_attach_to_note_and_view(store, source_id, seeded, cfg, tmp_path):
    deck = tmp_path / "card.pdf"
    # copy existing tiny PDF fixture
    src = Path(__file__).parent / "fixtures" / "mini-slides.pdf"
    deck.write_bytes(src.read_bytes())
    att, created = attach_file(store, cfg, "note", "definite-integral", deck)
    assert created and att["owner_type"] == "note"
    write_views(cfg, store)
    md = (cfg.notes_dir / "definite-integral.md").read_text(encoding="utf-8")
    assert "## 附件" in md and "card.pdf" in md
    d = store.note_detail("definite-integral")
    assert any(a["id"] == att["id"] for a in d["attachments"])


def test_curator_sees_attachments_and_reads_them(store, source_id, seeded, cfg, tmp_path):
    deck = tmp_path / "slides.pptx"
    _make_deck(deck)
    att, _ = attach_file(store, cfg, "source", source_id, deck)
    aid = att["id"]
    ops = [{
        "op": "update_note", "id": "definite-integral", "base_version": 1,
        "new_body": "## 应用\n圆盘法（课件第1页）。",
        "evidence": [{"attachment_id": aid, "quote": "圆盘法：把薄片旋转成半径为 f(x) 的圆盘"}],
        "reason": "课件写得更清楚",
    }]
    replies = [
        j({"tool": "search_notes", "query": "定积分"}),
        j({"tool": "read_note", "id": "definite-integral"}),
        j({"tool": "read_attachment", "attachment_id": aid}),
        j({"tool": "propose_patches", "summary": "用课件补充定积分", "ops": ops}),
    ]
    llm = ScriptedLLM(replies)
    out = run_curator(store, llm, source_id, max_tool_calls=8, max_attachment_chars=8000)
    assert out.status == "proposal", out.error
    first_user = llm.calls[0][1]["content"]
    assert "本讲课件 / 附件" in first_user and aid in first_user
    assert "圆盘法：把薄片旋转成半径为 f(x) 的圆盘" in first_user
    assert any(t.get("tool") == "read_attachment" for t in out.trace)
    assert out.preview and out.preview.changes[0]["kind"] == "update"


def test_unsupported_attachment(store, seeded, cfg, tmp_path):
    p = tmp_path / "picture.jpg"
    p.write_bytes(b"not really a jpeg")
    with pytest.raises(AttachmentError) as ei:
        attach_file(store, cfg, "note", "definite-integral", p)
    assert "暂不支持" in str(ei.value)


def test_old_evidence_schema_is_migrated(tmp_path):
    db = tmp_path / "old.sqlite"
    con = sqlite3.connect(db)
    con.executescript(
        """
        CREATE TABLE evidence (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            note_id TEXT NOT NULL,
            source_id TEXT NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            quote TEXT NOT NULL,
            patch_id INTEGER,
            created_at TEXT NOT NULL,
            UNIQUE (note_id, source_id, quote)
        );
        INSERT INTO evidence (note_id, source_id, start_ms, end_ms, quote, created_at)
        VALUES ('n1', 's1', 0, 1000, 'old quote', '2026-01-01');
        """
    )
    con.commit()
    con.close()
    st = Store(db)
    cols = [r[1] for r in st.conn.execute("PRAGMA table_info(evidence)").fetchall()]
    assert "attachment_id" in cols and "locator" in cols
    assert st.evidence_for("n1")[0]["quote"] == "old quote"
    st.close()


def test_source_id_slide_quote_autroutes_to_attachment(store, source_id, seeded, cfg, tmp_path):
    from cm.attachments import attach_file
    from cm.ops import preview_ops

    deck = tmp_path / "slides.pptx"
    _make_deck(deck)
    att, _ = attach_file(store, cfg, "source", source_id, deck)
    ops = [{
        "op": "update_note", "id": "definite-integral", "base_version": 1,
        "new_body": "x", "evidence": [{"source_id": source_id, "quote": "圆盘法：把薄片旋转成半径为 f(x) 的圆盘"}],
        "reason": "test",
    }]
    p = preview_ops(store, ops, source_id)
    e = p.changes[0]["evidence"][0]
    assert e["attachment_id"] == att["id"] and e["locator"] == "slide 1"


def test_repair_attachment_citation_and_lenient_json(store, source_id, seeded, cfg, tmp_path):
    from cm.attachments import attach_file
    from cm.assistant import _repair_attachment_citations
    from cm.llm import extract_json_object
    from cm.ops import commit_ops, preview_ops

    deck = tmp_path / "slides.pptx"
    _make_deck(deck)
    att, _ = attach_file(store, cfg, "source", source_id, deck)
    ops = [{
        "op": "update_note", "id": "definite-integral", "base_version": 1,
        "new_body": "x", "evidence": [{"attachment_id": att["id"], "quote": "圆盘法：把薄片旋转成半径为 f(x) 的圆盘"}],
        "reason": "test",
    }]
    p = preview_ops(store, ops, source_id)
    commit_ops(store, p.ops, source_id)
    assert _repair_attachment_citations(store, "见 [definite-integral slide 1]") == f"见 [{att['id']} slide 1]"

    raw = '{"tool":"answer","text":"$V=\\int_a^b f(x)dx$"}'
    obj = extract_json_object(raw)
    assert obj["tool"] == "answer" and "\\int" in obj["text"]
