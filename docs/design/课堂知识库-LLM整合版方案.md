# v0.2 · LLM 整合型知识库

> 你说得对。v0.1 的内核仍然是「抽取 → 存成固定概念的页 → 检索」：LLM 只在小范围内总结，没有真正改动旧知识。  
> 这一版换了核心：**LLM 是知识库的编辑（Curator），不是摘要器；助手读的是它持续编辑出来的同一份知识状态。**

配套图：[课堂知识库-LLM整合架构.png](./课堂知识库-LLM整合架构.png)

---

## 1. 上一版的问题

| 上一版做法 | 本质 |
| --- | --- |
| 新讲 → 概念抽取 → 写入 `concepts/` → FTS → RAG | 还是传统知识库的 ETL：LLM 只处理「这一讲」，看不到知识库已经说过什么 |
| `concepts/`、`课程地图`、概念页格式事先定好 | 结构是我们设计的，LLM 只负责填表 |
| 旧的讲次是彼此独立的一堆 Markdown | 新知识只是「又多了几份文档」，不是「被整合进已有知识」 |
| 问答 = 找几个 chunk 让 LLM 写答案 | 检索是主体，LLM 只是最后的答案生成器 |

用户想要的是：**每次新增的知识都能嵌入已有的知识**。这里的「嵌入」不是 embedding，而是新知识在旧知识里找到位置——补充、修正、合并、建立关系、暴露冲突。

---

## 2. 核心转变：两件事

### 2.1 知识库是一个可被 LLM 改写的「活状态」

不是「文档集合 + 索引」，而是：

- 一堆 **knowledge cards（知识卡片）**：概念、方法、例题、关系、问题……边界由 LLM 自己决定
- **links**：卡片之间的有向链接（方法来自、是……的应用、对比、前置）
- **map**：LLM 维护的目录 / outline（课程地图），随着知识生长被重写
- **open questions**：LLM 发现但还没答案的问题
- **evidence**：每张卡片上连回原始讲次、原话、时间戳的引用
- **history**：每一次修改的 patch、理由、旧版本

> 最小基础只是：卡片 + 链接 + 来源证据 + 版本。除此之外不强制任何 schema。

### 2.2 两个回路，共用一个知识状态

```text
写入回路（Curator，课后）
新一讲 → LLM 读目录/旧卡片 → 提出 patch（新建/改写/合并/链接/标冲突/提问）
       → Executor 校验并应用 → 知识状态变化

读取回路（Assistant，随时）
问题 → LLM 助手用工具 search/read 同一套 cards + evidence → 带引用的回答
     → 答不出来的 → 写成问题卡 → 回到写入回路
```

![LLM 整合型知识库结构](./课堂知识库-LLM整合架构.png)

---

## 3. 写入回路：LLM 作为知识编辑

### 3.1 它每次能看到什么

新一讲被当作一次「知识库改动请求」。Curator 拿到的是：

1. **新讲次**：逐字稿（带时间戳）+ 一讲摘要 / 术语
2. **知识目录**：所有已有卡片的标题 + 一句话摘要 + 少量链接（LLM 自己维护；不是全文）
3. **四个工具**，让它自己去翻：
   - `search_notes(query)` —— 在已有卡片里找相关
   - `read_note(id)` —— 读一张卡
   - `read_source(source_id, from, to)` —— 查原文某一段
   - `propose_patches(ops)` —— 提交改动（带证据与理由）

它先看目录 → 搜 → 读相关旧卡 → 判断新知识与旧知识的关系 → 提交 patch。最多 6 次工具调用，不会无限递归。

### 3.2 「整合」可以是哪些动作

| 动作 | 什么时候用 |
| --- | --- |
| **新建卡片 `create_note`** | 新知识是一个旧卡片不覆盖的概念 / 方法 / 例子 |
| **改写 / 补充 `update_note`** | 旧卡片有定义或结构，新讲补充了一步推导、一个例子、一种说法 |
| **合并 `merge_notes`** | 两张卡讲的是同一件事，只是用词不同或重复出现 |
| **拆分 `split_note`** | 一张卡被塞入太多不同东西，应该拆成两张 |
| **链接 `link`** | 前后讲的概念有关联：前置、应用、对比、推广 |
| **标冲突 `flag_conflict`** | 新讲与旧知识矛盾：两条都留下，引用各自的原话，不偷偷选一个 |
| **提问题 `add_question`** | 听懂了一半 / 讲课留下悬念 / 自测时答不出 |
| **重排目录 `reorganize_map`** | 学完一个阶段，LLM 重新整理「这一门课现在学成什么样」 |

一个例子，第 15 讲上线时 Curator 可能提交：

```json
{
  "source": "lecture-15",
  "ops": [
    {"op": "update_note", "id": "definite-integral", "base_version": 2,
     "change": "在「应用」一节追加：定积分可用于求旋转体体积",
     "evidence": [{"ts": "00:04:10", "quote": "……"}],
     "reason": "是同一概念的用途拓展，不必新建重复概念"},

    {"op": "create_note", "id": "solid-of-revolution", "title": "旋转体体积",
     "links": ["definite-integral", "disk-method"],
     "evidence": [{"ts": "00:04:44", "quote": "……"}],
     "reason": "新方法：用定积分求旋转体体积"},

    {"op": "flag_conflict", "note": "definite-integral",
     "claim_a": "……上一讲的说法", "claim_b": "……这一讲的说法",
     "evidence": ["lecture-13@00:21:02", "lecture-15@00:18:40"]}
  ]
}
```

### 3.3 不信任「LLM 随便改」：一个很薄的执行层

- **结构化 patch**：LLM 只能输出预定义的几种 op，不能自由覆盖整个知识库
- **evidence 必填**：`source_id + 时间戳 + 原文引用`；Executor 检查引用是否真的在逐字稿里
- **版本冲突**：`update_note` 要带 `base_version`；如果人工刚改过，不能覆盖，要基于新版本重做
- **全量留痕**：`patches` 表保存 before/after、理由；`cm log` 看改动，`cm undo <patch>` 回滚
- **先看 diff**：刚启用时可以 `cm sync --review`，逐条确认「新建 2、改写 1、合并 1、链接 3」；稳定后再自动
- **人改的优先**：在 Obsidian 手动改过的卡片打 `manual` 标记，LLM 只能在其上提 patch，不能悄悄改回
- **source 不可改**：原始逐字稿 / 音频只读；LLM 改的只是知识层的 cards、links、questions

> 一句话：**LLM 负责“想怎么改”，Executor 负责“安全地改”，版本记录负责“能反悔”。**

---

## 4. 读取回路：基于知识库的助手

助手不是「再跑一次 RAG」，它读的是同一份已经由 Curator 整合过的知识状态。

### 4.1 它怎么回答

1. 问题 → `search_notes` → 读相关卡片（不是从原始逐字稿切片开始）
2. 卡片信息不够 → 沿着卡片上的 `evidence` 去 `read_source` 读原话
3. 回答格式固定：**结论 → 来自哪张卡 → 原文证据 / 时间戳**
4. 知识库没覆盖 → 明确说「没找到」，不拿模型常识硬答
5. 答不出的部分 → `add_question(text)` → 写进 questions → **下次整合时由 Curator 处理**

助手只有 4 个工具：

```text
search_notes(query)       读已整合的卡片（标题 / 正文 / 别名）
read_note(id)             读一张卡片
read_source(id, from, to) 核对原文
add_question(text)        把没覆盖的点记成问题
```

**助手只读不写**：除了 `add_question`，它不改任何卡片。它的回答本身不自动进知识库，避免「模型说了一遍就变成事实」。

### 4.2 可以回答的问题

- 「老师讲定积分和导数是什么关系？」→ 整合后的卡片 + 两讲的时间戳
- 「这两次课老师的说法一样吗？」→ 读两处证据；如果之前标了 conflict，会明确告诉你
- 「我这门课到目前为止学了什么？」→ 读 `map` 与卡片关系
- 「老师有没有讲过 X？」→ 搜卡片 + 原文；没有就明说
- 「拿这些内容出几道题考我」→ 基于覆盖范围生成，附出处；不算新知识写入

---

## 5. 数据存在哪、长什么样

### 5.1 文件

```text
课堂知识库/
├── sources/                       # 不可变：每讲逐字稿（带时间戳）+ 摘要
│   └── 高数/2026-12-22-第13讲-定积分.md
├── notes/                         # LLM 持续编辑的卡片（可以手改；有版本）
│   ├── 定积分.md
│   ├── 旋转体体积.md
│   └── ...
├── map.md                         # LLM 维护的课程目录 / outline
├── questions.md                   # 未答问题（可自动生成这个视图）
├── changelog.jsonl                # 每次改动：patch + reason + evidence
└── .cm/
    ├── kb.sqlite                  # sources / notes / edges / evidence / patches / questions / jobs / FTS
    └── config.toml
```

**没有预先写死的 `concepts/` 目录**。目录结构、卡片边界、卡片叫什么、怎么分类，都是整合过程中由 LLM 决定的；文件系统只提供容器。

### 5.2 最小 schema

| 表 | 字段（核心） |
| --- | --- |
| `sources` | id, course, date, title, sha256, path, digest |
| `notes` | id, title, kind, body_md, version, status, manual_lock |
| `edges` | from_id, to_id, relation, reason |
| `evidence` | note_id, source_id, ts_start, ts_end, quote |
| `patches` | id, source_id, payload_json, summary, status, applied_at, undone_at |
| `questions` | id, text, source_id?, status, created_from |
| `aliases` | old_note_id, new_note_id（合并后旧链接不悬空） |
| `jobs` | 任务/重试/状态 |

另外：`notes_fts` / `sources_fts`（SQLite FTS5，中文用 trigram）用于检索；embedding 是可选，真正要时才加，**仍然不需要向量数据库**。

### 5.3 卡片示例

```markdown
---
id: definite-integral
title: 定积分
kind: concept
version: 3
aliases: [黎曼积分]
updated: 2026-12-29
---

# 定积分

**一句话**：无限细分后求和取极限，是面积 / 累积量的统一表达。

## 定义与推导
……（由 LLM 跨讲次整合，原文证据见下）

## 应用
- 求曲边梯形面积
- 求旋转体体积 → [[旋转体体积]]（第15讲 00:04:10）

## 关系
前置：[[黎曼和]] · [[极限]]
后续：[[微积分基本定理]] · [[旋转体体积]]
对比：[[不定积分]]

## 证据
- 第13讲 00:12:34 —— “……”
- 第15讲 00:04:10 —— “……”

## 仍有疑问
- 第15讲老师说……，和第13讲的说法哪一个是考试要求？（question #12）
```

---

## 6. 还是轻量级

| 项目 | v0.2 |
| --- | --- |
| 形态 | 还是 **1 个 Python 包 + 1 个 CLI**；`cm sync` / `cm ask` / `cm log` / `cm undo` / `cm status` |
| 常驻服务 | 0 个；launchd 监测 `inbox`，跑完退出 |
| 存储 | Markdown + 1 个 SQLite；索引可删可重建；不需要图数据库 |
| 检索 | FTS5 + 目录；embedding 可选，不装向量库 |
| 模型 | 默认还是 Ollama Qwen3-4B；Curator 和 Assistant 只是两个 prompt / 两套工具；只用时加载 |
| LLM 调用 | 每次 `sync` 最多 6 次工具调用；单 worker，串行；无 Agent 框架，就是几十行 JSON 工具循环 |
| 代码变化 | `concepts.py`（固定抽取）换成 `curator.py`（读→想→patch）+ `executor.py`（校验/应用/版本）；之前的 SQLite、Vault、CLI、FTS 都可以复用 |
| UI | 还是 Obsidian 看知识库；CLI 提问；以后可加菜单栏或简单聊天框 |

---

## 7. 为什么这和普通知识库软件不一样

| | 传统 RAG 知识库 | 这个设计 |
| --- | --- | --- |
| 知识单位 | 文档切片 / embedding | LLM 编辑过的卡片 + 链接 + 证据 |
| 新文档进来 | 插入、切片、建索引 | **作为改动请求**：读旧知识 → 决定新建 / 改写 / 合并 / 链接 / 标冲突 |
| LLM 的角色 | 回答问题时生成文字 | **知识编辑 + 问答助手**（两个回路共用一份状态） |
| 结构 | schema 由人先定好 | 卡片边界、分类、目录由 LLM 在整合中长出来 |
| 新旧冲突 | 不知道 / 靠相似度 | 显式标记并并列两方来源 |
| 没学会的东西 | 永远不知道 | 助手答不出 → 问题卡 → 计入 next integration |
| 历史 | 覆盖更新 | 每次修改带理由、证据、版本，可撤销 |

---

## 8. 最小落地顺序

| 阶段 | 做什么 | 验收 |
| --- | --- | --- |
| **A · Curator 原型** | 读一个新讲次；给目录 + 3 个读工具 + propose_patches；实现 `create / update / link / flag_conflict`；`cm sync --review` 显示 diff；SQLite 版本表 | 拿 3 讲真实课：第一讲建卡，第二、三讲能**改到**旧卡，而不是只建新卡；每次改动有证据和时间戳 |
| **B · Assistant** | search_notes / read_note / read_source / add_question；回答带引用、不会就承认 | 问 10 个问题，回答引用的 note 与时间戳全部对得上；答不出会留 question |
| **C · 合并与重排** | merge / split / map 重排；`cm undo`；launchd 自动跑；周度整理 | 重复概念不会越积越多；`定积分` 卡片能呈现跨讲次的综合视图 |
| **D · 可选** | embedding；Anki 生成；简单聊天 UI；导出 / 分享 | 用得上再加 |

**先手工 + review 跑通 A→B，再自动化。** 不建议一上来就让 LLM 无审改全库。

---

## 9. 需要你拍板

- 这个方向对不对：**LLM 有读旧知识 / 改知识库 / 留问题 / 下次补 的回路**，而不是只在新讲内部生成内容。
- 我建议先用「一讲真实课 + 两个已有概念」做 Curator 的小原型：看它是否真的会合并、改写旧卡片。
- 若方向 OK，我下一步先把 **patch schema、卡片模板、Curator 提示词与 `cm sync --review` 的 diff 界面**写出来，再动代码。

> 我个人的判断：这条路才是你真正想要的产品；也恰好是轻量的——重的不是代码，是模型，而模型本来就是按需启动的。
