# -*- coding: utf-8 -*-
"""
Streamlit 前端共享模块 — 后端 API 客户端 + 会话状态 + 图谱可视化辅助

设计：
  - 所有对后端的调用走这里，页面只管交互与展示
  - SSE 流式问答在本模块封装（httpx 行迭代解析）
  - 图谱可视化统一用 Plotly 网络图（node/link 格式）
"""

from __future__ import annotations

import json
from typing import Any, Dict, Generator, List, Optional

import requests
import streamlit as st
import plotly.graph_objects as go

# 默认后端地址（可用环境变量 AGRIGRAPH_API 覆盖）
import os
DEFAULT_API = os.environ.get("AGRIGRAPH_API", "http://127.0.0.1:8000")


# ============================================================
# 后端地址 + 认证
# ============================================================

def get_api_base() -> str:
    val = st.session_state.get("api_base", DEFAULT_API).strip().rstrip("/")
    return val


def set_api_base(url: str):
    st.session_state["api_base"] = url


def _headers(auth: bool = True) -> Dict[str, str]:
    h = {"Accept": "application/json"}
    token = st.session_state.get("access_token")
    if auth and token:
        h["Authorization"] = f"Bearer {token}"
    return h


def api_login(username: str, password: str) -> bool:
    """OAuth2 表单登录，成功后把 token 存进 session_state"""
    base = get_api_base()
    try:
        r = requests.post(
            f"{base}/api/auth/login",
            data={"username": username, "password": password},
            headers={"Accept": "application/json"},
            timeout=15,
        )
        if r.status_code == 200:
            data = r.json()
            st.session_state["access_token"] = data.get("access_token")
            st.session_state["authed_user"] = username
            return True
        st.error(f"登录失败 ({r.status_code})：{r.text.strip()[:200]}")
        return False
    except requests.exceptions.ConnectionError:
        st.error(f"无法连接后端 {base}。请先启动后端（uvicorn app.main:app）并确认地址。")
        return False


def api_logout():
    st.session_state.pop("access_token", None)
    st.session_state.pop("authed_user", None)
    st.session_state.pop("chat_history", None)


def authed() -> bool:
    return bool(st.session_state.get("access_token"))


def api_get(path: str, params: Optional[dict] = None) -> Optional[Any]:
    """GET 请求；失败返回 None（页面自行展示错误）"""
    base = get_api_base()
    try:
        r = requests.get(f"{base}{path}", params=params or {}, headers=_headers(), timeout=30)
        if r.status_code == 200:
            txt = r.text.strip()
            return json.loads(txt) if txt else {}
        st.error(f"GET {path} 失败 ({r.status_code})：{r.text.strip()[:200]}")
        return None
    except requests.exceptions.ConnectionError:
        st.error(f"无法连接后端 {base}")
        return None


# ============================================================
# SSE 流式问答
# ============================================================

def stream_question(question: str, conversation_id: int) -> Generator[Dict[str, Any], None, None]:
    """向 /api/conversations/{id}/messages 发送问题，逐事件产出。

    产出事件类型与后端 SSE 对应：
      {"type": "token", "content": ...}
      {"type": "sources", "sources": [...]}
      {"type": "citation", "citation": {...}}
      {"type": "done", "message_id": ..., "token_count": ...}
      {"type": "error", "error": ...}
    """
    base = get_api_base()
    url = f"{base}/api/conversations/{conversation_id}/messages"
    body = {"content": question}
    try:
        with requests.post(
            url, json=body, headers=_headers(), stream=True, timeout=120
        ) as r:
            if r.status_code != 200:
                yield {"type": "error", "error": f"HTTP {r.status_code}: {r.text.strip()[:200]}"}
                return
            current_event = None
            for raw_line in r.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                line = raw_line
                if line.startswith("event:"):
                    current_event = line[len("event:"):].strip()
                elif line.startswith("data:"):
                    payload = line[len("data:"):].strip()
                    if not payload:
                        continue
                    try:
                        data = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    # 归一化：不同事件字段名不同，统一补一个 type
                    ev = dict(data)
                    if "type" not in ev:
                        ev["type"] = current_event or "message"
                    yield ev
    except requests.exceptions.ConnectionError:
        yield {"type": "error", "error": "连接后端失败（SSE 流中断）"}


def create_conversation() -> Optional[int]:
    """新建会话（前端本地生成 id；后端按 conv_id 路由，需后端有该会话）。

    说明：当前后端 send_message 按 conv_id 查 Conversation 表，若不存在返回 404。
    这里调用后端创建；若无该端点则使用本地占位 id（首次发送时后端会自动补标题，
    但会话记录需已存在）。返回会话 id 或 None。
    """
    base = get_api_base()
    try:
        r = requests.post(
            f"{base}/api/conversations",
            json={"title": "新对话"},
            headers=_headers(),
            timeout=15,
        )
        if r.status_code in (200, 201):
            return r.json().get("id")
        # 若后端没有 create-conversation 端点，退化为固定 id=1（首个会话）
        st.session_state["_conv_fallback"] = True
        return 1
    except requests.exceptions.ConnectionError:
        st.error(f"无法连接后端 {base}")
        return None


# ============================================================
# 图谱可视化（Plotly 网络图）
# ============================================================

# 实体标签配色（按 label 类型着色）
_LABEL_COLORS = {
    "crop": "#2e7d32",
    "disease": "#c62828",
    "pest": "#ef6c00",
    "symptom": "#f9a825",
    "pesticide": "#1565c0",
    "fertilizer": "#6a1b9a",
    "irrigation": "#00838f",
    "standard": "#4527a0",
    "policy": "#4527a0",
    "weather": "#546e7a",
    "soil": "#795548",
    "practice": "#00695c",
}


def subgraph_to_plotly(subgraph: Dict[str, Any]) -> Optional[go.Figure]:
    """把 /api/kg/subgraph 或 /query 的 {nodes, relationships} 转成 Plotly 网络图。

    节点：圆形，按 label 着色，大小随度数。
    边：带方向箭头，label 为关系类型。
    """
    nodes = subgraph.get("nodes", []) or []
    rels = subgraph.get("relationships", []) or []
    if not nodes and not rels:
        return None

    # 节点 id → index，度数
    index_of: Dict[str, int] = {}
    names: List[str] = []
    labels: List[str] = []
    node_ids: List[str] = []   # 与 names/labels 对齐的实体 id
    deg: Dict[str, int] = {}
    for n in nodes:
        nid = str(n.get("id"))
        if nid not in index_of:
            index_of[nid] = len(names)
            names.append(n.get("name") or nid)
            labels.append(n.get("label") or "entity")
            node_ids.append(nid)
        deg[nid] = deg.get(nid, 0) + 1

    x, y = [], []
    # 圆形排布（按节点顺序，避免力导向计算开销）
    import math
    n = len(names)
    for i in range(n):
        ang = 2 * math.pi * i / max(n, 1)
        x.append(math.cos(ang))
        y.append(math.sin(ang))

    node_colors = [_LABEL_COLORS.get(str(l).lower(), "#607d8b") for l in labels]
    node_size = [float(28 + 8 * min(deg.get(node_ids[i], 0), 6)) for i in range(n)]

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=y, mode="markers",
        marker=dict(size=node_size, color=node_colors, line=dict(width=1, color="#fff")),
        text=[f"{names[i]}<br>({LABEL_CN.get(str(labels[i]).lower(), labels[i])})" for i in range(n)],
        hoverinfo="text",
        showlegend=False,
        name="实体",
    ))

    # 边
    edge_x, edge_y, edge_text = [], [], []
    for r in rels:
        sid = str(r.get("source_id"))
        tid = str(r.get("target_id"))
        if sid in index_of and tid in index_of:
            si, ti = index_of[sid], index_of[tid]
            edge_x += [x[si], x[ti], None]
            edge_y += [y[si], y[ti], None]
            edge_text.append(f"{r.get('type','')}<br>{r.get('source','') or ''} → {r.get('target','') or ''}")
    if edge_x:
        fig.add_trace(go.Scatter(
            x=edge_x, y=edge_y, mode="lines",
            line=dict(width=1.2, color="rgba(144,164,174,0.7)"),
            hoverinfo="text", text=edge_text,
            showlegend=False,
        ))

    fig.update_layout(
        title=dict(text=f"知识图谱子图（{n} 节点 / {len(rels)} 关系）", font=dict(size=18)),
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False, visible=False),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, visible=False),
        plot_bgcolor="#f7f9fc",
        paper_bgcolor="#f7f9fc",
        height=620,
        font=dict(family="Microsoft YaHei, sans-serif"),
    )
    return fig


def render_subgraph(subgraph: Dict[str, Any]) -> None:
    fig = subgraph_to_plotly(subgraph)
    if fig is None:
        st.info("该问题未命中知识图谱实体（子图为空）。可尝试加上作物名，如「番茄 晚疫病」。")
        return
    st.plotly_chart(fig, use_container_width=True)


# 实体 label → 中文字典（图例）
LABEL_CN = {
    "crop": "作物", "disease": "病害", "pest": "虫害", "symptom": "症状",
    "pesticide": "农药", "fertilizer": "肥料", "irrigation": "灌溉",
    "standard": "标准", "policy": "政策", "weather": "气象",
    "soil": "土壤", "practice": "栽培",
}


def _new_conversation_id() -> int:
    return create_conversation()
