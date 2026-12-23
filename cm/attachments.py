from __future__ import annotations

import hashlib
import mimetypes
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .store import now_iso

if TYPE_CHECKING:  # pragma: no cover
    from .config import Config
    from .store import Store


SUPPORTED = {".pdf", ".pptx", ".txt", ".md", ".markdown", ".docx"}
TEXT_EXTS = {".txt", ".md", ".markdown"}


class AttachmentError(ValueError):
    pass


@dataclass
class Extraction:
    blocks: list[dict] = field(default_factory=list)
    page_count: int = 0
    status: str = "ready"
    error: str = ""


def _clean(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+$", "", ln) for ln in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _chunk_text(text: str, prefix: str, chunk_size: int = 3000) -> list[dict]:
    """Split long plain text at paragraph/line boundaries into locatable blocks."""
    text = _clean(text)
    if not text:
        return []
    parts: list[str] = []
    cur: list[str] = []
    size = 0
    for para in text.split("\n"):
        if size + len(para) + 1 > chunk_size and cur:
            parts.append("\n".join(cur).strip())
            cur, size = [], 0
        cur.append(para)
        size += len(para) + 1
    if cur:
        parts.append("\n".join(cur).strip())
    return [
        {"seq": i + 1, "locator": f"{prefix} {i + 1}", "text": p}
        for i, p in enumerate(parts)
        if p.strip()
    ]


def _extract_pdf(path: Path) -> Extraction:
    try:
        from pypdf import PdfReader
    except Exception as e:  # pragma: no cover
        raise AttachmentError("解析 PDF 需要 pypdf：pip install pypdf") from e
    try:
        reader = PdfReader(str(path))
    except Exception as e:
        raise AttachmentError(f"无法打开 PDF：{e}") from e
    blocks: list[dict] = []
    page_count = len(reader.pages)
    for i, page in enumerate(reader.pages, 1):
        try:
            text = _clean(page.extract_text() or "")
        except Exception:
            text = ""
        if text:
            blocks.append({"seq": len(blocks) + 1, "locator": f"page {i}", "text": text})
    if not blocks:
        return Extraction(blocks=[], page_count=page_count, status="empty",
                          error="PDF 中没有可提取的文字（可能是扫描件，需要 OCR）")
    return Extraction(blocks=blocks, page_count=page_count)


def _shape_texts(shape) -> list[str]:
    out: list[str] = []
    # group shapes
    try:
        if hasattr(shape, "shapes"):
            for sub in shape.shapes:
                out.extend(_shape_texts(sub))
            return out
    except Exception:
        pass
    try:
        if getattr(shape, "has_text_frame", False):
            t = _clean(shape.text_frame.text)
            if t:
                out.append(t)
    except Exception:
        pass
    try:
        if getattr(shape, "has_table", False):
            for row in shape.table.rows:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells]
                if any(cells):
                    out.append(" | ".join(cells))
    except Exception:
        pass
    return out


def _extract_pptx(path: Path) -> Extraction:
    try:
        from pptx import Presentation
    except Exception as e:  # pragma: no cover
        raise AttachmentError("解析 PPTX 需要 python-pptx：pip install python-pptx") from e
    try:
        prs = Presentation(str(path))
    except Exception as e:
        raise AttachmentError(f"无法打开 PPTX：{e}") from e
    slides = list(prs.slides)
    blocks: list[dict] = []
    for i, slide in enumerate(slides, 1):
        chunks: list[str] = []
        for shape in slide.shapes:
            chunks.extend(_shape_texts(shape))
        try:
            if slide.has_notes_slide:
                notes = _clean(slide.notes_slide.notes_text_frame.text)
                if notes:
                    chunks.append("［备注］" + notes)
        except Exception:
            pass
        # remove adjacent duplicate chunks while preserving reading order
        dedup: list[str] = []
        for c in chunks:
            if c and (not dedup or c != dedup[-1]):
                dedup.append(c)
        text = _clean("\n\n".join(dedup))
        if text:
            blocks.append({"seq": len(blocks) + 1, "locator": f"slide {i}", "text": text})
    if not blocks:
        return Extraction(blocks=[], page_count=len(slides), status="empty",
                          error="PPTX 中没有可提取的文字")
    return Extraction(blocks=blocks, page_count=len(slides))


def _extract_docx(path: Path) -> Extraction:
    try:
        from docx import Document
    except Exception as e:  # pragma: no cover
        raise AttachmentError("解析 DOCX 需要 python-docx：pip install python-docx") from e
    try:
        doc = Document(str(path))
    except Exception as e:
        raise AttachmentError(f"无法打开 DOCX：{e}") from e
    pieces: list[str] = []
    for p in doc.paragraphs:
        t = _clean(p.text)
        if t:
            pieces.append(t)
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            if any(cells):
                pieces.append(" | ".join(cells))
    text = "\n".join(pieces)
    blocks = _chunk_text(text, "part")
    if not blocks:
        return Extraction(blocks=[], page_count=0, status="empty", error="DOCX 中没有可提取的文字")
    return Extraction(blocks=blocks, page_count=0)


def _extract_text(path: Path) -> Extraction:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            text = path.read_text(encoding="gb18030")
        except Exception as e:
            raise AttachmentError(f"无法读取文本文件（需 UTF-8 或 GB18030）：{e}") from e
    blocks = _chunk_text(text, "part")
    if not blocks:
        return Extraction(blocks=[], page_count=0, status="empty", error="附件是空文本")
    return Extraction(blocks=blocks, page_count=0)


def extract_attachment(path: str | Path) -> Extraction:
    path = Path(path).expanduser()
    if not path.exists() or not path.is_file():
        raise AttachmentError(f"找不到文件：{path}")
    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise AttachmentError(
            f"暂不支持 {ext or '无扩展名'} 附件；可用格式：PPTX、PDF、DOCX、TXT、MD。"
            "（.ppt/.doc 请先另存/转成 .pptx/.docx；图片/扫描件 OCR 还没接）"
        )
    if ext == ".pdf":
        return _extract_pdf(path)
    if ext == ".pptx":
        return _extract_pptx(path)
    if ext == ".docx":
        return _extract_docx(path)
    return _extract_text(path)


def _aid(owner_type: str, owner_id: str, sha256: str) -> str:
    return "att-" + hashlib.sha1(f"{owner_type}:{owner_id}:{sha256}".encode()).hexdigest()[:10]


def attach_file(
    store: "Store",
    cfg: "Config",
    owner_type: str,
    owner_id: str,
    path: str | Path,
    title: str | None = None,
) -> tuple[dict, bool]:
    """Attach a file to a source or note. Returns (attachment_row, created?)."""
    if owner_type == "source":
        if store.get_source(owner_id) is None:
            raise AttachmentError(f"找不到讲次 source：{owner_id!r}（先 cm import 这个讲次）")
    elif owner_type == "note":
        note = store.get_note(owner_id)
        if note is None or note["status"] != "active":
            raise AttachmentError(f"找不到可用的卡片：{owner_id!r}")
        owner_id = note["id"]
    else:
        raise AttachmentError("owner_type 只能是 source 或 note")

    path = Path(path).expanduser()
    if not path.exists() or not path.is_file():
        raise AttachmentError(f"找不到文件：{path}")
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    existing = store.one(
        "SELECT * FROM attachments WHERE owner_type=? AND owner_id=? AND sha256=?",
        (owner_type, owner_id, sha),
    )
    if existing is not None:
        return existing, False

    ext = path.suffix.lower()
    extraction = extract_attachment(path)
    aid = _aid(owner_type, owner_id, sha)
    dest_dir = cfg.attachments_dir / aid
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / path.name
    if not dest.exists():
        dest.write_bytes(data)
    file_type = ext.lstrip(".") if ext else "file"
    mime = mimetypes.guess_type(path.name)[0] or ""
    att = {
        "id": aid,
        "owner_type": owner_type,
        "owner_id": owner_id,
        "filename": path.name,
        "title": title or path.stem,
        "path": cfg.rel(dest),
        "mime": mime,
        "file_type": file_type,
        "sha256": sha,
        "page_count": extraction.page_count,
        "status": extraction.status,
        "error": extraction.error,
        "created_at": now_iso(),
    }
    store.insert_attachment(att, extraction.blocks)
    return store.get_attachment(aid) or att, True


def attachment_text(store: "Store", attachment: dict, max_chars: int = 8000) -> str:
    blocks = store.blocks_for_attachment(attachment["id"])
    lines: list[str] = []
    header = (
        f"[[附件 {attachment['id']}]] {attachment['title']} · "
        f"{attachment['file_type']} · {attachment['page_count'] or '?'} 页 · {attachment['filename']}"
    )
    lines.append(header)
    if attachment.get("status") != "ready":
        lines.append(f"（未提取到文字：{attachment.get('error') or '空附件'}）")
        return "\n".join(lines)
    total = len(header)
    for b in blocks:
        line = f"[{attachment['id']} {b['locator']}] {b['text']}"
        if total + len(line) > max_chars and len(lines) > 1:
            lines.append(f"…（附件过长，后面被截断；可用 read_attachment(\"{attachment['id']}\", from_block=...) 继续读）")
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def attachments_owned_by(store: "Store", owner_type: str, owner_id: str, max_chars: int = 8000) -> str:
    atts = store.attachments_for(owner_type, owner_id)
    if not atts:
        return ""
    parts = [attachment_text(store, a, max_chars).strip() for a in atts]
    return "【本讲课件 / 附件】\n" + "\n\n".join(p for p in parts if p)
