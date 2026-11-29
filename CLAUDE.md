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

- [ ] 阶段 1：示例数据体系
- [ ] 阶段 2：知识图谱建设
- [ ] 阶段 3：RAG 增强
- [ ] 阶段 4：GraphRAG 融合 + 引用校验
- [ ] 阶段 5：多模型网关 + Prompt 体系
- [ ] 阶段 6：Streamlit 前端 + 图谱可视化
- [ ] 阶段 7：压测、成本、部署文档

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
