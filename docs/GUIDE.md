# 使用与设计细节

这是 coursemind 的详细参考，补充 [README](../README.md) 中的简要说明：课件附件、整合流程、讲次格式、配置、命令行和代码结构。

## 录音转文字（Qwen3-ASR）

课堂录音可以直接在原生 app 里转写：**讲次与课件 → ＋ 导入录音**，选音频 / 视频，确认标题、课程与日期，然后点「开始转写」。转写完成后会生成 `inbox/<source_id>.md` 并立即导入为**待整合**讲次，接下来可以照常挂课件、点「开始整理」。

命令行走同一条路径：

```bash
.venv/bin/cm --config demo/cm.toml transcribe path/to/课堂录音.m4a \
  --title "第16讲 定积分的应用" --course "高等数学" --date 2026-12-23

# 常用选项
# --id lecture-16     指定 source_id（默认按文件名：第16讲 / lecture-16 → lecture-16）
# --language English  指定语言（默认取 asr.language；auto = 自动识别）
# --model PATH        覆盖 asr.model（Hugging Face 模型名或本地目录）
```

- 支持音频：WAV / M4A / MP3 / AAC / FLAC / OGG / Opus / AIFF / CAF；也支持 MP4 / MOV / M4V / WebM（要求有 ffmpeg）。
- 依赖：`mlx-qwen3-asr`（Qwen3-ASR 的 MLX 实现，Apple Silicon + Metal）以及 `imageio-ffmpeg`（非 WAV 解码）。`pyproject.toml` 的 `asr` extra 会一起装好：
  ```bash
  .venv/bin/pip install -e '.[asr]'
  ```
  如果环境里没有 ffmpeg，macOS 自带的 `afconvert` 仍可处理常见的 M4A / MP3 / WAV。
- 模型不随仓库分发。默认配置用 `Qwen/Qwen3-ASR-1.7B`（约 4.7 GB，Apache-2.0）；demo 配置指向 `models/Qwen3-ASR-1.7B`。可提前下载到本地：

  ```bash
  HF_ENDPOINT=https://hf-mirror.com HF_HOME="$PWD/.hf_home" HF_HUB_DISABLE_XET=1 \
  .venv/bin/python - <<'PY'
  from huggingface_hub import snapshot_download
  snapshot_download("Qwen/Qwen3-ASR-1.7B", local_dir="models/Qwen3-ASR-1.7B")
  PY
  ```

  若直接使用 Hugging Face 模型名，第一次转写会自动下载。需要更小、更快时可在 `[asr] model` 切回 `Qwen/Qwen3-ASR-0.6B`（约 1.9 GB）；默认用 1.7B 以换取更稳的中文识别。

- 时间戳：Qwen3-ASR 会在低能量处把长录音切成约 30 秒的 chunk，每条 `[HH:MM:SS]` 记录这一段的开始时间，逐字稿直接进入现有证据定位流程。没有启用逐词 forced-aligner，也还没有说话人分离（上游可接 pyannote，但需要额外的模型授权和 HF token）。
- 转写全程在本机进行，不走网络（首次拉模型除外）。原生 app 把用 NSOpenPanel 选中的**本地文件路径**发给回环服务 `/api/transcribe`；该接口也有 Host / Origin / JSON Content-Type 防护，只接受已知的媒体扩展名。转写在浏览器调试界面没有按钮。

配置文件里对应的段落：

```toml
[asr]
provider = "qwen3-asr"
model = "../models/Qwen3-ASR-1.7B"   # 相对于 cm.toml 所在目录；也可写 HF 模型名
language = "Chinese"                  # 留空 / "auto" = 自动识别
```

不带 `[asr]` 的旧配置也能用：默认 `provider=qwen3-asr`、`model=Qwen/Qwen3-ASR-1.7B`、`language=Chinese`。

## 随心记（录音时间轴笔记）

在原生 app 的「讲次与课件」里，每张讲次卡都有 **逐字稿 / 随心记**。打开后可以：

- 播放 / 暂停保存下来的课堂录音，拖动进度条或点击任意逐字稿时间戳定位；
- 写下自己的理解、疑问或老师补充，点「记下」；
- 如果已经输入了文字，会以开始输入时的播放位置作为锚点；也可以点逐字稿时间戳锁定到那一行；
- 每条随心记显示 `[HH:MM:SS]`，点时间可回到录音对应位置，支持删除。

录音在 `cm transcribe` 成功后会复制到 `recordings/<source_id>.<ext>`（已 git-ignore，只留本机）。原生 app 用 `AVPlayer` 播放；没有录音的 .md 讲次仍然可以点时间戳添加随心记。

**随心记不是课堂原文**：它存在 SQLite 的 `source_notes` 表（`id, source_id, time_ms, text, created_at`），不进入 `segments`、不计入证据，也不会被 Curator 当作逐字稿引文。API：

- `GET /api/source?id=<source_id>` — 讲次详情：逐字稿 segments、随心记 notes、`audio_path`
- `POST /api/source/note` — JSON `{source_id,time_ms,text}` 添加
- `POST /api/source/note/delete` — JSON `{id}` 删除

这三个接口都在本地回环服务上，沿用 Host / Origin / Content-Type 保护。

---

## 课件 / 附件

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
- 课堂录音可以用上文的 `cm transcribe` 在本机自动转写成这个格式；也可以手写，或从其他转写工具导出后整理成该格式。示例讲次与模拟课件是合成数据。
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

[asr]
provider = "qwen3-asr"
model = "../models/Qwen3-ASR-1.7B"
language = "Chinese"
```

三种 LLM provider：

- **mlx**：`model` 是本地 MLX 模型目录；不联网。需要 `.venv` 里的 `mlx-lm`。
- **ollama**：`provider = "ollama"`，`model = "qwen3:4b"`，`base_url = "http://127.0.0.1:11434/v1"`，走 OpenAI 兼容接口。
- **openai**：任意 OpenAI 兼容服务；`base_url` 改为服务地址，环境变量名写在 `api_key_env`（默认 `CM_API_KEY`）。

LLM 只在 `sync` / `ask` 时启动；录音转写模型只在 `transcribe`（或原生 app 的「导入录音」）时启动。没有常驻模型服务。MLX 在本机加载 Qwen3-4B 约 2 秒。

### 从头建一个新知识库

```bash
.venv/bin/cm init          # 写 ./cm.toml + 空库；或者 cm --config ~/my-kb/cm.toml init
# 编辑 cm.toml 的 llm 部分；把讲次 .md 放进 inbox/
.venv/bin/cm --config ~/my-kb/cm.toml import lecture-15.md
.venv/bin/cm --config ~/my-kb/cm.toml attach lecture-15 slides.pptx
.venv/bin/cm --config ~/my-kb/cm.toml sync --review
```

`cm init` 写入的默认配置是 Ollama；要用本机 MLX，把 demo 的 `[llm]` 三行抄过去即可。

### 从零搭环境

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[asr]' pytest mlx-lm python-pptx pypdf python-docx
# 已下载：models/Qwen3-4B-Instruct-2507-4bit（约 2.1 GB）和 models/Qwen3-ASR-1.7B（约 4.7 GB）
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
| `cm transcribe AUDIO [--title ...] [--course ...] [--date ...] [--id ...]` | 本机录音转写 → 带时间戳讲次 md → 待整合 |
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
  transcribe.py  录音转文字：Qwen3-ASR / 格式转换 / 时间戳 markdown
  web.py         本地 HTTP 服务 + JSON API（state / note / attach / import / transcribe / preview / apply / ask）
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
tests/           28 个 pytest（含附件 / 录音转写 / 随心记 / 迁移 / 引用纠正 / Web API / 安全边界）
demo/            demo 知识库 + inbox 讲次 + courseware 模拟课件
docs/demo/       实跑日志
docs/screenshots/ 原生界面 + 旧浏览器调试界面的截图
```

运行测试：

```bash
.venv/bin/python -m pytest -q   # 28 passed
```

测试覆盖：解析、引文定位、view 生成、preview 不落地、校验失败回滚、版本冲突、证据必填、merge + alias + undo、Curator 工具回路、Assistant 工具回路、课件提取（PPTX/PDF）、附件证据校验、source_id→附件自动改路由、引用纠正、旧 evidence schema 迁移、本地 Web API（state / note / attach / attachment）。
界面流程另用 headless Edge + Playwright 实际点过浏览器版；原生 app 用自身截图冒烟测试过：卡片列表、讲次/课件、卡片 sheet、课件文字 sheet、问知识库回答、整合 diff sheet（`docs/screenshots/native-*.png`）。

---

返回 [README](../README.md) · [安全说明](../SECURITY.md)
