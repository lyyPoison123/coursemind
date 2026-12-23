# coursemind

**把一学期的课，整理成会持续更新的知识网络。**

Coursemind 是一个本地优先的 macOS 课堂知识库。导入课堂录音或带时间戳的逐字稿（可附 PPTX / PDF 等课件），本机 LLM 会先读懂已有知识卡片，再提出补充、改写、合并、链接、标注冲突或待答问题；每条结论都经过证据校验，先看 diff，再决定是否应用。

它不是把讲次切块做 RAG：新讲会主动和旧卡片比较、修改、建立联系。每条结论都能回到逐字稿时间戳或课件原文。

![coursemind 原生应用 · 知识卡片](docs/screenshots/native-01-notes.png)

## 功能

- **原生 macOS 应用** — SwiftUI 窗口，包含知识卡片、讲次与课件、问知识库三个页签。点开卡片可看正文、证据、相关链接、冲突、问题与附件；不需要浏览器。
- **录音转文字** — 在原生 app 里点「导入录音」，或运行 `cm transcribe`：本机 Qwen3-ASR（MLX）把课堂录音 / 视频转成带时间戳的逐字稿，并自动进入「待整合」。
- **随心记** — 打开一节讲次的「逐字稿 / 随心记」：听课堂录音、点击任意逐字稿时间，随时在正在听的位置记下自己的理解、疑问或老师强调的重点。
- **LLM 编辑知识，而非只做摘要** — 新讲可以更新旧卡片、合并重复概念、建立关系，也可以把学不懂的地方记成「仍待解决」。
- **证据可核对** — 引用必须能在逐字稿或课件正文中逐字找到；支持时间戳定位（如 `00:01:20`）和幻灯片定位（如 `slide 5`）。
- **课件参与整合** — 支持 PPTX、PDF、DOCX、TXT、MD 附件。课件既可挂在一讲下，也可以挂在单张卡片上。
- **可审阅、可回滚** — 整合结果先以 diff 展示，确认后才写入；每次改动保留快照，`cm undo` 可以撤销最近一次应用。
- **本地优先** — 支持 MLX 本地模型、Ollama 和 OpenAI 兼容服务；自带的数据层、Markdown 视图与附件都留在本机。应用不会发送遥测。
- **离线数学公式** — 卡片正文和问答支持 LaTeX（`$…$`、`$$…$$`、`\(…\)`、`\[…\]`），由随应用打包的 KaTeX 排版。

更多截图：[讲次与课件](docs/screenshots/native-02-sources.png) · [导入录音](docs/screenshots/native-08-transcription-setup.png) · [随心记](docs/screenshots/native-09-shuyinji.png) · [卡片详情](docs/screenshots/native-03-card-detail.png) · [问知识库](docs/screenshots/native-04-ask.png) · [课件文字](docs/screenshots/native-05-attachment-text.png) · [整合 diff](docs/screenshots/native-06-review-diff.png)

## 快速开始

**环境**：macOS 14+（Apple Silicon）、Python 3.11+。本地推理使用 `mlx-lm`；录音转写使用 `mlx-qwen3-asr`（Qwen3-ASR）；也可以改用 Ollama / OpenAI 兼容接口。

```bash
git clone https://github.com/lyyPoison123/coursemind.git
cd coursemind

python3 -m venv .venv
.venv/bin/pip install -e '.[asr]' mlx-lm python-pptx pypdf python-docx

# 模型不随仓库分发：Qwen3-4B-Instruct-2507-4bit 和 Qwen3-ASR-1.7B 下载到 models/ 对应目录
# 下载命令见 [使用与设计细节](docs/GUIDE.md)
```

跑一遍自带的模拟课堂 demo（示例讲次与课件均为合成数据）：

```bash
.venv/bin/python scripts/reset_demo.py
.venv/bin/cm --config demo/cm.toml import "demo/inbox/lecture-15-定积分的应用.md"
.venv/bin/cm --config demo/cm.toml attach lecture-15 "demo/courseware/lecture-15-旋转体体积.pptx"
.venv/bin/cm --config demo/cm.toml sync --review

.venv/bin/cm app        # 打开原生应用
```

要建立自己的知识库：

```bash
.venv/bin/cm --config ~/my-kb/cm.toml init
# 编辑 cm.toml 的 [llm] 与 [asr] 配置
.venv/bin/cm --config ~/my-kb/cm.toml import path/to/lecture.md
.venv/bin/cm --config ~/my-kb/cm.toml sync --review
```

也可以直接从课堂录音开始：

```bash
.venv/bin/cm --config demo/cm.toml transcribe path/to/录音.m4a \
  --id lecture-16 --title "第16讲 定积分的应用" --course "高等数学"
# → 本机转写，生成 inbox/lecture-16.md，并导入为待整合讲次
```

> 当前原生 app 固定打开仓库里的 `demo/cm.toml`；其他知识库请暂时使用命令行。`cm web` 仍保留为可选的本地调试界面。

## 输入格式

讲次是一个带时间戳的 Markdown 文件：

```markdown
---
source_id: lecture-15
course: 高等数学
title: 第15讲 定积分的应用：旋转体体积
date: 2026-12-29
---

## 逐字稿
[00:00:00] 第一段……
[00:00:25] 第二段……
```

你也可以通过 `cm transcribe` 或原生 app 的「导入录音」直接从录音生成这种文件。完整格式、课件附件、录音转写、配置项和全部命令见 [使用与设计细节](docs/GUIDE.md)。

## 工作原理

```text
讲次逐字稿（导入 .md 或由录音转写）+ 课件附件
        │
        ▼
Curator（本地 LLM）
  读目录 → search_notes → read_note → read_source / read_attachment
        │  提出 KnowledgePatch（JSON）
        ▼
Executor（确定性校验）
  证据必须命中原文 · 版本必须匹配 · 原文不可改
        │
        ▼
预览 diff → 应用 / 放弃 → SQLite 知识状态 → 原生应用
```

- **先读再改**：Curator 必须先读过已有卡片，才能提交改动。
- **证据门槛**：新建或更新卡片至少需要一条可核对的原句；冲突至少要两条证据。
- **原文只读**：逐字稿和附件提取文本不可被模型修改，只作为证据与上下文。
- **审阅后生效**：所有写入先用事务试跑并显示 diff；应用后保存快照。
- **问不到就记下来**：助手回答只依据知识库内容；没有被覆盖的问题会进入「仍待解决」。

支持的操作包括新建卡片、更新卡片、建立链接、标记冲突、添加问题和合并卡片；数据模型与校验细节见 [使用与设计细节](docs/GUIDE.md)。

## 常见命令

| 命令 | 作用 |
| --- | --- |
| `cm app` | 打开原生 macOS 应用 |
| `cm transcribe AUDIO` | 本机转写录音 / 视频，生成带时间戳讲次并导入 |
| `cm import FILE` | 导入讲次 Markdown，稍后再整合 |
| `cm attach OWNER_ID FILE` | 给讲次或卡片挂课件 |
| `cm sync [--review]` | 整理待处理讲次；查看 diff 后应用 |
| `cm ask "问题"` | 基于知识库回答，附证据引用 |
| `cm status` / `cm show NOTE_ID` | 查看当前状态 / 一张卡片 |
| `cm log` / `cm undo` | 查看改动记录 / 撤销最近一次应用 |
| `cm questions` | 查看仍待解决的问题 |

所有命令的完整参数与示例见 [使用与设计细节](docs/GUIDE.md)。

## 项目结构

```text
app/       原生 macOS 应用（SwiftUI + 离线 KaTeX）
cm/        Python 知识引擎、CLI、本地 API 与录音转写
demo/      示例讲次、模拟课件、demo 配置
docs/      使用文档、设计稿、截图
tests/     pytest 测试
scripts/   demo 生成与重置脚本
```

## 开发

```bash
.venv/bin/python -m pytest -q
bash app/build.sh       # 重新编译 课堂知识库.app
```

测试覆盖讲次解析与引文定位、录音转写导入、证据校验、版本冲突、合并与撤销、Curator 与 Assistant 工具回路、课件文字提取、本地 API 与安全边界。

## 安全与隐私

- 本地服务只监听 `127.0.0.1`，并校验 Host、Origin 与 JSON Content-Type；不要把它暴露到公网。
- 附件限制格式与大小，下载路径不会越界；上传文件只被解析，不会执行。
- 模型输出按不可信文本处理：网页端转义，原生端使用本地 CSP 与 KaTeX `trust: false`。
- 录音转写也在本机完成：原生 app 只把用户选中的文件路径交给回环服务，路径受格式检查与 Host / Origin / JSON 校验保护；不会上传录音。
- API key 只从环境变量读取，不写入仓库。`.venv/`、模型、编译后的 app 和本地课堂数据都已被 `.gitignore` 排除。
- 详细威胁模型和限制见 [SECURITY.md](SECURITY.md)。

## 已知限制

- 录音转写使用 Qwen3-ASR 1.7B（可在 `[asr]` 切回更小的 0.6B）：时间戳来自约 30 秒的转写分段，尚不支持逐词时间戳和说话人区分；转写期间原生 app 会等待（越长越久）。
- 随心记只保存在本机讲次下（原生 app 内查看 / 删除），**不会**当作课堂原文或证据参与答案；目前仅支持逐字稿内的时间位置，还没有独立的笔记导出或账号同步。
- 也可以继续手写 / 导入带 `[HH:MM:SS]` 时间戳的逐字稿。
- 课件只提取文字，不做 OCR：扫描版 PDF 和图片里的内容无法读取。
- 仍是单用户、单进程原型；没有并发锁和多用户权限，原生 app 里暂不能直接编辑卡片正文。
- 仅用 Qwen3-4B、Qwen3-ASR 和合成课程做过验证，长逐字稿和课件上下文会按配置截断。
- SQLite 是主存，Markdown 视图目前单向；`undo` 只撤销最近一次应用。
- 原生 app 目前固定使用 `demo/cm.toml`，换知识库需用 CLI。模型会出错，重要材料请先看 diff。

## 许可证

本项目使用 [MIT License](LICENSE)。第三方组件与模型许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
设计文档：[v0.2 设计稿](docs/design/课堂知识库-LLM整合版方案.md) · [架构图](docs/design/课堂知识库-LLM整合架构.png)。
