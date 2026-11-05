/* ============================================================
 * AI 个性化学习规划与辅导系统 —— 前端 SPA（vanilla JS，无构建工具）
 * 与后端约定：所有响应为 {code, message, data}，code===0 才算成功
 * ============================================================ */
"use strict";

const API = "/api/v1";
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = {
  token: localStorage.getItem("token") || "",
  user: JSON.parse(localStorage.getItem("user") || "null"),
  view: "overview",
  sessions: [],
  currentSession: null,
  draft: null,          // {draft_id, plan, warnings}
  parsedReq: null,      // 解析出的需求（步骤2表单源）
  chatBusy: false,
};

/* ---------------- 基础工具 ---------------- */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function toast(msg, type = "") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  $("#toast-zone").appendChild(el);
  setTimeout(() => el.remove(), 3600);
}
function fmtTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
function todayStr() { return new Date().toISOString().slice(0, 10); }

async function api(method, path, body) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
  const res = await fetch(API + path, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  let payload;
  try { payload = await res.json(); } catch { payload = {}; }
  if (res.status === 401) { logout(true); throw new Error(payload.message || "登录已过期，请重新登录"); }
  if (!res.ok || payload.code !== 0) throw new Error(payload.message || `请求失败（${res.status}）`);
  return payload.data;
}
const get = p => api("GET", p);
const post = (p, b) => api("POST", p, b === undefined ? {} : b);
const patch = (p, b) => api("PATCH", p, b);
const del = p => api("DELETE", p);

function openModal(html) { $("#modal-box").innerHTML = html + `<div class="modal-close-row"><button class="btn btn-ghost btn-sm" onclick="closeModal()">关闭</button></div>`; $("#modal-mask").classList.remove("hidden"); }
function closeModal() { $("#modal-mask").classList.add("hidden"); }
$("#modal-mask")?.addEventListener("click", e => { if (e.target.id === "modal-mask") closeModal(); });

/* ---------------- 登录 / 注册 ---------------- */
$$(".auth-tab").forEach(t => t.addEventListener("click", () => {
  $$(".auth-tab").forEach(x => x.classList.toggle("active", x === t));
  $("#login-form").classList.toggle("hidden", t.dataset.tab !== "login");
  $("#register-form").classList.toggle("hidden", t.dataset.tab !== "register");
}));

$("#login-form").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const d = await post("/auth/login", { name: $("#login-name").value.trim(), password: $("#login-pass").value });
    saveAuth(d); toast("登录成功，欢迎回来！", "ok");
  } catch (err) { toast(err.message, "err"); }
});

$("#register-form").addEventListener("submit", async e => {
  e.preventDefault();
  try {
    const d = await post("/auth/register", {
      name: $("#reg-name").value.trim(), password: $("#reg-pass").value,
      level: $("#reg-level").value, role: $("#reg-role").value,
    });
    saveAuth(d); toast("注册成功，已自动登录", "ok");
  } catch (err) { toast(err.message, "err"); }
});

function saveAuth(d) {
  state.token = d.access_token; state.user = d;
  localStorage.setItem("token", d.access_token);
  localStorage.setItem("user", JSON.stringify(d));
  enterApp();
}
function logout(silent) {
  state.token = ""; state.user = null;
  localStorage.removeItem("token"); localStorage.removeItem("user");
  $("#app-view").classList.add("hidden");
  $("#auth-view").classList.remove("hidden");
  if (!silent) toast("已退出登录");
}
$("#logout-btn").addEventListener("click", () => logout());

/* ---------------- 视图切换 ---------------- */
const VIEW_META = {
  overview:  ["概览", "你的学习全貌，一眼看完"],
  chat:      ["AI 导师", "带长期记忆与工具调用的辅导对话"],
  plan:      ["学习计划", "需求 → 草稿 → 确认（两阶段流程）"],
  tasks:     ["我的任务", "按日期 / 阶段 / 状态管理每天的任务"],
  progress:  ["学习进度", "完成率由数据库统计（BR-004）"],
  memory:    ["长期记忆", "AI 对你的记忆画像，可检索、可管理"],
  courses:   ["课程库", "课程与先修关系（BR-003）"],
};

function switchView(name) {
  state.view = name;
  $$(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === name));
  $$(".view").forEach(v => v.classList.toggle("hidden", v.id !== `view-${name}`));
  const [title, sub] = VIEW_META[name] || [name, ""];
  $("#view-title").textContent = title;
  $("#view-sub").textContent = sub;
  // 教师账号：学生专属视图给出提示
  const studentOnly = ["chat", "plan", "tasks", "progress", "memory"];
  if (state.user?.role === "teacher" && studentOnly.includes(name)) {
    const el = $(`#view-${name}`);
    el.innerHTML = `<div class="card"><div class="empty">🧑‍🏫 教师账号为只读角色，该功能仅学生账号可用。<br>可前往「课程库」浏览课程。</div></div>`;
    return;
  }
  ({
    overview: renderOverview, chat: renderChat, plan: renderPlan,
    tasks: renderTasks, progress: renderProgress, memory: renderMemory,
    courses: renderCourses,
  }[name])();
}
$$(".nav-item").forEach(n => n.addEventListener("click", () => switchView(n.dataset.view)));
document.addEventListener("click", e => {
  const q = e.target.closest("[data-goto]");
  if (q) switchView(q.dataset.goto);
});

function enterApp() {
  $("#auth-view").classList.add("hidden");
  $("#app-view").classList.remove("hidden");
  $("#user-name").textContent = state.user?.name || "—";
  $("#user-role").textContent = state.user?.role === "teacher" ? "教师（只读）" : "学生";
  $("#user-avatar").textContent = (state.user?.name || "学").slice(0, 1);
  switchView("overview");
}

/* ================= 概览 ================= */
async function renderOverview() {
  try {
    const [req, plan, todayTasks] = await Promise.all([
      get("/requirements/current"),
      get("/plans/current"),
      get(`/tasks?day=${todayStr()}`),
    ]);

    // 需求卡
    const reqEl = $("#ov-requirement");
    if (!req) {
      reqEl.innerHTML = `<div class="empty">还没有填写学习需求</div>
        <button class="btn btn-primary" data-goto="plan">去制定我的学习计划 →</button>`;
    } else {
      reqEl.innerHTML = `<dl class="kv">
        <dt>学习目标</dt><dd>${esc(req.learning_goal)}</dd>
        <dt>当前水平</dt><dd>${esc(req.current_level)}</dd>
        <dt>目标日期</dt><dd>${esc(req.target_date)}</dd>
        <dt>每日时长</dt><dd>${req.daily_minutes} 分钟</dd>
        <dt>薄弱点</dt><dd>${req.weak_topics?.length ? esc(req.weak_topics.join("、")) : "—"}</dd>
      </dl>`;
    }

    // 计划卡
    const planEl = $("#ov-plan");
    if (!plan) {
      planEl.innerHTML = `<div class="empty">暂无生效中的学习计划</div>`;
    } else {
      const p = plan.progress || {};
      planEl.innerHTML = `
        <b>${esc(plan.goal)}</b>
        <p class="dim" style="margin:4px 0 12px">${esc(plan.start_date)} ~ ${esc(plan.end_date)}</p>
        <div class="bar"><i style="width:${(p.completion_rate || 0) * 100}%"></i></div>
        <p style="margin-top:8px;font-size:13px">
          完成率 <b>${esc(p.completion_percent || "0.0%")}</b>
          <span class="dim">（${p.done || 0}/${p.total || 0} 个任务）</span>
        </p>`;
    }

    // 今日任务
    const tEl = $("#ov-today");
    $("#ov-today-count").textContent = todayTasks.items ? `共 ${todayTasks.items.length} 项` : "0 项";
    if (!todayTasks.items?.length) {
      tEl.innerHTML = `<div class="empty">今天没有安排任务，好好休息 🌿</div>`;
    } else {
      tEl.innerHTML = todayTasks.items.map(t => `
        <div class="task-line">
          <span class="task-status-dot ${t.status}"></span>
          <span class="tl-title ${t.status === "done" ? "dim" : ""}" style="${t.status === "done" ? "text-decoration:line-through" : ""}">${esc(t.title)}</span>
          <span class="tl-meta">${esc(t.stage)} · ${t.planned_minutes} 分钟 · ${TASK_CN[t.status] || t.status}</span>
        </div>`).join("");
    }
  } catch (err) { toast(err.message, "err"); }
}

/* ================= AI 导师 ================= */
async function renderChat() {
  await loadSessions();
}
async function loadSessions() {
  try {
    state.sessions = (await get("/conversations")).items || [];
    const el = $("#chat-list");
    if (!state.sessions.length) {
      el.innerHTML = `<div class="empty" style="padding:14px 0">暂无会话</div>`;
      return;
    }
    el.innerHTML = state.sessions.map(c => `
      <button class="chat-item ${c.session_id === state.currentSession ? "active" : ""}" data-sid="${esc(c.session_id)}">
        ${esc(c.title || "未命名会话")}
        <span class="ci-time">${fmtTime(c.created_at)}</span>
      </button>`).join("");
    $$(".chat-item", el).forEach(b => b.addEventListener("click", () => selectSession(b.dataset.sid)));
  } catch (err) { toast(err.message, "err"); }
}
$("#new-chat-btn").addEventListener("click", async () => {
  const title = prompt("给新会话起个名字（可留空）：", "");
  if (title === null) return;
  try {
    const c = await post("/conversations", { title: title.trim() || null });
    state.currentSession = c.session_id;
    await loadSessions();
    renderChatShell(c.title || "新会话", "active");
    await loadMessages();
  } catch (err) { toast(err.message, "err"); }
});
async function selectSession(sid) {
  state.currentSession = sid;
  const c = state.sessions.find(x => x.session_id === sid);
  renderChatShell(c?.title || "会话", c?.status || "");
  $$(".chat-item").forEach(b => b.classList.toggle("active", b.dataset.sid === sid));
  await loadMessages();
}
function renderChatShell(title, status) {
  $("#chat-title").textContent = title;
  $("#chat-status").textContent = status === "archived" ? "已归档" : "";
}
async function loadMessages() {
  if (!state.currentSession) return;
  try {
    const d = await get(`/conversations/${state.currentSession}/messages`);
    const box = $("#chat-messages");
    box.innerHTML = d.items?.length ? d.items.map(msgBubble).join("") : chatEmptyHtml();
    box.scrollTop = box.scrollHeight;
  } catch (err) { toast(err.message, "err"); }
}
const chatEmptyHtml = () => `<div class="chat-empty"><div class="chat-empty-emoji">👋</div><p>开始你们的对话吧。</p></div>`;
function msgBubble(m) {
  const isUser = m.role === "user";
  return `<div class="bubble-row ${m.role}"><div>
    <div class="bubble">${esc(m.content)}</div>
    <div class="bubble-meta">${isUser ? "" : `<span class="pill">${fmtTime(m.created_at)}</span>`}</div>
  </div></div>`;
}

async function sendChat() {
  const text = $("#chat-input").value.trim();
  if (!text || state.chatBusy) return;
  if (!state.currentSession) {
    // 没有会话时自动创建一个
    try {
      const c = await post("/conversations", { title: text.slice(0, 20) });
      state.currentSession = c.session_id;
      await loadSessions();
      renderChatShell(c.title, "active");
    } catch (err) { toast(err.message, "err"); return; }
  }
  state.chatBusy = true;
  $("#chat-input").value = ""; autoGrow();
  const box = $("#chat-messages");
  box.insertAdjacentHTML("beforeend", `<div class="bubble-row user"><div><div class="bubble">${esc(text)}</div></div></div>`);
  box.insertAdjacentHTML("beforeend", `<div class="bubble-row assistant" id="chat-typing"><div class="typing"><i></i><i></i><i></i></div></div>`);
  box.scrollTop = box.scrollHeight;

  try {
    const d = await post(`/conversations/${state.currentSession}/chat`, { message: text });
    $("#chat-typing")?.remove();
    const meta = [];
    if (d.used_memories?.length) meta.push(`<span class="pill brand">🧠 记忆 ×${d.used_memories.length}</span>`);
    (d.tool_calls || []).forEach(t => meta.push(`<span class="pill">🔧 ${esc(t.tool || t.name || "工具")}</span>`));
    if (d.elapsed_ms != null) meta.push(`<span class="pill">${d.elapsed_ms} ms</span>`);
    box.insertAdjacentHTML("beforeend", `<div class="bubble-row assistant"><div>
      <div class="bubble">${esc(d.answer)}</div>
      <div class="bubble-meta">${meta.join("")}</div></div></div>`);
  } catch (err) {
    $("#chat-typing")?.remove();
    box.insertAdjacentHTML("beforeend", `<div class="bubble-row assistant"><div><div class="bubble" style="color:var(--bad)">⚠️ ${esc(err.message)}</div></div></div>`);
  } finally {
    state.chatBusy = false;
    box.scrollTop = box.scrollHeight;
  }
}
$("#chat-send").addEventListener("click", sendChat);
$("#chat-input").addEventListener("keydown", e => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); }
});
function autoGrow() {
  const ta = $("#chat-input");
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 130) + "px";
}
$("#chat-input").addEventListener("input", autoGrow);

/* ================= 学习计划（向导 + 当前计划） ================= */
const TASK_CN = { not_started: "未开始", in_progress: "进行中", done: "已完成", deferred: "已延期" };

async function renderPlan() {
  await renderPlanCurrentZone();
  // 保持向导当前步骤
}
async function renderPlanCurrentZone() {
  const zone = $("#plan-current-zone");
  try {
    const [req, plan] = await Promise.all([get("/requirements/current"), get("/plans/current")]);
    let html = "";
    if (req) {
      html += `<div class="card"><h3>🎯 当前有效需求 <span class="pill ok">active</span></h3>
        <dl class="kv">
          <dt>学习目标</dt><dd>${esc(req.learning_goal)}</dd>
          <dt>当前水平</dt><dd>${esc(req.current_level)}</dd>
          <dt>目标日期</dt><dd>${esc(req.target_date)}</dd>
          <dt>每日时长</dt><dd>${req.daily_minutes} 分钟</dd>
          <dt>薄弱点</dt><dd>${req.weak_topics?.length ? esc(req.weak_topics.join("、")) : "—"}</dd>
        </dl></div>`;
    }
    if (plan) {
      const p = plan.progress || {};
      html += `<div class="card"><h3>📜 生效中的计划</h3>
        <b>${esc(plan.goal)}</b>
        <p class="dim" style="margin:4px 0 12px">${esc(plan.start_date)} ~ ${esc(plan.end_date)}</p>
        <div class="bar"><i style="width:${(p.completion_rate || 0) * 100}%"></i></div>
        <p style="margin-top:8px;font-size:13px">完成率 <b>${esc(p.completion_percent || "0.0%")}</b>
        <span class="dim">（${p.done || 0}/${p.total || 0}）</span>
        <button class="btn btn-ghost btn-sm" data-goto="tasks" style="margin-left:10px">查看任务 →</button></p>
        ${renderAdjustForm()}</div>`;
    }
    zone.innerHTML = html || `<div class="card"><div class="empty">还没有需求与计划 —— 用下面的向导三步开启 👇</div></div>`;
  } catch (err) { toast(err.message, "err"); }
}
function renderAdjustForm() {
  return `<details style="margin-top:12px"><summary class="dim" style="cursor:pointer;font-size:13.5px">调整计划（改截止日期，需填写原因）</summary>
    <div class="defer-form" style="margin-top:10px">
      <input type="date" id="adjust-date">
      <input type="text" id="adjust-reason" placeholder="调整原因（必填，至少 2 字）" maxlength="200">
      <button class="btn btn-primary btn-sm" id="adjust-btn">提交调整</button>
    </div></details>`;
}
document.addEventListener("click", async e => {
  if (e.target.id !== "adjust-btn") return;
  const date = $("#adjust-date").value, reason = $("#adjust-reason").value.trim();
  if (!date || reason.length < 2) { toast("请选择新截止日期并填写原因", "err"); return; }
  try {
    await post("/plans/current/adjust", { reason, new_target_date: date });
    toast("调整已记录", "ok");
    renderPlan();
  } catch (err) { toast(err.message, "err"); }
});

/* --- 向导步骤管理 --- */
function setWizardStep(n) {
  $$(".wstep").forEach(s => {
    const k = +s.dataset.step;
    s.classList.toggle("active", k === n);
    s.classList.toggle("done", k < n);
  });
  $$(".wizard-pane").forEach(p => p.classList.toggle("hidden", +p.dataset.step !== n));
}
$$("[data-back]").forEach(b => b.addEventListener("click", () => setWizardStep(+b.dataset.back)));

/* 步骤 1 → 2：解析 */
$("#wiz-parse-btn").addEventListener("click", async () => {
  const text = $("#wiz-raw").value.trim();
  if (text.length < 2) { toast("多说两句，AI 才能解析出你的需求～", "err"); return; }
  const btn = $("#wiz-parse-btn");
  btn.disabled = true; btn.textContent = "AI 解析中…";
  try {
    const d = await post("/requirements/parse", { text });
    state.parsedReq = d;
    renderParseResult(d);
    buildWizForm(d);
    setWizardStep(2);
  } catch (err) { toast(err.message, "err"); }
  finally { btn.disabled = false; btn.textContent = "AI 解析我的需求"; }
});

function renderParseResult(d) {
  const el = $("#wiz-parse-result");
  if (d.degraded) {
    el.innerHTML = `<div class="alert err">解析失败（已降级为追问模式）：${esc(d.reason || "")}<br>${esc(d.follow_up_question || "")}</div>`;
  } else if (d.missing_fields?.length) {
    el.innerHTML = `<div class="alert">还缺一些信息，已为你标出：${d.missing_fields.map(f => `<code class="inline">${FIELD_CN[f] || f}</code>`).join(" ")}<br>${esc(d.follow_up_question || "")}</div>`;
  } else {
    el.innerHTML = `<div class="alert ok">解析成功，字段齐全！请在下一步确认或补充。</div>`;
  }
}

const FIELD_CN = { learning_goal: "学习目标", current_level: "当前水平", target_date: "目标日期", daily_minutes: "每日时长（分钟）", weak_topics: "薄弱点" };

function buildWizForm(d) {
  const p = d.parsed || {};
  const topics = (p.weak_topics || []).join("、");
  $("#wiz-form").innerHTML = `
    <label>学习目标<input id="wf-goal" value="${esc(p.learning_goal || "")}" maxlength="100"></label>
    <label>当前水平
      <select id="wf-level">
        ${["零基础", "入门了解", "有一定基础", "熟练"].map(l => `<option ${p.current_level === l ? "selected" : ""}>${l}</option>`).join("")}
      </select></label>
    <label>目标日期<input type="date" id="wf-date" value="${esc(p.target_date || "")}"></label>
    <label>每日时长（分钟）<input type="number" id="wf-minutes" min="15" max="720" value="${p.daily_minutes ?? 60}"></label>
    <label class="span-2">薄弱点（用、分隔）<input id="wf-topics" value="${esc(topics)}" placeholder="如：循环、装饰器"></label>
    <input type="hidden" id="wf-raw" value="${esc(d.raw_input || "")}">
  `;
  const fu = $("#wiz-followup");
  if (d.missing_fields?.length) {
    fu.classList.remove("hidden");
    fu.innerHTML = `💡 ${esc(d.follow_up_question || "")} —— 请把缺失的字补上。`;
  } else fu.classList.add("hidden");
}

/* 步骤 2 → 3：保存 + 生成 */
$("#wiz-save-btn").addEventListener("click", async () => {
  const body = {
    learning_goal: $("#wf-goal").value.trim(),
    current_level: $("#wf-level").value,
    target_date: $("#wf-date").value || null,
    daily_minutes: parseInt($("#wf-minutes").value, 10) || 60,
    weak_topics: $("#wf-topics").value.split(/[、,，]/).map(s => s.trim()).filter(Boolean),
    raw_input: $("#wiz-raw")?.value.trim() || null,
  };
  if (!body.learning_goal || !body.target_date) { toast("学习目标与目标日期不能为空", "err"); return; }
  if (!(body.daily_minutes >= 15)) { toast("每日时长至少 15 分钟", "err"); return; }
  const btn = $("#wiz-save-btn");
  btn.disabled = true; btn.textContent = "保存中…";
  try {
    const d = await post("/requirements", body);
    const n = d.memory_updates?.length || 0;
    toast(`需求已保存${n ? `，AI 记住了 ${n} 条新画像` : ""}`, "ok");
    await generateDraft();
  } catch (err) { toast(err.message, "err"); }
  finally { btn.disabled = false; btn.textContent = "保存需求"; }
});

async function generateDraft() {
  const zone = $("#wiz-draft-zone");
  zone.innerHTML = `<div class="empty">⏳ AI 正在为你编排学习计划草稿…（约 10~30 秒）</div>`;
  setWizardStep(3);
  try {
    state.draft = await post("/plans/generate", {});
    renderDraft();
    toast("草稿已生成，请确认", "ok");
  } catch (err) {
    zone.innerHTML = `<div class="alert err">${esc(err.message)}</div>`;
    toast(err.message, "err");
  }
}

function renderDraft() {
  const { draft_id, plan, warnings } = state.draft;
  const el = $("#wiz-draft-zone");
  const warnHtml = (warnings || []).length
    ? `<div class="alert">⚠️ ${warnings.map(esc).join("<br>")}</div>` : "";
  el.innerHTML = `
    <h3 style="margin-bottom:6px">📋 计划草稿 <span class="pill warn">draft · 待确认</span></h3>
    <dl class="kv" style="margin-bottom:14px">
      <dt>目标</dt><dd>${esc(plan.goal)}</dd>
      <dt>周期</dt><dd>${esc(plan.start_date)} ~ ${esc(plan.end_date)}</dd>
      <dt>每日时长</dt><dd>${plan.daily_minutes} 分钟</dd>
    </dl>
    ${warnHtml}
    ${plan.stages.map((s, i) => `
      <div class="stage-card">
        <h4>阶段 ${i + 1}：${esc(s.stage_name)}</h4>
        <div class="stage-dates">${esc(s.start_date)} ~ ${esc(s.end_date)}</div>
        ${s.tasks.map(t => `
          <div class="task-line">
            <span class="tl-title">${esc(t.title)}</span>
            <span class="tl-meta">${esc(t.due_date)} · ${t.planned_minutes} 分钟</span>
          </div>`).join("")}
      </div>`).join("")}
    <div class="wiz-actions">
      <button id="wiz-confirm-btn" class="btn btn-primary">✅ 确认生效（生成每日任务）</button>
    </div>
    <p class="dim" style="margin-top:10px;font-size:12.5px">草稿不落任务；确认后才会写入任务表（BR-007 两阶段）。</p>
  `;
  $("#wiz-confirm-btn").addEventListener("click", confirmDraft);
}

async function confirmDraft() {
  const btn = $("#wiz-confirm-btn");
  btn.disabled = true; btn.textContent = "确认中…";
  try {
    const d = await post(`/plans/drafts/${state.draft.draft_id}/confirm`,
      { plan_payload: state.draft.plan });
    toast(`计划已生效，共 ${d.task_count} 个任务！`, "ok");
    state.draft = null;
    $("#wiz-draft-zone").innerHTML = `<div class="alert ok">🎉 计划已生效（${d.task_count} 个任务）。去「我的任务」看看今天要做的事吧！<br><button class="btn btn-primary btn-sm" data-goto="tasks" style="margin-top:8px">查看我的任务 →</button></div>`;
    renderPlanCurrentZone();
  } catch (err) { toast(err.message, "err"); btn.disabled = false; btn.textContent = "✅ 确认生效（生成每日任务）"; }
}

/* ================= 任务 ================= */
async function renderTasks() {
  const apply = async () => {
    const params = new URLSearchParams();
    const day = $("#task-filter-day").value, stage = $("#task-filter-stage").value.trim(),
      status = $("#task-filter-status").value;
    if (day) params.set("day", day);
    if (stage) params.set("stage", stage);
    if (status) params.set("status", status);
    const qs = params.toString();
    try {
      const d = await get("/tasks" + (qs ? `?${qs}` : ""));
      renderTaskList(d.items || []);
    } catch (err) { toast(err.message, "err"); }
  };
  $("#task-filter-apply").onclick = apply;
  $("#task-filter-reset").onclick = () => {
    $("#task-filter-day").value = ""; $("#task-filter-stage").value = ""; $("#task-filter-status").value = "";
    apply();
  };
  apply();
}

function renderTaskList(items) {
  const el = $("#task-list");
  if (!items.length) { el.innerHTML = `<div class="card"><div class="empty">没有符合条件的任务</div></div>`; return; }
  el.innerHTML = items.map(t => `
    <div class="task-card" data-tid="${esc(t.task_id)}">
      <span class="task-status-dot ${t.status}"></span>
      <span class="tc-title ${t.status === "done" ? "dim" : ""}" style="${t.status === "done" ? "text-decoration:line-through" : ""}">${esc(t.title)}</span>
      <span class="tc-meta">
        <span class="pill ${t.status === "done" ? "ok" : t.status === "in_progress" ? "warn" : ""}">${TASK_CN[t.status] || t.status}</span>
        <span>📅 ${esc(t.due_date)}</span><span>🏷️ ${esc(t.stage)}</span><span>⏱️ ${t.planned_minutes} 分钟</span>
      </span>
      <span class="tc-actions">${taskActions(t)}</span>
      <div class="defer-slot span-2" style="width:100%"></div>
    </div>`).join("");
  $$(".task-card", el).forEach(card => bindTaskActions(card));
}

function taskActions(t) {
  const btns = [];
  if (t.status === "not_started") btns.push(`<button data-act="in_progress" class="btn btn-ghost btn-sm">开始</button>`);
  if (t.status === "in_progress") btns.push(`<button data-act="not_started" class="btn btn-ghost btn-sm">暂停</button>`);
  if (t.status !== "done") btns.push(`<button data-act="done" class="btn btn-primary btn-sm">完成</button>`);
  if (t.status === "deferred" || t.original) btns.push(`<button data-act="restore" class="btn btn-ghost btn-sm">恢复</button>`);
  if (t.status !== "done" && t.status !== "deferred") btns.push(`<button data-act="defer" class="btn btn-ghost btn-sm">延期</button>`);
  return btns.join("");
}

function bindTaskActions(card) {
  const tid = card.dataset.tid;
  $$("[data-act]", card).forEach(b => b.addEventListener("click", async () => {
    const act = b.dataset.act;
    if (act === "defer") { showDeferForm(card, tid); return; }
    try {
      if (act === "restore") {
        // 恢复 = 改回未开始（教学版简化）
        const d = await patch(`/tasks/${tid}/status`, { status: "not_started" });
        toast(`已恢复为未开始（完成率 ${d.progress?.completion_percent || "0.0%"}）`, "ok");
      } else {
        const d = await patch(`/tasks/${tid}/status`, { status: act });
        const mem = d.memory_updates?.length ? `，AI 新增 ${d.memory_updates.length} 条记忆` : "";
        toast(`${act === "done" ? "任务完成，干得漂亮！" : "状态已更新"} 完成率 ${d.progress?.completion_percent || "0.0%"}${mem}`, "ok");
      }
      renderTasks();
    } catch (err) { toast(err.message, "err"); }
  }));
}
function showDeferForm(card, tid) {
  const slot = $(".defer-slot", card);
  slot.innerHTML = `<div class="defer-form">
    <input type="date" class="defer-date">
    <input type="text" class="defer-reason" placeholder="延期原因（可留空）" maxlength="200">
    <button class="btn btn-primary btn-sm defer-go">确认延期</button>
    <button class="btn btn-ghost btn-sm defer-cancel">取消</button>
  </div>`;
  const dateInput = $(".defer-date", slot);
  dateInput.value = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  $(".defer-cancel", slot).onclick = () => slot.innerHTML = "";
  $(".defer-go", slot).onclick = async () => {
    if (!dateInput.value) { toast("请选择新日期", "err"); return; }
    try {
      await post(`/tasks/${tid}/defer`, { new_due_date: dateInput.value, reason: $(".defer-reason", slot).value.trim() || null });
      toast("任务已延期", "ok");
      renderTasks();
    } catch (err) { toast(err.message, "err"); }
  };
}

/* ================= 进度 ================= */
async function renderProgress() {
  const zone = $("#progress-zone");
  zone.innerHTML = `<div class="card"><div class="empty">加载中…</div></div>`;
  try {
    const d = await get("/tasks/progress");
    const o = d.overall || {};
    const rate = (o.completion_rate || 0) * 100;
    zone.innerHTML = `
      <div class="stat-cards">
        <div class="stat"><b>${esc(o.completion_percent || "0.0%")}</b><small>总完成率</small></div>
        <div class="stat"><b>${o.total ?? 0}</b><small>任务总数</small></div>
        <div class="stat"><b style="color:var(--ok)">${o.done ?? 0}</b><small>已完成</small></div>
        <div class="stat"><b style="color:var(--warn)">${o.in_progress ?? 0}</b><small>进行中</small></div>
        <div class="stat"><b>${o.not_started ?? 0}</b><small>未开始</small></div>
        <div class="stat"><b style="color:var(--dim)">${o.deferred ?? 0}</b><small>已延期</small></div>
      </div>
      <div class="card">
        <h3>总体进度</h3>
        <div class="bar" style="height:14px"><i style="width:${rate}%"></i></div>
        <p class="dim" style="margin-top:8px;font-size:12.5px">完成率由数据库统计（BR-004），不是 AI 估的。</p>
      </div>
      <div class="card">
        <h3>分阶段进度</h3>
        ${Object.entries(d.by_stage || {}).map(([stage, p]) => `
          <div class="stage-row">
            <div class="stage-row-head"><b>${esc(stage)}</b>
              <span class="dim">${p.done}/${p.total} · ${esc(p.completion_percent)}</span></div>
            <div class="bar"><i style="width:${(p.completion_rate || 0) * 100}%"></i></div>
          </div>`).join("") || `<div class="empty">暂无任务数据</div>`}
      </div>`;
  } catch (err) { zone.innerHTML = `<div class="card"><div class="empty">${esc(err.message)}</div></div>`; }
}

/* ================= 记忆 ================= */
const MEM_CN = { goal: "目标", weakness: "薄弱点", preference: "偏好" };

async function renderMemory() {
  $("#mem-search-btn").onclick = memorySearch;
  $("#mem-search-input").addEventListener("keydown", e => { if (e.key === "Enter") memorySearch(); });
  $("#mem-add-btn").onclick = addMemory;
  await loadMemories();
}
async function memorySearch() {
  const q = $("#mem-search-input").value.trim();
  if (!q) { toast("输入要检索的内容", "err"); return; }
  const el = $("#mem-search-result");
  el.innerHTML = `<div class="empty">检索中…</div>`;
  try {
    const d = await post("/memory/search", { query: q, top_k: 5 });
    const items = d.items || [];
    el.innerHTML = items.length
      ? `<div class="alert ok">混合检索（关键词 + 语义 RRF）命中 ${items.length} 条：</div>` + items.map(m => `
          <div class="mem-card card" data-type="${esc(m.memory_type)}" style="margin-top:10px">
            <div class="mem-head"><b>${esc(m.memory_key)}</b><span class="pill">${esc(MEM_CN[m.memory_type] || m.memory_type)}</span></div>
            <div class="mem-content">${esc(m.content)}</div>
          </div>`).join("")
      : `<div class="alert">没有命中任何长期记忆。</div>`;
  } catch (err) { toast(err.message, "err"); el.innerHTML = ""; }
}
async function addMemory() {
  const key = $("#mem-add-key").value.trim(), content = $("#mem-add-content").value.trim();
  if (!key || !content) { toast("主题词和内容都要填", "err"); return; }
  try {
    const d = await post("/memory", {
      memory_type: $("#mem-add-type").value, memory_key: key, content, confidence: 1.0,
    });
    toast(d.action === "create" ? "记忆已保存" : "同主题记忆已更新", "ok");
    $("#mem-add-key").value = ""; $("#mem-add-content").value = "";
    loadMemories();
  } catch (err) { toast(err.message, "err"); }
}
async function loadMemories() {
  const zone = $("#mem-list-zone");
  zone.innerHTML = `<div class="card"><div class="empty">加载中…</div></div>`;
  try {
    const d = await get("/memory");
    const items = d.items || [];
    if (!items.length) {
      zone.innerHTML = `<div class="card"><div class="empty">还没有长期记忆。<br>保存学习需求、完成任务、和 AI 聊天都会自动沉淀记忆。</div></div>`;
      return;
    }
    const groups = {};
    items.forEach(m => (groups[m.memory_type] = groups[m.memory_type] || []).push(m));
    zone.innerHTML = Object.entries(groups).map(([type, list]) => `
      <div class="card">
        <h3>${type === "goal" ? "🎯" : type === "weakness" ? "🩹" : "⚙️"} ${MEM_CN[type] || type}
          <span class="pill">${list.length} 条</span></h3>
        ${list.map(m => `
          <div class="mem-card card" data-type="${esc(m.memory_type)}" style="margin:0 0 10px;box-shadow:none;border:1px solid #e6e9f4">
            <div class="mem-head"><b>${esc(m.memory_key)}</b>
              <span class="pill ${m.confidence >= 0.8 ? "ok" : "warn"}">置信度 ${(m.confidence ?? 1).toFixed(2)}</span>
              <span class="pill">更新于 ${fmtTime(m.updated_at)}</span></div>
            <div class="mem-content">${esc(m.content)}</div>
            <div class="mem-foot">
              <button class="btn btn-ghost btn-sm" data-mem-events="${esc(m.memory_id)}">📜 变更留痕</button>
              <button class="btn btn-danger btn-sm" data-mem-del="${esc(m.memory_id)}">删除</button>
            </div>
            <div class="mem-events"></div>
          </div>`).join("")}
      </div>`).join("");
    $$("[data-mem-events]", zone).forEach(b => b.addEventListener("click", () => toggleMemEvents(b)));
    $$("[data-mem-del]", zone).forEach(b => b.addEventListener("click", async () => {
      if (!confirm("确定删除这条记忆？（软删除，留痕保留）")) return;
      try { await del(`/memory/${b.dataset.memDel}`); toast("已删除", "ok"); loadMemories(); }
      catch (err) { toast(err.message, "err"); }
    }));
  } catch (err) { toast(err.message, "err"); }
}

async function toggleMemEvents(btn) {
  const box = btn.closest(".mem-card").querySelector(".mem-events");
  if (box.innerHTML) { box.innerHTML = ""; return; }
  box.innerHTML = `<div class="empty">加载中…</div>`;
  try {
    const d = await get(`/memory/${btn.dataset.memEvents}/events`);
    box.innerHTML = (d.items || []).map(ev => `
      <div class="event-line"><code>${esc(ev.action)}</code>
        ${ev.old_content ? `旧：${esc(ev.old_content)} → ` : ""}新：${esc(ev.new_content || "")}
        ${ev.reason ? `<span class="dim">（${esc(ev.reason)}）</span>` : ""}
        <span class="dim">${fmtTime(ev.created_at)}</span></div>`).join("");
  } catch (err) { box.innerHTML = `<div class="alert err">${esc(err.message)}</div>`; }
}

/* ================= 课程 ================= */
async function renderCourses() {
  const apply = async (kw) => {
    const el = $("#course-list");
    el.innerHTML = `<div class="card"><div class="empty">加载中…</div></div>`;
    try {
      const d = await get("/courses" + (kw ? `?keyword=${encodeURIComponent(kw)}` : ""));
      const items = d.items || [];
      if (!items.length) { el.innerHTML = `<div class="card"><div class="empty">没有匹配的课程</div></div>`; return; }
      const isStudent = state.user?.role !== "teacher";
      el.innerHTML = items.map(c => `
        <div class="course-card">
          <h4>📘 ${esc(c.name)}</h4>
          <span class="pill tag course-tag">${esc(c.category)}</span>
          <div class="course-meta">总时长 <b>${Math.round((c.total_minutes || 0) / 60)} 小时</b>
            ${c.prerequisites?.length ? ` · 先修：${esc(c.prerequisites.join("、"))}` : " · 无先修要求"}</div>
          <div class="chapter-list">${(c.chapters || []).map(ch => `· ${esc(typeof ch === "string" ? ch : ch.name || "")}`).join("<br>")}</div>
          <div class="course-actions">
            <button class="btn btn-ghost btn-sm" data-chain="${esc(c.course_id)}">🔗 先修链</button>
            ${isStudent ? `<button class="btn btn-ghost btn-sm" data-prereq="${esc(c.course_id)}">✅ 先修检查</button>` : ""}
          </div>
        </div>`).join("");
      $$("[data-chain]", el).forEach(b => b.addEventListener("click", () => showChain(b.dataset.chain)));
      $$("[data-prereq]", el).forEach(b => b.addEventListener("click", () => showPrereq(b.dataset.prereq)));
    } catch (err) { toast(err.message, "err"); }
  };
  $("#course-search-btn").onclick = () => apply($("#course-search-input").value.trim());
  $("#course-search-reset").onclick = () => { $("#course-search-input").value = ""; apply(""); };
  apply("");
}

async function showChain(cid) {
  try {
    const c = await get(`/courses/${cid}/chain`);
    let html = `<h3>🔗 先修依赖链</h3>`;
    const walk = (node, depth) => {
      html += `<div class="chain-line" style="padding-left:${depth * 22}px">
        ${depth ? "└─ " : ""}<b>${esc(node.name)}</b> <span class="dim">${esc(node.course_id)}</span></div>`;
      (node.prerequisites || []).forEach(p => walk(p, depth + 1));
    };
    walk(c, 0);
    openModal(html);
  } catch (err) { toast(err.message, "err"); }
}
async function showPrereq(cid) {
  try {
    const d = await get(`/courses/${cid}/prerequisite-check`);
    const ok = !d.missing?.length;
    openModal(`<h3>✅ 先修检查</h3>
      <p><b>${esc(d.course_id)}</b> 的建议：${esc(d.advice)}</p>
      ${ok ? `<div class="alert ok">先修齐备，可以开始学习！</div>`
           : `<div class="alert">缺少先修：<br>${d.missing.map(m => `· ${esc(m.name)}（${esc(m.course_id)}）`).join("<br>")}</div>`}
      ${d.required?.length ? `<p class="dim" style="margin-top:10px;font-size:12.5px">完整先修清单：${esc(d.required.join("、"))}</p>` : ""}`);
  } catch (err) { toast(err.message, "err"); }
}

/* ---------------- 启动 ---------------- */
if (state.token && state.user) {
  // 已登录：校验 token 是否仍有效
  get("/auth/me").then(() => enterApp()).catch(() => logout(true));
} else {
  $("#auth-view").classList.remove("hidden");
}
