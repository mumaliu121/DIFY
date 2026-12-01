# AgriGraph Copilot — Streamlit 前端（阶段 6）

设施番茄农业知识图谱 + RAG 智能问答的 Web 前端。后端为 FastAPI，前端通过 HTTP + SSE 调用。

## 前置

1. 启动后端（另开终端）：
   ```bash
   cd backend
   uvicorn app.main:app --reload --port 8000
   ```
2. 知识图谱需要 Neo4j：`docker compose up -d neo4j`

## 安装

```bash
pip install -r requirements.txt
```

## 运行

```bash
streamlit run app.py
# 指定后端地址（非默认 127.0.0.1:8000 时）：
AGRIGRAPH_API=http://127.0.0.1:8000 streamlit run app.py
```

打开 http://localhost:8501 ，左侧侧栏：
- 填 API 地址 → 点「测试连接」
- 登录（默认 admin / 123456）
- 选择页面

## 页面

| 页面 | 功能 |
|------|------|
| 🌱 智能问答 | 会话 + 提问，SSE 流式渲染；展示引用文档、图谱子图、引用校验 |
| 🕸 知识图谱 | 实体搜索 / 子图 Plotly 可视化 / 问题驱动子图 / 统计 |
| 📚 知识库 | 文档上传·列表·删除·重建索引·语义搜索（需 admin） |

## 结构

```
app.py                 # 入口 + 侧栏导航
agrirag.py             # 共享：API 客户端 / SSE / Plotly 网络图
pages/qa.py            # 智能问答
pages/graph.py         # 知识图谱
pages/kb.py            # 知识库管理
```

## 说明

- 文档向量化需有效 DashScope embedding key，否则摄入/检索会 401。
- 图谱子图来自 Neo4j，实体 id 形如 `crop_番茄`、`disease_晚疫病`。
