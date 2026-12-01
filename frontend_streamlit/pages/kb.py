# -*- coding: utf-8 -*-
"""
页面 3：知识库管理 — 文档列表 / 上传 / 删除 / 重建索引（需 admin）

说明：文档向量化需要有效的 DashScope embedding key；若 401 会在此显示失败原因。
"""

import json

import streamlit as st

import agrirag


def _require_admin():
    if not agrirag.authed():
        st.info("🔐 请登录后再管理知识库。")
        return False
    me = agrirag.api_get("/api/auth/me")
    if me and me.get("role") != "admin":
        st.warning("知识库管理需要 admin 权限，当前账号权限不足。")
        return False
    return True


def _upload_block():
    if not _require_admin():
        return
    st.subheader("上传文档")
    c1, c2, c3 = st.columns(3)
    f = c1.file_uploader(
        "选择文件（txt/md/pdf/docx/csv/xlsx）",
        type=["txt", "md", "pdf", "docx", "csv", "xlsx"],
    )
    crop = c2.selectbox("作物", ["番茄", "不限"])
    gstage = c3.selectbox("生长阶段（可选）", ["不限", "苗期", "开花期", "结果期", "成熟期"])

    if st.button("上传并摄入") and f is not None:
        base = agrirag.get_api_base()
        try:
            import requests
            r = requests.post(
                f"{base}/api/kb/documents/upload",
                headers=agrirag._headers(),
                files={"file": (f.name, f)},
                data={"crop": crop, "growth_stage": None if gstage == "不限" else gstage},
                timeout=60,
            )
            if r.status_code == 201:
                st.success(f"已提交摄入：{f.name}（后台向量化）")
                st.rerun()
            else:
                st.error(f"上传失败 ({r.status_code})：{r.text.strip()[:300]}")
        except Exception as e:
            st.error(f"上传异常：{e}")


def _list_block():
    if not _require_admin():
        return
    st.subheader("文档列表")
    data = agrirag.api_get("/api/kb/documents", {"page_size": 50})
    if not data:
        st.info("暂无文档（或请求失败）。")
        return
    items = data.get("items", [])
    if not items:
        st.info("知识库为空，请先上传文档。")
        return

    # 简单表格
    rows = []
    for d in items:
        rows.append({
            "ID": d.get("id"),
            "文件名": d.get("filename"),
            "作物": d.get("crop") or "—",
            "块数": d.get("chunk_count"),
            "状态": d.get("status"),
            "上传于": (d.get("created_at") or "")[:10],
        })
    st.dataframe(rows, use_container_width=True, hide_index=True)

    # 删除
    ids = [str(d.get("id")) for d in items]
    ids_by_key = {str(d.get("id")): f"{d.get('id')} · {d.get('filename')} ({d.get('status')})"
                  for d in items}
    sel = st.multiselect("选择要删除的文档", ids, format_func=lambda k: ids_by_key.get(k, k))
    if sel and st.button("删除所选"):
        base = agrirag.get_api_base()
        import requests
        for cid in sel:
            r = requests.delete(
                f"{base}/api/kb/documents/{cid}",
                headers=agrirag._headers(),
                timeout=30,
            )
            mark = "✅" if r.status_code == 200 else "❌"
            st.markdown(f"{mark} 删除 {cid}: {r.text.strip()[:120]}")
        st.rerun()


def _reindex_block():
    if not _require_admin():
        return
    st.subheader("重建索引")
    st.caption("重建全量向量索引并刷新 BM25 关键词索引（混合检索）。耗时与文档量成正比。")
    if st.button("执行重建", key="reindexbtn"):
        base = agrirag.get_api_base()
        import requests
        with st.spinner("正在重建索引…"):
            r = requests.post(
                f"{base}/api/kb/reindex",
                headers=agrirag._headers(),
                timeout=300,
            )
        if r.status_code == 200:
            st.success(r.json().get("message", "完成"))
        else:
            st.error(f"重建失败 ({r.status_code})：{r.text.strip()[:300]}")


def _search_block():
    if not _require_admin():
        return
    st.subheader("语义搜索（调试）")
    q = st.text_input("搜索词", placeholder="例如：叶霉病 防治")
    topk = st.slider("top_k", 1, 10, 5, key="srtopk")
    if st.button("搜索", key="searchbtn") and q.strip():
        res = agrirag.api_get("/api/kb/search", {"q": q, "top_k": topk})
        if res and res.get("results"):
            for i, item in enumerate(res["results"], 1):
                with st.expander(f"[{i}] {item.get('filename')}  ·  {item.get('chunk_text','')[:40]}"):
                    st.markdown(item.get("chunk_text", ""))
                    st.caption(f"metadata: {json.dumps(item.get('metadata', {}), ensure_ascii=False)}")
        else:
            st.info("无结果（可能 embedding 未配置，或向量库为空）。")


def render():
    st.caption("知识库管理（文档需 DashScope embedding 向量化；401 时请检查 API key）")
    _upload_block()
    st.divider()
    _list_block()
    st.divider()
    _reindex_block()
    st.divider()
    _search_block()
