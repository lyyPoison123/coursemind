from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Callable

from .curator import _render_attachment_range, _render_source_range
from .llm import ChatLLM, extract_json_object
from .store import Store, now_iso


ASSISTANT_SYSTEM = r"""你是「课堂知识库助手」。你只根据这个知识库回答学习问题。

工作方式：
- 每次只输出一个 JSON 对象。不要输出解释、前后缀或 markdown 代码块；不要直接输出中文答案。
- 先用 search_notes 搜相关卡片，再用 read_note 读至少一张卡片；需要核对原话时用 read_source。
- 同一个工具 / 同一份附件不要重复读；读到所需内容后就输出 {"tool":"answer","text":"..."}。
- 课件 / 附件：read_note 返回的 attachments 可以用 read_attachment 查看；证据引用写 [attachment_id slide 3] / [attachment_id page 2]。
- 工具最多 __MAX_TOOL_CALLS__ 次。
- 可用工具：
  {"tool":"search_notes","query":"搜索词"}
  {"tool":"read_note","id":"卡片id"}
  {"tool":"read_source","source_id":"...","from":"00:00:00","to":"00:05:00"}   (from/to 可省)
  {"tool":"read_attachment","attachment_id":"att-...","from_block":1,"to_block":5}  (from/to 可省)
  {"tool":"add_question","text":"把知识库没覆盖的问题记下来"}
  {"tool":"answer","text":"最终回答（markdown）"}
- 收到工具结果后，继续输出下一个 JSON。

回答规则：
- 结论先行，用中文，简洁但把因果说清。
- 引用格式：卡片用 [[note-id]]；逐字稿证据用 [source_id HH:MM:SS]，例如 [[definite-integral]] [lecture-15 00:02:15]；课件证据用 [attachment_id slide 3] 或 [attachment_id page 2]，其中 attachment_id 是 evidence 里以 att- 开头的那个 id，不要写成卡片 id。不要把时间戳写进 [[ ]] 里。
- 时间戳和原话只能来自工具返回的结果，不能自己编。
- 知识库没有覆盖的，就明确说「知识库里没有找到……」，不要拿常识冒充课堂内容。
- 若确需补充一般知识，先标注「（一般常识补充，不是课堂内容）」。
- 不要在还没读任何卡片之前就 add_question；只有读完相关卡片仍然找不到答案时，才调用 add_question 把疑问记入问题清单。
- 如果连续两次 search_notes 都没有结果，不要继续换关键词搜索：直接 add_question 记下这个知识缺口，并用 answer 说明知识库里没有覆盖。
- 回答中不要提及你内部使用了哪些工具，不要输出 JSON 以外的草稿。
"""


def _repair_attachment_citations(store: Store, text: str) -> str:
    """If the model writes [note-id slide 4] for an attachment evidence, point it at att-... ."""
    pat = re.compile(r"\[\[?([A-Za-z0-9_.-]+)\]?\s+((?:slide|page)\s+\d+(?:–\d+)?)\]")

    def repl(m: re.Match) -> str:
        ident, loc = m.group(1), m.group(2)
        if store.get_attachment(ident) is not None:
            return m.group(0)
        n = store.get_note(ident)
        if n is not None:
            for e in store.evidence_for(n["id"]):
                if e.get("attachment_id") and e.get("locator") == loc:
                    return f"[{e['attachment_id']} {loc}]"
        return m.group(0)

    return pat.sub(repl, text)


@dataclass
class AssistantOutcome:
    status: str  # answer | error
    answer: str = ""
    error: str | None = None
    trace: list[dict] = field(default_factory=list)
    added_questions: list[str] = field(default_factory=list)


ToolTrace = Callable[[dict], None]


def _add_question(store: Store, text: str, note_id: str | None = None) -> bool:
    text = text.strip()
    if not text:
        return False
    nid = store.resolve_id(note_id) if note_id else None
    if nid:
        n = store.get_note(nid)
        if n is None:
            nid = None
    cur = store.conn.execute(
        """INSERT OR IGNORE INTO questions (text, note_id, source_id, origin, status, created_at)
           VALUES (?, ?, NULL, 'assistant', 'open', ?)""",
        (text, nid, now_iso()),
    )
    return cur.rowcount > 0


def run_assistant(
    store: Store,
    llm: ChatLLM,
    question: str,
    *,
    max_tool_calls: int = 6,
    on_trace: ToolTrace | None = None,
) -> AssistantOutcome:
    if not question.strip():
        raise ValueError("empty question")
    notes_exist = bool(store.list_notes())
    catalog = store.catalog()
    messages: list[dict] = [
        {"role": "system", "content": ASSISTANT_SYSTEM.replace("__MAX_TOOL_CALLS__", str(max_tool_calls))},
        {
            "role": "user",
            "content": "【知识目录】\n"
            + catalog
            + "\n\n【问题】\n"
            + question.strip()
            + "\n\n请开始。只输出一个 JSON 对象。",
        },
    ]
    trace: list[dict] = []
    added_questions: list[str] = []

    def emit(item: dict) -> None:
        trace.append(item)
        if on_trace:
            on_trace(item)

    tool_calls = 0
    used_search = False
    search_found_any = False
    used_read = False
    json_errors = 0
    turn_limit = max_tool_calls * 2 + 12

    for _turn in range(turn_limit):
        reply = llm.chat(messages)
        messages.append({"role": "assistant", "content": reply})
        try:
            obj = extract_json_object(reply)
        except ValueError as e:
            json_errors += 1
            if json_errors >= 3:
                return AssistantOutcome("error", error=f"模型连续输出非法 JSON：{e}", trace=trace)
            messages.append(
                {"role": "user", "content": '上一条不是合法的 JSON。请只输出一个带 "tool" 字段的 JSON 对象。已经可以回答就用 {"tool":"answer","text":"..."}；还要查就用 {"tool":"search_notes","query":"..."}。不要直接输出中文段落。'}
            )
            continue
        tool = obj.get("tool")
        if not isinstance(tool, str):
            messages.append({"role": "user", "content": '缺少 "tool" 字段。每个回复都必须是带 tool 的 JSON 对象，例如 {"tool":"answer","text":"..."}。'})
            continue

        if tool in ("search_notes", "read_note", "read_source", "read_attachment", "add_question"):
            tool_calls += 1
            if tool_calls > max_tool_calls:
                return AssistantOutcome("error", error=f"超过工具调用上限 {max_tool_calls}", trace=trace)

        if tool == "search_notes":
            query = obj.get("query")
            if not isinstance(query, str) or not query.strip():
                payload: dict = {"error": "search_notes 需要非空 query"}
            else:
                payload = {"results": store.search_notes(query, limit=6)}
                used_search = True
                search_found_any = search_found_any or bool(payload["results"])
            emit({"tool": tool, "args": {"query": query}, "result_count": len(payload.get("results", []))})
            messages.append({"role": "user", "content": "工具结果 search_notes:\n" + json.dumps(payload, ensure_ascii=False)})
        elif tool == "read_note":
            nid = obj.get("id")
            d = store.note_detail(nid) if isinstance(nid, str) else None
            if d is None:
                payload = {"error": f"找不到卡片 {nid!r}"}
            else:
                payload = d
                used_read = True
            emit({"tool": tool, "args": {"id": nid}, "found": d is not None})
            messages.append({"role": "user", "content": "工具结果 read_note:\n" + json.dumps(payload, ensure_ascii=False)})
        elif tool == "read_source":
            sid = obj.get("source_id")
            if not isinstance(sid, str) or not sid.strip():
                payload = {"error": "read_source 需要 source_id"}
            else:
                payload = _render_source_range(store, sid, obj.get("from"), obj.get("to"))
            emit({"tool": tool, "args": {"source_id": sid, "from": obj.get("from"), "to": obj.get("to")}, "error": payload.get("error")})
            messages.append({"role": "user", "content": "工具结果 read_source:\n" + json.dumps(payload, ensure_ascii=False)})
        elif tool == "read_attachment":
            aid = obj.get("attachment_id")
            if not isinstance(aid, str) or not aid.strip():
                payload = {"error": "read_attachment 需要 attachment_id"}
            else:
                payload = _render_attachment_range(store, aid.strip(), obj.get("from_block"), obj.get("to_block"))
            emit({"tool": tool, "args": {"attachment_id": aid, "from_block": obj.get("from_block"), "to_block": obj.get("to_block")}, "error": payload.get("error")})
            messages.append({"role": "user", "content": "工具结果 read_attachment:\n" + json.dumps(payload, ensure_ascii=False)})
        elif tool == "add_question":
            text = obj.get("text")
            searched_empty = used_search and not search_found_any
            if notes_exist and not used_read and not searched_empty:
                payload = {"ok": False, "error": "先 search_notes 并 read_note 相关卡片，确认知识库确实没覆盖，再 add_question。如果搜索完全没有命中，可以直接记问题。"}
            elif not isinstance(text, str) or not text.strip():
                payload = {"error": "add_question 需要非空 text"}
            else:
                inserted = _add_question(store, text, obj.get("note_id"))
                payload = {"ok": True, "inserted": inserted, "text": text.strip()}
                if inserted:
                    added_questions.append(text.strip())
            emit({"tool": tool, "args": {"text": obj.get("text")}, "inserted": payload.get("inserted")})
            messages.append({"role": "user", "content": "工具结果 add_question:\n" + json.dumps(payload, ensure_ascii=False)})
        elif tool == "answer":
            text = obj.get("text")
            if not isinstance(text, str) or not text.strip():
                messages.append({"role": "user", "content": 'answer 需要非空 text 字段。'})
                continue
            if notes_exist and not used_read and not (used_search and not search_found_any):
                messages.append(
                    {
                        "role": "user",
                        "content": "在 answer 之前，请先 search_notes 并 read_note 读知识库里的卡片；不能凭记忆回答。若搜索完全没有命中，可以直接说明未覆盖并 add_question。",
                    }
                )
                continue
            emit({"tool": "answer"})
            text = _repair_attachment_citations(store, text.strip())
            return AssistantOutcome("answer", answer=text, trace=trace, added_questions=added_questions)
        else:
            messages.append(
                {
                    "role": "user",
                    "content": f'未知 tool {tool!r}。可用：search_notes, read_note, read_source, read_attachment, add_question, answer。',
                }
            )
            emit({"tool": str(tool), "error": "unknown"})

    return AssistantOutcome("error", error="模型在限定回合内没有给出 answer", trace=trace, added_questions=added_questions)
