from __future__ import annotations

from conftest import SOURCE_TEXT, ScriptedLLM, j

from cm.assistant import run_assistant
from cm.curator import run_curator
from cm.ops import PatchError, commit_ops, preview_ops, undo_last
from cm.sources import fmt_ms, parse_source, parse_timestamp
from cm.vault import write_views


def test_parse_source():
    p = parse_source(SOURCE_TEXT)
    assert p.source_id == "lecture-15"
    assert p.course == "高等数学"
    assert "圆盘法" in p.digest
    assert len(p.segments) == 6
    assert p.segments[0]["start_ms"] == 0
    assert p.segments[1]["start_ms"] == 20000
    assert p.segments[0]["end_ms"] == 20000
    assert parse_timestamp("00:01:20") == 80000
    assert parse_timestamp("01:20") == 80000
    assert fmt_ms(80000) == "00:01:20"


def test_parse_continuation_and_fallback():
    text = """---
source_id: s1
title: T
---

[00:00:01] first line
continued line
[00:00:05] second line
"""
    p = parse_source(text)
    assert "continued line" in p.segments[0]["text"]
    assert p.segments[0]["end_ms"] == 5000


def test_quote_lookup_and_fts(store, source_id, seeded):
    span = store.locate_quote(source_id, "圆盘法 体积 V 等于 π 乘 f(x) 平方")
    assert span is not None
    assert span["start_ms"] == 60000
    assert store.locate_quote(source_id, "根本不存在的一句话") is None

    hits = store.search_notes("圆盘", limit=5)
    assert hits and hits[0]["id"] == "disk-method"
    hits2 = store.search_notes("旋转体", limit=5)
    assert hits2
    detail = store.note_detail("definite-integral")
    assert detail and len(detail["evidence"]) == 1
    assert any(x["to"] == "definite-integral" for x in store.note_detail("disk-method")["links_out"])


def _update_ops(source_id: str) -> list[dict]:
    return [
        {
            "op": "update_note",
            "id": "definite-integral",
            "base_version": 1,
            "new_body": "## 定义\n定积分是黎曼和的极限，记作 ∫ f(x) dx。\n\n## 应用\n- 求曲边梯形面积\n- 求旋转体体积",
            "summary": "增加定积分的几何应用",
            "evidence": [{"source_id": source_id, "quote": "圆盘法：体积 V 等于 π 乘 f(x) 平方从 a 到 b 的定积分"}],
            "reason": "新讲拓展了定积分的应用",
        },
        {
            "op": "create_note",
            "id": "solid-of-revolution",
            "title": "旋转体体积",
            "kind": "concept",
            "summary": "平面图形绕轴旋转所得立体的体积。",
            "body": "把曲线 y=f(x) 绕 x 轴旋转得到旋转体。\n\n圆盘法：V = π∫ f(x)² dx。",
            "evidence": [{"source_id": source_id, "quote": "把曲线 y=f(x) 绕 x 轴旋转一周，得到旋转体"}],
            "reason": "新概念",
        },
        {"op": "link", "from": "solid-of-revolution", "to": "definite-integral", "relation": "应用", "reason": "用定积分求体积"},
        {
            "op": "flag_conflict",
            "note": "definite-integral",
            "claim_a": "定积分只等于面积",
            "claim_b": "定积分还可以求旋转体体积",
            "evidence": [
                {"source_id": source_id, "quote": "在 x 处取一个薄片，旋转后近似为圆盘"},
                {"source_id": source_id, "quote": "把曲线 y=f(x) 绕 x 轴旋转一周，得到旋转体"},
            ],
            "reason": "测试冲突记录",
        },
        {"op": "add_question", "text": "旋转体侧面积怎么算？", "note_id": "solid-of-revolution"},
    ]


def test_preview_commit_and_undo(store, source_id, seeded):
    before = store.snapshot_state()
    before_notes = len(store.list_notes())
    ops = _update_ops(source_id)

    p = preview_ops(store, ops, source_id, summary="第15讲整合")
    assert [c["kind"] for c in p.changes] == ["update", "create", "link", "conflict", "question"]
    # preview must not mutate
    assert store.snapshot_state() == before
    assert len(store.list_notes()) == before_notes

    patch_id, _ = commit_ops(store, p.ops, source_id, summary=p.summary)
    assert store.get_note("definite-integral")["version"] == 2
    assert store.get_note("solid-of-revolution") is not None
    assert store.note_detail("solid-of-revolution")["links_out"][0]["to"] == "definite-integral"
    assert len(store.conflicts_for("definite-integral")) == 1
    assert any(q["text"] == "旋转体侧面积怎么算？" for q in store.questions_for("solid-of-revolution"))

    undo_last(store)
    assert store.get_note("solid-of-revolution") is None
    assert store.get_note("definite-integral")["version"] == 1
    assert store.snapshot_state() == before
    assert store.get_patch(patch_id)["status"] == "undone"


def test_invalid_evidence_rolls_back(store, source_id, seeded):
    before = store.snapshot_state()
    bad = [
        {
            "op": "update_note",
            "id": "definite-integral",
            "base_version": 1,
            "new_body": "被改写的正文",
            "evidence": [{"source_id": source_id, "quote": "老师并没有说过这句话"}],
            "reason": "test",
        }
    ]
    try:
        preview_ops(store, bad, source_id)
        assert False, "expected PatchError"
    except PatchError as e:
        assert "逐字稿里找不到" in str(e)
    assert store.snapshot_state() == before


def test_version_conflict(store, source_id, seeded):
    p = preview_ops(store, _update_ops(source_id)[:1], source_id)
    commit_ops(store, p.ops, source_id)
    stale = [
        {
            "op": "update_note",
            "id": "definite-integral",
            "base_version": 1,
            "new_body": "陈旧 base_version 的修改",
            "evidence": [{"source_id": source_id, "quote": "定积分本质上是分割、近似、求和、取极限"}],
            "reason": "test",
        }
    ]
    try:
        preview_ops(store, stale, source_id)
        assert False, "expected PatchError"
    except PatchError as e:
        assert "版本不一致" in str(e)


def test_curator_loop_with_tools(store, source_id, seeded):
    ops = _update_ops(source_id)[:2]  # update + create
    replies = [
        j({"tool": "search_notes", "query": "定积分"}),
        j({"tool": "read_note", "id": "definite-integral"}),
        j({"tool": "propose_patches", "summary": "把旋转体补进定积分", "ops": ops}),
    ]
    llm = ScriptedLLM(replies)
    out = run_curator(store, llm, source_id, max_tool_calls=8)
    assert out.status == "proposal", out.error
    assert out.preview is not None
    assert [c["kind"] for c in out.preview.changes] == ["update", "create"]
    assert len(out.trace) == 3
    assert "工具结果 search_notes" in llm.calls[1][-1]["content"]


def test_curator_requires_reading_and_gets_validation_feedback(store, source_id, seeded):
    bad_ops = [
        {
            "op": "update_note",
            "id": "definite-integral",
            "base_version": 1,
            "new_body": "x",
            "evidence": [{"source_id": source_id, "quote": "编造的引文"}],
            "reason": "test",
        }
    ]
    good_ops = [
        {
            "op": "update_note",
            "id": "definite-integral",
            "base_version": 1,
            "new_body": "## 定义\n新的完整正文。",
            "evidence": [{"source_id": source_id, "quote": "定积分本质上是分割、近似、求和、取极限"}],
            "reason": "test",
        }
    ]
    replies = [
        j({"tool": "propose_patches", "summary": "too early", "ops": good_ops}),  # no read yet
        j({"tool": "search_notes", "query": "定积分"}),
        j({"tool": "read_note", "id": "definite-integral"}),
        j({"tool": "propose_patches", "summary": "bad quote", "ops": bad_ops}),
        j({"tool": "propose_patches", "summary": "fixed", "ops": good_ops}),
    ]
    llm = ScriptedLLM(replies)
    out = run_curator(store, llm, source_id, max_tool_calls=8)
    assert out.status == "proposal", out.error
    assert out.preview and out.preview.changes[0]["kind"] == "update"
    joined = "\n".join(m["content"] for c in llm.calls for m in c)
    assert "请先 read_note 至少一张" in joined
    assert "逐字稿里找不到" in joined


def test_assistant_uses_tools_and_answers(store, source_id, seeded):
    replies = [
        j({"tool": "search_notes", "query": "圆盘"}),
        j({"tool": "read_note", "id": "disk-method"}),
        j({"tool": "answer", "text": "圆盘法用定积分求旋转体体积。[[disk-method]] [lecture-15 00:00:40]"}),
    ]
    out = run_assistant(store, ScriptedLLM(replies), "圆盘法是什么？")
    assert out.status == "answer"
    assert "圆盘法" in out.answer and "[[disk-method]]" in out.answer
    assert len(out.trace) == 3


def test_assistant_can_record_gap(store, source_id, seeded):
    replies = [
        j({"tool": "search_notes", "query": "侧面积"}),
        j({"tool": "read_note", "id": "disk-method"}),
        j({"tool": "add_question", "text": "旋转体侧面积怎么求？"}),
        j({"tool": "answer", "text": "知识库里没有找到侧面积的内容。"}),
    ]
    out = run_assistant(store, ScriptedLLM(replies), "旋转体侧面积怎么求？")
    assert out.status == "answer" and out.added_questions
    assert any(q["text"] == "旋转体侧面积怎么求？" for q in store.questions_for())


def test_write_views(tmp_path, cfg):
    from cm.ops import commit_ops
    from cm.sources import import_source_file, text_sha256

    store = __import__("cm.store", fromlist=["Store"]).Store(cfg.db_path)
    inbox = cfg.inbox / "lecture-15.md"
    inbox.write_text(SOURCE_TEXT, encoding="utf-8")
    sid, _ = import_source_file(store, cfg, inbox)
    ops = [
        {
            "op": "create_note",
            "id": "definite-integral",
            "title": "定积分",
            "kind": "concept",
            "summary": "累积量",
            "body": "正文",
            "evidence": [{"source_id": sid, "quote": "定积分本质上是分割、近似、求和、取极限"}],
            "reason": "test",
        }
    ]
    commit_ops(store, ops, sid)
    write_views(cfg, store)
    md = (cfg.notes_dir / "definite-integral.md").read_text(encoding="utf-8")
    assert "# 定积分" in md and "## 证据" in md and "lecture-15" in md
    assert (cfg.root / "map.md").exists() and (cfg.root / "questions.md").exists()
    assert (cfg.root / "changelog.md").exists()
    store.close()


def test_multiterm_search(store, source_id, seeded):
    hits = store.search_notes("圆盘 定积分")
    ids = {h["id"] for h in hits}
    assert "definite-integral" in ids and "disk-method" in ids


def test_merge_notes_alias_and_undo(store, source_id, seeded):
    ops = [
        {
            "op": "merge_notes",
            "into": "definite-integral",
            "from": ["disk-method"],
            "base_version": 1,
            "new_body": "## 定义\n定积分是黎曼和的极限。\n\n## 圆盘法\n用旋转薄片近似圆盘，对体积求和取极限。",
            "summary": "定积分及其圆盘法应用",
            "evidence": [
                {"source_id": source_id, "quote": "圆盘法：体积 V 等于 π 乘 f(x) 平方从 a 到 b 的定积分"}
            ],
            "reason": "圆盘法并入定积分这张主卡",
        }
    ]
    p = preview_ops(store, ops, source_id, summary="merge test")
    assert [c["kind"] for c in p.changes] == ["merge"]
    commit_ops(store, p.ops, source_id)

    assert store.resolve_id("disk-method") == "definite-integral"
    assert store.one("SELECT status FROM notes WHERE id='disk-method'")["status"] == "merged"
    assert store.get_note("disk-method")["id"] == "definite-integral"
    assert len(store.evidence_for("definite-integral")) >= 3
    assert store.evidence_for("disk-method") == []
    assert all(h["id"] != "disk-method" for h in store.search_notes("圆盘", limit=5))

    undo_last(store)
    assert store.one("SELECT status FROM notes WHERE id='disk-method'")["status"] == "active"
    assert store.resolve_id("disk-method") == "disk-method"
    assert store.get_note("disk-method") is not None
