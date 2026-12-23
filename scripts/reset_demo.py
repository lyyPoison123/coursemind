#!/usr/bin/env python3
"""Reset the demo to: lecture-13 ingested + two seeded existing cards.

Then replay the lecture-15-with-slides flow:

    .venv/bin/cm --config demo/cm.toml import "demo/inbox/lecture-15-定积分的应用.md"
    .venv/bin/cm --config demo/cm.toml attach lecture-15 "demo/courseware/lecture-15-旋转体体积.pptx"
    .venv/bin/cm --config demo/cm.toml sync --review

WARNING: this deletes the demo's generated notes, sources copy, attachments and database.
Only touches <coursemind>/demo/. The courseware originals and inbox lessons are kept.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cm.config import load_config, make_dirs  # noqa: E402
from cm.ops import commit_ops  # noqa: E402
from cm.sources import import_source_file  # noqa: E402
from cm.store import Store  # noqa: E402
from cm.vault import write_views  # noqa: E402


def main() -> int:
    demo = (ROOT / "demo").resolve()
    assert demo == ROOT.resolve() / "demo", "refusing to reset outside the demo dir"
    for name in (".cm", "notes", "sources", "attachments", "map.md", "questions.md", "changelog.md", "run-13.log", "run-15.log"):
        p = demo / name
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()

    cfg = load_config(demo / "cm.toml")
    make_dirs(cfg)
    store = Store(cfg.db_path)

    lecture = demo / "inbox" / "lecture-13-定积分的概念.md"
    sid, _ = import_source_file(store, cfg, lecture)
    ops = [
        {
            "op": "create_note",
            "id": "definite-integral",
            "title": "定积分",
            "kind": "concept",
            "summary": "黎曼和的极限，是带符号面积与累积量的统一表达。",
            "body": "定积分是黎曼和的极限：当最大小区间长度 λ→0 时，若和式的极限存在且与分法、点的选取无关，就记作\n\n$$\\int_a^b f(x)\\,dx$$\n\n- a：积分下限；b：积分上限；f(x)：被积函数。\n- 定积分是一个数，不是函数。\n- 几何意义：f(x)≥0 时为曲边梯形面积；有正有负时为 x 轴上下方面积的代数和。\n- 闭区间上的连续函数一定可积。\n\n## 应用\n- 求曲边梯形面积",
            "evidence": [
                {"source_id": sid, "quote": "这个极限记作 ∫_a^b f(x) dx。a 是积分下限，b 是积分上限，f(x) 是被积函数。"},
                {"source_id": sid, "quote": "注意，定积分的结果是一个数，不是函数。"},
            ],
            "reason": "先建立本课程最核心的定积分概念卡片",
        },
        {
            "op": "create_note",
            "id": "riemann-sum",
            "title": "黎曼和",
            "kind": "concept",
            "summary": "分割、近似、求和得到的和式；取极限后得到定积分。",
            "body": "把区间 [a,b] 分成 n 个小区间，第 i 个小区间长度 Δx_i，在其上任取一点 ξ_i。\n\n和式\n\n$$\\sum f(\\xi_i)\\Delta x_i$$\n\n称为黎曼和。\n\n当最大小区间长度 λ→0 时，若黎曼和的极限存在且与分割方式、点的选取无关，则 f 在 [a,b] 上可积，这个极限就是定积分。",
            "evidence": [
                {"source_id": sid, "quote": "以 f(ξ_i) 为高、Δx_i 为底做一个小矩形。把这些小矩形的面积加起来，得到 Σ f(ξ_i)Δx_i，这个和式叫做黎曼和。"}
            ],
            "reason": "黎曼和是定义定积分的直接工具，单独成卡",
        },
        {
            "op": "link",
            "from": "riemann-sum",
            "to": "definite-integral",
            "relation": "取极限得到",
            "reason": "黎曼和取极限就是定积分",
        },
    ]
    commit_ops(store, ops, sid, summary="seed: 第13讲生成两张基础卡片")
    store.set_source_status(sid, "processed")
    write_views(cfg, store)
    store.close()
    print("Demo reset: lecture-13 ingested + seeded cards: definite-integral, riemann-sum")
    print("Next:")
    print('  .venv/bin/cm --config demo/cm.toml import "demo/inbox/lecture-15-定积分的应用.md"')
    print('  .venv/bin/cm --config demo/cm.toml attach lecture-15 "demo/courseware/lecture-15-旋转体体积.pptx"')
    print('  .venv/bin/cm --config demo/cm.toml sync --review')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
