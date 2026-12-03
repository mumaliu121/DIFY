# -*- coding: utf-8 -*-
"""
页面 1：智能问答 — 混合检索 + GraphRAG + 引用校验，SSE 流式

交互：
  - 会话列表（左侧列）+ 新建会话
  - 输入框提问 → 流式渲染回答
  - 回答完成后展示：引用文档、图谱子图（可选展开）、引用校验结果
"""

import json
from typing import Optional

import streamlit as st

import agrirag


def _ensure_conv() -> Optional[int]:
    """确保有当前会话 id，没有就新建一个"""
    conv_id = st.session_state.get("current_conv_id")
    if conv_id:
        return conv_id
    conv_id = agrirag.create_conversation()
    if conv_id:
        st.session_state["current_conv_id"] = conv_id
        st.session_state.setdefault("chat_history", [])
    return conv_id


def _conv_list() -> list:
    data = agrirag.api_get("/api/conversations", {"page_size": 50})
    return data.get("items", []) if isinstance(data, dict) else []


def _conversation_sidebar():
    st.session_state.setdefault("current_conv_id", None)

    st.subheader("会话")
    convs = _conv_list()
    options = [f"{c.get('id')} · {c.get('title','（未命名）')}" for c in convs]
    id_by_opt = {f"{c.get('id')} · {c.get('title','（未命名）')}": c["id"] for c in convs}

    if options:
        sel = st.selectbox("选择会话", options, index=0, key="conv_select")
        conv_id = id_by_opt.get(sel)
        # 选中会话与当前不同 → 载入该会话历史
        if conv_id and st.session_state.get("current_conv_id") != conv_id:
            st.session_state["current_conv_id"] = conv_id
            _load_history(conv_id)
    else:
        st.caption("还没有会话，点「新建会话」开始。")

    if st.button("＋ 新建会话"):
        agrirag.create_conversation()
        st.session_state["current_conv_id"] = None
        st.session_state["chat_history"] = []
        st.rerun()


def _load_history(conv_id: int):
    detail = agrirag.api_get(f"/api/conversations/{conv_id}")
    msgs = []
    if isinstance(detail, dict):
        for m in detail.get("messages", []):
            role = m.get("role")
            text = m.get("content", "")
            if role in ("user", "assistant"):
                msgs.append({
                    "role": "user" if role == "user" else "assistant",
                    "content": text,
                    "sources": json.loads(m.get("sources")) if m.get("sources") else None,
                })
    st.session_state["chat_history"] = msgs


def _render_history():
    for m in st.session_state.get("chat_history", []):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m.get("sources"):
                _render_sources(m["sources"])


def _render_sources(sources: list):
    with st.expander(f"📄 引用文档（{len(sources)}）", expanded=False):
        for i, s in enumerate(sources, 1):
            fn = s.get("filename", "未知")
            crop = s.get("crop")
            score = s.get("similarity_score")
            head = f"[{i}] {fn}"
            if crop:
                head += f"（{crop}）"
            if score is not None:
                head += f"  相似度 {score}"
            st.markdown(head)
            st.caption((s.get("chunk_text") or "").strip()[:300])


def _render_citation(citation: dict):
    """渲染引用校验结果（阶段 4）：{ok, unverified:[{kind,value}], kg_refs:[...]}"""
    if not citation:
        return
    ok = citation.get("ok")
    unverified = citation.get("unverified") or []
    kg_refs = citation.get("kg_refs") or []

    title = "✅ 引用校验（剂量 / PHI 溯源）" if ok else "⚠️ 引用校验（存在未溯源项）"
    with st.expander(title, expanded=not ok):
        if ok:
            st.caption("答案中的剂量 / 安全间隔期均可在参考文档或图谱中找到出处。")
        for u in unverified[:20]:
            st.markdown(f"⚠️ `{u.get('kind')}` = `{u.get('value')}` — 未在文档或图谱中找到出处，请人工复核")
        if kg_refs:
            st.caption("图谱侧可溯源值：" + "、".join(str(x) for x in kg_refs[:20]))


def _render_meta(meta: dict):
    """风险等级 / 建议追问（来自 LLM 结构化输出）"""
    if not meta:
        return
    risk = meta.get("risk_level")
    follow = meta.get("follow_up") or []
    cols = st.columns([1, 3])
    if risk:
        label = {"high": "🔴 高风险", "medium": "🟠 中风险", "low": "🟢 低风险"}.get(risk, risk)
        cols[0].caption(f"风险等级：{label}")
    if follow:
        with cols[1]:
            st.caption("建议追问：" + "；".join(str(x) for x in follow[:3]))
    if meta.get("parsed") is False and meta.get("answer_format") == "json":
        st.caption("（模型未按 JSON 输出，已按原文展示）")


def _ask(question: str, crop: Optional[str]):
    """发问并流式渲染回答"""
    conv_id = _ensure_conv()
    if not conv_id:
        st.error("未登录或无法创建会话，请先在侧栏登录。")
        return

    # 记录 user 消息
    st.session_state.setdefault("chat_history", [])
    st.session_state["chat_history"].append({"role": "user", "content": question, "sources": None})

    with st.chat_message("assistant"):
        placeholder = st.empty()
        buf = ""
        sources = []
        citation = None
        meta = None
        subgraph = {}

        for ev in agrirag.stream_question(question, conv_id):
            t = ev.get("type")
            if t == "token":
                buf += ev.get("content", "") or ev.get("token", "")
                placeholder.markdown(buf or "...")
            elif t == "sources":
                sources = ev.get("sources", [])
            elif t == "kg_subgraph":
                subgraph = ev.get("subgraph") or {}
            elif t == "citation":
                citation = ev.get("citation")
            elif t == "answer_meta":
                meta = ev.get("meta")
            elif t == "done":
                pass
            elif t == "error":
                st.error(ev.get("error", "问答流出错"))
                # 出错前已拿到的检索结果仍然展示（便于判断是检索问题还是 LLM 问题）
                if sources:
                    _render_sources(sources)
                st.session_state["chat_history"].append(
                    {"role": "assistant", "content": buf, "sources": sources}
                )
                return

        placeholder.markdown(buf or "（无内容）")
        _render_meta(meta)
        if sources:
            _render_sources(sources)
        if subgraph:
            with st.expander(f"🕸 图谱子图（{len(subgraph.get('nodes', []))} 节点）", expanded=False):
                agrirag.render_subgraph(subgraph)
        if citation:
            _render_citation(citation)

    st.session_state["chat_history"].append(
        {"role": "assistant", "content": buf, "sources": sources}
    )


def render():
    _conversation_sidebar()

    # 历史渲染
    _render_history()

    # 输入区
    st.write("---")
    with st.form("qa_form", clear_on_submit=True):
        c1, c2, c3 = st.columns([4, 1.2, 1])
        with c1:
            q = st.text_input(
                "问题",
                placeholder="例如：番茄晚疫病用什么药？安全间隔期多久？",
                key="qa_input",
            )
        with c2:
            crop = st.selectbox(
                "作物（可选）",
                ["不限", "番茄", "大葱", "萝卜"],
                index=0,
            )
        with c3:
            submit = st.form_submit_button("提问", type="primary")

        if submit and q.strip():
            _ask(q.strip(), None if crop == "不限" else crop)
