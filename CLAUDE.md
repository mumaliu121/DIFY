# CLAUDE.md — AgriGraph Copilot 项目指南

## 项目概述

将原「电商 RAG 知识库问答系统」改造为「设施番茄农业知识图谱 + RAG 智能问答系统」。

- 项目名：AgriGraph Copilot
- 版本：2.0.0
- 冷启动作物：设施番茄
- 场景：病虫害诊断、水肥决策、农技标准问答

## 技术选型

| 组件 | 选择 | 备注 |
|------|------|------|
| 后端 | FastAPI + LangChain | 保留原有架构 |
| 向量库 | ChromaDB | 保留原有，集合名 agri_kb |
| 图数据库 | Neo4j 7 Community | Docker 部署 |
| 检索 | ChromaDB + BM25 + BGE Reranker | 混合检索 |
| 前端 | 原生 Web（`frontend_web/`，FastAPI 托管）+ Streamlit | 两套并存 |
| 模型 | DeepSeek / 智谱 GLM / Qwen | OpenAI 兼容接口 |
| 本地推理 | 无 | 仅外部 API |

## 阶段完成状态

- [x] **阶段 0：场景迁移骨架**（2026-11-29）
  - config.py 增加 Neo4j、多模型、Reranker 配置
  - docker-compose.yml 创建，所有容器归属 agrigraph-net 网络
  - SYSTEM_PROMPT 重写为农业场景
  - 新增目录：kg/、llm/、prompts/、eval/
  - KnowledgeDocument 模型增加 crop、growth_stage 字段
  - requirements.txt 增加 neo4j、rank-bm25、openai、streamlit
  - data/agri/ 放入 3 个占位文档
  - .env / .env.example 更新

- [x] **阶段 1：示例数据体系**（2026-11-29）
  - `scripts/generate_agri_data.py`：确定性生成（纯标准库，seed=20261129）
  - `data/agri/docs/`：57 篇文档（22 病虫害手册 + 6 水肥 + 10 标准 + 16 气象 + 土壤/轮作）
  - `data/agri/kg_seed.json`：1258 实体 / 5368 三元组（含 source_doc_id/confidence/version）
  - `data/agri/eval/golden_set.jsonl`：300 条黄金评测集
  - `data/agri/synonyms.json`：67 组口语→术语同义词
  - `scripts/load_sample_data.py`：加载器（ChromaDB 索引 + Neo4j 入库 + 评测集校验）
  - 修复阶段 0 遗留：kb_service/rag_service/api/schemas 全链路 product_category → crop 统一
  - **数据管理改用 DVC**（v3.67.1，位于 D:\miniconda\Scripts\dvc.exe）

- [x] **阶段 2：知识图谱建设**（代码主体 2026-11-29 已实现，2026-11-30 收尾）
  - `kg/schema.py`：本体（19 实体类型 + 24 关系 + Neo4j 约束/索引 + `is_valid_triple_shape` 三元组形状校验 + 高风险字段白名单）
  - `kg/store.py`：Neo4j Driver 单例、幂等约束初始化、MERGE 批量读写（统一 `:Entity` 标签 + `:REL` 关系）、1-N 跳子图、统计
  - `kg/entity_link.py`：两级实体链接（token 名称匹配 + Symptom 扫描 + crop 兜底种子）
  - `kg/extractor.py`：LLM 三元组抽取（候选）+ 规则校验（本体形状/置信度阈值/剂量·PHI 白名单）
  - `kg/subgraph.py`：意图过滤子图检索（disease_pest/water_fertilizer/standard_policy）+ 子图→LLM 上下文格式化 + 优雅降级
  - `api/kg.py`：/api/kg/health | entities | subgraph | query | stats
  - `schemas/answer.py`：KG 端点 schema + 答案/引用 schema
  - ✅ 收尾修复（2026-11-30）：`scripts/load_sample_data.py` 的 Neo4j 入库改为调用 `kg/store.seed_graph`（原先裸 Cypher 无 `:Entity` 标签、无约束，与 store 查询不一致）

- [x] **阶段 3：RAG 增强**（2026-11-30 完成）
  - `rag/hybrid.py`：混合检索 —— 向量路 + BM25 路（rank-bm25，中文 bigram）→ RRF 融合（`RRF_K`）→ 可选 Reranker（BGE，API/本地双通道，未配置自动降级为 RRF）
  - 查询改写：`expand_query_with_synonyms` 用 `data/agri/synonyms.json` 口语→术语扩展
  - `rag/chain.py` 检索入口改为 `_retrieve_docs`（混合优先，失败降级纯向量）
  - BM25 语料从 ChromaDB 全量构建、进程内缓存；`api/kb.py /reindex` 后自动 `rebuild_bm25`
  - `vector_store.py` 在 chromadb C 扩展不可用环境做了惰性导入隔离（顶层 import 不再连坐整个 app）

- [x] **阶段 4：GraphRAG 融合 + 引用校验**（2026-11-30 完成）
  - `kg/intent.py`：关键词意图识别（disease_pest / water_fertilizer / standard_policy），驱动子图关系过滤
  - `rag/chain.py` `_get_kg_context`：意图 → 子图 → LLM 上下文，图谱不可用时优雅降级
  - `rag/citation.py`：高风险字段（剂量/PHI）溯源校验 —— 答案中的 PHI/剂量必须能在图谱或参考文档中找到，否则标记 `unverified`
  - 流式端点新增 `citation` SSE 事件；`generate_rag_response` 返回 `citation` 字段
  - 收尾修复：`kg/store.py` 补 `_row_to_rel`（原缺失导致 `get_subgraph` 运行期 `NameError`）；`entity_link.extract_keywords_from_query` 改为 2/3/4-gram 滑窗（原正则把整句无标点中文当一个 token）

- [x] **阶段 5：多模型网关 + Prompt 体系**（2026-11-30 完成）
  - `llm/__init__.py`：provider 路由（qwen/deepseek/zhipu，均 OpenAI 兼容）+ 按用途路由（intent/extract/answer/long_doc）+ API key 注入（环境变量 > LLM_PROVIDERS 内联 > .env 兜底）
  - `chain.get_llm / get_llm_by_provider / get_default_llm` 全部委托网关，消除原 `NotImplementedError`
  - `api/system.py` 新增 `GET /api/system/providers`（网关配置可见性）
  - Prompt 体系：`prompts/__init__.py` 暂为占位（阶段 5 的 few-shot 版本化管理留待扩展）；当前农业 SYSTEM_PROMPT 在 `rag/chain.py`
  - 遗留：DeepSeek/智谱 API key 尚未填入 `.env`（按 CLAUDE.md 约定阶段 5 再填）

- [x] **阶段 6：Streamlit 前端 + 图谱可视化**（2026-12-01 完成）
  - `frontend_streamlit/app.py`：入口 + 侧栏导航（后端地址/测试连接/登录 admin/123456）
  - `frontend_streamlit/agrirag.py`：共享模块 —— HTTP 客户端、SSE 流式问答、Plotly 网络图（节点按 label 着色 / 边带关系 label / 按度数缩放）
  - `frontend_streamlit/pages/qa.py`：智能问答（会话列表 + 新建/载入历史、SSE 流式渲染、引用文档/子图/引用校验展示）
  - `frontend_streamlit/pages/graph.py`：实体搜索→勾选→子图可视化；问题驱动子图（GraphRAG 入口）；图谱统计
  - `frontend_streamlit/pages/kb.py`：知识库管理（上传/列表/删除/重建索引/语义搜索，需 admin）
  - `frontend_streamlit/requirements.txt` + `README.md`；启动：`streamlit run app.py`（默认 API 127.0.0.1:8000，可用 AGRIGRAPH_API 覆盖）
  - 运行验证：本地 8501 端口可起，模块 import + Plotly figure 构建全通过

- [ ] 阶段 7：压测、成本、部署文档（app/eval/ 空占位，无评测 runner；golden_set 已在 data/agri/eval/）

## 进度盘点备忘（2026-11-30）

- 阶段 2–5 代码全部落地，`backend/tests/` 74 项单测全绿（含阶段 3/4/5 新增 15 项）；`app.main` 可整体导入（28 条路由）
- 验证边界：Neo4j / ChromaDB 实际链路未跑通——本机 Docker 未启动、chromadb 的 C 扩展（chroma-hnswlib）编译失败。混合检索/图谱入库只做代码级检查，启动服务前需先解决这两项
- 惰性导入约定：`vector_store`（chromadb）相关 import 已从 `chain.py / kb_service.py / rag_service.py / kb.py` 顶层移到函数内，避免 chromadb 不可用时连坐整个 FastAPI 应用
- 遗留环境项：重建可用 venv（或带 C 工具链 / 预编译 wheel 的 Python）装齐 requirements；`docker compose up -d neo4j` 起图数据库

## LLM 接入备忘（2026-12-01）

- **默认 provider 已切到 Agnes AI**（`.env` 中 `DEFAULT_LLM_PROVIDER=agnes`；网关在 `config.py LLM_PROVIDERS` + `llm/__init__.py` 注册了 `agnes`，`AGNES_API_KEY` 走环境变量）
- 网关接线验证通过：`list_providers()` 显示 agnes `configured: True`，模型 `agnes-3.0-flash`、base `apihub.agnes-ai.com/v1` 解析正确
- **当前阻塞**：agnes 调用返回 `401 Invalid token`（raw HTTP + openai SDK 均复现，/models 也 401）——Agnes 账户余额 $0.00，平台对无余额/未开通请求统一报 "Invalid token"。需确认账户可访问模型后，AGNES_API_KEY 填入 `backend/.env`（gitignored，勿提交）即可
- 真实 key 只存 `backend/.env`；`backend/.env.example` 仅放占位符 `AGNES_API_KEY=sk-xxx`

## 非 LLM 链修复（2026-12-01）

目标：让「Neo4j 图谱 + 知识库 + 混合检索 + SSE 事件」在没有可用 LLM key 的情况下也能跑通。

- **图谱恢复**：项目容器 `agrigraph-neo4j`（bind `./neo4j-data`，密码 `your_password`）此前被 `docker ps` 里的 `neo4j-test`（bind `D:\neo4j\data`，密码 `password`）抢占 7474/7687 而退出。
  - 处理：`docker stop neo4j-test` → `docker start agrigraph-neo4j`
  - 现状：`/api/kg/stats` = 1258 实体 / **5361** 三元组（种子 5368，差 7 条是端点实体缺失被 `MATCH` 跳过）
- **SQLite 迁移**：`knowledge_documents` 仍是电商版结构（只有 `product_category`），缺 `crop/growth_stage/doc_type` → `/api/kb/*` 全 500
  - 新增 `scripts/migrate_db.py`（幂等 ALTER TABLE）；项目无 alembic.ini，`create_all` 不会补列
- **嵌入离线兜底**：`app/rag/embeddings.py` 重写
  - 远端走 OpenAI 兼容 `/embeddings`（不再依赖 `dashscope` SDK）；`EMBEDDING_PROVIDER=auto` 先探测，401 时自动回退**本地字符 n-gram 哈希嵌入**（dim=512，确定性、零依赖）
  - 集合隔离：local 模式写 `agri_kb_local`，remote 写 `agri_kb`（维度不同，避免冲突；切换模式需重灌）
  - 本地向量相关度不可与神经嵌入同尺度比较 → `retriever` 在 local 模式**不做 0.4 绝对阈值过滤**，按距离排序
- **文档重灌**：`scripts/load_sample_data.py --reset-docs --skip-kg` → 57 篇入库，`agri_kb_local` 57 向量；`/api/kb/stats` 200（59 文档 = 57 农业 + 2 条旧电商遗留）
- **混合检索调参**：`RRF_K` 60→20；新增 `RRF_VECTOR_WEIGHT/RRF_BM25_WEIGHT`，local 模式向量路自动降权 0.3；BM25 增加**标题加权**（首行重复 3 次参与分词），修正「短文档只提一句就排前面」
- **接线修复（阶段 4 未落地部分）**
  - `api/chat.py`：转发此前被丢弃的 `kg_subgraph` / `citation` / `answer_meta` 事件
  - `rag/chain.py`：子图 dict 真正传给 `verify_citations`（原传 `None`，只查文档不查图谱）；事件顺序改为 sources→kg_subgraph→token→citation→answer_meta→done（LLM 失败时前端仍能看到检索结果）
  - `rag/chain.py`：`SYSTEM_PROMPT` 的 JSON 示例花括号改为 `{{ }}`（原 `.format()` 会 KeyError，**即使 key 有效也会 500**）；新增 `parse_answer()` 解析 ```json 围栏/前后缀；JSON 模式缓冲解析后只推正文，纯文本模式保持真流式
  - `kg/store.find_entities` label 大小写不敏感；`rag/citation` Pesticide 判断同改；`kg/entity_link.resolve_symptoms_to_targets` 修正 `(t:Disease|Pest)` 旧标签死代码
  - 前端：`agrirag` 配色/中文图例按小写匹配；`pages/qa.py` 适配 `{ok,unverified,kg_refs}` 校验结构与子图/风险展示；`pages/graph.py` 修 `sub` 未定义 `NameError`、类型下拉改本体大写
- **验证**：`backend/tests` 91 项全绿（新增 `test_wiring.py` / `test_stream_events.py` 共 17 项，含假 LLM 驱动的事件顺序与引用校验）；SSE 实测返回 sources(5) + kg_subgraph(120 节点/120 关系) + 可读的 401 提示
- **仍然阻塞**：LLM 生成（agnes / dashscope key 均 401）。key 恢复后把 `EMBEDDING_PROVIDER=remote` 并 `--reset-docs` 重灌即可切回神经嵌入

## Web 前端（2026-12-01，零构建）

`frontend_web/` 是一个不依赖 npm / CDN 的单页应用，由 FastAPI 直接托管：

```
frontend_web/index.html   # 布局：顶栏状态芯片 / 左栏导航 / 三个视图
frontend_web/style.css    # 深色主题
frontend_web/app.js       # 交互逻辑（约 1k 行，原生 JS）
frontend_web/ui_smoke_test.py  # 用 Edge headless + CDP 做的端到端 UI 自测（含截图）
```

- 挂载：`app/main.py` 末尾 `app.mount("/static", StaticFiles(...))` + `GET /` 返回 index.html（放在所有路由之后，不影响 `/api/*`）
- 访问：**http://127.0.0.1:8000/**（Streamlit 仍在 8501，两套前端并存）
- 功能
  - 顶栏状态：API 版本 / 嵌入模式 / Neo4j / LLM provider（30s 轮询）
  - 智能问答：会话列表与切换、SSE 流式渲染、引用文档、引用校验、图谱子图（可跳转图谱页）
  - 知识图谱：实体搜索（复选）→ 子图、问题驱动子图、**手写 Canvas 力导向图**（拖拽平移 / 滚轮缩放 / 点选看属性 / 度数定半径）
  - 知识库：上传、列表、删除、重建索引、混合检索调试
- 自测：`& $PY frontend_web/ui_smoke_test.py`（登录 → 提问 → 切图谱 → 搜索 → 截图，落盘到 `docs/screenshots/`）
  - 实测：0 个 JS 错误；问答 1.0s 拿到 sources(5) + 子图(120 节点)；图谱页 57 节点；知识库 59 行、检索 5 条

## 运行方式（2026-12-01 实测）

```powershell
# 解释器（唯一装齐依赖的）
$PY = 'D:\BaiduNetdiskDownload\软件\deepseek\resources\runtime\primary-runtime\dependencies\python\python.exe'
# 后端
cd backend; & $PY -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# 前端
cd frontend_streamlit; & $PY -m streamlit run app.py --server.port 8501 --server.headless true
# 依赖：fastapi/chromadb 1.5.9/langchain 1.5.2/langchain-openai 0.3.0/neo4j 6.4.1/streamlit 1.67/rank-bm25
```

- Docker CLI 不在 PATH：`C:\Users\lenovo\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe`
- 单测：`cd backend; & $PY -m pytest tests -q`
- Web 前端：**http://127.0.0.1:8000/**（FastAPI 托管 `frontend_web/`）；Streamlit：http://localhost:8501

## DVC 数据管理

- `data/agri`（57 文档 + kg_seed + 评测集 + 同义词）由 DVC 跟踪，元文件：`data/agri.dvc`
- 数据存在本地 `.dvc/cache`（已 gitignore），`.dvc/tmp` 忽略
- 常用命令：
  ```bash
  dvc add data/agri          # 数据更新后重新跟踪
  dvc status                  # 查看数据变更
  dvc pull                    # 拉取数据（需配置 remote，或本地 cache 即可）
  git add data/agri.dvc       # 元文件进 git
  ```
- 新增数据文件后用 `dvc add` 跟踪，不再直接 git add 数据目录

## 本地环境备忘

- 项目 venv 依然不可用（`backend/venv` 指向不存在的 D:\dev\sdk\Python\Python310；`backend/.venv312` 只有 pytest）
- **实际运行环境**：`D:\BaiduNetdiskDownload\软件\deepseek\resources\runtime\primary-runtime\dependencies\python\python.exe`（3.12.14，装齐 fastapi/chromadb 1.5.9/langchain 1.5.2/neo4j 6.4.1/streamlit 1.67/rank-bm25/openai）
- git 路径：`D:\BaiduNetdiskDownload\软件\git\Git\cmd\git.exe`
- DVC 路径：`D:\miniconda\Scripts\dvc.exe`
- Docker CLI 未进 PATH：`C:\Users\lenovo\AppData\Local\Programs\DockerDesktop\resources\bin\docker.exe`

## 关键文件路径

```
backend/app/config.py          # 全局配置（含 Neo4j、多模型路由、嵌入/答案格式）
backend/app/rag/chain.py       # RAG 链（SYSTEM_PROMPT、JSON 解析、SSE 事件顺序）
backend/app/rag/embeddings.py  # 远端 OpenAI 兼容嵌入 + 本地哈希兜底
backend/app/rag/retriever.py   # 向量检索（本地模式不做绝对阈值）
backend/app/rag/hybrid.py      # 混合检索（加权 RRF + BM25 标题加权）
backend/app/rag/vector_store.py # ChromaDB 单例（agri_kb / agri_kb_local）
backend/app/kg/store.py        # Neo4j 存储（label 大小写不敏感查询）
scripts/migrate_db.py          # SQLite 补列迁移（幂等）
scripts/load_sample_data.py    # 数据加载器（--reset-docs 重灌）
docker-compose.yml            # Neo4j 容器 + 网络
data/agri/                    # 示例文档
```

## Docker 集合

- 项目名：`agrigraph`
- 网络：`agrigraph-net`
- 当前服务：`neo4j`
- 后续启用：`api`、`streamlit`

## 注意事项

1. 现有 `.env` 中 DASHSCOPE_API_KEY 保留（qwen provider 兜底）
2. DeepSeek/智谱 API Key 尚未填入（provider 已注册，`configured:false`）
3. Neo4j 默认密码 `your_password`，生产环境需修改；**注意端口被 `neo4j-test` 抢占的问题**（见「非 LLM 链修复」）
4. ChromaDB 集合从 `ecommerce_kb` 改为 `agri_kb`；本地嵌入模式使用 `agri_kb_local`，旧数据不兼容
5. Streamlit 前端已实现（`frontend_streamlit/`，8501 端口），旧 React 前端 `frontend/` 仅作历史保留
6. SQLite 新增字段需跑 `scripts/migrate_db.py`（`create_all` 不会补列，项目无 alembic.ini）

## 工作约定

- **每完成一个阶段，立即更新上方「阶段完成状态」对应条目**（勾选、补文件清单、标注日期与遗留项），保持进度记录与代码一致
