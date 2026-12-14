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
  modelConfigs: [],     // 本人自配模型配置列表（/models/configs，含 is_active 标记）
  // ---- A09/A10 追加字段（只增不改，兼容既有结构）----
  attachments: [],      // 待发送附件元数据（/uploads 返回：attachment_id/filename/kind/size），发送成功后清空
  thinkingLevel: "off", // 深度思考档位：off/low/high/max（随会话内操作即时生效，不作跨刷新持久化）
  webSearch: false,     // 联网搜索开关（同上，仅会话内存态）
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

/**
 * 字节数格式化为人类可读大小（附件 chips 与消息气泡 pill 共用）。
 * @param {number} bytes 字节数
 * @returns {string} 如 "1.5 MB" / "320 KB" / "812 B"
 */
function fmtSize(bytes) {
  const n = Number(bytes) || 0;
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + " MB";
  if (n >= 1024) return (n / 1024).toFixed(0) + " KB";
  return n + " B";
}

async function api(method, path, body) {
  const headers = { "Content-Type": "application/json" };
  if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
  const res = await fetch(API + path, {
    method, headers, body: body === undefined ? undefined : JSON.stringify(body),
  });
  let payload;
  try { payload = await res.json(); } catch { payload = {}; }
  if (res.status === 401) { logout(true); throw new Error(payload.message || "登录已过期，请重新登录"); }
  if (!res.ok || payload.code !== 0) {
    // 业务错误码挂到 Error 对象上（如 4006 联网搜索不支持 / 4007 深度思考不支持 / 4008 视觉不支持），
    // 供调用方按码分支处理；其余调用方忽略该字段，行为不受影响
    const err = new Error(payload.message || `请求失败（${res.status}）`);
    err.code = payload.code;
    throw err;
  }
  return payload.data;
}

/**
 * multipart 文件上传专用请求（不复用 api()：api() 强制 JSON Content-Type，
 * 会破坏浏览器自动生成的 multipart boundary）。
 * @param {string} method HTTP 方法（实际只用 POST）
 * @param {string} path API 路径（相对 /api/v1），如 "/uploads"
 * @param {File} file 待上传文件对象
 * @returns {Promise<object>} 上传成功后的附件元数据 {attachment_id, filename, kind, size}
 * @throws {Error} 服务端业务错误（3002 类型不支持 / 3001 超配额 / 3003 解析失败等），message 可直接 toast
 */
async function apiForm(method, path, file) {
  const fd = new FormData();
  fd.append("file", file);
  const headers = {};
  if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
  const res = await fetch(API + path, { method, headers, body: fd });
  let payload;
  try { payload = await res.json(); } catch { payload = {}; }
  if (res.status === 401) { logout(true); throw new Error(payload.message || "登录已过期，请重新登录"); }
  if (!res.ok || payload.code !== 0) throw new Error(payload.message || `上传失败（${res.status}）`);
  return payload.data;
}
const get = p => api("GET", p);
const post = (p, b) => api("POST", p, b === undefined ? {} : b);
const patch = (p, b) => api("PATCH", p, b);
const put = (p, b) => api("PUT", p, b === undefined ? {} : b);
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

/* ================= AI 导师（百炼式布局 M08 + 模型管理 M09） ================= */

/**
 * 渲染 AI 导师页入口：加载会话列表与模型下拉，并按当前选中状态切换 空态/会话态。
 * 无返回值（异常统一 toast 提示）。
 */
async function renderChat() {
  await Promise.all([loadSessions(), loadChatModelConfigs()]);
  // A08：两处输入区的工具行（＋上传/深度思考/联网搜索）进入聊天页即渲染
  renderChatTools();
  // 会话态恢复：state.currentSession 仍在则还原消息流；否则展示空态欢迎页
  if (state.currentSession) {
    const c = state.sessions.find(x => x.session_id === state.currentSession);
    enterSessionState();
    renderChatShell(c?.title || "会话", c?.status || "");
    await loadMessages();
  } else {
    enterEmptyState();
  }
}

/**
 * 切换到空态视图：显示欢迎语 + 悬浮输入卡片 + 快捷胶囊。
 * 无参数；无返回值。
 */
function enterEmptyState() {
  $("#chat-empty-state").classList.remove("hidden");
  $("#chat-session-state").classList.add("hidden");
}

/**
 * 切换到会话态视图：显示消息流 + 底部输入行。
 * 无参数；无返回值。
 */
function enterSessionState() {
  $("#chat-session-state").classList.remove("hidden");
  $("#chat-empty-state").classList.add("hidden");
}

/**
 * 加载本人历史会话列表并渲染到左列（会话名 + 重命名/删除按钮）。
 * 无参数；无返回值；写入 state.sessions。
 */
async function loadSessions() {
  try {
    state.sessions = (await get("/conversations")).items || [];
    const el = $("#chat-list");
    if (!state.sessions.length) {
      el.innerHTML = `<div class="empty" style="padding:14px 0">暂无历史会话<br>在右侧输入即可开始对话</div>`;
      return;
    }
    // 每项：会话名 + 时间 + 重命名/删除按钮（重命名进入行内编辑；删除=后端归档）
    el.innerHTML = state.sessions.map(c => `
      <div class="chat-item ${c.session_id === state.currentSession ? "active" : ""}" data-sid="${esc(c.session_id)}">
        <span class="ci-name">${esc(c.title || "未命名会话")}</span>
        <span class="ci-foot">
          <span class="ci-time">${fmtTime(c.created_at)}</span>
          <span class="ci-ops">
            <button class="ci-ren" data-ren="${esc(c.session_id)}" title="重命名">✏️</button>
            <button class="ci-del" data-del="${esc(c.session_id)}" title="删除会话">🗑</button>
          </span>
        </span>
      </div>`).join("");
    // 点选整行切换会话；重命名/删除按钮单独绑定并阻止冒泡
    $$(".chat-item", el).forEach(item => item.addEventListener("click", e => {
      if (e.target.closest(".ci-del") || e.target.closest(".ci-ren")) return;
      selectSession(item.dataset.sid);
    }));
    $$("[data-del]", el).forEach(b =>
      b.addEventListener("click", e => { e.stopPropagation(); deleteSession(b.dataset.del); }));
    // R02：重命名按钮 → 标题变行内输入框（回车/失焦保存，Esc 取消）
    $$("[data-ren]", el).forEach(b =>
      b.addEventListener("click", e => {
        e.stopPropagation();
        startRename(b.closest(".chat-item"), b.dataset.ren);
      }));
  } catch (err) { toast(err.message, "err"); }
}

/**
 * 会话行内重命名（R02）：标题 span 替换为 input，预填当前名并全选。
 * 交互约定：回车或失焦 → 调 PUT /conversations/{sid}/title 保存并刷新列表；
 * Esc → 取消还原；成功 toast「已重命名」，失败 toast 服务端 message。
 * @param {HTMLElement} item 会话列表项（.chat-item）
 * @param {string} sid 会话 session_id
 * 无返回值。
 */
function startRename(item, sid) {
  // 防重复进入编辑态（连续点击重命名按钮时忽略）
  if (item.dataset.renaming === "1") return;
  item.dataset.renaming = "1";
  const nameEl = $(".ci-name", item);
  const old = nameEl.textContent;
  nameEl.innerHTML = `<input class="ci-rename-input" maxlength="50">`;
  const input = $(".ci-rename-input", nameEl);
  input.value = old;
  input.focus();
  input.select();
  let settled = false;    // Enter/blur 双触发防护：只允许提交一次
  const restore = () => { nameEl.textContent = old; delete item.dataset.renaming; };

  /** 结束编辑：save=true 走保存流程（空串或无变化时静默还原）；false 直接还原 */
  const finish = async save => {
    if (settled) return;
    settled = true;
    const title = input.value.trim();
    // 取消 / 空串 / 未改动：不请求后端，直接还原（避免无意义请求）
    if (!save || !title || title === old) { restore(); return; }
    try {
      await put(`/conversations/${sid}/title`, { title });
      toast("已重命名", "ok");
      await loadSessions();   // 刷新列表（同时会重建 .chat-item，无需手动还原）
    } catch (err) {
      toast(err.message, "err");
      restore();
    }
  };

  input.addEventListener("keydown", e => {
    if (e.key === "Enter") { e.preventDefault(); finish(true); }
    else if (e.key === "Escape") { e.preventDefault(); finish(false); }
  });
  // 失焦视为确认（点击列表其它区域自然提交，符合行内编辑惯例）
  input.addEventListener("blur", () => finish(true));
}

/**
 * 删除（归档）一个会话；若删除的是当前会话则清空选中并回到空态。
 * @param {string} sid 会话 session_id
 * 无返回值。
 */
async function deleteSession(sid) {
  if (!confirm("确定删除这个会话吗？（删除后将不再展示）")) return;
  try {
    await del(`/conversations/${sid}`);
    toast("会话已删除", "ok");
    // 删除的是当前选中会话：清空选择，切回空态，避免消息流指向已归档会话
    if (state.currentSession === sid) {
      state.currentSession = null;
      clearAttachments();   // 会话已不存在，未发送附件一并清空（防误绑）
      enterEmptyState();
    }
    await loadSessions();
  } catch (err) { toast(err.message, "err"); }
}

/**
 * 新建会话（不弹 prompt）：直接创建并进入会话态，等待用户输入首条消息。
 * 切换会话即清空未发送附件（A10）：附件语义上属于「正在编辑的那条消息」，
 * 跨会话残留会让用户把 A 会话的文件误发到 B 会话。
 * 无参数；无返回值。
 */
async function newChat() {
  try {
    const c = await post("/conversations", { title: null });
    state.currentSession = c.session_id;
    clearAttachments();
    await loadSessions();
    enterSessionState();
    renderChatShell(c.title || "新会话", "active");
    $("#chat-messages").innerHTML = chatEmptyHtml();
    $("#chat-input").focus();
  } catch (err) { toast(err.message, "err"); }
}
$("#new-chat-btn").addEventListener("click", newChat);

/**
 * 点选左列会话：记录选中项、渲染会话头与消息流。
 * 同 newChat：切换目标会话后清空未发送附件，防止附件误绑到新会话消息。
 * @param {string} sid 会话 session_id
 * 无返回值。
 */
async function selectSession(sid) {
  state.currentSession = sid;
  clearAttachments();
  const c = state.sessions.find(x => x.session_id === sid);
  enterSessionState();
  renderChatShell(c?.title || "会话", c?.status || "");
  // 左列高亮刷新（不整列重渲染，避免列表闪烁）
  $$("#chat-list .chat-item").forEach(b => b.classList.toggle("active", b.dataset.sid === sid));
  await loadMessages();
}

/**
 * 渲染会话头部标题与状态徽标（如「已归档」）。
 * @param {string} title 会话标题
 * @param {string} status 会话状态（active/archived）
 * 无返回值。
 */
function renderChatShell(title, status) {
  $("#chat-title").textContent = title;
  $("#chat-status").textContent = status === "archived" ? "已归档" : "";
}

/**
 * 拉取当前会话消息并渲染气泡流（空会话显示占位欢迎语）。
 * 无参数；无返回值。
 */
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

// 深度思考非 off 档位的按钮/标签文案（A08/A09：档位变化按钮文案随之变化）
const THINK_LABEL = { low: "深度思考·低", high: "深度思考·高", max: "深度思考·极致" };
// 档位菜单展示名（A08：关闭 / 低 / 高 / 极致 四选一）
const THINK_MENU = { off: "关闭", low: "低", high: "高", max: "极致" };

/**
 * 生成消息气泡内附件 pill 列表 HTML。
 * 说明：后端 uploads 接口不提供图片预览直链（仅存元数据 + 落盘文件），
 * 因此不做 <img> 假缩略——图片/文档统一用 emoji + 文件名 pill 表达，真实可点。
 * @param {Array<{filename:string, kind:string, size:number}>} atts 附件元数据数组
 * @returns {string} HTML 片段（pill 列表拼接，可为空串）
 */
function attachPillsHtml(atts) {
  return (atts || []).map(a =>
    `<span class="pill attach-pill">${a.kind === "image" ? "🖼️" : "📄"} ${esc(a.filename)} · ${fmtSize(a.size)}</span>`
  ).join("");
}

/**
 * 渲染一条消息气泡：正文 + 附件 pill + （用户消息）深度思考/联网标签。
 * thinking_level / web_search 为可选字段——历史消息后端未持久化时自然不渲染，
 * 不影响旧会话回放。
 * @param {object} m 消息对象 {role, content, created_at, attachments?, thinking_level?, web_search?}
 * @returns {string} HTML 片段
 */
function msgBubble(m) {
  const isUser = m.role === "user";
  const tags = [];
  tags.push(attachPillsHtml(m.attachments)); // 附件 pill：本人消息与服务端回显共用同一渲染
  if (isUser && m.thinking_level && m.thinking_level !== "off") {
    tags.push(`<span class="pill brand">🧠 ${THINK_LABEL[m.thinking_level] || m.thinking_level}</span>`);
  }
  if (isUser && m.web_search) {
    tags.push(`<span class="pill brand">🌐 联网</span>`);
  }
  return `<div class="bubble-row ${m.role}"><div>
    <div class="bubble">${esc(m.content)}</div>
    <div class="bubble-meta">${isUser ? tags.join("") : `<span class="pill">${fmtTime(m.created_at)}</span>`}</div>
  </div></div>`;
}

/**
 * 取当前生效的输入框：空态用悬浮卡片输入，会话态用底部输入行。
 * @returns {HTMLTextAreaElement} 当前应读取/清空的 textarea 元素
 */
function activeChatInput() {
  return $("#chat-session-state").classList.contains("hidden") ? $("#hero-input") : $("#chat-input");
}

/**
 * 发送一条辅导消息（空态/会话态共用）。
 * 无选中会话时自动创建（沿用原 sendChat 自动建会话逻辑），随后进入会话态。
 * A09/A10：请求体带 attachment_ids（state.attachments 快照）+ thinking_level + web_search；
 * 发送成功才清空附件（失败保留，便于修正后重发），输入框沿用「发送即清空」习惯。
 * 无参数；无返回值；发送期间置 state.chatBusy 防重复提交。
 */
async function sendChat() {
  const input = activeChatInput();
  const text = input.value.trim();
  if (!text || state.chatBusy) return;
  // 附件快照：渲染气泡与组装请求体用同一份数据，避免清空时机错乱
  const atts = state.attachments.slice();
  const body = { message: text };
  if (atts.length) body.attachment_ids = atts.map(a => a.attachment_id); // 附件先传后绑（≤5 由上传侧保障）
  body.thinking_level = state.thinkingLevel;   // off/low/high/max 全量下发，后端 off 不注入
  body.web_search = state.webSearch;
  if (!state.currentSession) {
    // 没有会话时自动创建一个，并从空态切换进会话态
    try {
      const c = await post("/conversations", { title: text.slice(0, 20) });
      state.currentSession = c.session_id;
      await loadSessions();
      enterSessionState();
      renderChatShell(c.title, "active");
    } catch (err) { toast(err.message, "err"); return; }
  }
  state.chatBusy = true;
  input.value = ""; autoGrow(input);
  const box = $("#chat-messages");
  // 用户气泡乐观渲染：正文 + 附件 pill + 能力标签（增强「这次请求带了什么」的可见性）
  const optimisticTags = [
    attachPillsHtml(atts),
    state.thinkingLevel !== "off" ? `<span class="pill brand">🧠 ${THINK_LABEL[state.thinkingLevel]}</span>` : "",
    state.webSearch ? `<span class="pill brand">🌐 联网</span>` : "",
  ].filter(Boolean).join("");
  box.insertAdjacentHTML("beforeend",
    `<div class="bubble-row user"><div><div class="bubble">${esc(text)}</div>` +
    (optimisticTags ? `<div class="bubble-meta">${optimisticTags}</div>` : "") + `</div></div>`);
  box.insertAdjacentHTML("beforeend", `<div class="bubble-row assistant" id="chat-typing"><div class="typing"><i></i><i></i><i></i></div></div>`);
  box.scrollTop = box.scrollHeight;

  try {
    const d = await post(`/conversations/${state.currentSession}/chat`, body);
    // 发送成功：清空附件（失败分支保留，便于用户修档位/换模型后重发）
    clearAttachments();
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
    // A10：4006 联网搜索不支持 / 4007 深度思考不支持 / 4008 视觉消息不支持——
    // 属「模型能力不支持」而非网络故障，服务端 message 已含改用 qwen 系建议，
    // 只 toast 提示、不追加错误气泡，也绝不自动重发（防重复扣费/重复请求）
    if ([4006, 4007, 4008].includes(err.code)) {
      toast(err.message, "err");
    } else {
      box.insertAdjacentHTML("beforeend", `<div class="bubble-row assistant"><div><div class="bubble" style="color:var(--bad)">⚠️ ${esc(err.message)}</div></div></div>`);
    }
  } finally {
    state.chatBusy = false;
    box.scrollTop = box.scrollHeight;
  }
}
$("#chat-send").addEventListener("click", sendChat);
$("#hero-send").addEventListener("click", sendChat);

/** 输入框回车发送（两个输入源统一走 sendChat；Shift+Enter 换行） */
function bindChatEnter(ta) {
  ta.addEventListener("keydown", e => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendChat(); }
  });
}
bindChatEnter($("#chat-input"));
bindChatEnter($("#hero-input"));

/**
 * 输入框自适应高度（上限 130px，两处输入框通用）。
 * @param {HTMLTextAreaElement} ta 目标 textarea
 * 无返回值。
 */
function autoGrow(ta) {
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 130) + "px";
}
$("#chat-input").addEventListener("input", e => autoGrow(e.target));
$("#hero-input").addEventListener("input", e => autoGrow(e.target));

/* --- 快捷胶囊：点击填入空态输入框（不自动发送） --- */
$$(".hero-pill").forEach(p => p.addEventListener("click", () => {
  const ta = $("#hero-input");
  ta.value = p.dataset.fill;
  ta.focus();
}));

/* ================= 输入工具行 + 附件交互（A08~A10） ================= */

/**
 * 生成工具行 HTML 模板（空态 #hero-tools 与会话态 #session-tools 共用同一份输出）。
 * 取舍说明：两处输入区 DOM 结构分立，若各自写死控件会出现样式/状态漂移；
 * 故统一由本函数产出，事件用文档级委托绑定，天然兼容「一份模板两处渲染」。
 * @returns {string} HTML 片段：＋按钮（含上传菜单）、深度思考档位按钮（含档位菜单）、联网搜索开关
 */
function chatToolsHtml() {
  const lv = state.thinkingLevel;
  // 按钮文案随档位变化：off 显示「深度思考」，其余显示「深度思考·档位名」
  const thinkText = lv === "off" ? "深度思考" : THINK_LABEL[lv];
  return `
    <button type="button" class="tool-pill" data-tool="plus" title="上传图片或文档随消息发送">＋</button>
    <button type="button" class="tool-pill ${lv !== "off" ? "on" : ""}" data-tool="think" title="选择推理深度档位">${esc(thinkText)}</button>
    <button type="button" class="tool-pill ${state.webSearch ? "on" : ""}" data-tool="search" title="开启后回答将结合实时网络结果">🌐 联网搜索</button>
    <!-- ＋ 菜单：仅图片/文档两类（视频不做）；限额提示写在菜单项内 -->
    <div class="tool-menu hidden" data-menu="upload">
      <button type="button" class="tool-menu-item" data-upload="image">🖼️ 上传图片 <small>≤10MB</small></button>
      <button type="button" class="tool-menu-item" data-upload="doc">📄 上传文档 <small>≤20MB</small></button>
    </div>
    <!-- 深度思考档位菜单：四选一，当前档位 ✓ 标记 -->
    <div class="tool-menu hidden" data-menu="think">
      ${["off", "low", "high", "max"].map(k => `
        <button type="button" class="tool-menu-item ${lv === k ? "sel" : ""}" data-level="${k}">
          ${lv === k ? "✓" : ""} ${THINK_MENU[k]}
        </button>`).join("")}
    </div>`;
}

/**
 * 渲染两处输入区的工具行（同一模板写入 #hero-tools 与 #session-tools），
 * 并顺带刷新附件 chips——两者都是「当前编辑态」的一部分，保持同步渲染。
 * 无参数；无返回值。
 */
function renderChatTools() {
  const html = chatToolsHtml();
  $$(".chat-tools").forEach(el => { el.innerHTML = html; });
  renderAttachChips();
}

/**
 * 渲染附件预览 chips 到两个输入区（文件名 + 大小 + ✕ 移除按钮）。
 * 用 /uploads 返回的服务端元数据渲染（不读本地路径，安全且跨端一致）。
 * 无参数；无返回值。
 */
function renderAttachChips() {
  const html = state.attachments.map(a => `
    <span class="attach-chip">${a.kind === "image" ? "🖼️" : "📄"} <b>${esc(a.filename)}</b>
      <small>${fmtSize(a.size)}</small>
      <button type="button" class="chip-x" data-chip-del="${esc(a.attachment_id)}" title="移除附件">✕</button>
    </span>`).join("");
  $$(".attach-chips").forEach(el => { el.innerHTML = html; });
}

/**
 * 清空未发送附件并刷新 chips（发送成功或切换会话时调用）。
 * 无参数；无返回值。
 */
function clearAttachments() {
  if (!state.attachments.length) return;
  state.attachments = [];
  renderAttachChips();
}

/** 收起所有工具行浮层菜单（点菜单项、点其他区域时统一调用）。无参数；无返回值。 */
function closeToolMenus() {
  $$(".tool-menu").forEach(m => m.classList.add("hidden"));
}

/**
 * 上传一个附件：POST /uploads → 成功入队 state.attachments 并刷新 chips；
 * 失败（3002 类型不支持 / 3001 超配额 / 3003 解析失败）toast 服务端 message。
 * @param {File} file 用户选择的文件
 * 无返回值。
 */
async function uploadAttachment(file) {
  if (state.attachments.length >= 5) { toast("单条消息最多携带 5 个附件", "err"); return; }
  toast(`正在上传 ${file.name}…`);
  try {
    const meta = await apiForm("POST", "/uploads", file);
    state.attachments.push(meta);
    renderAttachChips();
    toast(`${meta.filename} 上传成功`, "ok");
  } catch (err) { toast(err.message, "err"); }
}

/**
 * 工具行/附件 chips 的文档级事件委托（一份委托覆盖两处输入区渲染实例）。
 * 处理顺序：chip 删除 → 菜单项（上传/档位）→ 工具按钮 → 点击空白处收菜单。
 * 无参数；无返回值。
 */
document.addEventListener("click", e => {
  // ① 移除附件 chip（✕）
  const chipDel = e.target.closest("[data-chip-del]");
  if (chipDel) {
    state.attachments = state.attachments.filter(a => a.attachment_id !== chipDel.dataset.chipDel);
    renderAttachChips();
    return;
  }
  // ② 上传菜单项：触发对应隐藏 file input（accept 已限定白名单 mime/后缀）
  const upItem = e.target.closest("[data-upload]");
  if (upItem) {
    closeToolMenus();
    const input = $(upItem.dataset.upload === "image" ? "#file-input-image" : "#file-input-doc");
    input.value = "";   // 复位以便同一文件可重复选择（change 事件依赖 value 变化）
    input.click();
    return;
  }
  // ③ 档位菜单项：更新 state.thinkingLevel 并整体重渲染（按钮文案/勾选态随之变化）
  const lvItem = e.target.closest("[data-level]");
  if (lvItem) {
    state.thinkingLevel = lvItem.dataset.level;
    renderChatTools();
    return;
  }
  // ④ 工具按钮：联网开关直接翻转；＋/深度思考弹各自菜单（同一时刻只开一个）
  const toolBtn = e.target.closest("[data-tool]");
  if (toolBtn) {
    if (toolBtn.dataset.tool === "search") {
      state.webSearch = !state.webSearch;
      renderChatTools();
      return;
    }
    const menu = toolBtn.closest(".chat-tools")?.querySelector(
      `[data-menu="${toolBtn.dataset.tool === "plus" ? "upload" : "think"}"]`);
    const reopen = menu && menu.classList.contains("hidden");
    closeToolMenus();
    if (reopen) menu.classList.remove("hidden");
    return;
  }
  // ⑤ 点击工具行以外的任意区域：收起所有浮层菜单
  if (!e.target.closest(".chat-tools")) closeToolMenus();
});

/**
 * 隐藏 file input 的 change 回调：取所选文件走上传流程并复位 input。
 * @param {Event} e change 事件对象
 * 无返回值。
 */
function onFilePicked(e) {
  const file = e.target.files?.[0];
  e.target.value = "";
  if (file) uploadAttachment(file);
}
$("#file-input-image").addEventListener("change", onFilePicked);
$("#file-input-doc").addEventListener("change", onFilePicked);

/* ================= 模型管理（M09：下拉选择 + 管理弹窗） ================= */

/**
 * 拉取本人模型配置列表并渲染顶部下拉（不弹 toast 的加载入口）。
 * 无参数；无返回值；写入 state.modelConfigs。
 */
async function loadChatModelConfigs() {
  try {
    state.modelConfigs = (await get("/models/configs")).items || [];
    renderModelSelect();
  } catch (err) { toast(err.message, "err"); }
}

/**
 * 刷新模型配置（拉取 + 重渲染下拉）；供增删改/切换成功后统一调用。
 * 无参数；无返回值（失败 toast）。
 */
async function refreshModelConfigs() {
  await loadChatModelConfigs();
}

/**
 * 渲染顶部模型下拉：「系统默认模型」(value="") + 本人配置列表；
 * 当前 active 配置自动选中。无参数；无返回值。
 */
function renderModelSelect() {
  const sel = $("#model-select");
  const active = state.modelConfigs.find(c => c.is_active);
  sel.innerHTML = `<option value="">系统默认模型</option>` +
    state.modelConfigs.map(c =>
      `<option value="${esc(c.config_id)}">${esc(c.name)}（${esc(c.model_name)}）</option>`).join("");
  sel.value = active ? active.config_id : "";
}

/**
 * 下拉切换当前对话模型（即时生效：下一个对话请求即走新模型）。
 * 选中「系统默认模型」时：若仍有 active 配置（后端无取消激活端点），
 * 提示通过管理弹窗删除来回退，并把下拉回弹到当前配置，避免界面与实际不一致。
 * 无参数；无返回值。
 */
async function onModelSelectChange() {
  const id = $("#model-select").value;
  if (!id) {
    // 下拉选「系统默认模型」：调用取消激活端点，服务端清除 active 标记，
    // 后续对话即走系统默认；幂等（本无激活配置也返回成功）。
    // 注意必须走 del() 辅助（内部做 DELETE + API 前缀拼接）：
    // 直接调 api() 会因参数错位（签名是 method, path, body）变成对错误路径的 GET
    await del("/models/configs/active");
    toast("已回退系统默认模型", "ok");
    // 本地同步激活标记，保持下拉与后端状态一致
    state.modelConfigs.forEach(c => (c.is_active = false));
    return;
  }
  await activateModelConfig(id);
}
$("#model-select").addEventListener("change", onModelSelectChange);

/**
 * 调用 active 端点切换当前对话模型，成功后刷新下拉。
 * @param {string} configId 目标配置 config_id
 * 无返回值；只负责 API + 下拉刷新，弹窗列表刷新由调用方处理。
 */
async function activateModelConfig(configId) {
  try {
    await api("PUT", `/models/configs/${configId}/active`);
    const cfg = state.modelConfigs.find(c => c.config_id === configId);
    toast(`已切换当前对话模型：${cfg?.name || ""}`, "ok");
    await refreshModelConfigs();
    // 弹窗若处于打开状态，同步刷新其中列表（判断依据：新增按钮存在）
    if ($("#mm-add-btn")) renderModelManager();
  } catch (err) { toast(err.message, "err"); }
}

/**
 * 打开模型管理弹窗：拉取配置列表后渲染 列表 + 表单区 + 新增按钮。
 * 无参数；无返回值。
 */
async function openModelManager() {
  try {
    state.modelConfigs = (await get("/models/configs")).items || [];
    renderModelManager();
  } catch (err) { toast(err.message, "err"); }
}
$("#model-manage-btn").addEventListener("click", openModelManager);

/**
 * 渲染模型管理弹窗内容（复用现有 modal-mask/modal 结构）。
 * 列表行：名称 / 模型名 / base_url / masked_key / 当前使用标记 / 操作。
 * 无参数；无返回值。
 */
function renderModelManager() {
  const rows = state.modelConfigs.map(c => `
    <div class="mm-row ${c.is_active ? "active" : ""}">
      <div class="mm-info">
        <b>${esc(c.name)} ${c.is_active ? `<span class="pill brand">当前使用</span>` : ""}</b>
        <small>${esc(c.model_name)} · ${esc(c.base_url)}</small>
        <small>Key：${esc(c.api_key)}</small>
      </div>
      <div class="mm-actions">
        ${c.is_active ? "" : `<button class="btn btn-ghost btn-sm" data-mm-active="${esc(c.config_id)}">设为当前</button>`}
        <button class="btn btn-ghost btn-sm" data-mm-edit="${esc(c.config_id)}">编辑</button>
        <button class="btn btn-danger btn-sm" data-mm-del="${esc(c.config_id)}">删除</button>
      </div>
    </div>`).join("");
  openModal(`
    <h3>⚙️ 模型管理 <span class="pill">${state.modelConfigs.length}/10</span></h3>
    <p class="dim" style="font-size:12.5px;margin-bottom:10px">在下方选择对话使用的自定义模型；未启用任何配置时使用系统默认模型。</p>
    <div id="mm-list">${rows || `<div class="empty">还没有模型配置，当前使用系统默认模型</div>`}</div>
    <div id="mm-form-zone"></div>
    <button id="mm-add-btn" class="btn btn-primary btn-sm" style="margin-top:12px">＋ 新增模型配置</button>
  `);
  // 绑定列表行操作（编辑/删除/设为当前）
  $$("[data-mm-active]").forEach(b => b.addEventListener("click", () => activateModelConfig(b.dataset.mmActive)));
  $$("[data-mm-edit]").forEach(b => b.addEventListener("click", () => {
    showModelForm(state.modelConfigs.find(c => c.config_id === b.dataset.mmEdit));
  }));
  $$("[data-mm-del]").forEach(b => b.addEventListener("click", () => deleteModelConfig(b.dataset.mmDel)));
  $("#mm-add-btn").addEventListener("click", () => showModelForm(null));
}

/**
 * 渲染新增/编辑表单到弹窗表单区。
 * 安全约定：编辑时 API Key 输入框永远留空（placeholder 注明「留空则不修改」），
 * 明文 Key 只在用户新输入时提交，绝不从后端回显到表单。
 * @param {object|null} cfg 要编辑的配置对象；null 表示新增模式
 * 无返回值。
 */
function showModelForm(cfg) {
  const isEdit = !!cfg;
  $("#mm-form-zone").innerHTML = `
    <div class="mm-form">
      <h4>${isEdit ? `✏️ 编辑：${esc(cfg.name)}` : "➕ 新增模型配置"}</h4>
      <label>显示名<input id="mm-name" maxlength="50" placeholder="如：DeepSeek-V3" value="${isEdit ? esc(cfg.name) : ""}"></label>
      <label>模型名<input id="mm-model" maxlength="100" placeholder="如：deepseek-chat" value="${isEdit ? esc(cfg.model_name) : ""}"></label>
      <label>Base URL<input id="mm-url" maxlength="300" placeholder="如：https://api.deepseek.com" value="${isEdit ? esc(cfg.base_url) : ""}"></label>
      <label>API Key<input id="mm-key" type="password" maxlength="200" placeholder="${isEdit ? "留空则不修改" : "必填，如 sk-xxxxxxxx"}"></label>
      <div class="mm-form-actions">
        <button id="mm-cancel" class="btn btn-ghost btn-sm">取消</button>
        <button id="mm-save" class="btn btn-primary btn-sm">${isEdit ? "保存修改" : "创建"}</button>
      </div>
    </div>`;
  $("#mm-cancel").addEventListener("click", () => { $("#mm-form-zone").innerHTML = ""; });
  $("#mm-save").addEventListener("click", () => saveModelConfig(isEdit ? cfg.config_id : null));
  $("#mm-name").focus();
}

/**
 * 保存（新增或更新）模型配置：前端必填校验 → 调 API → 刷新弹窗与下拉。
 * 编辑模式：key 留空/传脱敏值 = 保留原 key（后端约定，前端不回填 key）。
 * @param {string|null} configId 编辑目标 config_id；null 表示新增
 * 无返回值。
 */
async function saveModelConfig(configId) {
  const body = {
    name: $("#mm-name").value.trim(),
    model_name: $("#mm-model").value.trim(),
    base_url: $("#mm-url").value.trim(),
    api_key: $("#mm-key").value.trim(),
  };
  if (!body.name || !body.model_name || !body.base_url) {
    toast("显示名、模型名、Base URL 均为必填", "err"); return;
  }
  if (!configId && !body.api_key) {
    toast("新增配置必须填写 API Key", "err"); return;
  }
  try {
    if (configId) {
      // 编辑：key 留空传空串 → 后端视为保留原 key
      await api("PUT", `/models/configs/${configId}`, body);
      toast("模型配置已更新", "ok");
    } else {
      await post("/models/configs", body);
      toast("模型配置已创建", "ok");
    }
    $("#mm-form-zone").innerHTML = "";
    await refreshModelConfigs();
    renderModelManager();       // 刷新弹窗内列表
  } catch (err) { toast(err.message, "err"); }
}

/**
 * 删除模型配置（带确认）；若删除的是当前使用中的配置，
 * 提示对话将回退系统默认模型（后端删除 active 行后自然无 active）。
 * @param {string} configId 目标配置 config_id
 * 无返回值。
 */
async function deleteModelConfig(configId) {
  const cfg = state.modelConfigs.find(c => c.config_id === configId);
  if (!cfg) return;
  if (!confirm(`确定删除模型配置「${cfg.name}」吗？`)) return;
  try {
    await del(`/models/configs/${configId}`);
    toast(cfg.is_active ? "已删除当前使用的模型，对话将回退系统默认模型" : "模型配置已删除", "ok");
    await refreshModelConfigs();
    renderModelManager();
  } catch (err) { toast(err.message, "err"); }
}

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
          <div class="chapter-list">${(c.chapters || []).length
            // 章节对象字段为 title（与 course.chapters 数据结构一致，原 ch.name 是字段名错配，
            // 导致每章渲染为空字符串、卡片被空行撑高）；无章节数据时给出占位文案，避免空 div
            ? (c.chapters).map(ch => `· ${esc(typeof ch === "string" ? ch : ch.title || "")}`).join("<br>")
            : "暂无章节信息"}</div>
          ${renderCourseResources(c)}
          <div class="course-actions">
            <button class="btn btn-ghost btn-sm" data-chain="${esc(c.course_id)}">🔗 先修链</button>
            ${isStudent ? `<button class="btn btn-ghost btn-sm" data-prereq="${esc(c.course_id)}">✅ 先修检查</button>` : ""}
            ${(c.resources || []).length
              ? `<button class="btn btn-ghost btn-sm" data-res="${esc(c.course_id)}">📖 教程资料</button>` : ""}
          </div>
        </div>`).join("");
      $$("[data-chain]", el).forEach(b => b.addEventListener("click", () => showChain(b.dataset.chain)));
      $$("[data-prereq]", el).forEach(b => b.addEventListener("click", () => showPrereq(b.dataset.prereq)));
      // R04：教程资料按钮 → 展开/收起该课链接组（视觉简洁：默认收起）
      $$("[data-res]", el).forEach(b => b.addEventListener("click", () => {
        const box = $(`[data-res-box="${b.dataset.res}"]`, el);
        if (box) box.classList.toggle("hidden");
      }));
    } catch (err) { toast(err.message, "err"); }
  };
  $("#course-search-btn").onclick = () => apply($("#course-search-input").value.trim());
  $("#course-search-reset").onclick = () => { $("#course-search-input").value = ""; apply(""); };
  apply("");
}

/**
 * 渲染课程的外部教程链接组（R04）。
 * 安全说明：外链统一 target="_blank" + rel="noopener noreferrer"——
 * noopener 防止新窗口通过 window.opener 反向操纵本页（钓鱼/注入风险）；
 * noreferrer 顺带不泄露来源。href/name 经 esc 转义后再进 HTML 属性。
 * @param {object} c 课程对象（含 resources: [{name,url}]）
 * @returns {string} HTML 片段；无链接时返回空串（不渲染按钮与容器）
 */
function renderCourseResources(c) {
  if (!c.resources?.length) return "";
  const pills = c.resources.map(r =>
    `<a class="res-pill" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.name)}</a>`
  ).join("");
  return `<div class="course-resources hidden" data-res-box="${esc(c.course_id)}">${pills}</div>`;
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
