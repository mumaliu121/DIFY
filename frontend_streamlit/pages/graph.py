# -*- coding: utf-8 -*-
"""
页面 2：知识图谱 — 实体搜索 / 子图可视化 / 问题驱动子图 / 统计

交互：
  - 实体搜索 → 勾选实体 → 取子图 → Plotly 网络图
  - 问题驱动：输入自然语言问题 → /api/kg/query → 子图 + LLM 上下文
  - 图谱统计（需 admin）
"""

import json

import streamlit as st

import agrirag


def _require_auth():
    if not agrirag.authed():
        st.info("🔐 请在左侧侧栏登录后再使用图谱查询。")
        return False
    return True


def _entity_search_block():
    st.subheader("1. 实体搜索 + 子图")
    c1, c2 = st.columns([3, 1])
    q = c1.text_input("实体名称 / 关键词", placeholder="例如：晚疫病 或 番茄")
    # 本体里实体类型是首字母大写（schema.ENTITY_LABELS），与图谱一致
    labels = [
        "Crop", "Disease", "Pest", "Symptom", "Pesticide", "Fertilizer",
        "Practice", "Standard", "Soil", "Weather", "Variety", "GrowthStage",
        "Pathogen", "Nutrient", "Region", "Season", "ActiveIngredient",
        "MonitoringDevice", "PhysiologicalDisorder",
    ]
    label = c2.selectbox(
        "限定类型（可选）",
        ["不限"] + labels,
        index=0,
        format_func=lambda x: x if x == "不限" else agrirag.LABEL_CN.get(x.lower(), x),
    )
    limit = st.slider("返回数量", 1, 30, 10)

    if st.button("搜索实体"):
        if not _require_auth():
            return
        label_arg = None if label == "不限" else label
        rows = agrirag.api_get("/api/kg/entities", {"q": q, "label": label_arg, "limit": limit})
        if not rows:
            st.info("未找到相关实体。")
            return

        # 显示候选，让用户勾选
        st.markdown("### 命中实体（勾选后取子图）")
        opts = {str(r.get("id")): f"{r.get('name')}  ({agrirag.LABEL_CN.get(str(r.get('label')).lower(), r.get('label'))})" for r in rows}
        checked = st.multiselect("选择实体", list(opts.keys()), format_func=lambda k: opts[k],
                                default=list(opts.keys())[:5])

        sub = None
        if checked and st.button("取子图可视化", key="subbtn"):
            ids = ",".join(checked)
            hops = st.slider("跳数", 1, 3, 2, key="hops")
            sub = agrirag.api_get("/api/kg/subgraph", {"ids": ids, "hops": hops})
            if sub:
                agrirag.render_subgraph(sub)
                with st.expander("查看原始 JSON"):
                    st.json(sub)

        # 保存勾选结果供下方展开（此前 checked 为空时会 NameError）
        st.session_state["_last_subgraph"] = sub


def _query_driven_block():
    st.subheader("2. 问题驱动子图（GraphRAG 入口）")
    st.caption("输入自然语言问题：实体链接 → 意图识别 → 1-N 跳子图 → LLM 上下文")
    c1, c2 = st.columns([4, 1])
    q = c1.text_input("问题 / 关键词", placeholder="例如：番茄 晚疫病 用什么药 安全间隔期多久")
    crop = c2.selectbox("作物（兜底种子，可选）", ["不限", "番茄", "大葱", "萝卜"], index=0)
    col_a, col_b = st.columns(2)
    intent = col_a.selectbox(
        "意图过滤（可选）",
        ["自动", "disease_pest", "water_fertilizer", "standard_policy"],
        index=0,
    )
    hops = col_b.slider("跳数", 1, 3, 2, key="qhops")

    if st.button("检索子图", key="qbtn"):
        if not _require_auth():
            return
        params = {"q": q, "hops": hops}
        if crop != "不限":
            params["crop"] = crop
        if intent != "自动":
            params["intent"] = intent
        res = agrirag.api_get("/api/kg/query", params)
        if res:
            agrirag.render_subgraph(res)
            ctx = res.get("context")
            if ctx:
                with st.expander("📝 子图 → LLM 上下文", expanded=False):
                    st.code(ctx, language="text")
        else:
            st.info("未取到子图（可能该问题没有命中图谱实体，或 Neo4j 不可用）。")


def _stats_block():
    st.subheader("3. 图谱统计（需 admin）")
    if not _require_auth():
        return
    if st.button("加载统计", key="statsbtn"):
        health = agrirag.api_get("/api/kg/health")
        if health and not health.get("neo4j_available"):
            st.warning("Neo4j 不可用。请执行：docker compose up -d neo4j")
            return
        stats = agrirag.api_get("/api/kg/stats")
        if stats:
            c1, c2 = st.columns(2)
            c1.metric("实体数", stats.get("entity_count", 0))
            c2.metric("三元组数", stats.get("triple_count", 0))
        # health 信息
        with st.expander("图谱可用性"):
            st.json(health or {})


def render():
    st.caption("知识图谱查询与可视化（数据来自 Neo4j，统一 :Entity 节点 + :REL 关系）")
    _entity_search_block()
    st.divider()
    _query_driven_block()
    st.divider()
    _stats_block()
