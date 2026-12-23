# coursemind · LLM 整合型课堂知识库（v0.5 原生应用）

原生 macOS 应用（SwiftUI）+ 本地 Python 知识引擎：不是浏览器页面，也不是 Electron。

这不是「把讲次切成 chunk 再 RAG」的文档库。每次来一份新讲次，LLM 会先读已有知识目录、用工具翻旧卡片，再提出一组**对知识库的改动**（新建 / 改写 / 合并 / 链接 / 标冲突 / 提问）；一个很薄的 Executor 校验证据后应用。**课件（PPTX / PDF 等）可以作为附件挂在讲次或卡片下**，Curator 会同时读「课件 + 上课逐字稿」再整合。

> 设计稿：[v0.2 设计文档](docs/design/课堂知识库-LLM整合版方案.md) · [架构图](docs/design/课堂知识库-LLM整合架构.png)

---

## 已经跑通的东西（本机实跑）

这台 Mac（Apple M5 / 16 GB / macOS 26）上，用本地 **Qwen3-4B-Instruct-2507-4bit（MLX）** 跑过：

1. **初始知识库**：2 张已有卡片「定积分」「黎曼和」（脚本 seed，带第 13 讲引文与时间戳）。
2. **第 15 讲 + 课件一起整合**：`cm import` 讲次 → `cm attach lecture-15 课件.pptx` → `cm sync`。
   - Curator 读完 6 页课件和逐字稿后，把 `定积分` **v1 → v2**，在「应用」里补上旋转体体积；证据里**同时有逐字稿原话和课件原话**，例如 `[att-f79f724c3e slide 4] “绕 x 轴：V = π∫ₐᵇ [f(x)]² dx”`。
   - 同一轮 `sync` 还处理了 inbox 中剩下的第 14 讲：`定积分` **v2 → v3**，补上线性性质、区间可加性、比较性质、积分中值定理。
3. **课件问答**：问「课件里关于绕 y 轴旋转的易错提醒是什么？」→ 助手 `search_notes` → `read_note` → `read_attachment` 读课件 → 回答并引用 `[att-f79f724c3e slide 5]`。
4. **不编造**：问「旋转体侧面积怎么求？」→ 搜索 0 命中 → 助手诚实说「知识库里没有」→ 自动写入问题清单。
5. **审查 / 回滚**：`--review` 先显示 diff；每次 patch 有 before 快照；`cm undo` 回滚最近一次应用，并把 source 放回 pending。

当前 demo 状态：3 个讲次 source、2 张卡片（定积分 v3 / 黎曼和 v1）、13 条证据（其中 1 条来自课件）、3 条链接、**1 个附件（6 页 / 6 块）**、1 个未答问题。

实际日志（未编辑）：
- [第15讲（带课件）+ 第14讲整合](docs/demo/lecture-15-14-sync.log)
- [课件问答](docs/demo/ask-slides.log)
- [普通问答](docs/demo/ask-answer.log)
- [未覆盖问题的问答](docs/demo/ask-gap.log)
- [附件列表](docs/demo/attachments.txt)

---

## 原生 macOS 应用（主界面）

![原生界面 · 知识卡片](docs/screenshots/native-01-notes.png)

双击项目里的 `课堂知识库.app`，或：

```bash
cd coursemind
.venv/bin/cm app        # 等价于 open 课堂知识库.app
```

- **SwiftUI 原生窗口**：没有浏览器窗口，没有 Electron；数学公式用应用内 WKWebView + 本地 KaTeX 排版（离线、不是浏览器窗口）
- App 启动时如果本地后端没在运行，会自动用项目里的 `.venv/bin/python` 拉起本地 JSON 服务（仅监听 `127.0.0.1:8765`）；退出 App 时，如果这个后台服务是它启动的，会一起关掉
- 三个页签：
  - **知识卡片**：卡片墙；点卡片弹出原生 sheet → 正文、逐字稿/课件证据、相关链接、冲突、未答问题、附件；底部还有「仍待解决」和「最近改动」
  - **讲次与课件**：导入 `.md` 讲次、给讲次挂课件、查看课件提取文字；待整合讲次点「开始整理」→ 本地 LLM → **diff sheet → 应用改动 / 放弃**
  - **问知识库**：对话式提问，回答下面显示用过的工具，答不出的会记进问题清单
- 当前是 Apple Silicon + macOS 14+ 的本机编译 app；界面源文件在 `app/Sources/*.swift`，修改后运行 `bash app/build.sh` 重新构建；图标由 `app/make_icon.py` 生成

原生界面截图：[知识卡片](docs/screenshots/native-01-notes.png) · [讲次与课件](docs/screenshots/native-02-sources.png) · [卡片详情](docs/screenshots/native-03-card-detail.png) · [问知识库](docs/screenshots/native-04-ask.png) · [课件文字](docs/screenshots/native-05-attachment-text.png) · [整合 diff](docs/screenshots/native-06-review-diff.png)

> `cm web` 仍保留为后端（原生 app 内部会用它）和可选的浏览器调试界面（`docs/screenshots/01-notes.png` 等截图）；主界面是上面的原生 app。

---

## 一分钟看结果

```bash
cd coursemind

# 原生应用（主界面）
.venv/bin/cm app

# 命令行也可以
.venv/bin/cm --config demo/cm.toml status
.venv/bin/cm --config demo/cm.toml attachments
.venv/bin/cm --config demo/cm.toml show definite-integral
.venv/bin/cm --config demo/cm.toml log
.venv/bin/cm --config demo/cm.toml ask "课件里关于绕 y 轴旋转的易错提醒是什么？"
.venv/bin/cm --config demo/cm.toml questions
```

`demo/notes/definite-integral.md` 里可以看到课件证据；`demo/attachments/att-f79f724c3e/` 是原始课件的副本。

### 重放 demo

```bash
.venv/bin/python scripts/reset_demo.py
# 此时：第13讲已导入 + 种子卡片两张
.venv/bin/cm --config demo/cm.toml import "demo/inbox/lecture-15-定积分的应用.md"
.venv/bin/cm --config demo/cm.toml attach lecture-15 "demo/courseware/lecture-15-旋转体体积.pptx"
.venv/bin/cm --config demo/cm.toml sync --review
```

`sync` 会处理待处理的第 15 讲，并扫描 inbox 里剩下的第 14 讲。`--review` 先打印纯文本 diff 再问 y/N（默认行为）；非交互环境只显示 diff 不应用。加 `--yes` 直接应用。`--verbose` 可以看到模型每一次工具调用。

`demo/courseware/lecture-15-旋转体体积.pptx` 是 `scripts/make_demo_slides.py` 生成的**模拟课件**（与模拟讲次配套，不是真实课堂材料）。

---

## 课件 / 附件（v0.3 新增）

### 怎么用

```bash
# 1) 先让数据条目存在：讲次用 import / sync；卡片用 create/update 得到
.venv/bin/cm --config demo/cm.toml import "demo/inbox/lecture-15-定积分的应用.md"

# 2) 把课件挂在「讲次 source」下（推荐：老师这一讲的 PPT/PDF）
.venv/bin/cm --config demo/cm.toml attach lecture-15 "demo/courseware/lecture-15-旋转体体积.pptx"

# 或者：把补充材料挂在「知识卡片 note」下
.venv/bin/cm --config demo/cm.toml attach --note definite-integral formula-sheet.pdf

# 查看 / 指定讲次
.venv/bin/cm --config demo/cm.toml attachments
.venv/bin/cm --config demo/cm.toml attachments lecture-15

# 3) sync：Curator 会把该讲次的课件正文 + 逐字稿一起读
.venv/bin/cm --config demo/cm.toml sync --review
```

- `cm attach <owner_id> <files...>` 会先按讲次 source 找，再按卡片 note 找；有歧义时用 `--source` / `--note`。
- **给已经处理完的 source 新挂附件，会自动把它放回 pending**；下一次 `cm sync` 会重新整合这一讲（以目前的知识库为起点）。
- 同一个 owner 重复上传同一内容幂等（按 sha256 去重）。
- 支持：**PPTX、PDF、DOCX、TXT、MD**。`.ppt/.doc` 旧格式请先转成 `.pptx/.docx`；图片 / 扫描件 OCR 还没接。

### 提取出来长什么样

- PPTX：逐页取文本框、表格、组内形状，顺带取演讲者备注 → 每页一个 block，`locator = slide 3`。
- PDF：逐页 `extract_text()` → `locator = page 2`。
- DOCX/TXT/MD：按段落切成 3000 字左右的 blocks，`locator = part 1`。
- 原文文件复制到 `attachments/<att-id>/<filename>`；提取文字存 `attachment_blocks` 表。
- **扫描版 PDF / 图片**目前无法读；会保存附件并标 `status=empty`（`cm attach` 会警告「未提取到文字」）。
- 每个附件的提取正文在 `cm sync` 时进入 Curator 的「【本讲课件 / 附件】」上下文，受 `max_attachment_chars` 限制；过长可再用 `read_attachment(attachment_id, from_block, to_block)` 读。
- `read_note` 会返回卡片自己的 `attachments` 清单，Curator / 助手都可以用 `read_attachment` 读；**讲次级附件**在初始上下文里给 Curator，不需要它主动找。

### 课件也可以当证据

证据现在有两种来源（`evidence` 的 `source_id` / `attachment_id` **二选一**）：

```json
{"source_id":"lecture-15","quote":"逐字稿原话"}
{"attachment_id":"att-f79f724c3e","quote":"课件原文，例如：绕 y 轴时，圆盘半径是 x = g(y)，不是 f(x)"}
```

- `quote` 必须在该页/该幻灯片的提取文字里**原样找得到**（忽略标点、空白和大小写）；`locator`（slide/page）由系统自动定位并写入。
- 如果模型把课件原话误写成 `source_id`，但这句话恰好在这讲的附件里，系统会**自动把它改路由到附件证据**（不会再错杀）；找不到才返回错误让它修正。
- 助手引用课件的格式：`[att-f79f724c3e slide 5]`。如果模型错写成 `[note-id slide 5]`，而该 note 的附件证据正是这个幻灯片，会自动纠正。
- 助手工具已支持 `read_attachment`；`cm ask`、`cm sync --verbose` 会显示它读了哪一页。

相关代码：`cm/attachments.py`（提取 + attach）、`cm/store.py` 的 `attachments` / `attachment_blocks`（schema 带旧库自动迁移）、`cm/ops.py` 的 evidence 校验、`cm/curator.py` 的附件上下文与 `read_attachment`、`cm/assistant.py` 的引用修复。

---

## 它怎么整合一张新卡

```text
新讲次（摘要 + 带时间戳逐字稿 + 【本讲课件 / 附件】按页文字）
        │
        ▼
【Curator · LLM】  读目录 → search_notes → read_note → read_source / read_attachment
        │          提出 KnowledgePatch（JSON）
        ▼
【Executor · 确定性】校验 evidence（逐字稿或课件原话必须找得到）→ 应用 → 版本 + 快照 + 索引
        │
        ▼
【知识状态】 notes + edges + evidence + conflicts + questions + aliases + attachments
        │
        ▼
【Assistant · LLM】 search_notes → read_note → read_source / read_attachment → answer（带引用）
        │
        └── 答不出的 → add_question → 下一次整合时处理
```

**几条关键规则（都已实现）：**

- **必须读旧卡**：Curator 必须 `read_note` 过至少一张已有卡片，才允许 `propose_patches`。只做一次空搜索不算。
- **整合守卫**：如果已有卡片、但提出的 ops 只有 `create_note` / `link` 而没有 `update_note` / `merge_notes`，系统会先打回：让它再考虑「新讲是不是某张旧卡的应用/补充」。确认是全新主题时才放行。
- **证据必须可核对**：`quote` 必须能在逐字稿或课件提取文字里找到（忽略标点、空白和大小写）；找不到就拒绝，并把错误回给模型让它修正。不接受省略号。`create_note` / `update_note` 至少一条 evidence，`flag_conflict` 至少两条。
- **版本冲突**：`update_note` / `merge_notes` 必须带 read_note 返回的 `base_version`；对不上就拒绝。
- **不改证据**：sources / segments / attachment_blocks 不可改；LLM 只能改 notes / edges / conflicts / questions。
- **合并保留旧链接**：`merge_notes` 会迁移 evidence、edges、questions，把旧 id 写进 `aliases`，老链接不悬空。
- **可审、可回滚**：`cm sync` 先 `preview_ops`（事务里试跑再回滚）给出 diff；同意后 `commit_ops` 再校验应用，保留 before 快照；`cm log` / `cm undo`（只允许撤销最近一次 applied patch，撤销后 source 回到 pending 可重跑）。

### 支持的 op

| op | 作用 |
| --- | --- |
| `create_note` | 新建卡片（必有 evidence） |
| `update_note` | 改写 / 补充旧卡（全量 `new_body` + `base_version`） |
| `link` | 有向关系（前置/应用/对比/相关…） |
| `flag_conflict` | 保留两方说法 + 两边证据 |
| `add_question` | 未解问题 |
| `merge_notes` | 把重复卡并入主卡（迁移证据/链接/问题，旧 id 变 alias） |

`split_note` / LLM 重排 `map.md` 还没实现（见「限制」）。

---

## 讲次文件格式（当前的输入边界）

```markdown
---
source_id: lecture-15
course: 高等数学
title: 第15讲 定积分的应用：旋转体体积
date: 2026-12-29
---

## 摘要
可选的一段摘要。

## 逐字稿
[00:00:00] 第一段……
[00:00:25] 第二段……
[00:01:20] ……
```

- `source_id` 建议用 ASCII 字母数字、`-`、`_`；逐字稿每行 `[HH:MM:SS]` 开头。
- 当前**尚未接入真实录音 / 转写**。这个原型从「已有逐字稿的 Markdown」开始，下一步才是把 Earnote 导出或 FunASR/whisper 转写结果接成这个格式。示例讲次与模拟课件是假的数据。
- **SQLite 是当前主存**；`notes/*.md` 是自动生成的 Obsidian 视图（**目前单向**：手工改 `.md` 暂不回写，重新 `write_views` 会被覆盖）。附件原件仍单独存在 `attachments/`。

---

## 配置

`cm.toml`：

```toml
[paths]
root = "."

[llm]
provider = "mlx"          # mlx | ollama | openai
model = "../models/Qwen3-4B-Instruct-2507-4bit"
max_tokens = 1800
temperature = 0.2
max_tool_calls = 8

[retrieval]
top_k = 6
max_lecture_chars = 14000
max_attachment_chars = 8000
```

三种 provider：

- **mlx**（本机已配好）：`model` 是本地 MLX 模型目录；不联网。需要 `.venv` 里的 `mlx-lm`。
- **ollama**：`provider = "ollama"`，`model = "qwen3:4b"`，`base_url = "http://127.0.0.1:11434/v1"`，走 OpenAI 兼容接口。
- **openai**：任意 OpenAI 兼容服务；`base_url` 改为服务地址，环境变量名写在 `api_key_env`（默认 `CM_API_KEY`）。

模型只在 `sync` / `ask` 时启动；没有常驻服务。MLX 在本机加载 Qwen3-4B 约 2 秒。

### 从头建一个新知识库

```bash
.venv/bin/cm init          # 写 ./cm.toml + 空库；或者 cm --config ~/my-kb/cm.toml init
# 编辑 cm.toml 的 llm 部分；把讲次 .md 放进 inbox/
.venv/bin/cm --config ~/my-kb/cm.toml import lecture-15.md
.venv/bin/cm --config ~/my-kb/cm.toml attach lecture-15 slides.pptx
.venv/bin/cm --config ~/my-kb/cm.toml sync --review
```

`cm init` 写入的默认配置是 Ollama；要用本机 MLX，把 demo 的 `[llm]` 三行抄过去即可。

### 从零搭环境（当前工作区已经装好）

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest mlx-lm python-pptx pypdf python-docx
# 已下载：models/Qwen3-4B-Instruct-2507-4bit（约 2.1 GB）
```

重新下载模型（走 hf-mirror；HF_HOME 设到 workspace 里避免写 ~/.cache）：

```bash
HF_ENDPOINT=https://hf-mirror.com HF_HOME="$PWD/.hf_home" HF_HUB_DISABLE_XET=1 \
.venv/bin/python - <<'EOF'
from huggingface_hub import snapshot_download
snapshot_download("mlx-community/Qwen3-4B-Instruct-2507-4bit",
                  local_dir="models/Qwen3-4B-Instruct-2507-4bit")
EOF
```

---

## 命令

| 命令 | 作用 |
| --- | --- |
| `cm app` | 打开原生 macOS 应用（课堂知识库.app） |
| `cm web [--port 8765] [--host 127.0.0.1] [--no-open]` | 启动本地后端 / 可选浏览器调试界面（原生应用内部会用它） |
| `cm init [--force]` | 写配置、建空库、目录 |
| `cm import FILES...` | 只导入讲次（不跑 Curator）；方便先 import 再 attach 课件 |
| `cm attach OWNER_ID FILES... [--note\|--source] [--title]` | 给讲次或卡片上传附件（PPTX/PDF/DOCX/TXT/MD） |
| `cm attachments [OWNER_ID]` | 查看附件（owner、页/块数、状态） |
| `cm sync [FILES...] [--review] [--yes] [-v]` | 导入 inbox/指定讲次 → Curator（含课件）→ diff → 应用 |
| `cm ask "问题" [-v]` | 基于知识库的助手，带引用回答；没覆盖会写入问题 |
| `cm status` | 统计 + 卡片列表 + 最近 patch |
| `cm show NOTE_ID` | 看一张卡的正文/证据/链接/冲突/附件 |
| `cm log [--limit N]` | patch 记录 |
| `cm undo [PATCH_ID]` | 撤销最近一次 applied patch；source 回到 pending |
| `cm questions` | 未答问题 / 冲突 |
| `cm reindex` | 重建 FTS 与 Markdown 视图 |

全局选项：`--config PATH` 可以放在命令前或后；不写时读 `$CM_CONFIG` 或 `./cm.toml`。

---

## 代码结构

```text
cm/
  cli.py         命令行 (init/import/attach/attachments/sync/ask/log/undo/...)
  config.py      cm.toml → Config
  sources.py     讲次 Markdown 解析 / 时间戳 / 引文定位 / import
  attachments.py 课件提取（pptx/pdf/docx/text）+ attach_file + 附件上下文
  store.py       SQLite schema + 旧库迁移、FTS、catalog、snapshot/restore
  ops.py         六种 op 的校验 + 事务式 apply/preview + commit/undo（逐字稿 or 附件证据）
  curator.py     Curator 工具回路 + 整合守卫 + read_attachment
  assistant.py   助手工具回路 + 引用纠正
  review.py      给人类看的 diff
  vault.py       生成 notes/*.md、map.md、questions.md、changelog.md
  llm.py         provider：MLX / OpenAI-compatible + 容错 JSON 提取（修 LaTeX 反斜杠）
  web.py         本地 HTTP 服务 + JSON API（state / note / attach / import / preview / apply / ask）
  web_assets/    可选的浏览器调试界面（index.html + style.css + app.js）
app/
  Sources/       SwiftUI 原生界面（CourseMindApp / AppState / NotesView / SourcesView / AskView / …）
  Info.plist.template  CMProjectRoot 指向项目目录
  build.sh       编译 课堂知识库.app
  make_icon.py   生成 AppIcon.icns
课堂知识库.app    已编译好的原生应用（arm64，macOS 14+）
scripts/
  reset_demo.py
  make_demo_slides.py
tests/           23 个 pytest（含附件 / 迁移 / 引用纠正 / Web API / 安全边界）
demo/            demo 知识库 + inbox 讲次 + courseware 模拟课件
docs/demo/       实跑日志
docs/screenshots/ 原生界面 + 旧浏览器调试界面的截图
```

运行测试：

```bash
.venv/bin/python -m pytest -q   # 23 passed
```

测试覆盖：解析、引文定位、view 生成、preview 不落地、校验失败回滚、版本冲突、证据必填、merge + alias + undo、Curator 工具回路、Assistant 工具回路、课件提取（PPTX/PDF）、附件证据校验、source_id→附件自动改路由、引用纠正、旧 evidence schema 迁移、本地 Web API（state / note / attach / attachment）。
界面流程另用 headless Edge + Playwright 实际点过浏览器版；原生 app 用自身截图冒烟测试过：卡片列表、讲次/课件、卡片 sheet、课件文字 sheet、问知识库回答、整合 diff sheet（`docs/screenshots/native-*.png`）。

---

## 许可证与安全（开源前已检查）

- 本项目自有代码：**MIT**，见 [LICENSE](LICENSE)。
- 第三方组件与模型：见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)（KaTeX 0.19.1 已随 app 离线打包，MIT；模型不随仓库分发）。
- 安全边界、威胁模型和已知限制：见 [SECURITY.md](SECURITY.md)。
- 已做的加固：本地服务只允许 loopback；`/api/*` 做 `Host` 白名单、同源 `Origin` 校验、JSON 端点 `Content-Type: application/json` 校验；附件下载做目录穿越检查；上传文件名只取 basename 并限 100 MB；上传格式白名单；模型内容按不可信文本转义后渲染（网页转义；原生 WKWebView 只加载内置页面 + CSP + KaTeX `trust:false`）。
- **不要提交**：`.venv/`、`models/`、`.build/`、`*.app/`（编译后的 app 的 Info.plist 含本机路径）、`.cm/` 与 `demo/` 下生成的 DB/笔记/附件、`.env` 或任何 key。`.gitignore` 已排除这些；千万别把真实课堂录音/同学信息或 API key 推到公开仓库。

---

## 当前限制 / 下一步

1. **没有录音 / ASR**：当前只吃 `[HH:MM:SS]` 逐字稿 Markdown。下一步接 Earnote 导出，或 FunASR/SenseVoice/Whisper。实时字幕、系统内录不在这个原型里。
2. **课件只做文字提取**：不做版面理解，不读图片、图表数值、动画或少见对象；扫描版 PDF / 图片 OCR 未接。PPTX 读文本框、表格、备注；PDF 逐页 text；准确度取决于原文件。
3. **SQLite 主存，Markdown 只是视图**：手改 `.md` 暂不回写（见上）。
4. **`split_note` 未实现**；`map.md` 是自动派生视图，还不是 LLM 重排；embedding 未实现；`cm ask` 单轮问答，不保存会话。
5. **`undo` 只允许撤销最近一次 applied patch**（整库快照式，不是 per-op 逆向：会一并回滚之后由 `ask` 追加的问题；撤销后 source 回 pending 可重跑）。
6. **只测过 Qwen3-4B + 模拟课 + 模拟课件**。真实课堂、长讲次（超过 14000 字符会截断逐字稿上下文；课件超过 8000 字会被截断，可用 `read_attachment` 继续读）和 Ollama/远端联调还没做。
7. 单用户单进程原型：没有并发锁、权限系统、手机端。原生界面操作是阻塞式请求（整理一讲可能要等 1–3 分钟，有遮罩）；原生 app 里还不能编辑卡片正文、不能撤回单条 diff。公式由本地 KaTeX（离线资源，WKWebView 仅用于富文本排版，不是浏览器窗口）渲染 `$…$` / `$$…$$` / `\(…\)` / `\[…\]`；diff 预览仍是源 Markdown 文本。原生 app 依赖项目目录内的 `.venv` 与 `demo/cm.toml`（编译时写入 Info.plist 的 `CMProjectRoot`），换目录后需重新 `bash app/build.sh`。
8. **LLM 会犯错**：所以所有改动都要过 evidence 校验和版本；认真使用时先 `--review`，别直接 `--yes` 跑一学期。

下一步建议：
- 把一份**真实课程**的逐字稿 + 真实课件放进 `demo/inbox/` / `demo/courseware/` 跑一遍；
- 接 Earnote 导出 adapter → 全自动 `sync`；再做图片/扫描件 OCR、手工编辑回写、split / map 重排。
