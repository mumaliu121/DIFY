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
| 前端 | Streamlit | 替代 React |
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

- [ ] 阶段 2：知识图谱建设
- [ ] 阶段 3：RAG 增强
- [ ] 阶段 4：GraphRAG 融合 + 引用校验
- [ ] 阶段 5：多模型网关 + Prompt 体系
- [ ] 阶段 6：Streamlit 前端 + 图谱可视化
- [ ] 阶段 7：压测、成本、部署文档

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

- 项目 venv 已损坏（指向不存在的 D:\dev\sdk\Python\Python310），系统 Python 3.8（无项目依赖）
- 可用解释器：`D:\BaiduNetdiskDownload\软件\deepseek\resources\runtime\primary-runtime\dependencies\python\python.exe`（3.12.14，跑生成脚本用）
- git 路径：`D:\BaiduNetdiskDownload\软件\git\Git\cmd\git.exe`
- DVC 路径：`D:\miniconda\Scripts\dvc.exe`
- 运行单测需先重建 venv 或安装项目依赖到可用解释器

## 关键文件路径

```
backend/app/config.py          # 全局配置（含 Neo4j、多模型路由）
backend/app/rag/chain.py       # RAG 链（SYSTEM_PROMPT 已重写）
backend/app/rag/retriever.py  # 向量检索（crop/growth_stage 过滤）
backend/app/rag/vector_store.py # ChromaDB 单例（agri_kb 集合）
backend/app/models/knowledge_document.py # 文档 ORM（crop 字段）
docker-compose.yml            # Neo4j 容器 + 网络
data/agri/                    # 示例文档
```

## Docker 集合

- 项目名：`agrigraph`
- 网络：`agrigraph-net`
- 当前服务：`neo4j`
- 后续启用：`api`、`streamlit`

## 注意事项

1. 现有 `.env` 中 DASHSCOPE_API_KEY 保留（Qwen 默认 provider）
2. DeepSeek/智谱 API Key 阶段 5 再填入
3. Neo4j 默认密码 `your_password`，生产环境需修改
4. ChromaDB 集合从 `ecommerce_kb` 改为 `agri_kb`，旧数据不兼容
5. Streamlit 前端目录 `frontend_streamlit/` 尚未实现（阶段 6）
