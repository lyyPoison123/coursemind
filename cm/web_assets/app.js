/* coursemind local UI — no build step, no dependencies. */
"use strict";

let S = null;
let currentNoteId = null;
let currentPreview = null;
let busyDepth = 0;
let chat = [];

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const KIND_LABEL = {
  concept: "概念", method: "方法", example: "例题", overview: "总览",
  question: "问题", note: "笔记", definition: "定义", theorem: "定理",
};
const kindLabel = (k) => KIND_LABEL[k] || k || "卡片";

function esc(v) {
  return String(v ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#039;");
}
function shortDate(iso) {
  if (!iso) return "";
  const s = String(iso);
  return s.length >= 16 ? s.slice(5, 16).replace("T", " ") : s;
}

function inlineMd(s) {
  s = s.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/\$([^$\n]+)\$/g, (m) => `<span class="mathinline">${m}</span>`);
  s = s.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (m, id, label) =>
    `<a href="#" class="wikilink" data-note="${id}">${label || id}</a>`);
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
    '<a href="$2" target="_blank" rel="noopener">$1</a>');
  return s;
}

function mdToHtml(md) {
  const lines = esc(md || "").split("\n");
  const out = [];
  let para = [];
  let listType = null;
  let inCode = false;
  let code = [];
  const flushPara = () => {
    if (para.length) { out.push("<p>" + inlineMd(para.join(" ")) + "</p>"); para = []; }
  };
  const flushList = () => {
    if (listType) { out.push("</" + listType + ">"); listType = null; }
  };
  for (const raw of lines) {
    const t = raw.trim();
    if (inCode) {
      if (t.startsWith("```")) { out.push("<pre>" + code.join("\n") + "</pre>"); code = []; inCode = false; }
      else code.push(raw);
      continue;
    }
    if (t.startsWith("```")) { flushPara(); flushList(); inCode = true; continue; }
    if (!t) { flushPara(); flushList(); continue; }
    if (/^\$\$.*\$\$$/.test(t)) { flushPara(); flushList(); out.push('<div class="mathblock">' + t + "</div>"); continue; }
    if (/^#{1,4}\s+/.test(t)) {
      flushPara(); flushList();
      const m = t.match(/^(#{1,4})\s+(.*)$/);
      const lvl = m[1].length;
      out.push(`<h${lvl}>${inlineMd(m[2])}</h${lvl}>`);
      continue;
    }
    if (/^[-*]\s+/.test(t)) {
      flushPara();
      if (listType !== "ul") { flushList(); listType = "ul"; out.push("<ul>"); }
      out.push("<li>" + inlineMd(t.replace(/^[-*]\s+/, "")) + "</li>");
      continue;
    }
    if (/^\d+\.\s+/.test(t)) {
      flushPara();
      if (listType !== "ol") { flushList(); listType = "ol"; out.push("<ol>"); }
      out.push("<li>" + inlineMd(t.replace(/^\d+\.\s+/, "")) + "</li>");
      continue;
    }
    if (t.startsWith("&gt; ")) {
      flushPara(); flushList();
      out.push("<blockquote>" + inlineMd(t.slice(5)) + "</blockquote>");
      continue;
    }
    if (t === "---") { flushPara(); flushList(); out.push("<hr>"); continue; }
    if (listType) flushList();
    para.push(t);
  }
  flushPara(); flushList();
  if (inCode) out.push("<pre>" + code.join("\n") + "</pre>");
  return out.join("\n");
}

function typesetMath(root) {
  if (!root || !window.renderMathInElement) return;
  try {
    window.renderMathInElement(root, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\[", right: "\\]", display: true },
        { left: "\\(", right: "\\)", display: false },
        { left: "$", right: "$", display: false }
      ],
      throwOnError: false, strict: "ignore", trust: false,
      ignoredTags: ["script", "noscript", "style", "textarea", "pre", "code"]
    });
  } catch (e) { /* math failure must never break the UI */ }
}

async function api(url, options) {
  let res;
  try { res = await fetch(url, options || {}); }
  catch (e) { throw new Error("连接不上本地服务，请确认 cm web 还在运行"); }
  let data;
  try { data = await res.json(); } catch (e) { throw new Error("服务器返回了无法解析的内容"); }
  if (!res.ok || data.ok === false) throw new Error(data.error || `请求失败（${res.status}）`);
  return data;
}

function toast(msg, type, ms) {
  const el = document.createElement("div");
  el.className = "toast" + (type === "error" ? " error" : "");
  el.textContent = msg;
  $("#toasts").appendChild(el);
  setTimeout(() => { el.remove(); }, ms || 4200);
}
function busyOn(text) {
  busyDepth += 1;
  if (text) $("#busy-text").textContent = text;
  $("#busy").classList.add("show");
}
function busyOff() {
  busyDepth = Math.max(0, busyDepth - 1);
  if (busyDepth === 0) $("#busy").classList.remove("show");
}

/* ---------------- tabs ---------------- */
function switchTab(name) {
  if (!["notes", "sources", "ask"].includes(name)) name = "notes";
  $$(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === "panel-" + name));
  if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
  if (name === "ask") setTimeout(() => $("#ask-input").focus(), 40);
  window.scrollTo({ top: 0, behavior: "smooth" });
}

/* ---------------- state / render ---------------- */
async function loadState() {
  try {
    S = await api("/api/state");
    renderAll();
  } catch (e) {
    toast(e.message, "error", 8000);
  }
}

function renderAll() {
  if (!S) return;
  renderStats();
  renderNotes();
  renderQuestions();
  renderRecent();
  renderSources();
  $("#footer-model").textContent = "本地模型：" + S.provider + (S.provider === "mlx" ? " · Qwen3-4B" : "");
  $("#footer-model").title = String(S.model || "");
  $("#footer-root").textContent = S.root;
}

function renderStats() {
  const st = S.stats;
  const items = [
    [st.notes, "知识卡片"], [st.sources, "讲次"], [st.sources_pending, "待整合"],
    [st.attachments, "课件附件"], [st.questions_open, "待答问题"],
  ];
  $("#stats").innerHTML = items.map(([num, label], i) =>
    `<div class="stat${i === 2 && num > 0 ? " accent" : ""}"><span class="num">${esc(num)}</span><span class="label">${label}</span></div>`
  ).join("");
  const tn = $('.tab[data-tab="notes"]');
  const ts = $('.tab[data-tab="sources"]');
  if (tn) tn.innerHTML = `知识卡片 <span class="n">${st.notes}</span>`;
  if (ts) ts.innerHTML = `讲次与课件 <span class="n">${st.sources}</span>${st.sources_pending ? ` <span class="n" style="background:#fbf0db;color:#9a631b">待整合 ${st.sources_pending}</span>` : ""}`;
}

function renderNotes() {
  const list = S.notes || [];
  $("#notes-grid").innerHTML = list.map((n) => `
    <button class="note-card" data-note="${esc(n.id)}">
      <div class="note-top"><span class="chip kind">${esc(kindLabel(n.kind))}</span><span class="chip version">v${esc(n.version)}</span></div>
      <h3 class="note-title">${esc(n.title)}</h3>
      <p class="note-summary">${esc(n.summary)}</p>
      <div class="note-bottom">
        <span>${esc(n.evidence_count)} 条证据${n.attachments && n.attachments.length ? " · " + n.attachments.length + " 个附件" : ""}</span>
        <span>${esc(shortDate(n.updated_at))}</span>
      </div>
    </button>`).join("");
  $("#notes-empty").classList.toggle("hidden", list.length > 0);
}

function renderQuestions() {
  const qs = S.questions || [];
  $("#question-count").textContent = qs.length;
  const list = qs.length
    ? qs.map((q) => `<div class="small-item"><div>${esc(q.text)}</div><div class="meta">${q.note_title ? esc(q.note_title) + " · " : ""}${esc(q.origin || "assistant")}</div></div>`).join("")
    : `<div class="quiet">目前没有问题。</div>`;
  $("#questions-list").innerHTML = list;
}

function renderRecent() {
  const ps = S.patches || [];
  $("#patch-count").textContent = ps.length;
  const statusLabel = { applied: "已应用", undone: "已撤销" };
  const list = ps.length
    ? ps.slice(0, 5).map((p) => `<div class="small-item"><div>${esc(p.summary || "（无说明）")}</div><div class="meta">#${esc(p.id)} · ${esc(statusLabel[p.status] || p.status)} · ${esc(shortDate(p.applied_at || p.created_at))}${p.ops && p.ops.length ? " · " + p.ops.map(esc).join(" / ") : ""}</div></div>`).join("")
    : `<div class="quiet">还没有改动。</div>`;
  $("#recent-list").innerHTML = list;
}

function attChip(a, ownerType) {
  const meta = `${a.page_count || "?"} 页`;
  const warn = a.status !== "ready";
  const cls = "att-chip" + (warn ? " warn" : "");
  return `<span class="${cls}" title="${esc(a.error || a.filename)}">
    <span class="att-kind">${esc(a.file_type || "file")}</span>
    <a href="/api/attachment/raw?id=${esc(a.id)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:none">${esc(a.filename)}</a>
    <span class="att-meta">· ${esc(meta)}</span>
    <button class="linklike" data-action="att-text" data-id="${esc(a.id)}" title="查看 LLM 读到的文字">看文字</button>
  </span>`;
}

function renderSources() {
  const list = S.sources || [];
  $("#sources-list").innerHTML = list.map((s) => {
    const isPending = s.status === "pending";
    const statusText = isPending ? "待整合" : s.status === "processed" ? "已整合" : s.status;
    const atts = s.attachments || [];
    return `<article class="source-card ${isPending ? "pending" : ""}">
      <div class="source-row">
        <div class="source-head-left">
          <h3 class="source-title">${esc(s.title)}</h3>
          <div class="source-sub">
            <span class="chip kind">${esc(s.course || "未分类")}</span>
            ${s.date ? `<span>${esc(s.date)}</span><span class="dot">·</span>` : ""}
            <span>${esc(s.id)}</span><span class="dot">·</span><span>${atts.length} 个附件</span>
          </div>
        </div>
        <div class="source-actions">
          <span class="chip ${isPending ? "pending" : "processed"}">${esc(statusText)}</span>
          ${isPending ? `<button class="btn primary small" data-action="preview" data-id="${esc(s.id)}">开始整理</button>` : ""}
          <button class="btn secondary small" data-action="attach" data-id="${esc(s.id)}">＋ 课件</button>
        </div>
      </div>
      <div class="source-attachments">${atts.length ? atts.map((a) => attChip(a, "source")).join("") : '<span class="quiet" style="font-size:12px">还没有课件；可以挂 PPT / PDF</span>'}</div>
    </article>`;
  }).join("");
  $("#sources-empty").classList.toggle("hidden", list.length > 0);
}

/* ---------------- note drawer ---------------- */
function drawerOpen() {
  $("#drawer").classList.add("open");
  $("#drawer").setAttribute("aria-hidden", "false");
  $("#drawer-backdrop").classList.add("open");
  document.body.style.overflow = "hidden";
}
function drawerClose() {
  $("#drawer").classList.remove("open");
  $("#drawer").setAttribute("aria-hidden", "true");
  $("#drawer-backdrop").classList.remove("open");
  document.body.style.overflow = "";
  currentNoteId = null;
}

function evidenceHtm(e) {
  if (e.attachment_id) {
    return `<li class="evidence-item">
      <div class="evidence-head"><span class="chip evidence-slide">课件</span><span class="evidence-loc">${esc(e.attachment_id)} · ${esc(e.locator)}</span></div>
      <blockquote>${esc(e.quote)}</blockquote></li>`;
  }
  return `<li class="evidence-item">
    <div class="evidence-head"><span class="chip evidence-transcript">逐字稿</span><span class="evidence-loc">${esc(e.source_id)} · ${esc(e.time || "")}</span></div>
    <blockquote>${esc(e.quote)}</blockquote></li>`;
}

function renderNoteDetail(n) {
  const evs = n.evidence || [];
  const outs = n.links_out || [];
  const ins = n.links_in || [];
  const edges = [];
  outs.forEach((e) => edges.push(`<div class="edge-row"><span class="chip">→</span><a href="#" class="wikilink" data-note="${esc(e.to)}">${esc(e.to_title || e.to)}</a><span class="edge-rel">${esc(e.relation || "相关")}</span></div>`));
  ins.forEach((e) => edges.push(`<div class="edge-row"><span class="chip">←</span><a href="#" class="wikilink" data-note="${esc(e.from)}">${esc(e.from_title || e.from)}</a><span class="edge-rel">${esc(e.relation || "相关")}</span></div>`));
  const conflicts = (n.conflicts || []).map((c) => `<div class="conflict-box"><strong>A：</strong>${esc(c.claim_a)}<br><strong>B：</strong>${esc(c.claim_b)}${c.reason ? `<div class="meta">${esc(c.reason)}</div>` : ""}</div>`).join("");
  const questions = (n.open_questions || []).map((q) => `<div class="small-item">Q${esc(q.id)} · ${esc(q.text)}</div>`).join("");
  const atts = (n.attachments || []).map((a) => `<div class="attachment-item"><div><span class="chip kind">${esc(a.file_type || "file")}</span> <a href="/api/attachment/raw?id=${esc(a.id)}" target="_blank" rel="noopener">${esc(a.filename)}</a> <span class="att-meta">· ${esc(a.page_count || "?")} 页 · ${esc(a.block_count)} 块${a.status !== "ready" ? " · 未提取到文字" : ""}</span></div><div class="att-actions"><button class="linklike" data-action="att-text" data-id="${esc(a.id)}">看文字</button></div></div>`).join("");

  $("#drawer-body").innerHTML = `
    <div class="badge-row"><span class="chip kind">${esc(kindLabel(n.kind))}</span><span class="chip version">v${esc(n.version)}</span><span class="chip kind">${esc(n.course || "未分类")}</span></div>
    <h2>${esc(n.title)}</h2>
    <p class="note-summary">${esc(n.summary)}</p>
    <div class="badge-row"><button class="btn secondary small" data-action="drawer-attach">＋ 给这张卡挂附件</button></div>
    <div class="drawer-section"><div class="md-body">${mdToHtml(n.body)}</div></div>
    <div class="drawer-section"><h3>证据 <span class="count-pill">${evs.length}</span></h3>${evs.length ? `<ul class="evidence-list">${evs.map(evidenceHtm).join("")}</ul>` : '<div class="quiet">还没有证据。</div>'}</div>
    ${edges.length ? `<div class="drawer-section"><h3>相关 <span class="count-pill">${edges.length}</span></h3><div class="edge-list">${edges.join("")}</div></div>` : ""}
    ${conflicts ? `<div class="drawer-section"><h3>冲突待确认</h3>${conflicts}</div>` : ""}
    ${questions ? `<div class="drawer-section"><h3>仍待解决</h3>${questions}</div>` : ""}
    <div class="drawer-section"><h3>附件 <span class="count-pill">${(n.attachments || []).length}</span></h3>${atts ? `<div class="attachment-list">${atts}</div>` : '<div class="quiet">这张卡还没有附件。</div>'}</div>
    <p class="tiny muted" style="margin-top:22px">更新于 ${esc(shortDate(n.updated_at))} · 正文与证据由 LLM 整理，可在 CLI 用 cm undo 回滚最近一次改动。</p>`;
  typesetMath($("#drawer-body"));
}

async function openNote(id) {
  currentNoteId = id;
  drawerOpen();
  $("#drawer-body").innerHTML = `<p class="quiet" style="margin-top:28px">正在读卡片…</p>`;
  try {
    const res = await api("/api/note?id=" + encodeURIComponent(id));
    if (currentNoteId !== id) return;
    renderNoteDetail(res.note);
    $("#drawer").scrollTop = 0;
  } catch (e) {
    $("#drawer-body").innerHTML = `<p class="answer-error">${esc(e.message)}</p>`;
  }
}

/* ---------------- attachment text ---------------- */
function modalCloseText() { $("#text-backdrop").classList.remove("open"); }
async function openAttachmentText(id) {
  try {
    const res = await api("/api/attachment?id=" + encodeURIComponent(id));
    const a = res.attachment;
    $("#text-title").textContent = a.title || a.filename;
    $("#text-summary").textContent = `${a.filename} · ${a.file_type || ""} · ${a.page_count || "?"} 页 · ${a.status === "ready" ? res.blocks.length + " 个文字块" : "未提取到文字"}`;
    const blocks = (res.blocks || []).map((b) =>
      `<div class="text-block"><div class="text-locator">${esc(b.locator)}</div><pre>${esc(b.text)}</pre></div>`).join("");
    $("#text-body").innerHTML = blocks || `<p class="quiet">${esc(a.error || "没有可展示的文字")}</p>`;
    $("#text-backdrop").classList.add("open");
  } catch (e) { toast(e.message, "error"); }
}

/* ---------------- attachments / import ---------------- */
function chooseFiles(accept, multiple, cb) {
  const inp = document.createElement("input");
  inp.type = "file";
  inp.accept = accept;
  inp.multiple = !!multiple;
  inp.style.display = "none";
  inp.onchange = () => { const fs = Array.from(inp.files || []); inp.remove(); if (fs.length) cb(fs); };
  document.body.appendChild(inp);
  inp.click();
}

async function uploadAttachments(ownerType, ownerId, files) {
  busyOn(`正在上传 ${files.length} 个附件…`);
  let ok = 0; let lastWarn = "";
  try {
    for (const f of files) {
      try {
        $("#busy-text").textContent = `正在上传并解析 ${f.name}…`;
        const res = await api(`/api/attach?owner_type=${encodeURIComponent(ownerType)}&owner_id=${encodeURIComponent(ownerId)}&filename=${encodeURIComponent(f.name)}`,
          { method: "POST", body: f });
        ok += 1;
        if (res.attachment.status !== "ready") lastWarn = res.attachment.error || "没有提取到文字";
      } catch (e) { toast(f.name + "：" + e.message, "error", 6500); }
    }
    await loadState();
    if (currentNoteId && ownerType === "note") await openNote(currentNoteId);
    if (ok) toast(`已上传 ${ok} 个附件` + (lastWarn ? `；${lastWarn}` : "") + (ownerType === "source" ? "。讲次已置为待整合，可以点「开始整理」。" : ""));
  } finally { busyOff(); }
}

async function importLectureFiles(files) {
  busyOn("正在导入讲次…");
  let ok = 0;
  try {
    for (const f of files) {
      try {
        $("#busy-text").textContent = `正在导入 ${f.name}…`;
        const res = await api("/api/import?filename=" + encodeURIComponent(f.name), { method: "POST", body: f });
        ok += 1;
        toast(`已导入 ${res.source_id}（${res.status === "new" ? "新讲次" : "已存在"}）`);
      } catch (e) { toast(f.name + "：" + e.message, "error", 6500); }
    }
    if (ok) await loadState();
  } finally { busyOff(); }
}

/* ---------------- sync preview flow ---------------- */
function showPreview(item) {
  currentPreview = item;
  $("#modal-title").textContent = "待确认的改动 · " + item.title;
  $("#modal-summary").textContent = item.summary || "";
  $("#modal-diff").textContent = item.diff || "";
  $("#modal-hint").textContent = `来源：${item.source_id} · 应用后会记入知识库并生成 patch，可用 cm undo 回滚。`;
  $("#modal-backdrop").classList.add("open");
  document.body.style.overflow = "hidden";
}
function hidePreview() {
  $("#modal-backdrop").classList.remove("open");
  if (!$("#drawer").classList.contains("open")) document.body.style.overflow = "";
  currentPreview = null;
}
async function startPreview(sourceId) {
  busyOn("正在让本地模型读讲次和课件，并整合知识……这可能需要 1–3 分钟。");
  try {
    const res = await api("/api/sync/preview", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ source_id: sourceId }),
    });
    await loadState();
    if (!res.item) { toast(res.message || "没有待处理的讲次"); return; }
    const it = res.item;
    if (it.status === "proposal") showPreview(it);
    else if (it.status === "done") toast("模型认为这讲无需改动：" + (it.message || ""));
    else toast("没有完成：" + (it.message || "未知错误"), "error", 6500);
  } catch (e) { toast(e.message, "error", 8000); }
  finally { busyOff(); }
}
async function applyPreview() {
  if (!currentPreview) return;
  busyOn("正在应用改动…");
  try {
    const res = await api("/api/sync/apply", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_id: currentPreview.preview_id }),
    });
    hidePreview();
    toast(`已应用 patch #${res.patch_id}`);
    await loadState();
  } catch (e) { toast(e.message, "error", 8000); }
  finally { busyOff(); }
}
async function discardPreview(silent) {
  if (!currentPreview) { hidePreview(); return; }
  const pv = currentPreview;
  hidePreview();
  try {
    await api("/api/sync/discard", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_id: pv.preview_id }),
    });
    if (!silent) toast("已放弃这次改动；讲次仍在待整合。");
  } catch (e) { /* ignore */ }
  await loadState();
}

/* ---------------- ask ---------------- */
function renderChat() {
  const el = $("#chat-list");
  el.innerHTML = chat.map((m) => {
    if (m.role === "user") return `<div class="bubble user">${esc(m.text).replace(/\n/g, "<br>")}</div>`;
    if (m.error) return `<div class="bubble assistant answer-error">${esc(m.text)}</div>`;
    const tools = (m.tools || []).filter((t) => t !== "answer" && t !== "propose_patches");
    return `<div class="bubble assistant">${mdToHtml(m.text)}${tools.length ? `<div class="trace">工具：${tools.map((t) => `<span class="tool">${esc(t)}</span>`).join("")}</div>` : ""}${(m.added || []).length ? `<div class="trace">已记下知识缺口：${esc(m.added.join("；"))}</div>` : ""}</div>`;
  }).join("");
  typesetMath(el);
  window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
}

async function askQuestion(question) {
  if (!question.trim()) return;
  chat.push({ role: "user", text: question.trim() });
  renderChat();
  $("#ask-input").value = "";
  $("#ask-input").disabled = true;
  busyOn("正在读知识库、找证据……");
  try {
    const res = await api("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: question.trim() }),
    });
    chat.push({ role: "assistant", text: res.answer, tools: res.tools || [], added: res.added_questions || [] });
    renderChat();
    await loadState();
  } catch (e) {
    chat.push({ role: "assistant", error: true, text: e.message });
    renderChat();
  } finally {
    $("#ask-input").disabled = false;
    busyOff();
  }
}

/* ---------------- events ---------------- */
function bindEvents() {
  $("#tabs").addEventListener("click", (e) => {
    const b = e.target.closest(".tab");
    if (b) switchTab(b.dataset.tab);
  });
  $("#refresh-btn").addEventListener("click", async () => {
    busyOn("正在刷新…");
    await loadState(); busyOff(); toast("已刷新");
  });
  $("#notes-grid").addEventListener("click", (e) => {
    const card = e.target.closest("[data-note]");
    if (card) openNote(card.dataset.note);
  });
  $("#drawer-body").addEventListener("click", (e) => {
    const link = e.target.closest(".wikilink[data-note]");
    if (link) { e.preventDefault(); openNote(link.dataset.note); return; }
    const b = e.target.closest("[data-action]");
    if (!b) return;
    if (b.dataset.action === "drawer-attach") {
      chooseFiles(".pptx,.pdf,.docx,.txt,.md,.markdown", true, (fs) => uploadAttachments("note", currentNoteId, fs));
    } else if (b.dataset.action === "att-text") {
      openAttachmentText(b.dataset.id);
    }
  });
  $("#drawer-close").addEventListener("click", drawerClose);
  $("#drawer-backdrop").addEventListener("click", drawerClose);
  $("#sources-list").addEventListener("click", (e) => {
    const b = e.target.closest("[data-action]");
    if (!b) return;
    const id = b.dataset.id;
    if (b.dataset.action === "preview") startPreview(id);
    else if (b.dataset.action === "attach") chooseFiles(".pptx,.pdf,.docx,.txt,.md,.markdown", true, (fs) => uploadAttachments("source", id, fs));
    else if (b.dataset.action === "att-text") openAttachmentText(id);
  });
  $("#import-btn").addEventListener("click", () => chooseFiles(".md,.markdown", true, importLectureFiles));
  $("#sources-empty").addEventListener("click", () => chooseFiles(".md,.markdown", true, importLectureFiles));

  $("#ask-form").addEventListener("submit", (e) => { e.preventDefault(); askQuestion($("#ask-input").value); });
  $("#ask-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); askQuestion($("#ask-input").value); }
  });
  $("#suggestions").addEventListener("click", (e) => {
    const b = e.target.closest(".suggestion");
    if (b) askQuestion(b.dataset.q);
  });
  $("#chat-list").addEventListener("click", (e) => {
    const link = e.target.closest(".wikilink[data-note]");
    if (link) { e.preventDefault(); openNote(link.dataset.note); }
  });

  $("#modal-apply").addEventListener("click", applyPreview);
  $("#modal-discard").addEventListener("click", () => discardPreview(false));
  $("#modal-close").addEventListener("click", () => discardPreview(false));
  $("#modal-backdrop").addEventListener("click", (e) => { if (e.target === e.currentTarget) discardPreview(false); });
  $("#text-close").addEventListener("click", modalCloseText);
  $("#text-close-btn").addEventListener("click", modalCloseText);
  $("#text-backdrop").addEventListener("click", (e) => { if (e.target === e.currentTarget) modalCloseText(); });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if ($("#modal-backdrop").classList.contains("open")) discardPreview(false);
      else if ($("#text-backdrop").classList.contains("open")) modalCloseText();
      else if ($("#drawer").classList.contains("open")) drawerClose();
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  bindEvents();
  await loadState();
  const initial = location.hash.replace("#", "");
  if (initial) switchTab(initial);
});
