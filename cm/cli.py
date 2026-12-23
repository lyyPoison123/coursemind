from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import __version__
from .assistant import run_assistant
from .attachments import AttachmentError, attach_file
from .config import Config, default_config_path, load_config, make_dirs, write_default_config
from .curator import run_curator
from .llm import LLMError, get_llm
from .ops import PatchError, commit_ops, undo_last
from .review import render_review
from .sources import SourceError, fmt_ms, import_source_file
from .transcribe import TranscriptionError, transcribe_to_source
from .store import Store
from .vault import render_note, render_questions, write_views


def _print_trace(item: dict) -> None:
    name = item.get("tool", "?")
    if name == "search_notes":
        print(f"  · search_notes({item.get('args', {}).get('query')!r}) → {item.get('result_count', 0)} 条", file=sys.stderr)
    elif name == "read_note":
        print(f"  · read_note({item.get('args', {}).get('id')!r}) {'✓' if item.get('found') else '✗'}", file=sys.stderr)
    elif name == "read_source":
        print(f"  · read_source({item.get('args', {}).get('source_id')!r}) {item.get('error') or ''}", file=sys.stderr)
    elif name == "read_attachment":
        print(f"  · read_attachment({item.get('args', {}).get('attachment_id')!r}) {item.get('error') or ''}", file=sys.stderr)
    elif name == "add_question":
        print(f"  · add_question({str(item.get('args', {}).get('text'))[:60]!r}) inserted={item.get('inserted')}", file=sys.stderr)
    elif name == "propose_patches":
        if item.get("error"):
            print(f"  · propose_patches 被拒: {item['error']}", file=sys.stderr)
        else:
            print(f"  · propose_patches: {item.get('ops', 0)} 个 op", file=sys.stderr)
    elif name == "answer":
        print("  · answer", file=sys.stderr)
    elif item.get("error"):
        print(f"  · {name}: {item['error']}", file=sys.stderr)


def _open(cfg_path: str | None) -> tuple[Config, Store]:
    cfg = load_config(cfg_path)
    make_dirs(cfg)
    return cfg, Store(cfg.db_path)


def cmd_init(args: argparse.Namespace, cfg_path: str | None) -> int:
    path = Path(cfg_path).expanduser().resolve() if cfg_path else default_config_path().resolve()
    existed = path.exists()
    write_default_config(path, force=args.force)
    cfg = load_config(path)
    make_dirs(cfg)
    store = Store(cfg.db_path)
    write_views(cfg, store)
    store.close()
    if not existed:
        print(f"✓ 已创建 {path}")
    else:
        print(f"配置已存在：{path}" + ("（已按 --force 重写）" if args.force else ""))
    print(f"知识库根目录：{cfg.root}")
    print(f"1) 把讲次 .md 放进 {cfg.inbox}/")
    print(f"2) 运行：cm --config {path} sync（默认先显示 diff；加 --yes 直接应用）")
    if cfg.provider == "mlx":
        print(f"LLM: mlx · {cfg.resolve_model_path()}")
    else:
        print(f"LLM: {cfg.provider} · {cfg.model} · {cfg.base_url}")
    return 0


def cmd_sync(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    if args.files:
        candidates = [Path(f).expanduser() for f in args.files]
    else:
        candidates = sorted(cfg.inbox.rglob("*.md")) if cfg.inbox.exists() else []
    for f in candidates:
        if not f.exists():
            print(f"跳过：{f} 不存在", file=sys.stderr)
            continue
        try:
            sid, status = import_source_file(store, cfg, f)
            print(f"[ingest] {sid} · {status} · {f.name}")
        except (SourceError, OSError) as e:
            print(f"[ingest 失败] {f}: {e}", file=sys.stderr)

    pending = store.list_sources("pending")
    if not pending:
        print("没有待处理的讲次。")
        return 0
    try:
        llm = get_llm(cfg)
    except LLMError as e:
        print(f"✗ 模型不可用：{e}", file=sys.stderr)
        print("  source 保持 pending，修好模型后再运行 cm sync。")
        return 1

    max_calls = args.max_tool_calls or cfg.max_tool_calls
    for src in pending:
        print(f"\n━━ 处理 {src['id']} · {src['title']} ━━")
        try:
            out = run_curator(
                store,
                llm,
                src["id"],
                max_tool_calls=max_calls,
                max_lecture_chars=cfg.max_lecture_chars,
                max_attachment_chars=cfg.max_attachment_chars,
                on_trace=_print_trace if args.verbose else None,
            )
        except LLMError as e:
            print(f"✗ LLM 出错：{e}", file=sys.stderr)
            continue
        except Exception as e:  # keep the source pending for a retry
            print(f"✗ 处理失败：{type(e).__name__}: {e}", file=sys.stderr)
            continue

        if out.status == "error":
            print(f"✗ 未完成：{out.error}", file=sys.stderr)
            continue
        if out.status == "done":
            print(f"· 模型认为无需改动：{out.summary or '（无说明）'}")
            store.set_source_status(src["id"], "processed")
            continue

        preview = out.preview
        assert preview is not None
        print(render_review(preview))

        apply = False
        if args.yes:
            apply = True
        elif sys.stdin.isatty():
            try:
                answer = input("\n应用这些改动？ [y/N] ").strip().lower()
            except EOFError:
                answer = ""
            apply = answer in ("y", "yes", "是")
        else:
            print("\n非交互环境，未自动应用。")
        if not apply:
            print("未应用；source 保持 pending。")
            continue

        try:
            patch_id, _ = commit_ops(store, preview.ops, src["id"], summary=preview.summary)
        except PatchError as e:
            print(f"✗ 应用失败：{e}", file=sys.stderr)
            continue
        store.set_source_status(src["id"], "processed")
        write_views(cfg, store)
        print(f"✓ 已应用 patch #{patch_id}。看改动：cm log；反悔：cm undo")

    st = store.stats()
    print(
        f"\n完成。卡片 {st['notes']} · 待处理讲次 {st['sources_pending']} · "
        f"待答问题 {st['questions_open']} · 冲突 {st['conflicts_open']}"
    )
    return 0


def cmd_ask(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    question = " ".join(args.question).strip()
    if not store.list_notes():
        print("知识库还没有卡片；先运行 cm sync。")
        return 1
    try:
        llm = get_llm(cfg)
    except LLMError as e:
        print(f"✗ 模型不可用：{e}", file=sys.stderr)
        return 1
    try:
        out = run_assistant(
            store,
            llm,
            question,
            max_tool_calls=args.max_tool_calls or cfg.max_tool_calls,
            on_trace=_print_trace if args.verbose else None,
        )
    except LLMError as e:
        print(f"✗ LLM 出错：{e}", file=sys.stderr)
        return 1
    if out.status == "error":
        print(f"✗ {out.error}", file=sys.stderr)
        return 1
    print(out.answer)
    if out.added_questions:
        write_views(cfg, store)
        print("\n（已把知识库未覆盖的问题记入 questions）")
    return 0


def cmd_transcribe(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    if cfg.asr_provider != "qwen3-asr":
        print(f"✗ 不支持的 asr.provider：{cfg.asr_provider!r}（目前支持 qwen3-asr）", file=sys.stderr)
        store.close()
        return 1

    def progress(e: dict) -> None:
        if e.get("event") == "chunk_completed":
            pct = int(float(e.get("progress", 0)) * 100)
            done = float(e.get("processed_audio_sec", 0) or 0)
            total = float(e.get("audio_duration_sec", 0) or 0)
            print(f"  转写 {pct:3d}%  ({done:.0f}/{total:.0f} 秒)", file=sys.stderr, flush=True)

    path = Path(args.audio).expanduser()
    print(f"正在用本地 Qwen3-ASR 转写 {path.name}…", file=sys.stderr)
    print("  首次使用会下载模型；之后只在本机运行。", file=sys.stderr)
    try:
        out = transcribe_to_source(
            store, cfg, path,
            title=args.title, course=args.course, date_str=args.date,
            source_id=args.source_id, model=args.model, language=args.language,
            on_progress=progress,
        )
    except (TranscriptionError, SourceError, OSError) as e:
        print(f"✗ 录音转写失败：{e}", file=sys.stderr)
        store.close()
        return 1

    cfg_s = str(cfg.config_path)
    print(f"✓ 转写完成：{out['source_id']} · {out['title']}")
    print(f"  讲次：{out['course']} · {out['date']} · {out['line_count']} 个时间锚点 · "
          f"{out['duration_sec'] / 60:.1f} 分钟 · {out['language'] or '未知语言'}")
    print(f"  逐字稿：{out['transcript_path']}（已导入为待整合讲次）")
    if out.get("truncated"):
        print("  ⚠ 有些分段达到输出上限，转写可能不完整。", file=sys.stderr)
    print(f"  继续：.venv/bin/cm --config {cfg_s} attach {out['source_id']} 课件.pptx")
    print(f"        .venv/bin/cm --config {cfg_s} sync --review")
    store.close()
    return 0


def cmd_app(args: argparse.Namespace, cfg_path: str | None) -> int:
    app = Path(__file__).resolve().parents[1] / "课堂知识库.app"
    if not app.exists():
        print(f"找不到 {app}；先运行：bash app/build.sh", file=sys.stderr)
        return 1
    subprocess.Popen(["open", str(app)])
    print("已打开原生应用：课堂知识库")
    return 0


def cmd_web(args: argparse.Namespace, cfg_path: str | None) -> int:
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print("✗ 为安全起见，本地服务只允许监听 127.0.0.1 / localhost / ::1。", file=sys.stderr)
        return 1
    cfg, store = _open(cfg_path)
    store.close()
    from .web import serve

    try:
        serve(cfg, host=args.host, port=args.port, open_browser=not args.no_open)
    except OSError as e:
        print(f"✗ 无法启动本地界面：{e}", file=sys.stderr)
        if "address already in use" in str(e).lower():
            print("  端口被占用；换一个：cm --config <...> web --port 8766", file=sys.stderr)
        return 1
    return 0


def cmd_import(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    imported = 0
    for f in args.files:
        path = Path(f).expanduser()
        try:
            sid, status = import_source_file(store, cfg, path)
            print(f"[import] {sid} · {status} · {path.name}")
            imported += status == "new"
        except (SourceError, OSError) as e:
            print(f"[import 失败] {path}: {e}", file=sys.stderr)
    pending = len(store.list_sources("pending"))
    print(f"完成：新增 {imported} 个讲次；pending {pending}。")
    print("现在可以给讲次挂课件：cm attach <source_id> slides.pptx   （然后运行 cm sync）")
    return 0


def _resolve_owner(store: Store, owner_id: str, *, force_note: bool = False, force_source: bool = False) -> tuple[str, str] | None:
    src = store.get_source(owner_id)
    note = store.get_note(owner_id)
    if force_source:
        return ("source", owner_id) if src is not None else None
    if force_note:
        return ("note", note["id"]) if note is not None and note["status"] == "active" else None
    if src is not None:
        return "source", owner_id
    if note is not None and note["status"] == "active":
        return "note", note["id"]
    return None


def cmd_attach(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    resolved = _resolve_owner(store, args.owner_id, force_note=args.note, force_source=args.source)
    if resolved is None:
        print(f"✗ 找不到数据条目 {args.owner_id!r}（source 或 note）。"
              "先 cm import / cm sync 产生讲次，或先建卡片。", file=sys.stderr)
        return 1
    owner_type, owner_id = resolved
    ok = 0
    for f in args.files:
        try:
            att, created = attach_file(store, cfg, owner_type, owner_id, f, title=args.title)
        except AttachmentError as e:
            print(f"✗ {f}: {e}", file=sys.stderr)
            continue
        blocks = store.blocks_for_attachment(att["id"])
        what = "新附件" if created else "已存在，跳过"
        print(
            f"[attach] {what} {att['id']} → {owner_type}:{owner_id} · "
            f"{att['filename']} · {att['file_type']} · {att['page_count'] or '?'} 页 · {len(blocks)} 个文字块"
        )
        if att.get("status") != "ready":
            print(f"  ⚠ {att.get('error') or '没有提取到文字'}", file=sys.stderr)
        else:
            print("  之后 cm sync 会把该讲次（连同下方课件文字）交给 Curator；课件原话可作为证据。")
        ok += 1
    if ok:
        write_views(cfg, store)
        if owner_type == "source":
            src = store.get_source(owner_id)
            if src is not None and src.get("status") != "pending":
                store.set_source_status(owner_id, "pending")
                print("  source 已放回 pending；下次 cm sync 会连同新附件重新读这一讲。")
    return 0


def cmd_attachments(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    if args.owner_id:
        owner = _resolve_owner(store, args.owner_id, force_note=args.note, force_source=args.source)
        if owner is None:
            print(f"找不到数据条目：{args.owner_id}", file=sys.stderr)
            return 1
        atts = store.attachments_for(*owner)
    else:
        atts = store.attachments_for()
    if not atts:
        print("没有附件。用 `cm attach <source_or_note_id> <file...>` 上传。")
        return 0
    for a in atts:
        blocks = len(store.blocks_for_attachment(a["id"]))
        print(
            f"{a['id']} · {a['owner_type']}:{a['owner_id']} · {a['filename']} · {a['file_type']} · "
            f"{a['page_count'] or '?'} 页 · {blocks} 块 · {a['status']} · {a['path']}"
        )
        if a.get("status") != "ready":
            print(f"    ⚠ {a.get('error')}")
    return 0


def cmd_status(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    st = store.stats()
    print(f"知识库：{cfg.root}")
    print(
        f"讲次 source {st['sources']}（pending {st['sources_pending']}） · 卡片 {st['notes']} · "
        f"链接 {st['edges']} · 证据 {st['evidence']} · 附件 {st['attachments']}（{st['attachment_pages']} 块）"
    )
    print(f"未答问题 {st['questions_open']} · 冲突 {st['conflicts_open']} · patch {st['patches']}（applied {st['patches_applied']}）")
    notes = store.list_notes()
    if notes:
        print("\n卡片：")
        for n in notes:
            print(f"  [{n['id']}] {n['title']}  v{n['version']}  {n['kind']} — {n['summary'][:70]}")
    patches = store.list_patches(3)
    if patches:
        print("\n最近 patch：")
        for p in patches:
            print(f"  #{p['id']} · {p['status']} · {p['summary'][:90]}")
    return 0


def cmd_log(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    rows = store.list_patches(args.limit)
    if not rows:
        print("还没有 patch。")
        return 0
    for r in rows:
        print(f"#{r['id']} · {r['status']} · {r['applied_at'] or r['created_at']} · {r['source_id'] or '-'}")
        if r["summary"]:
            print(f"   {r['summary']}")
        try:
            ops = json.loads(store.get_patch(r["id"])["payload_json"]).get("ops", [])
            kinds = ", ".join(str(o.get("op")) for o in ops)
            print(f"   ops: {kinds}")
        except Exception:
            pass
    return 0


def cmd_show(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    n = store.get_note(args.note_id)
    if n is None:
        print(f"找不到卡片：{args.note_id}", file=sys.stderr)
        return 1
    print(render_note(store, n))
    return 0


def cmd_undo(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    try:
        p = undo_last(store, args.patch_id)
    except PatchError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    write_views(cfg, store)
    if p.get("source_id") and store.get_source(p["source_id"]) is not None:
        store.set_source_status(p["source_id"], "pending")
    print(f"✓ 已撤销 patch #{p['id']}（恢复 patch 之前的状态）。")
    if p.get("source_id"):
        print(f"  source {p['source_id']} 已放回 pending，可再运行 cm sync 重做。")
    return 0


def cmd_questions(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    print(render_questions(store))
    return 0


def cmd_reindex(args: argparse.Namespace, cfg_path: str | None) -> int:
    cfg, store = _open(cfg_path)
    store.rebuild_fts()
    write_views(cfg, store)
    print("✓ 已重建 FTS 与 Markdown 视图。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cm", description="coursemind — LLM 整合型课堂知识库")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("init", help="创建配置 / 空知识库")
    s.add_argument("--force", action="store_true", help="覆盖已有 cm.toml")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("sync", help="把 inbox 里的新讲次整合进知识库")
    s.add_argument("files", nargs="*", help="指定讲次 .md（不给则扫 inbox/）")
    s.add_argument("--yes", "-y", action="store_true", help="不需要确认直接应用")
    s.add_argument("--review", action="store_true", help="先显示 diff 再确认（默认行为）")
    s.add_argument("--verbose", "-v", action="store_true", help="打印模型用了哪些工具")
    s.add_argument("--max-tool-calls", type=int, default=None)
    s.set_defaults(func=cmd_sync)

    s = sub.add_parser("ask", help="基于知识库提问（带引用的助手）")
    s.add_argument("question", nargs="+")
    s.add_argument("--verbose", "-v", action="store_true")
    s.add_argument("--max-tool-calls", type=int, default=None)
    s.set_defaults(func=cmd_ask)

    s = sub.add_parser("status", help="知识库状态")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("log", help="查看 patch 记录")
    s.add_argument("--limit", type=int, default=20)
    s.set_defaults(func=cmd_log)

    s = sub.add_parser("show", help="看一张卡片（含证据 / 链接 / 冲突）")
    s.add_argument("note_id")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("undo", help="撤销最近一次 applied patch")
    s.add_argument("patch_id", nargs="?", type=int)
    s.set_defaults(func=cmd_undo)

    s = sub.add_parser("questions", help="查看未答问题和冲突")
    s.set_defaults(func=cmd_questions)

    s = sub.add_parser("reindex", help="从 notes 重建 FTS 与视图文件")
    s.set_defaults(func=cmd_reindex)

    s = sub.add_parser("transcribe", help="用本地 Qwen3-ASR 把录音 / 视频转成带时间戳的讲次 Markdown 并导入")
    s.add_argument("audio", help="录音或视频文件（wav / m4a / mp3 / mp4 / mov…）")
    s.add_argument("--title", default=None, help="讲次标题（默认：录音文件名）")
    s.add_argument("--course", default=None, help="课程名（默认：未分类）")
    s.add_argument("--date", default=None, help="日期（默认：今天）")
    s.add_argument("--id", dest="source_id", default=None, help="source_id（默认按文件名生成）")
    s.add_argument("--model", default=None, help="覆盖 asr.model（HF 模型名或本地目录）")
    s.add_argument("--language", default=None, help="Chinese / English / auto（默认取配置）")
    s.set_defaults(func=cmd_transcribe)

    s = sub.add_parser("app", help="打开原生 macOS 应用（课堂知识库.app）")
    s.set_defaults(func=cmd_app)

    s = sub.add_parser("web", help="仅启动本地后端 / 可选浏览器调试界面（原生应用会自动用它）")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-open", action="store_true", help="不自动打开浏览器")
    s.set_defaults(func=cmd_web)

    s = sub.add_parser("import", help="只导入讲次（不跑 Curator）；方便先 import 再 attach 课件")
    s.add_argument("files", nargs="+")
    s.set_defaults(func=cmd_import)

    s = sub.add_parser("attach", help="给讲次 source 或卡片 note 上传课件/附件")
    s.add_argument("owner_id", help="source_id 或 note id（默认先当 source 找，再当 note 找）")
    s.add_argument("files", nargs="+", help="PPTX / PDF / DOCX / TXT / MD")
    s.add_argument("--note", action="store_true", help="强制挂到知识卡片 note")
    s.add_argument("--source", action="store_true", help="强制挂到讲次 source")
    s.add_argument("--title", default=None, help="可选显示标题")
    s.set_defaults(func=cmd_attach)

    s = sub.add_parser("attachments", help="查看附件")
    s.add_argument("owner_id", nargs="?")
    s.add_argument("--note", action="store_true")
    s.add_argument("--source", action="store_true")
    s.set_defaults(func=cmd_attachments)

    s = sub.add_parser("version", help="打印版本")
    s.set_defaults(func=lambda a, c: (print(__version__), 0)[1])
    return p


def _pull_config(argv: list[str]) -> tuple[list[str], str | None]:
    out: list[str] = []
    cfg_path: str | None = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--config":
            if i + 1 >= len(argv):
                raise SystemExit("--config 需要一个路径")
            cfg_path = argv[i + 1]
            i += 2
        elif a.startswith("--config="):
            cfg_path = a.split("=", 1)[1]
            i += 1
        else:
            out.append(a)
            i += 1
    return out, cfg_path


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    raw, cfg_path = _pull_config(raw)
    parser = build_parser()
    args = parser.parse_args(raw)
    if not getattr(args, "cmd", None):
        parser.print_help()
        return 0
    try:
        return int(args.func(args, cfg_path) or 0)
    except FileNotFoundError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130
