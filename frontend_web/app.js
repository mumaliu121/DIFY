/* AgriGraph Copilot — 前端交互逻辑（原生 JS，无构建、无 CDN 依赖）
 *
 * 功能：
 *   1. 登录（OAuth2 表单）/ 状态总览（health、providers、Neo4j）
 *   2. 智能问答：会话列表、SSE 流式渲染、引用文档、引用校验、图谱子图
 *   3. 知识图谱：实体搜索 → 子图、问题驱动子图、力导向图（平移/缩放/点选）、统计
 *   4. 知识库：上传、列表、删除、重建索引、混合检索调试
 */
'use strict';

/* ============================== 工具 ============================== */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function toast(msg, kind = 'ok', ms = 3600) {
  const box = $('#toast');
  const el = document.createElement('div');
  el.className = 'toast' + (kind === 'err' ? ' err' : kind === 'warn' ? ' warn' : '');
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transition = 'opacity .3s'; }, ms);
  setTimeout(() => el.remove(), ms + 350);
}

function fmtTime(s) {
  if (!s) return '';
  try { return String(s).replace('T', ' ').slice(0, 16); } catch (e) { return s; }
}

/* 轻量 Markdown：代码块 / 标题 / 列表 / 表格 / 粗体 / 行内代码 */
function inlineMd(s) {
  return String(s)
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/`([^`]+)`/g, '<code>$1</code>');
}

function mdToHtml(src) {
  if (!src) return '';
  const raw = String(src);
  const parts = raw.split('```');
  let out = '';
  parts.forEach((part, i) => {
    if (i % 2 === 1) {
      out += '<pre><code>' + esc(part.replace(/^[a-zA-Z0-9_+-]*\r?\n/, '')) + '</code></pre>';
    } else {
      out += mdText(part);
    }
  });
  return out;
}

function mdText(t) {
  const lines = esc(t).split(/\r?\n/);
  let html = '';
  let i = 0;
  const isTable = (l) => /^\s*\|.*\|\s*$/.test(l);
  const isHead = (l) => /^#{1,4}\s+/.test(l);
  const isList = (l) => /^\s*(?:[-*+]|\d+\.)\s+/.test(l);

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    if (isTable(line)) {
      const rows = [];
      while (i < lines.length && isTable(lines[i])) { rows.push(lines[i]); i++; }
      const cellsOf = (l) => l.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((c) => c.trim());
      const body = rows.filter((r) => !cellsOf(r).every((c) => /^:?-{2,}:?$/.test(c)));
      if (body.length) {
        html += '<table><thead><tr>' + cellsOf(body[0]).map((c) => '<th>' + inlineMd(c) + '</th>').join('') + '</tr></thead><tbody>';
        body.slice(1).forEach((r) => {
          html += '<tr>' + cellsOf(r).map((c) => '<td>' + inlineMd(c) + '</td>').join('') + '</tr>';
        });
        html += '</tbody></table>';
      }
      continue;
    }

    if (isHead(line)) {
      const m = /^(#{1,4})\s+(.+)$/.exec(line);
      const lv = Math.min(5, m[1].length + 1);
      html += '<h' + lv + '>' + inlineMd(m[2]) + '</h' + lv + '>';
      i++;
      continue;
    }

    if (isList(line)) {
      const ordered = /^\s*\d+\.\s+/.test(line);
      const items = [];
      while (i < lines.length && isList(lines[i])) {
        items.push(lines[i].replace(/^\s*(?:[-*+]|\d+\.)\s+/, ''));
        i++;
      }
      const tag = ordered ? 'ol' : 'ul';
      html += '<' + tag + '>' + items.map((x) => '<li>' + inlineMd(x) + '</li>').join('') + '</' + tag + '>';
      continue;
    }

    const buf = [];
    while (i < lines.length && lines[i].trim() && !isTable(lines[i]) && !isHead(lines[i]) && !isList(lines[i])) {
      buf.push(lines[i]); i++;
    }
    if (buf.length) html += '<p>' + buf.map(inlineMd).join('<br>') + '</p>';
    else i++;
  }
  return html;
}

/* ============================== 状态 ============================== */

const state = {
  token: sessionStorage.getItem('ag_token') || '',
  user: sessionStorage.getItem('ag_user') || '',
  role: sessionStorage.getItem('ag_role') || '',
  health: null,
  providers: null,
  kgHealth: null,
  conversations: [],
  convId: null,
  convTitle: '',
  streaming: false,
  lastSubgraph: null,
  lastKgContext: '',
  selectedEntityIds: new Set(),
  docs: [],
};

/* ============================== API ============================== */

async function api(path, opts = {}) {
  const { method = 'GET', body, form, timeout = 60000 } = opts;
  const headers = {};
  if (state.token) headers['Authorization'] = 'Bearer ' + state.token;

  let payload;
  if (form) payload = form;
  else if (body !== undefined && body !== null) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, signal: ctrl.signal });
  } finally {
    clearTimeout(timer);
  }

  if (res.status === 401) {
    if (path !== '/api/auth/login') {
      authClear();
      openLogin('登录已失效，请重新登录');
    }
    throw new Error('401 未授权');
  }

  if (!res.ok) {
    let detail = '';
    try {
      const j = await res.json();
      detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail || j);
    } catch (e) {
      try { detail = await res.text(); } catch (e2) { detail = ''; }
    }
    const err = new Error(res.status + ' ' + (detail || res.statusText));
    err.status = res.status;
    throw err;
  }

  if (res.status === 204) return null;
  const ct = res.headers.get('content-type') || '';
  return ct.indexOf('application/json') >= 0 ? res.json() : res.text();
}

/* ============================== 认证 ============================== */

function authSave(token, username, role) {
  state.token = token; state.user = username; state.role = role || '';
  sessionStorage.setItem('ag_token', token);
  sessionStorage.setItem('ag_user', username);
  sessionStorage.setItem('ag_role', role || '');
  renderUser();
}

function authClear() {
  state.token = ''; state.user = ''; state.role = '';
  sessionStorage.removeItem('ag_token');
  sessionStorage.removeItem('ag_user');
  sessionStorage.removeItem('ag_role');
  renderUser();
}

function renderUser() {
  const box = $('#userBox');
  if (state.user) {
    box.innerHTML = '<span class="chip ok"><span class="dot"></span>' + esc(state.user) +
      (state.role === 'admin' ? ' · admin' : '') + '</span><button class="btn sm ghost" id="btnLogout">退出</button>';
    $('#btnLogout').onclick = () => { authClear(); toast('已退出登录', 'warn'); loadConversations(); };
  } else {
    box.innerHTML = '<button class="btn sm" id="btnOpenLogin">登录</button>';
    $('#btnOpenLogin').onclick = () => openLogin();
  }
}

function openLogin(msg) {
  $('#loginModal').classList.add('on');
  $('#loginErr').textContent = msg || '';
  setTimeout(() => $('#loginUser').focus(), 30);
}
function closeLogin() { $('#loginModal').classList.remove('on'); }

async function doLogin() {
  const u = $('#loginUser').value.trim();
  const p = $('#loginPass').value;
  if (!u || !p) { $('#loginErr').textContent = '请输入用户名和密码'; return; }
  $('#loginErr').textContent = '';
  try {
    const fd = new URLSearchParams();
    fd.set('username', u); fd.set('password', p);
    const data = await api('/api/auth/login', { method: 'POST', form: fd });
    // 先临时写入 token：/api/auth/me 需要鉴权，否则会 401 并弹出登录框
    state.token = data.access_token;
    let role = '';
    try {
      const me = await api('/api/auth/me');
      role = me.role || '';
    } catch (e) { /* 角色取不到不影响登录 */ }
    authSave(data.access_token, u, role);
    closeLogin();
    toast('登录成功：' + u);
    loadConversations();
    loadDocs();
    loadKgStats();
  } catch (e) {
    $('#loginErr').textContent = e.message;
  }
}

/* ============================== 顶栏状态 ============================== */

function setChips(list) {
  $('#statusChips').innerHTML = list.map((c) => {
    const cls = c.state === 'ok' ? ' ok' : c.state === 'bad' ? ' bad' : c.state === 'warn' ? ' warn' : '';
    return '<span class="chip' + cls + '" title="' + esc(c.title || '') + '"><span class="dot"></span>' + esc(c.text) + '</span>';
  }).join('');
}

async function refreshStatus() {
  const chips = [];
  try {
    const h = await api('/api/health', { timeout: 8000 });
    state.health = h;
    chips.push({ text: 'API ' + (h.version || ''), state: 'ok', title: h.app });
    chips.push({
      text: '嵌入 ' + (h.embedding_mode === 'local' ? '本地哈希' : h.embedding_mode === 'remote' ? '远端 API' : '未初始化'),
      state: h.embedding_mode === 'local' ? 'warn' : h.embedding_mode === 'remote' ? 'ok' : 'warn',
      title: h.embedding_mode === 'unresolved'
        ? '首次检索/问答时自动选择：远端 embedding 探测失败会回退本地哈希嵌入（离线可用）'
        : h.embedding_mode === 'local' ? '远端 embedding 不可用，当前使用本地哈希嵌入' : '远端语义嵌入',
    });
  } catch (e) {
    chips.push({ text: 'API 不可达', state: 'bad', title: e.message });
  }
  try {
    const k = await api('/api/kg/health', { timeout: 12000 });
    state.kgHealth = k;
    chips.push({ text: 'Neo4j ' + (k.neo4j_available ? '已连接' : '未连接'), state: k.neo4j_available ? 'ok' : 'bad', title: k.message || '' });
  } catch (e) {
    chips.push({ text: 'Neo4j 未知', state: 'warn' });
  }
  try {
    const p = await api('/api/system/providers', { timeout: 8000 });
    state.providers = p;
    const def = (p.providers || []).find((x) => x.is_default) || {};
    chips.push({
      text: 'LLM ' + (p.default_provider || '-') + (p.default_available ? '' : ' (无key)'),
      state: p.default_available ? 'ok' : 'bad',
      title: '模型 ' + (def.model || '') + ' · 可用 ' + (def.configured ? '是' : '否'),
    });
    if (!p.default_available) {
      $('#composerHint').textContent = '未检测到可用 LLM key：检索/图谱正常，生成回答会失败并给出提示';
    }
  } catch (e) { /* 忽略 */ }
  setChips(chips);
}

/* ============================== 导航 ============================== */

function switchView(view) {
  $$('#nav button').forEach((b) => b.classList.toggle('active', b.dataset.view === view));
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === 'view-' + view));
  if (view === 'graph') {
    setTimeout(() => graph.resize(), 20);
    loadKgStats();
  }
  if (view === 'kb') loadDocs();
}

/* ============================== 对话 ============================== */

function railRender() {  const body = $('#railBody');
  const items = state.conversations;
  body.innerHTML = '<div class="rail-title"><span>会话</span><span class="small">' + items.length + '</span></div>' +
    (items.length ? items.map((c) => {
      const on = String(c.id) === String(state.convId) ? ' style="background:#16302a;border-color:#1f6b4f"' : '';
      return '<div class="entity-item" data-conv="' + c.id + '"' + on + '>' +
        '<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">' + esc(c.title || '（未命名）') + '</span>' +
        '<span class="lbl">' + (c.message_count || 0) + '</span></div>';
    }).join('') : '<div class="small muted">暂无会话</div>');

  $$('#railBody [data-conv]').forEach((el) => {
    el.onclick = () => openConversation(Number(el.dataset.conv));
  });
}

async function loadConversations() {
  if (!state.token) { state.conversations = []; railRender(); return; }
  try {
    const data = await api('/api/conversations?page=1&page_size=50');
    state.conversations = data.items || [];
  } catch (e) {
    state.conversations = [];
  }
  railRender();
}

/* 后端在首条消息时自动生成会话标题，这里把它同步到标题栏 */
function syncConvTitle() {
  if (!state.convId) return;
  const cur = state.conversations.find((c) => String(c.id) === String(state.convId));
  if (cur && cur.title) {
    state.convTitle = cur.title;
    $('#convTitle').textContent = cur.title;
  }
}

async function newConversation() {
  if (!state.token) { openLogin('请先登录'); return null; }
  const conv = await api('/api/conversations', { method: 'POST', body: { title: '新对话' } });
  state.convId = conv.id;
  state.convTitle = conv.title || '新对话';
  $('#convTitle').textContent = state.convTitle;
  $('#convTag').textContent = '已创建';
  $('#emptyState').style.display = 'none';
  $('#messages').innerHTML = '';
  await loadConversations();
  return conv.id;
}

async function openConversation(id) {
  state.convId = id;
  const meta = state.conversations.find((c) => Number(c.id) === Number(id)) || {};
  state.convTitle = meta.title || '对话';
  $('#convTitle').textContent = state.convTitle;
  $('#convTag').textContent = '';
  $('#messages').innerHTML = '';
  $('#emptyState').style.display = 'none';
  railRender();
  try {
    const detail = await api('/api/conversations/' + id);
    (detail.messages || []).forEach((m) => {
      let sources = null;
      try { sources = m.sources ? JSON.parse(m.sources) : null; } catch (e) { sources = null; }
      addMessage(m.role === 'user' ? 'user' : 'assistant', m.content || '', { sources });
    });
    scrollBottom();
  } catch (e) {
    toast('载入会话失败：' + e.message, 'err');
  }
}

function addMessage(role, content, opts = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'msg ' + role;
  const isUser = role === 'user';
  wrap.innerHTML =
    '<div class="avatar">' + (isUser ? '🧑‍🌾' : '🌱') + '</div>' +
    '<div class="body">' +
      '<div class="name">' + (isUser ? '你' : 'AgriGraph Copilot') + '</div>' +
      '<div class="bubble"></div>' +
      '<div class="meta-row"></div>' +
    '</div>';

  const bubble = $('.bubble', wrap);
  if (isUser) bubble.innerHTML = esc(content).replace(/\n/g, '<br>');
  else bubble.innerHTML = mdToHtml(content);

  const meta = $('.meta-row', wrap);
  if (opts.sources && opts.sources.length) meta.appendChild(sourcesPanel(opts.sources));
  if (opts.subgraph && (opts.subgraph.nodes || []).length) meta.appendChild(subgraphPanel(opts.subgraph, opts.kgContext, opts.intent));
  if (opts.citation) meta.appendChild(citationPanel(opts.citation));
  if (opts.meta) meta.appendChild(metaPanel(opts.meta));

  $('#messages').appendChild(wrap);
  return { wrap, bubble, meta };
}

function sourcesPanel(sources) {
  const d = document.createElement('details');
  d.className = 'panel';
  d.innerHTML = '<summary>📄 引用文档（' + sources.length + '）</summary><div class="panel-body">' +
    sources.map((s, i) =>
      '<div class="src-item"><span class="fn">[' + (i + 1) + '] ' + esc(s.filename || '未知') + '</span>' +
      '<span class="small muted">　相似度 ' + (s.similarity_score != null ? s.similarity_score : '-') +
      (s.crop ? ' · ' + esc(s.crop) : '') + '</span>' +
      '<div class="snippet">' + esc((s.chunk_text || '').slice(0, 220)) + '…</div></div>'
    ).join('') + '</div>';
  return d;
}

function subgraphPanel(subgraph, ctx, intent) {
  const n = (subgraph.nodes || []).length;
  const r = (subgraph.relationships || []).length;
  const d = document.createElement('details');
  d.className = 'panel';
  d.innerHTML = '<summary>🕸 知识图谱子图（' + n + ' 节点 / ' + r + ' 关系' +
    (intent ? ' · ' + esc(intentName(intent)) : '') + '）</summary>' +
    '<div class="panel-body"><div class="row"><button class="btn sm">在图谱页查看</button></div></div>';
  $('button', d).onclick = () => {
    graph.setData(subgraph);
    switchView('graph');
    if (ctx) { $('#ctxWrap').hidden = false; $('#ctxPanel').textContent = ctx; }
  };
  return d;
}

function citationPanel(c) {
  const ok = !!c.ok;
  const un = c.unverified || [];
  const d = document.createElement('details');
  d.className = 'panel';
  d.innerHTML = '<summary>' + (ok ? '✅ 引用校验通过（剂量/PHI 可溯源）' : '⚠️ 引用校验：' + un.length + ' 项未溯源') + '</summary>' +
    '<div class="panel-body small">' +
      (un.length
        ? un.map((u) => '<div>⚠️ <code>' + esc(u.kind) + '</code> = <code>' + esc(u.value) + '</code> 未在文档/图谱中找到出处</div>').join('')
        : '<div class="muted">答案中的剂量与安全间隔期均可在参考文档或图谱中找到。</div>') +
      ((c.kg_refs || []).length ? '<div class="muted" style="margin-top:6px">图谱可溯源：' + esc(c.kg_refs.slice(0, 12).join('、')) + '</div>' : '') +
    '</div>';
  return d;
}

function metaPanel(m) {
  const wrap = document.createElement('details');
  wrap.className = 'panel';
  const risk = m.risk_level || '';
  const riskCls = risk === 'high' ? 'bad' : risk === 'medium' ? 'warn' : 'ok';
  wrap.innerHTML = '<summary>ℹ️ 风险等级 / 建议追问</summary><div class="panel-body">' +
    (risk ? '<span class="tag ' + riskCls + '">风险：' + esc(risk) + '</span>' : '<span class="tag">风险：未标注</span>') +
    ((m.follow_up || []).length
      ? '<div style="margin-top:8px" class="row">' + m.follow_up.slice(0, 4).map((q) =>
          '<button class="btn sm ghost" data-follow="' + esc(q) + '">' + esc(q) + '</button>').join('') + '</div>'
      : '') +
    '</div>';
  $$('[data-follow]', wrap).forEach((b) => { b.onclick = () => { $('#input').value = b.dataset.follow; $('#input').focus(); }; });
  return wrap;
}

function intentName(i) {
  return ({ disease_pest: '病害虫害', water_fertilizer: '水肥管理', standard_policy: '标准规程' })[i] || i;
}

function scrollBottom() {
  const el = $('#chatScroll');
  el.scrollTop = el.scrollHeight;
}

async function sendMessage() {
  const input = $('#input');
  const text = input.value.trim();
  if (!text || state.streaming) return;
  if (!state.token) { openLogin('请先登录'); return; }

  if (!state.convId) {
    try { await newConversation(); } catch (e) { toast('创建会话失败：' + e.message, 'err'); return; }
  }

  input.value = '';
  input.style.height = 'auto';
  $('#emptyState').style.display = 'none';
  addMessage('user', text);
  scrollBottom();

  // 后端在首条消息时才生成标题（且提交在流式结束后），这里先按同样规则本地更新
  if (!state.convTitle || state.convTitle === '新对话') {
    const t = text.length > 30 ? text.slice(0, 30) + '...' : text;
    state.convTitle = t;
    $('#convTitle').textContent = t;
  }

  const holder = addMessage('assistant', '', {});
  holder.bubble.classList.add('typing');
  holder.bubble.innerHTML = '<span class="muted">检索中…</span>';

  state.streaming = true;
  $('#btnSend').disabled = true;

  let answer = '';
  let sources = [];
  let subgraph = null;
  let kgContext = '';
  let intent = null;
  let citation = null;
  let meta = null;
  let firstToken = true;

  try {
    const res = await fetch('/api/conversations/' + state.convId + '/messages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + state.token },
      body: JSON.stringify({ content: text }),
    });

    if (!res.ok || !res.body) {
      throw new Error('HTTP ' + res.status + ' ' + (await res.text()).slice(0, 200));
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buf = '';

    const handle = (frame) => {
      let ev = 'message';
      let dataLine = '';
      frame.split(/\r?\n/).forEach((line) => {
        if (line.startsWith('event:')) ev = line.slice(6).trim();
        else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
      });
      if (!dataLine) return;
      let data;
      try { data = JSON.parse(dataLine); } catch (e) { return; }

      if (ev === 'token') {
        if (firstToken) { holder.bubble.innerHTML = ''; firstToken = false; }
        answer += (data.token != null ? data.token : data.content || '');
        holder.bubble.innerHTML = mdToHtml(answer);
        scrollBottom();
      } else if (ev === 'sources') {
        sources = data.sources || [];
      } else if (ev === 'kg_subgraph') {
        subgraph = data.subgraph || null;
        kgContext = data.kg_context || '';
        intent = data.intent || null;
      } else if (ev === 'citation') {
        citation = data.citation || null;
      } else if (ev === 'answer_meta') {
        meta = data.meta || null;
      } else if (ev === 'done') {
        if (!answer && data.full_response) { answer = data.full_response; holder.bubble.innerHTML = mdToHtml(answer); }
      } else if (ev === 'error') {
        throw new Error(data.error || '问答流出错');
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let idx;
      while ((idx = buf.indexOf('\n\n')) >= 0) {
        const frame = buf.slice(0, idx);
        buf = buf.slice(idx + 2);
        handle(frame);
      }
    }
    if (buf.trim()) handle(buf);

    holder.bubble.classList.remove('typing');
    holder.bubble.innerHTML = mdToHtml(answer || '（无内容）');

    if (sources.length) holder.meta.appendChild(sourcesPanel(sources));
    if (subgraph && (subgraph.nodes || []).length) holder.meta.appendChild(subgraphPanel(subgraph, kgContext, intent));
    if (citation) holder.meta.appendChild(citationPanel(citation));
    if (meta) holder.meta.appendChild(metaPanel(meta));

    state.lastSubgraph = subgraph;
    state.lastKgContext = kgContext;
    $('#convTag').textContent = '已回复';
    await loadConversations();
    syncConvTitle();
  } catch (e) {
    holder.bubble.classList.remove('typing');
    if (!answer) {
      // 一个字都没生成 → 不要留一个空的气泡
      holder.bubble.style.display = 'none';
    }
    const hint = /401|鉴权|Invalid token|api key/i.test(e.message)
      ? '<div class="small muted" style="margin-top:6px">提示：LLM key 不可用。检索与图谱结果仍然有效，修复 backend/.env 中的 key 后即可生成回答。</div>'
      : '';
    holder.meta.innerHTML = '<div class="banner err"><div><b>生成失败</b><br>' + esc(e.message) + hint + '</div></div>';
    if (sources.length) holder.meta.appendChild(sourcesPanel(sources));
    if (subgraph && (subgraph.nodes || []).length) holder.meta.appendChild(subgraphPanel(subgraph, kgContext, intent));
    if (citation) holder.meta.appendChild(citationPanel(citation));
    state.lastSubgraph = subgraph;
    state.lastKgContext = kgContext;
  } finally {
    state.streaming = false;
    $('#btnSend').disabled = false;
    $('#input').focus();
    scrollBottom();
  }
}

/* ============================== 力导向图 ============================== */

const LABEL_COLORS = {
  crop: '#2e7d32', variety: '#66bb6a', growthstage: '#26a69a', disease: '#ef5350',
  pest: '#ff7043', physiologicaldisorder: '#ec407a', symptom: '#ffca28', pathogen: '#ab47bc',
  pesticide: '#42a5f5', activeingredient: '#29b6f6', fertilizer: '#9ccc65', nutrient: '#8d6e63',
  soil: '#795548', weather: '#78909c', season: '#4db6ac', region: '#5c6bc0',
  standard: '#7e57c2', practice: '#00897b', monitoringdevice: '#546e7a',
};
const LABEL_CN = {
  crop: '作物', variety: '品种', growthstage: '生育期', disease: '病害', pest: '虫害',
  physiologicaldisorder: '生理病害', symptom: '症状', pathogen: '病原', pesticide: '农药',
  activeingredient: '有效成分', fertilizer: '肥料', nutrient: '养分', soil: '土壤', weather: '气象',
  season: '季节', region: '地区', standard: '标准', practice: '措施', monitoringdevice: '设备',
};
const colorOf = (label) => LABEL_COLORS[String(label || '').toLowerCase()] || '#607d8b';
const cnOf = (label) => LABEL_CN[String(label || '').toLowerCase()] || label || '实体';

class ForceGraph {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.nodes = [];
    this.links = [];
    this.scale = 1;
    this.tx = 0;
    this.ty = 0;
    this.hover = null;
    this.selected = null;
    this.onSelect = null;
    this.w = 600;
    this.h = 400;
    this._dragging = false;
    this._moved = false;
    this._last = { x: 0, y: 0 };
    this._bind();
    this.resize();
    window.addEventListener('resize', () => this.resize());
  }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    this.w = Math.max(120, rect.width);
    this.h = Math.max(120, rect.height);
    this.canvas.width = Math.round(this.w * dpr);
    this.canvas.height = Math.round(this.h * dpr);
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.draw();
  }

  setData(sub) {
    const rawNodes = (sub && sub.nodes) || [];
    const rawRels = (sub && sub.relationships) || [];

    const byId = new Map();
    this.nodes = rawNodes.map((n) => {
      const id = String(n.id);
      const node = {
        id, name: n.name || id, label: n.label || '',
        props: n.properties || {}, x: 0, y: 0, vx: 0, vy: 0, deg: 0,
      };
      byId.set(id, node);
      return node;
    });

    this.links = [];
    rawRels.forEach((r) => {
      const s = byId.get(String(r.source_id));
      const t = byId.get(String(r.target_id));
      if (!s || !t || s === t) return;
      s.deg++; t.deg++;
      this.links.push({ s, t, type: r.type || '' });
    });

    this.selected = null;
    this.layout();
    this.scale = 1; this.tx = 0; this.ty = 0;
    this._fit();
    this.draw();
    return this.nodes.length;
  }

  layout() {
    const n = this.nodes.length;
    if (!n) return;
    const cx = 0, cy = 0;
    this.nodes.forEach((nd, i) => {
      const ang = (2 * Math.PI * i) / n;
      const rad = 120 + (i % 7) * 12;
      nd.x = cx + Math.cos(ang) * rad;
      nd.y = cy + Math.sin(ang) * rad;
    });

    const iterations = n > 90 ? 260 : 320;
    for (let it = 0; it < iterations; it++) {
      const cooling = 1 - it / iterations;

      // 斥力
      for (let i = 0; i < n; i++) {
        for (let j = i + 1; j < n; j++) {
          const a = this.nodes[i], b = this.nodes[j];
          let dx = a.x - b.x, dy = a.y - b.y;
          let d2 = dx * dx + dy * dy;
          if (d2 < 1) { d2 = 1; dx = Math.random() - 0.5; dy = Math.random() - 0.5; }
          const f = 2600 / d2;
          const d = Math.sqrt(d2);
          const fx = (dx / d) * f, fy = (dy / d) * f;
          a.vx += fx; a.vy += fy; b.vx -= fx; b.vy -= fy;
        }
      }

      // 弹簧
      this.links.forEach((l) => {
        const dx = l.t.x - l.s.x, dy = l.t.y - l.s.y;
        const d = Math.sqrt(dx * dx + dy * dy) || 1;
        const f = (d - 70) * 0.045;
        const fx = (dx / d) * f, fy = (dy / d) * f;
        l.s.vx += fx; l.s.vy += fy; l.t.vx -= fx; l.t.vy -= fy;
      });

      // 向心 + 阻尼
      this.nodes.forEach((nd) => {
        nd.vx += -nd.x * 0.004;
        nd.vy += -nd.y * 0.004;
        nd.vx *= 0.82 * cooling;
        nd.vy *= 0.82 * cooling;
        nd.x += nd.vx;
        nd.y += nd.vy;
      });
    }
  }

  _fit() {
    if (!this.nodes.length) return;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    this.nodes.forEach((n) => {
      minX = Math.min(minX, n.x); maxX = Math.max(maxX, n.x);
      minY = Math.min(minY, n.y); maxY = Math.max(maxY, n.y);
    });
    const pad = 46;
    const gw = Math.max(1, maxX - minX), gh = Math.max(1, maxY - minY);
    const s = Math.min((this.w - pad * 2) / gw, (this.h - pad * 2) / gh, 2.2);
    this.scale = Math.max(0.15, s);
    const ccx = (minX + maxX) / 2, ccy = (minY + maxY) / 2;
    this.tx = this.w / 2 - ccx * this.scale;
    this.ty = this.h / 2 - ccy * this.scale;
  }

  toScreen(n) { return { x: n.x * this.scale + this.tx, y: n.y * this.scale + this.ty }; }

  radiusOf(n) { return 5 + Math.min(8, Math.sqrt(n.deg) * 1.6); }

  draw() {
    const ctx = this.ctx;
    ctx.clearRect(0, 0, this.w, this.h);
    if (!this.nodes.length) {
      ctx.fillStyle = '#5c6b7a';
      ctx.font = '13px "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('暂无子图：搜索实体后点击「取子图」，或使用「问题驱动」检索', this.w / 2, this.h / 2);
      return;
    }

    const sel = this.selected;
    const near = new Set();
    if (sel) { near.add(sel.id); this.links.forEach((l) => { if (l.s === sel) near.add(l.t.id); if (l.t === sel) near.add(l.s.id); }); }

    // 边
    this.links.forEach((l) => {
      const a = this.toScreen(l.s), b = this.toScreen(l.t);
      const active = sel && (l.s === sel || l.t === sel);
      ctx.strokeStyle = active ? 'rgba(52,211,153,.9)' : 'rgba(125,145,165,.28)';
      ctx.lineWidth = active ? 1.6 : 1;
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
    });

    // 边标签（只看选中节点的边，避免糊成一团）
    if (sel) {
      ctx.font = '10px "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center';
      this.links.forEach((l) => {
        if (l.s !== sel && l.t !== sel) return;
        const a = this.toScreen(l.s), b = this.toScreen(l.t);
        ctx.fillStyle = 'rgba(160,200,185,.9)';
        ctx.fillText(l.type, (a.x + b.x) / 2, (a.y + b.y) / 2 - 3);
      });
    }

    // 节点
    const showLabels = this.nodes.length <= 70 || this.scale > 1.1;
    this.nodes.forEach((n) => {
      const p = this.toScreen(n);
      const r = this.radiusOf(n);
      const dim = sel && !near.has(n.id) ? 0.28 : 1;
      ctx.globalAlpha = dim;
      ctx.beginPath();
      ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
      ctx.fillStyle = colorOf(n.label);
      ctx.fill();
      if (n === this.selected) {
        ctx.lineWidth = 2.5; ctx.strokeStyle = '#eafff5';
      } else {
        ctx.lineWidth = 1; ctx.strokeStyle = 'rgba(255,255,255,.35)';
      }
      ctx.stroke();

      if (showLabels || n === this.hover || n === this.selected) {
        ctx.globalAlpha = 1;
        const name = String(n.name);
        const text = name.length > 14 ? name.slice(0, 14) + '…' : name;
        ctx.font = (n === this.selected ? '600 ' : '') + '11px "Microsoft YaHei", sans-serif';
        ctx.textAlign = 'center';
        const tw = ctx.measureText(text).width;
        ctx.fillStyle = 'rgba(11,16,22,.72)';
        ctx.fillRect(p.x - tw / 2 - 3, p.y + r + 3, tw + 6, 14);
        ctx.fillStyle = '#dbe7f1';
        ctx.fillText(text, p.x, p.y + r + 14);
      }
      ctx.globalAlpha = 1;
    });
  }

  _pick(mx, my) {
    for (let i = this.nodes.length - 1; i >= 0; i--) {
      const n = this.nodes[i];
      const p = this.toScreen(n);
      const r = this.radiusOf(n) + 6;
      const dx = mx - p.x, dy = my - p.y;
      if (dx * dx + dy * dy <= r * r) return n;
    }
    return null;
  }

  _bind() {
    const c = this.canvas;
    const local = (e) => {
      const rect = c.getBoundingClientRect();
      return { x: e.clientX - rect.left, y: e.clientY - rect.top };
    };

    c.addEventListener('mousedown', (e) => {
      this._dragging = true; this._moved = false;
      this._last = local(e);
      c.classList.add('dragging');
    });

    window.addEventListener('mouseup', () => {
      this._dragging = false;
      c.classList.remove('dragging');
    });

    c.addEventListener('mousemove', (e) => {
      const p = local(e);
      if (this._dragging) {
        const dx = p.x - this._last.x, dy = p.y - this._last.y;
        if (Math.abs(dx) + Math.abs(dy) > 2) this._moved = true;
        this.tx += dx; this.ty += dy;
        this._last = p;
        this.draw();
        return;
      }
      const hit = this._pick(p.x, p.y);
      if (hit !== this.hover) { this.hover = hit; this.draw(); }
      c.style.cursor = hit ? 'pointer' : 'grab';
    });

    c.addEventListener('click', (e) => {
      if (this._moved) return;
      const p = local(e);
      const hit = this._pick(p.x, p.y);
      this.selected = hit;
      this.draw();
      if (this.onSelect) this.onSelect(hit);
    });

    c.addEventListener('wheel', (e) => {
      e.preventDefault();
      const p = local(e);
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      const ns = Math.min(6, Math.max(0.15, this.scale * factor));
      const k = ns / this.scale;
      this.tx = p.x - (p.x - this.tx) * k;
      this.ty = p.y - (p.y - this.ty) * k;
      this.scale = ns;
      this.draw();
    }, { passive: false });
  }
}

/* ============================== 图谱页 ============================== */

let graph = null;

function initGraphView() {
  graph = new ForceGraph($('#kgCanvas'));
  graph.onSelect = (node) => showNodeInfo(node);

  const labels = ['Crop', 'Disease', 'Pest', 'Symptom', 'Pesticide', 'Fertilizer', 'Practice',
    'Standard', 'Soil', 'Weather', 'Variety', 'GrowthStage', 'Pathogen', 'Nutrient', 'Region',
    'Season', 'ActiveIngredient', 'MonitoringDevice', 'PhysiologicalDisorder'];
  $('#entLabel').innerHTML = '<option value="">不限</option>' +
    labels.map((l) => '<option value="' + l + '">' + cnOf(l) + '</option>').join('');

  $('#legend').innerHTML = Object.keys(LABEL_COLORS).map((k) =>
    '<span class="lg"><i style="background:' + LABEL_COLORS[k] + '"></i>' + cnOf(k) + '</span>').join('');

  $('#btnSearchEnt').onclick = searchEntities;
  $('#entQuery').addEventListener('keydown', (e) => { if (e.key === 'Enter') searchEntities(); });
  $('#btnSubgraph').onclick = loadSelectedSubgraph;
  $('#btnQueryKg').onclick = queryKg;
  $('#qQuery').addEventListener('keydown', (e) => { if (e.key === 'Enter') queryKg(); });

  if (state.lastSubgraph) {
    graph.setData(state.lastSubgraph);
    updateSubStats(state.lastSubgraph);
  }
}

function updateSubStats(sub) {
  const n = (sub && sub.nodes || []).length;
  const r = (sub && sub.relationships || []).length;
  $('#statSub').textContent = n ? n + '/' + r : '—';
}

async function loadKgStats() {
  if (!state.token) {
    $('#statEnt').textContent = '—';
    $('#statTri').textContent = '—';
    $('#kgStatsAt').textContent = '需要登录';
    return;
  }
  try {
    const s = await api('/api/kg/stats');
    $('#statEnt').textContent = s.entity_count;
    $('#statTri').textContent = s.triple_count;
    $('#kgStatsAt').textContent = '已加载';
  } catch (e) {
    $('#statEnt').textContent = '—';
    $('#statTri').textContent = '—';
    $('#kgStatsAt').textContent = '需要登录/Neo4j';
  }
}

async function searchEntities() {
  if (!state.token) { openLogin('请先登录'); return; }
  const q = $('#entQuery').value.trim();
  if (!q) { toast('请输入实体关键词', 'warn'); return; }
  const label = $('#entLabel').value;
  const box = $('#entResults');
  box.innerHTML = '<span class="muted">搜索中…</span>';
  try {
    const params = new URLSearchParams({ q, limit: '20' });
    if (label) params.set('label', label);
    const rows = await api('/api/kg/entities?' + params.toString());
    if (!rows.length) { box.innerHTML = '<span class="muted">未找到相关实体</span>'; return; }
    box.innerHTML = rows.map((r) => {
      const on = state.selectedEntityIds.has(String(r.id));
      return '<div class="entity-item' + (on ? ' on' : '') + '" data-id="' + esc(r.id) + '">' +
        esc(r.name) + '<span class="lbl">' + cnOf(r.label) + '</span></div>';
    }).join('');
    $('#entCount').textContent = rows.length + ' 条';
    $$('#entResults .entity-item').forEach((el) => {
      el.onclick = () => {
        const id = el.dataset.id;
        if (state.selectedEntityIds.has(id)) state.selectedEntityIds.delete(id);
        else state.selectedEntityIds.add(id);
        el.classList.toggle('on');
        $('#btnSubgraph').disabled = state.selectedEntityIds.size === 0;
        $('#btnSubgraph').textContent = state.selectedEntityIds.size
          ? '取子图（' + state.selectedEntityIds.size + '）' : '取子图';
      };
    });
    $('#btnSubgraph').disabled = state.selectedEntityIds.size === 0;
  } catch (e) {
    box.innerHTML = '<span class="muted">搜索失败：' + esc(e.message) + '</span>';
  }
}

async function loadSelectedSubgraph() {
  const ids = Array.from(state.selectedEntityIds);
  if (!ids.length) return;
  const hops = $('#hops').value;
  try {
    const sub = await api('/api/kg/subgraph?ids=' + encodeURIComponent(ids.join(',')) + '&hops=' + hops);
    graph.setData(sub);
    updateSubStats(sub);
    $('#ctxWrap').hidden = true;
  } catch (e) {
    toast('取子图失败：' + e.message, 'err');
  }
}

async function queryKg() {
  if (!state.token) { openLogin('请先登录'); return; }
  const q = $('#qQuery').value.trim();
  if (!q) { toast('请输入问题或关键词', 'warn'); return; }
  const intent = $('#qIntent').value;
  const hops = $('#hops').value;
  const params = new URLSearchParams({ q, hops });
  if (intent) params.set('intent', intent);
  try {
    const res = await api('/api/kg/query?' + params.toString());
    graph.setData(res);
    updateSubStats(res);
    $('#ctxWrap').hidden = false;
    $('#ctxPanel').textContent = res.context || '（空）';
    if (res.reason) toast('未命中图谱实体：' + res.reason, 'warn');
  } catch (e) {
    toast('检索失败：' + e.message, 'err');
  }
}

function showNodeInfo(node) {
  const wrap = $('#nodeInfoWrap');
  if (!node) { wrap.hidden = true; return; }
  wrap.hidden = false;
  const props = Object.entries(node.props || {}).filter(([k]) => k !== 'name' && k !== 'label');
  $('#nodeInfo').innerHTML =
    '<div><b>' + esc(node.name) + '</b></div>' +
    '<div class="small muted" style="margin-bottom:6px">' + esc(node.label) + ' / ' + cnOf(node.label) +
    ' · 度数 ' + node.deg + '</div>' +
    '<div class="small muted">' + esc(node.id) + '</div>' +
    (props.length
      ? '<div style="margin-top:8px">' + props.map(([k, v]) =>
          '<div class="small"><span class="muted">' + esc(k) + '：</span>' + esc(typeof v === 'object' ? JSON.stringify(v) : v) + '</div>').join('') + '</div>'
      : '<div class="small muted" style="margin-top:8px">（无额外属性）</div>');
}

/* ============================== 知识库 ============================== */

async function loadDocs() {
  if (!state.token) { $('#docTableWrap').innerHTML = '<span class="muted">登录后可查看文档</span>'; return; }
  try {
    const [stats, list] = await Promise.all([
      api('/api/kb/stats').catch(() => null),
      api('/api/kb/documents?page=1&page_size=100'),
    ]);
    state.docs = list.items || [];
    if (stats) {
      $('#kbStats').textContent = '共 ' + stats.total_documents + ' 篇 / ' + stats.total_chunks +
        ' 块 · 状态 ' + JSON.stringify(stats.by_status || {}) + ' · 最近摄入 ' + fmtTime(stats.last_ingested_at);
    }
    $('#docCount').textContent = state.docs.length + ' 篇';
    if (!state.docs.length) { $('#docTableWrap').innerHTML = '<span class="muted">知识库为空</span>'; return; }
    $('#docTableWrap').innerHTML =
      '<table class="tbl"><thead><tr><th>ID</th><th>文件名</th><th>作物</th><th>块数</th><th>状态</th><th>上传时间</th><th></th></tr></thead><tbody>' +
      state.docs.map((d) =>
        '<tr><td>' + d.id + '</td><td>' + esc(d.filename) + '</td><td>' + esc(d.crop || '—') + '</td>' +
        '<td>' + (d.chunk_count || 0) + '</td>' +
        '<td><span class="status ' + esc(d.status) + '">' + esc(d.status) + '</span></td>' +
        '<td class="muted">' + fmtTime(d.created_at) + '</td>' +
        '<td><button class="btn sm danger" data-del="' + d.id + '">删除</button></td></tr>').join('') +
      '</tbody></table>';
    $$('#docTableWrap [data-del]').forEach((b) => {
      b.onclick = async () => {
        if (!confirm('确认删除文档 #' + b.dataset.del + ' 及其向量？')) return;
        try {
          await api('/api/kb/documents/' + b.dataset.del, { method: 'DELETE' });
          toast('已删除 #' + b.dataset.del);
          loadDocs();
        } catch (e) { toast('删除失败：' + e.message, 'err'); }
      };
    });
  } catch (e) {
    $('#docTableWrap').innerHTML = '<span class="muted">加载失败：' + esc(e.message) + '</span>';
  }
}

async function uploadDoc() {
  const input = $('#fileInput');
  if (!input.files || !input.files.length) { toast('请选择文件', 'warn'); return; }
  const fd = new FormData();
  fd.append('file', input.files[0]);
  fd.append('crop', $('#cropSel').value);
  try {
    await api('/api/kb/documents/upload', { method: 'POST', form: fd, timeout: 120000 });
    toast('已提交摄入：' + input.files[0].name);
    input.value = '';
    setTimeout(loadDocs, 1200);
  } catch (e) {
    toast('上传失败：' + e.message, 'err');
  }
}

async function reindex() {
  if (!confirm('重建索引会清空向量集合并重灌全部文档，继续？')) return;
  try {
    toast('正在重建索引…', 'warn', 6000);
    const r = await api('/api/kb/reindex', { method: 'POST', timeout: 600000 });
    toast(r.message || '重建完成');
    loadDocs();
  } catch (e) {
    toast('重建失败：' + e.message, 'err');
  }
}

async function kbSearch() {
  const q = $('#kbQuery').value.trim();
  if (!q) { toast('请输入检索词', 'warn'); return; }
  const box = $('#kbResults');
  box.innerHTML = '<span class="muted">检索中…</span>';
  try {
    const r = await api('/api/kb/search?q=' + encodeURIComponent(q) + '&top_k=5');
    const items = r.results || [];
    if (!items.length) { box.innerHTML = '<span class="muted">无结果</span>'; return; }
    box.innerHTML = items.map((x, i) =>
      '<div class="src-item"><span class="fn">[' + (i + 1) + '] ' + esc(x.filename) + '</span>' +
      '<span class="small muted">　分数 ' + (x.similarity_score != null ? x.similarity_score : '-') + '</span>' +
      '<div class="snippet">' + esc((x.chunk_text || '').slice(0, 240)) + '…</div></div>').join('');
  } catch (e) {
    box.innerHTML = '<span class="muted">检索失败：' + esc(e.message) + '</span>';
  }
}

/* ============================== 启动 ============================== */

function bindChat() {
  const input = $('#input');
  const auto = () => {
    input.style.height = 'auto';
    input.style.height = Math.min(160, input.scrollHeight) + 'px';
  };
  input.addEventListener('input', auto);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
  });
  $('#btnSend').onclick = sendMessage;
  $('#btnNewConv').onclick = async () => {
    try { await newConversation(); toast('新会话已创建'); } catch (e) { toast('创建失败：' + e.message, 'err'); }
  };
  $('#btnDelConv').onclick = async () => {
    if (!state.convId) { toast('没有选中的会话', 'warn'); return; }
    if (!confirm('删除当前会话？')) return;
    try {
      await api('/api/conversations/' + state.convId, { method: 'DELETE' });
      state.convId = null;
      $('#messages').innerHTML = '';
      $('#emptyState').style.display = '';
      $('#convTitle').textContent = '新对话';
      $('#convTag').textContent = '未开始';
      await loadConversations();
      toast('会话已删除');
    } catch (e) { toast('删除失败：' + e.message, 'err'); }
  };
  $$('.quick [data-q]').forEach((b) => {
    b.onclick = () => { $('#input').value = b.dataset.q; sendMessage(); };
  });
}

function bindKb() {
  $('#btnUpload').onclick = uploadDoc;
  $('#btnReindex').onclick = reindex;
  $('#btnRefreshDocs').onclick = loadDocs;
  $('#btnKbSearch').onclick = kbSearch;
  $('#kbQuery').addEventListener('keydown', (e) => { if (e.key === 'Enter') kbSearch(); });
}

function bindLogin() {
  $('#btnDoLogin').onclick = doLogin;
  $('#btnCloseLogin').onclick = closeLogin;
  $('#loginPass').addEventListener('keydown', (e) => { if (e.key === 'Enter') doLogin(); });
  $('#loginUser').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#loginPass').focus(); });
  $('#loginModal').addEventListener('click', (e) => { if (e.target === $('#loginModal')) closeLogin(); });
}

async function boot() {
  bindChat();
  bindKb();
  bindLogin();
  initGraphView();
  renderUser();
  switchView('chat');

  $$('#nav button').forEach((b) => { b.onclick = () => switchView(b.dataset.view); });

  await refreshStatus();
  setInterval(refreshStatus, 30000);

  if (state.token) {
    try {
      const me = await api('/api/auth/me');
      authSave(state.token, me.username, me.role);
      await loadConversations();
      await loadDocs();
    } catch (e) {
      authClear();
    }
  }
}

document.addEventListener('DOMContentLoaded', boot);
