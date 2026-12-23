from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable

from .llm import ChatLLM, extract_json_object
from .ops import PatchError, Preview, preview_ops
from .attachments import attachments_owned_by
from .sources import fmt_ms, parse_timestamp
from .store import Store


CURATOR_SYSTEM = r"""你是课堂知识库的「知识编辑」(Curator)。

你的工作：读一份新讲次，对照已有知识卡片，决定怎样把新知识整合进知识库。
你不是摘要器：不要只把新讲次总结成一张新卡。你要判断新知识与旧知识的关系：
- 旧卡需要补充 / 改写 → update_note
- 讲的其实是同一件事 → merge_notes
- 全新的概念 / 方法 / 例子 → create_note
- 两张卡有关系 → link
- 新说法与旧知识冲突 → flag_conflict（两方都保留，不要自己裁决）
- 还有没解决的问题 → add_question
优先更新、合并、链接；只有确实是新知识时才新建卡片。

工作方式：
- 每次只输出一个 JSON 对象。不要输出解释、前后缀或 markdown 代码块。
- 先看知识目录；如果已有卡片，必须至少 read_note 一张相关旧卡（search_notes 只能帮你找，不能代替读卡），再 propose_patches。
- 本讲可能带有老师的课件（PPT/PDF 等）。它会出现在【本讲课件 / 附件】里，按页/幻灯片给出文字。课件和逐字稿都是课堂证据；两者说法冲突时用 flag_conflict 标出来。read_note 返回的 attachments 是卡片自己的附件，可用 read_attachment 读。
- 如果新讲是某张旧卡所述概念的延伸、应用、性质或补充，必须用 update_note 把新内容补进那张旧卡；必要时再新建更细的子卡。只新建卡片 + link，而完全不改旧卡，不算完成整合。
- 可用工具（每次选一个）：
  {"tool":"search_notes","query":"搜索词"}
  {"tool":"read_note","id":"卡片id"}
  {"tool":"read_source","source_id":"...","from":"00:00:00","to":"00:05:00"}  (from/to 可省)
  {"tool":"read_attachment","attachment_id":"att-...","from_block":1,"to_block":5}  (from/to 可省)
  {"tool":"propose_patches","summary":"一句话说明这次整合","ops":[...]}
  {"tool":"done","summary":"没有值得写入知识库的改动"}
- 收到「工具结果」后，继续输出下一个 JSON。
- 最多 4 个 ops；工具调用最多 __MAX_TOOL_CALLS__ 次。

ops 的 schema：
1) 新建卡片：
{"op":"create_note","id":"english-slug","title":"中文标题","kind":"concept","summary":"一句话摘要","body":"markdown 正文","evidence":[{"source_id":"...","quote":"逐字稿或课件原话"}],"reason":"为什么新建"}
2) 改写旧卡：
{"op":"update_note","id":"existing-id","base_version":2,"title":"可选","summary":"可选","new_body":"完整的新正文","evidence":[{"source_id":"...","quote":"逐字稿原话"}],"reason":"补充了什么"}
3) 建立链接：
{"op":"link","from":"卡片id","to":"卡片id","relation":"前置/应用/对比/相关","reason":"..."}
4) 标冲突：
{"op":"flag_conflict","note":"卡片id","claim_a":"旧说法","claim_b":"新说法","evidence":[{"source_id":"...","quote":"..."},{"source_id":"...","quote":"..."}],"reason":"..."}
5) 提问题：
{"op":"add_question","text":"...","note_id":"可选","reason":"..."}
6) 合并重复：
{"op":"merge_notes","into":"保留的id","from":["被并掉的id"],"base_version":3,"new_body":"合并后的完整正文","summary":"可选","evidence":[...],"reason":"..."}

硬性规则：
- evidence.quote 必须从逐字稿或课件里原样复制：3–80 个字，不改写，不加省略号，不加引号。
  证据来自逐字稿时写 {"source_id":"lecture-15","quote":"..."}；来自课件时写 {"attachment_id":"att-xxxx","quote":"..."}（二选一，不要同时给）。
  课件证据用课件块里给出的 attachment_id；不要自称时间戳。
- create_note 和 update_note 必须至少有一条 evidence；flag_conflict 必须至少两条。工具校验失败会返回错误，你要改正后再 propose_patches。
- update_note / merge_notes 的 base_version 必须填写刚才 read_note 返回的 version，不要猜。
- id 只能用小写英文、数字、-、_（2–64 位）。新建时用有意义的 slug。
- new_body / body 是这张卡的完整内容；不要写 # 一级标题；不要写「## 证据」「## 相关链接」这类系统自动生成的区块。
- 改写时保留旧卡里仍然正确、有用的信息，不要无故删旧内容。
- 只写逐字稿或课件讲过、有证据支持的内容，不编造。
- 正文禁止加入逐字稿/课件没有提到的课外例子、物理/工程应用、人物、类比或其他说法。若课件写了而逐字稿没说，可以用，但 evidence 要引课件。
- 新卡标题 2–16 字；一张卡聚焦一个概念；一讲新建卡片不超过 3 张；已有旧卡能承载的不要新建。
- 新卡的 id 使用和主题相关的英文 slug（不要随机串或通用编号）。
"""


@dataclass
class CuratorOutcome:
    status: str  # proposal | done | error
    summary: str = ""
    preview: Preview | None = None
    error: str | None = None
    trace: list[dict] = field(default_factory=list)


ToolTrace = Callable[[dict], None]


def _source_block(store: Store, source_id: str, max_chars: int) -> str:
    src = store.get_source(source_id)
    assert src is not None
    segs = store.get_segments(source_id)
    transcript = "\n".join(f"[{fmt_ms(s['start_ms'])}] {s['text']}" for s in segs)
    header = (
        "【新讲次】\n"
        f"source_id: {src['id']}\n"
        f"course: {src['course']}\n"
        f"title: {src['title']}\n"
        f"date: {src['date']}\n\n"
    )
    digest = (src.get("digest") or "").strip()
    block = header + "【一讲摘要】\n" + (digest or "（没有摘要）") + "\n\n【逐字稿】\n"
    budget = max(1000, max_chars - len(block) - len(transcript))
    if len(transcript) > budget:
        cut = transcript[:budget].rsplit("\n", 1)[0]
        block += cut + "\n…（逐字稿过长，后面被截断；可用 read_source 查看指定时间段）\n"
    else:
        block += transcript + "\n"
    return block


def _render_source_range(store: Store, source_id: str, from_s: str | None, to_s: str | None) -> dict:
    src = store.get_source(source_id)
    if src is None:
        return {"error": f"找不到 source: {source_id}"}
    segs = store.get_segments(source_id)
    from_ms = parse_timestamp(from_s) if from_s else 0
    to_ms = parse_timestamp(to_s) if to_s else None
    if from_ms is None:
        return {"error": f"无法解析 from 时间 {from_s!r}，用 HH:MM:SS"}
    picked = [s for s in segs if s["start_ms"] >= from_ms and (to_ms is None or s["start_ms"] <= to_ms)]
    if not picked:
        picked = segs[:10]
    # keep tool payload small
    out = []
    size = 0
    for s in picked:
        line = f"[{fmt_ms(s['start_ms'])}] {s['text']}"
        if size + len(line) > 5000 and out:
            break
        out.append(line)
        size += len(line)
    return {
        "source_id": source_id,
        "title": src["title"],
        "text": "\n".join(out) + ("\n…（已截断）" if len(out) < len(picked) else ""),
    }


def _render_attachment_range(
    store: Store,
    attachment_id: str,
    from_block: int | None = None,
    to_block: int | None = None,
) -> dict:
    att = store.get_attachment(attachment_id)
    if att is None:
        return {"error": f"找不到附件: {attachment_id!r}"}
    blocks = store.blocks_for_attachment(attachment_id)
    out = []
    size = 0
    try:
        fb = int(from_block) if from_block is not None else 1
        tb = int(to_block) if to_block is not None else 10**9
    except (TypeError, ValueError):
        return {"error": "from_block / to_block 必须是整数块号"}
    for b in blocks:
        if b["seq"] < fb or b["seq"] > tb:
            continue
        line = f"[{attachment_id} {b['locator']}] {b['text']}"
        if size + len(line) > 5000 and out:
            break
        out.append(line)
        size += len(line)
    return {
        "attachment_id": attachment_id,
        "title": att["title"],
        "filename": att["filename"],
        "file_type": att["file_type"],
        "page_count": att["page_count"],
        "status": att["status"],
        "blocks": out,
        "text": "\n".join(out) + ("\n…（还有更多，调整 from_block/to_block 继续读）" if len(out) < len(blocks) else ""),
    }


def run_curator(
    store: Store,
    llm: ChatLLM,
    source_id: str,
    *,
    max_tool_calls: int = 8,
    max_lecture_chars: int = 14000,
    max_attachment_chars: int = 8000,
    on_trace: ToolTrace | None = None,
) -> CuratorOutcome:
    src = store.get_source(source_id)
    if src is None:
        raise ValueError(f"unknown source: {source_id}")
    catalog = store.catalog()
    notes_exist = bool(store.list_notes())
    att_block = attachments_owned_by(store, "source", source_id, max_attachment_chars)
    context = _source_block(store, source_id, max_lecture_chars)
    if att_block:
        context += "\n\n" + att_block
    context += "\n【已有知识目录】\n" + catalog + "\n\n请开始整合。只输出一个 JSON 对象。"
    messages: list[dict] = [
        {"role": "system", "content": CURATOR_SYSTEM.replace("__MAX_TOOL_CALLS__", str(max_tool_calls))},
        {"role": "user", "content": context},
    ]
    trace: list[dict] = []

    def emit(item: dict) -> None:
        trace.append(item)
        if on_trace:
            on_trace(item)

    tool_calls = 0
    read_any = not notes_exist
    nudged_no_update = False
    json_errors = 0
    turn_limit = max_tool_calls * 2 + 12  # allow JSON format retries + validation feedback

    for _turn in range(turn_limit):
        reply = llm.chat(messages)
        messages.append({"role": "assistant", "content": reply})
        try:
            obj = extract_json_object(reply)
        except ValueError as e:
            json_errors += 1
            if json_errors >= 3:
                return CuratorOutcome("error", error=f"模型连续输出非法 JSON：{e}; 最后回复：{reply[:300]}", trace=trace)
            messages.append(
                {
                    "role": "user",
                    "content": '上一条不是合法的 JSON。请只输出一个带 tool 字段的 JSON 对象；可以查资料，也可以 {"tool":"propose_patches","ops":[...]} 或 {"tool":"done"}。',
                }
            )
            continue

        tool = obj.get("tool")
        if not isinstance(tool, str):
            messages.append({"role": "user", "content": '缺少 "tool" 字段。请输出一个工具 JSON。'})
            continue
        if tool == "done":
            return CuratorOutcome("done", summary=str(obj.get("summary", "")), trace=trace)

        if tool in ("search_notes", "read_note", "read_source", "read_attachment", "propose_patches"):
            tool_calls += 1
            if tool_calls > max_tool_calls:
                return CuratorOutcome("error", error=f"超过工具调用上限 {max_tool_calls}", trace=trace)

        if tool == "search_notes":
            query = obj.get("query")
            if not isinstance(query, str) or not query.strip():
                payload: dict = {"error": "search_notes 需要非空 query"}
            else:
                results = store.search_notes(query, limit=6)
                payload = {"results": results}
                if not results:
                    payload["hint"] = "0 条命中：换一个更宽泛的词搜索，或从目录里选一张相关旧卡直接 read_note。"
            emit({"tool": tool, "args": {"query": query}, "result_count": len(payload.get("results", []))})
            messages.append(
                {"role": "user", "content": "工具结果 search_notes:\n" + json.dumps(payload, ensure_ascii=False) + "\n下一步继续输出一个 JSON。"}
            )
        elif tool == "read_note":
            nid = obj.get("id")
            d = store.note_detail(nid) if isinstance(nid, str) else None
            if d is None:
                payload = {"error": f"找不到卡片 {nid!r}"}
            else:
                payload = d
                read_any = True
            emit({"tool": tool, "args": {"id": nid}, "found": d is not None})
            messages.append(
                {"role": "user", "content": "工具结果 read_note:\n" + json.dumps(payload, ensure_ascii=False) + "\n下一步继续输出一个 JSON。"}
            )
        elif tool == "read_source":
            sid = obj.get("source_id") or source_id
            payload = _render_source_range(store, sid, obj.get("from"), obj.get("to"))
            emit({"tool": tool, "args": {"source_id": sid, "from": obj.get("from"), "to": obj.get("to")}, "error": payload.get("error")})
            messages.append(
                {"role": "user", "content": "工具结果 read_source:\n" + json.dumps(payload, ensure_ascii=False) + "\n下一步继续输出一个 JSON。"}
            )
        elif tool == "read_attachment":
            aid = obj.get("attachment_id")
            if not isinstance(aid, str) or not aid.strip():
                payload = {"error": "read_attachment 需要 attachment_id"}
            else:
                payload = _render_attachment_range(store, aid.strip(), obj.get("from_block"), obj.get("to_block"))
            emit({"tool": tool, "args": {"attachment_id": aid, "from_block": obj.get("from_block"), "to_block": obj.get("to_block")}, "error": payload.get("error")})
            messages.append({"role": "user", "content": "工具结果 read_attachment:\n" + json.dumps(payload, ensure_ascii=False)})
        elif tool == "propose_patches":
            if not read_any:
                payload = {"ok": False, "error": "请先 read_note 至少一张已有知识卡片（从目录里选最相关的一张），再 propose_patches。只 search 过还不够。"}
                emit({"tool": tool, "rejected": "not_read_yet"})
                messages.append({"role": "user", "content": "工具结果 propose_patches:\n" + json.dumps(payload, ensure_ascii=False)})
                continue
            ops = obj.get("ops")
            summary = str(obj.get("summary") or "")
            try:
                preview = preview_ops(store, ops, source_id, summary=summary)  # type: ignore[arg-type]
            except PatchError as e:
                payload = {
                    "ok": False,
                    "error": str(e),
                    "hint": "根据错误修正 ops，再输出一个完整的 propose_patches JSON。quote 要逐字复制逐字稿。",
                }
                emit({"tool": tool, "error": str(e)})
                messages.append({"role": "user", "content": "工具结果 propose_patches:\n" + json.dumps(payload, ensure_ascii=False)})
                continue
            # Integration guard: if notes exist but nothing old was changed, ask once
            # whether this really is a brand-new topic before accepting create-only output.
            changed_old = any(c.get("kind") in ("update", "merge") for c in preview.changes)
            if notes_exist and not changed_old and not nudged_no_update:
                nudged_no_update = True
                payload = {
                    "ok": "needs_reconsideration",
                    "message": "这次 ops 里没有 update_note / merge_notes：没有任何旧卡被改动。"
                    "如果新讲是某张旧卡的延伸、应用、性质或补充，请 read_note 那张旧卡并用 update_note 把新内容补进去。"
                    "如果确认是全新的独立主题，就再次 propose 同样（或修正后的）ops，并在 summary 里说明为什么不需要改旧卡。",
                }
                emit({"tool": tool, "nudge": "no_update"})
                messages.append({"role": "user", "content": "工具结果 propose_patches:\n" + json.dumps(payload, ensure_ascii=False)})
                continue
            emit({"tool": tool, "summary": summary, "ops": len(preview.changes)})
            return CuratorOutcome("proposal", summary=summary, preview=preview, trace=trace)
        else:
            messages.append(
                {
                    "role": "user",
                    "content": f'未知 tool {tool!r}。可用：search_notes, read_note, read_source, read_attachment, propose_patches, done。',
                }
            )
            emit({"tool": str(tool), "error": "unknown"})

    return CuratorOutcome("error", error="模型在限定回合内没有提出 patch 或 done", trace=trace)
