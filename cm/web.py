from __future__ import annotations

import json
import mimetypes
import re
import sys
import tempfile
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from .assistant import run_assistant
from .attachments import AttachmentError, attach_file
from .config import Config
from .curator import run_curator
from .llm import LLMError, get_llm
from .ops import PatchError, commit_ops
from .review import render_review
from .sources import SourceError, import_source_file
from .store import Store
from .transcribe import AUDIO_EXTENSIONS, TranscriptionError, transcribe_to_source
from .vault import write_views


ASSET_DIR = Path(__file__).parent / "web_assets"
MAX_UPLOAD = 100 * 1024 * 1024


class WebApp:
    """State shared by the little single-user local UI."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.llm = None
        self.previews: dict[str, dict] = {}

    def open_store(self) -> Store:
        return Store(self.cfg.db_path)

    def get_llm(self):
        if self.llm is None:
            self.llm = get_llm(self.cfg)
        return self.llm


def _owner_title(store: Store, owner_type: str, owner_id: str) -> str:
    if owner_type == "source":
        s = store.get_source(owner_id)
        return s["title"] if s else owner_id
    n = store.get_note(owner_id)
    return n["title"] if n else owner_id


def build_state(app: WebApp) -> dict:
    cfg = app.cfg
    store = app.open_store()
    try:
        stats = store.stats()
        notes = store.query(
            "SELECT id,title,kind,summary,version,course,updated_at FROM notes "
            "WHERE status='active' ORDER BY course, kind, title"
        )
        sources_rows = store.query(
            "SELECT id,title,course,date,status,created_at,processed_at FROM sources "
            "ORDER BY created_at DESC, id"
        )
        atts = store.attachments_for()
        att_by_owner: dict[tuple[str, str], list[dict]] = {}
        for a in atts:
            blocks = len(store.blocks_for_attachment(a["id"]))
            item = {
                "id": a["id"],
                "owner_type": a["owner_type"],
                "owner_id": a["owner_id"],
                "filename": a["filename"],
                "title": a["title"],
                "file_type": a["file_type"],
                "page_count": a["page_count"],
                "block_count": blocks,
                "status": a["status"],
                "error": a["error"],
                "path": a["path"],
            }
            att_by_owner.setdefault((a["owner_type"], a["owner_id"]), []).append(item)
        for n in notes:
            n["attachments"] = att_by_owner.get(("note", n["id"]), [])
            n["evidence_count"] = int(
                store.one("SELECT COUNT(*) n FROM evidence WHERE note_id=?", (n["id"],))["n"]
            )
        for s in sources_rows:
            s["attachments"] = att_by_owner.get(("source", s["id"]), [])
        questions = store.query(
            "SELECT q.id, q.text, q.note_id, q.origin, n.title AS note_title "
            "FROM questions q LEFT JOIN notes n ON n.id=q.note_id "
            "WHERE q.status='open' ORDER BY q.id DESC"
        )
        conflicts = store.query(
            "SELECT c.id, c.note_id, c.claim_a, c.claim_b, c.status, n.title AS note_title "
            "FROM conflicts c LEFT JOIN notes n ON n.id=c.note_id "
            "WHERE c.status='open' ORDER BY c.id DESC"
        )
        patches = []
        for p in store.list_patches(8):
            ops = []
            try:
                ops = [o.get("op") for o in json.loads(store.get_patch(p["id"])["payload_json"]).get("ops", [])]
            except Exception:
                pass
            patches.append({**p, "ops": ops})
        return {
            "ok": True,
            "root": str(cfg.root),
            "provider": cfg.provider,
            "model": cfg.model,
            "stats": stats,
            "notes": notes,
            "sources": sources_rows,
            "attachments": [
                {
                    "id": a["id"], "owner_type": a["owner_type"], "owner_id": a["owner_id"],
                    "owner_title": _owner_title(store, a["owner_type"], a["owner_id"]),
                    "filename": a["filename"], "file_type": a["file_type"],
                    "page_count": a["page_count"], "status": a["status"],
                }
                for a in atts
            ],
            "questions": questions,
            "conflicts": conflicts,
            "patches": patches,
            "preview_count": len(app.previews),
        }
    finally:
        store.close()


def build_note_detail(app: WebApp, note_id: str) -> dict | None:
    store = app.open_store()
    try:
        d = store.note_detail(note_id)
        if d is None:
            return None
        row = store.get_note(note_id)
        if row is not None:
            d["updated_at"] = row.get("updated_at")
            d["created_at"] = row.get("created_at")
        for a in d.get("attachments", []):
            a["block_count"] = len(store.blocks_for_attachment(a["id"]))
        return d
    finally:
        store.close()


def _recording_relpath(cfg: Config, source_id: str) -> str | None:
    """Find the private audio copy saved by cm transcribe, if any."""
    directory = cfg.recordings_dir
    if not directory.exists():
        return None
    for path in sorted(directory.glob(f"{source_id}.*")):
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS:
            return cfg.rel(path)
    return None


def build_source_detail(app: WebApp, source_id: str) -> dict | None:
    store = app.open_store()
    try:
        src = store.get_source(source_id)
        if src is None:
            return None
        return {
            "ok": True,
            "source": {
                **src,
                "segments": store.get_segments(source_id),
                "notes": store.list_source_notes(source_id),
                "audio_path": _recording_relpath(app.cfg, source_id),
            },
        }
    finally:
        store.close()


def _preview_item(app: WebApp, source: dict, out) -> dict:
    if out.status == "done":
        return {"status": "done", "source_id": source["id"], "title": source["title"],
                "message": out.summary or "模型认为无需改动"}
    if out.status == "error":
        return {"status": "error", "source_id": source["id"], "title": source["title"],
                "message": out.error or "未知错误"}
    assert out.preview is not None
    pid = uuid.uuid4().hex[:12]
    app.previews[pid] = {
        "source_id": source["id"],
        "title": source["title"],
        "summary": out.preview.summary,
        "ops": out.preview.ops,
        "diff": render_review(out.preview),
        "created": time.time(),
    }
    return {
        "status": "proposal", "source_id": source["id"], "title": source["title"],
        "preview_id": pid, "summary": out.preview.summary,
        "diff": render_review(out.preview),
        "n_ops": len(out.preview.changes),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "coursemind-web/0.3"

    @property
    def app(self) -> WebApp:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt, *args):  # quieter terminal
        return

    # ---------- response helpers ----------
    def _send_bytes(self, data: bytes, ctype: str, code: int = 200, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, code: int = 200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(data, "application/json; charset=utf-8", code)

    def _read_body(self) -> bytes:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n > MAX_UPLOAD:
            raise ValueError("请求太大（上限 100 MB）")
        return self.rfile.read(n) if n > 0 else b""

    def _read_json(self) -> dict:
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise PermissionError("Content-Type 必须是 application/json")
        raw = self._read_body()
        if not raw:
            return {}
        try:
            obj = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("请求不是合法 JSON")
        return obj if isinstance(obj, dict) else {}

    # ---------- request origin / host guard ----------
    def _guard_api(self) -> bool:
        """Reject DNS-rebinding and cross-site browser writes to the local API.

        The server is loopback-only by default. Browsers may still send requests
        from another origin (CSRF); require Host to be a loopback name and, when
        Origin is present, require it to match the Host exactly. Native URLSession
        and curl do not send Origin. JSON endpoints additionally require a JSON
        Content-Type (which an HTML form cannot set without a CORS preflight).
        """
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            host_only = host.split("]")[0] + "]"
        else:
            host_only = host.split(":")[0]
        if host_only not in ("127.0.0.1", "localhost", "[::1]"):
            self._json({"ok": False, "error": "forbidden host"}, 403)
            return False
        origin = self.headers.get("Origin")
        if origin is not None:
            parsed = urlparse(origin.strip())
            if parsed.scheme != "http" or parsed.netloc.lower() != host:
                self._json({"ok": False, "error": "forbidden origin"}, 403)
                return False
        return True

    # ---------- GET ----------
    def do_GET(self):
        try:
            u = urlparse(self.path)
            path = u.path
            if path.startswith("/api/") and not self._guard_api():
                return
            qs = parse_qs(u.query)
            if path in ("/", "/index.html"):
                return self._serve_asset("index.html", "text/html; charset=utf-8")
            if path.startswith("/static/"):
                name = unquote(path[len("/static/"):])
                target = (ASSET_DIR / name).resolve()
                try:
                    target.relative_to(ASSET_DIR.resolve())
                except ValueError:
                    return self._json({"ok": False, "error": "not found"}, 404)
                if not target.is_file():
                    return self._json({"ok": False, "error": "not found"}, 404)
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                if target.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                elif target.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                return self._send_bytes(target.read_bytes(), ctype)
            if path == "/favicon.ico":
                return self._send_bytes(b"", "image/x-icon", 204)
            if path == "/api/state":
                return self._json(build_state(self.app))
            if path == "/api/note":
                nid = (qs.get("id") or [""])[0]
                d = build_note_detail(self.app, nid)
                if d is None:
                    return self._json({"ok": False, "error": f"找不到卡片 {nid}"}, 404)
                return self._json({"ok": True, "note": d})
            if path == "/api/attachment/raw":
                return self._serve_attachment_raw((qs.get("id") or [""])[0], download=bool(qs.get("download")))
            if path == "/api/attachment":
                return self._attachment_blocks((qs.get("id") or [""])[0])
            if path == "/api/source":
                d = build_source_detail(self.app, (qs.get("id") or [""])[0])
                if d is None:
                    return self._json({"ok": False, "error": "找不到讲次"}, 404)
                return self._json(d)
            if path == "/api/health":
                return self._json({"ok": True})
            return self._json({"ok": False, "error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)

    def _serve_asset(self, name: str, ctype: str):
        path = (ASSET_DIR / name).resolve()
        if not path.exists():
            return self._json({"ok": False, "error": f"missing asset {name}"}, 404)
        self._send_bytes(path.read_bytes(), ctype)

    def _serve_attachment_raw(self, aid: str, download: bool = False):
        app = self.app
        store = app.open_store()
        try:
            a = store.get_attachment(aid)
            if a is None:
                return self._json({"ok": False, "error": "找不到附件"}, 404)
            path = (app.cfg.root / a["path"]).resolve()
            try:
                path.relative_to(app.cfg.attachments_dir.resolve())
            except ValueError:
                return self._json({"ok": False, "error": "bad attachment path"}, 400)
            if not path.exists():
                return self._json({"ok": False, "error": "附件原文件不存在"}, 404)
            ctype = a.get("mime") or mimetypes.guess_type(a["filename"])[0] or "application/octet-stream"
            disposition = "attachment" if download else "inline"
            fn = quote(a["filename"])
            data = path.read_bytes()
            self._send_bytes(data, ctype, 200, {
                "Content-Disposition": f"{disposition}; filename*=UTF-8''{fn}",
            })
        finally:
            store.close()

    def _attachment_blocks(self, aid: str):
        app = self.app
        store = app.open_store()
        try:
            a = store.get_attachment(aid)
            if a is None:
                return self._json({"ok": False, "error": "找不到附件"}, 404)
            blocks = store.blocks_for_attachment(aid)
            return self._json({"ok": True, "attachment": {
                "id": a["id"], "title": a["title"], "filename": a["filename"],
                "file_type": a["file_type"], "page_count": a["page_count"],
                "status": a["status"], "error": a["error"], "owner_type": a["owner_type"],
                "owner_id": a["owner_id"],
            }, "blocks": blocks})
        finally:
            store.close()

    # ---------- POST ----------
    def do_POST(self):
        try:
            u = urlparse(self.path)
            path = u.path
            qs = parse_qs(u.query)
            if path.startswith("/api/") and not self._guard_api():
                return
            if path == "/api/attach":
                return self._api_attach(qs)
            if path == "/api/import":
                return self._api_import(qs)
            if path == "/api/transcribe":
                return self._api_transcribe()
            if path == "/api/source/note":
                return self._api_source_note()
            if path == "/api/source/note/delete":
                return self._api_source_note_delete()
            if path == "/api/sync/preview":
                return self._api_sync_preview()
            if path == "/api/sync/apply":
                return self._api_sync_apply()
            if path == "/api/sync/discard":
                return self._api_sync_discard()
            if path == "/api/ask":
                return self._api_ask()
            return self._json({"ok": False, "error": "not found"}, 404)
        except PermissionError as e:
            self._json({"ok": False, "error": str(e)}, 403)
        except Exception as e:  # noqa: BLE001
            self._json({"ok": False, "error": f"{type(e).__name__}: {e}"}, 500)

    def _api_attach(self, qs: dict):
        app = self.app
        owner_type = (qs.get("owner_type") or ["source"])[0]
        owner_id = (qs.get("owner_id") or [""])[0]
        filename = (qs.get("filename") or ["upload.bin"])[0]
        filename = Path(filename).name.strip()
        if filename in ("", ".", ".."):
            return self._json({"ok": False, "error": "无效文件名"}, 400)
        if not owner_id:
            return self._json({"ok": False, "error": "缺少 owner_id"}, 400)
        data = self._read_body()
        if not data:
            return self._json({"ok": False, "error": "空文件"}, 400)
        tmpdir = app.cfg.db_path.parent / "uploads" / uuid.uuid4().hex[:10]
        tmpdir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmpdir / filename
        tmp_path.write_bytes(data)
        store = app.open_store()
        try:
            try:
                att, created = attach_file(store, app.cfg, owner_type, owner_id, tmp_path, title=Path(filename).stem)
            except AttachmentError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            if owner_type == "source":
                s = store.get_source(owner_id)
                if s is not None and s.get("status") != "pending":
                    store.set_source_status(owner_id, "pending")
            write_views(app.cfg, store)
            blocks = store.blocks_for_attachment(att["id"])
            return self._json({
                "ok": True, "created": created,
                "attachment": {
                    "id": att["id"], "filename": att["filename"], "file_type": att["file_type"],
                    "page_count": att["page_count"], "block_count": len(blocks), "status": att["status"],
                    "error": att["error"],
                },
            })
        finally:
            store.close()
            try:
                tmp_path.unlink(missing_ok=True)
                tmp_path.parent.rmdir()
            except Exception:
                pass

    def _api_import(self, qs: dict):
        app = self.app
        filename = Path((qs.get("filename") or ["lecture.md"])[0]).name.strip()
        if filename in ("", ".", ".."):
            return self._json({"ok": False, "error": "无效文件名"}, 400)
        if Path(filename).suffix.lower() not in (".md", ".markdown"):
            return self._json({"ok": False, "error": "讲次文件只支持 .md / .markdown"}, 400)
        data = self._read_body()
        if not data:
            return self._json({"ok": False, "error": "空文件"}, 400)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return self._json({"ok": False, "error": "讲次文件需要 UTF-8 编码"}, 400)
        inbox = app.cfg.inbox
        inbox.mkdir(parents=True, exist_ok=True)
        dest = inbox / filename
        if dest.exists():
            dest = inbox / f"{dest.stem}-{time.strftime('%H%M%S')}{dest.suffix}"
        dest.write_text(text, encoding="utf-8")
        store = app.open_store()
        try:
            try:
                sid, status = import_source_file(store, app.cfg, dest)
            except SourceError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            return self._json({"ok": True, "source_id": sid, "status": status})
        finally:
            store.close()

    def _api_transcribe(self):
        """Local file path → Qwen3-ASR → timestamped inbox .md → pending source.

        The native app picks the file with NSOpenPanel and sends its path on
        loopback. This is intentionally path-based (not multipart): a 2-hour
        lecture can exceed the 100 MB upload cap and need not be copied again.
        Host/Origin/Content-Type guards protect this from cross-site browsers.
        """
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        raw = str(body.get("path") or "").strip()
        if not raw:
            return self._json({"ok": False, "error": "缺少录音文件路径"}, 400)
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = (app.cfg.root / path).resolve()
        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            return self._json({"ok": False, "error": "不支持的录音格式：需要 wav / m4a / mp3 / flac / mp4 等"}, 400)
        if not path.is_file():
            return self._json({"ok": False, "error": f"找不到录音文件：{path.name}"}, 400)

        def progress(e: dict) -> None:
            if e.get("event") == "chunk_completed":
                try:
                    pct = int(float(e.get("progress", 0)) * 100)
                    print(f"[transcribe] {path.name} {pct}%", file=sys.stderr, flush=True)
                except Exception:
                    pass

        store = app.open_store()
        try:
            try:
                out = transcribe_to_source(
                    store, app.cfg, path,
                    title=body.get("title") or None,
                    course=body.get("course") or None,
                    date_str=body.get("date") or None,
                    source_id=body.get("source_id") or None,
                    language=body.get("language") or None,
                    on_progress=progress,
                )
            except (TranscriptionError, SourceError, OSError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            return self._json({"ok": True, **out})
        finally:
            store.close()

    def _api_source_note(self):
        """Add a 随心记 note anchored to a time on a lecture recording."""
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        source_id = str(body.get("source_id") or "").strip()
        text = str(body.get("text") or "").strip()
        if not source_id or not text:
            return self._json({"ok": False, "error": "缺少讲次或随心记内容"}, 400)
        if len(text) > 4000:
            return self._json({"ok": False, "error": "随心记太长（最多 4000 字）"}, 400)
        try:
            time_ms = max(0, int(round(float(body.get("time_ms") or 0))))
        except (TypeError, ValueError):
            return self._json({"ok": False, "error": "无效的时间位置"}, 400)
        store = app.open_store()
        try:
            if store.get_source(source_id) is None:
                return self._json({"ok": False, "error": f"找不到讲次 {source_id}"}, 404)
            note = store.add_source_note(source_id, time_ms, text)
            return self._json({"ok": True, "note": note})
        finally:
            store.close()

    def _api_source_note_delete(self):
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        try:
            note_id = int(body.get("id"))
        except (TypeError, ValueError):
            return self._json({"ok": False, "error": "缺少随心记 id"}, 400)
        store = app.open_store()
        try:
            deleted = store.delete_source_note(note_id)
            return self._json({"ok": True, "deleted": deleted})
        finally:
            store.close()

    def _api_sync_preview(self):
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        store = app.open_store()
        try:
            sid = body.get("source_id")
            if sid:
                src = store.get_source(str(sid))
                if src is None:
                    return self._json({"ok": False, "error": f"找不到讲次 {sid}"}, 404)
            else:
                pending = store.list_sources("pending")
                if not pending:
                    return self._json({"ok": True, "item": None, "message": "没有待处理的讲次"})
                src = pending[0]
            try:
                llm = app.get_llm()
            except LLMError as e:
                return self._json({"ok": False, "error": f"模型不可用：{e}"}, 500)
            try:
                out = run_curator(
                    store, llm, src["id"],
                    max_tool_calls=app.cfg.max_tool_calls,
                    max_lecture_chars=app.cfg.max_lecture_chars,
                    max_attachment_chars=app.cfg.max_attachment_chars,
                )
            except LLMError as e:
                return self._json({"ok": False, "error": f"LLM 出错：{e}"}, 500)
            item = _preview_item(app, src, out)
            if out.status == "done":
                store.set_source_status(src["id"], "processed")
                write_views(app.cfg, store)
            return self._json({"ok": True, "item": item})
        finally:
            store.close()

    def _preview_for_apply(self, pid: str) -> dict | None:
        return self.app.previews.get(pid)

    def _api_sync_apply(self):
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        pid = str(body.get("preview_id") or "")
        pv = self._preview_for_apply(pid)
        if pv is None:
            return self._json({"ok": False, "error": "预览已失效，请重新开始整理"}, 404)
        store = app.open_store()
        try:
            try:
                patch_id, _ = commit_ops(store, pv["ops"], pv["source_id"], summary=pv.get("summary", ""))
            except PatchError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            store.set_source_status(pv["source_id"], "processed")
            write_views(app.cfg, store)
            app.previews.pop(pid, None)
            return self._json({"ok": True, "patch_id": patch_id, "source_id": pv["source_id"]})
        finally:
            store.close()

    def _api_sync_discard(self):
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        pid = str(body.get("preview_id") or "")
        app.previews.pop(pid, None)
        return self._json({"ok": True})

    def _api_ask(self):
        app = self.app
        try:
            body = self._read_json()
        except ValueError as e:
            return self._json({"ok": False, "error": str(e)}, 400)
        q = str(body.get("question") or "").strip()
        if not q:
            return self._json({"ok": False, "error": "问题不能为空"}, 400)
        store = app.open_store()
        try:
            if not store.list_notes():
                return self._json({"ok": False, "error": "知识库还没有卡片，先导入讲次并整理"}, 400)
            try:
                llm = app.get_llm()
            except LLMError as e:
                return self._json({"ok": False, "error": f"模型不可用：{e}"}, 500)
            try:
                out = run_assistant(store, llm, q, max_tool_calls=app.cfg.max_tool_calls)
            except LLMError as e:
                return self._json({"ok": False, "error": f"LLM 出错：{e}"}, 500)
            if out.status == "error":
                return self._json({"ok": False, "error": out.error or "没有回答"}, 500)
            if out.added_questions:
                write_views(app.cfg, store)
            tools = [str(t.get("tool")) for t in out.trace]
            return self._json({
                "ok": True, "answer": out.answer, "tools": tools,
                "added_questions": out.added_questions,
            })
        finally:
            store.close()


def make_server(cfg: Config, host: str = "127.0.0.1", port: int = 8765) -> HTTPServer:
    app = WebApp(cfg)
    server = HTTPServer((host, port), Handler)
    server.app = app  # type: ignore[attr-defined]
    return server


def serve(cfg: Config, host: str = "127.0.0.1", port: int = 8765, open_browser: bool = True) -> None:
    server = make_server(cfg, host, port)
    url_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    url = f"http://{url_host}:{server.server_address[1]}/"
    print(f"coursemind web · {url}")
    print("只监听本机；按 Ctrl+C 停止。首次 sync/ask 会加载本地模型。")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        server.server_close()
