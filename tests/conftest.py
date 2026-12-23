from __future__ import annotations

import json
from pathlib import Path

import pytest

from cm.config import Config, load_config, make_dirs, write_default_config
from cm.ops import commit_ops
from cm.sources import parse_source, text_sha256
from cm.store import Store


SOURCE_TEXT = """---
source_id: lecture-15
course: 高等数学
title: 第15讲 定积分的应用
date: 2026-12-22
---

## 摘要
用定积分求旋转体体积，圆盘法。

## 逐字稿
[00:00:00] 今天我们讲定积分的应用，用定积分求旋转体体积。
[00:00:20] 把曲线 y=f(x) 绕 x 轴旋转一周，得到旋转体。
[00:00:40] 在 x 处取一个薄片，旋转后近似为圆盘，底面半径是 f(x)。
[00:01:00] 圆盘法：体积 V 等于 π 乘 f(x) 平方从 a 到 b 的定积分。
[00:01:20] 定积分本质上是分割、近似、求和、取极限。
[00:01:40] 这里还有一个无关的例子：二加二等于四。
"""


@pytest.fixture
def store(tmp_path: Path) -> Store:
    s = Store(tmp_path / ".cm" / "kb.sqlite")
    yield s
    s.close()


@pytest.fixture
def source_id(store: Store) -> str:
    parsed = parse_source(SOURCE_TEXT)
    store.insert_source(parsed, text_sha256(SOURCE_TEXT), "sources/lecture-15.md")
    return parsed.source_id


@pytest.fixture
def seeded(store: Store, source_id: str) -> dict:
    """Two existing cards, created through the normal patch path."""
    ops = [
        {
            "op": "create_note",
            "id": "definite-integral",
            "title": "定积分",
            "kind": "concept",
            "summary": "无限细分、求和、取极限得到的累积量。",
            "body": "## 定义\n定积分是黎曼和的极限，记作 ∫ f(x) dx。\n\n## 应用\n- 求曲边梯形面积",
            "evidence": [{"source_id": source_id, "quote": "定积分本质上是分割、近似、求和、取极限"}],
            "reason": "新概念",
        },
        {
            "op": "create_note",
            "id": "disk-method",
            "title": "圆盘法",
            "kind": "method",
            "summary": "用旋转薄片近似圆盘来求旋转体体积。",
            "body": "在 x 处取薄片，旋转后近似为半径 f(x) 的圆盘。",
            "evidence": [{"source_id": source_id, "quote": "旋转后近似为圆盘，底面半径是 f(x)"}],
            "reason": "新方法",
        },
        {"op": "link", "from": "disk-method", "to": "definite-integral", "relation": "应用", "reason": "圆盘法用定积分求和"},
    ]
    pid, _ = commit_ops(store, ops, source_id, summary="seed cards")
    return {"source_id": source_id, "seed_patch": pid}


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    p = tmp_path / "cm.toml"
    write_default_config(p)
    c = load_config(p)
    make_dirs(c)
    return c


class ScriptedLLM:
    """A tiny test double: returns scripted raw replies and records the messages."""

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    def chat(self, messages: list[dict]) -> str:
        self.calls.append([dict(m) for m in messages])
        if not self.replies:
            raise AssertionError("ScriptedLLM ran out of replies")
        return self.replies.pop(0)


def j(x) -> str:
    return json.dumps(x, ensure_ascii=False)
