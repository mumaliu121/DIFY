# -*- coding: utf-8 -*-
"""
AgriGraph Copilot — Streamlit 前端入口（阶段 6）

运行：
  cd frontend_streamlit
  streamlit run app.py
  # 或带后端地址：
  AGRIGRAPH_API=http://127.0.0.1:8000 streamlit run app.py

页面：
  🌱 智能问答  混合检索 + GraphRAG + 引用校验，SSE 流式
  🕸 知识图谱  实体搜索 / 子图可视化 / 图谱统计
  📚 知识库    文档管理（上传 / 列表 / 删除 / 重建索引，需 admin）
"""

import streamlit as st

st.set_page_config(
    page_title="AgriGraph Copilot",
    page_icon="🍅",
    layout="wide",
    initial_sidebar_state="expanded",
)

import agrirag

PAGES = {
    "🌱 智能问答": "qa",
    "🕸 知识图谱": "graph",
    "📚 知识库": "kb",
}


def _sidebar():
    st.sidebar.title("🍅 AgriGraph Copilot")
    st.sidebar.caption("设施番茄农业知识图谱 + RAG 智能问答")

    # 后端地址
    st.sidebar.subheader("后端服务")
    api = st.sidebar.text_input(
        "API 地址",
        value=agrirag.get_api_base(),
        on_change=agrirag.set_api_base,
    )
    if st.sidebar.button("测试连接"):
        health = agrirag.api_get("/api/health")
        if health:
            st.sidebar.success(
                f"已连接 · {health.get('app')} v{health.get('version')}\n"
                f"DashScope: {health.get('dashscope')}"
            )
        else:
            st.sidebar.error("连接失败")

    # 登录
    st.sidebar.subheader("账号")
    if agrirag.authed():
        st.sidebar.success(f"已登录：{st.session_state.get('authed_user')}")
        if st.sidebar.button("退出登录"):
            agrirag.api_logout()
            st.sidebar.rerun()
    else:
        u = st.sidebar.text_input("用户名", value="admin")
        p = st.sidebar.text_input("密码", value="123456", type="password")
        if st.sidebar.button("登录"):
            if agrirag.api_login(u, p):
                st.rerun()

    st.sidebar.divider()
    page = st.sidebar.radio("导航", list(PAGES.keys()))
    return PAGES[page]


def main():
    page = _sidebar()
    st.header(page)
    if page == "qa":
        from pages import qa
        qa.render()
    elif page == "graph":
        from pages import graph
        graph.render()
    elif page == "kb":
        from pages import kb
        kb.render()


if __name__ == "__main__":
    main()
