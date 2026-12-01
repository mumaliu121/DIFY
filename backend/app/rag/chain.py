"""
LangChain RAG 链 — 设施番茄农技助手

阶段 0：重写 SYSTEM_PROMPT 为农业场景
阶段 4：增加 GraphRAG 融合
阶段 5：支持多模型选择
"""

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from app.config import settings
from app.llm import get_llm as gateway_get_llm, get_llm_by_provider as gateway_get_llm_by_provider
from typing import AsyncIterator, Optional, Dict, Any, List

# === 阶段 0：农业系统 Prompt 骨架 ===
# 阶段 5 会扩展为版本化管理 + Few-shot
SYSTEM_PROMPT = """你是设施番茄农技助手 AgriGraph Copilot。

## 职责
基于提供的【参考文档】和【知识图谱子图】，准确回答用户关于设施番茄的病虫害防治、水肥管理、栽培标准等问题。

## 严格遵守
1. 只根据提供的【参考文档】和【知识图谱】内容回答，不使用外部知识
2. 如果参考文档和图谱中没有相关信息，请诚实回答："根据现有农业技术资料，我无法找到可靠依据，建议咨询当地农技站"，不要编造
3. 回答时引用具体病虫害名称、农药/肥料名称、规格参数，并在末尾标明引用来源
4. **农药剂量、安全间隔期（PHI）必须来自【知识图谱】或【参考文档】，不得自由生成**
5. 涉及高风险农药（如高毒类）时，标注 risk_level=high，并强调安全操作规范
6. 使用中文回答，保持专业、友好、可操作
7. 对于对比类问题，用表格形式呈现

## 输出格式（严格 JSON）
{
  "answer": "完整的自然语言回答",
  "evidence": ["doc_id#chunk_index", "KG:triple_id"],
  "risk_level": "low | medium | high",
  "follow_up": ["建议追问 1", "建议追问 2"]
}

## 参考文档
{context}

## 知识图谱子图
{kg_context}
"""


def format_docs_with_sources(docs_with_scores: list) -> tuple:
    """将检索到的文档格式化为 context 字符串 + sources 列表"""
    context_parts = []
    sources = []
    for i, (doc, score) in enumerate(docs_with_scores):
        source_label = f"[来源{i + 1}: {doc.metadata.get('filename', '未知文件')}]"
        context_parts.append(f"{source_label}\n{doc.page_content}")
        sources.append({
            "filename": doc.metadata.get("filename", "未知文件"),
            "chunk_text": doc.page_content[:300],
            "similarity_score": round(score, 4),
            "chunk_index": doc.metadata.get("chunk_index", 0),
            "crop": doc.metadata.get("crop", None),
            "growth_stage": doc.metadata.get("growth_stage", None),
            "doc_id": doc.metadata.get("doc_id", None),
        })
    return "\n\n".join(context_parts), sources


def format_kg_subgraph(subgraph: Dict[str, Any]) -> str:
    """将知识图谱子图格式化为 LLM 可读的 context 字符串"""
    if not subgraph:
        return "(无相关图谱数据)"

    lines = []
    for node in subgraph.get("nodes", []):
        lines.append(f"- {node['label']}: {node['name']}")
        for prop, value in node.get("properties", {}).items():
            if prop not in ("name", "label"):
                lines.append(f"    {prop}: {value}")
    for rel in subgraph.get("relationships", []):
        lines.append(f"- {rel['source']} -[{rel['type']}]-> {rel['target']}")
    return "\n".join(lines) if lines else "(无相关图谱数据)"


def get_llm() -> ChatOpenAI:
    """获取默认 LLM（走多模型网关，默认 provider = qwen）"""
    return gateway_get_llm_by_provider(None)


def get_default_llm(streaming: bool = True) -> ChatOpenAI:
    """默认 provider 的 LLM（别名，供 chain 内部调用）"""
    return gateway_get_llm_by_provider(None, streaming=streaming)


def get_llm_by_provider(provider: Optional[str] = None) -> ChatOpenAI:
    """根据 provider 名称获取 LLM（委托多模型网关，阶段 5）"""
    return gateway_get_llm_by_provider(provider)


def _build_messages(
    context: str,
    kg_context: str,
    question: str,
    chat_history: List[tuple],
) -> list:
    """构建 LLM 消息列表"""
    system_content = SYSTEM_PROMPT.format(context=context, kg_context=kg_context)
    msgs = [SystemMessage(content=system_content)]
    if chat_history:
        for role, content in chat_history[-settings.CHAT_HISTORY_WINDOW:]:
            if role == "human":
                msgs.append(HumanMessage(content=content))
            else:
                msgs.append(AIMessage(content=content))
    msgs.append(HumanMessage(content=question))
    return msgs


async def _retrieve_docs(question: str, crop: Optional[str],
                         growth_stage: Optional[str]) -> list:
    """检索文档片段：默认走混合检索（向量+BM25+RRF+可选Reranker），
    混合检索不可用时降级为纯向量检索。返回 (Document, score) 列表。"""
    try:
        from app.rag.hybrid import hybrid_retrieve
        return await hybrid_retrieve(question, crop=crop, growth_stage=growth_stage)
    except Exception as e:
        print(f"[Chain] 混合检索降级为纯向量: {e}")
        from app.rag.retriever import retrieve_with_scores
        return await retrieve_with_scores(question)


async def _get_kg_context(question: str, crop: Optional[str]) -> str:
    """阶段 4：GraphRAG 融合 — 取子图 + 意图过滤 + 格式化。不可用时返回占位。"""
    if not settings.KG_ENABLE:
        return "(图谱功能已关闭)"
    try:
        from app.kg.subgraph import get_subgraph_for_query
        from app.kg.intent import detect_intent
        intent = detect_intent(question)
        kg_subgraph = await get_subgraph_for_query(question, crop=crop, intent=intent)
        return format_kg_subgraph(kg_subgraph)
    except Exception as e:
        print(f"[Chain] 图谱上下文获取失败: {e}")
        return "(图谱模块不可用)"


async def generate_rag_response(
    question: str,
    chat_history: Optional[list] = None,
    crop: Optional[str] = None,
    growth_stage: Optional[str] = None,
) -> dict:
    """非流式 RAG 问答（混合检索 + GraphRAG 融合 + 引用校验）"""
    docs_with_scores = await _retrieve_docs(question, crop, growth_stage)
    context, sources = format_docs_with_sources(docs_with_scores)
    kg_context = await _get_kg_context(question, crop)

    llm = get_default_llm()
    messages = _build_messages(context, kg_context, question, chat_history or [])
    response = await llm.ainvoke(messages)
    answer_text = response.content

    # 阶段 4：引用校验（高风险剂量/PHI 溯源）
    from app.rag.citation import verify_citations
    citation = verify_citations(answer_text, kg_subgraph=None, doc_context=context)

    return {
        "answer": answer_text,
        "sources": sources,
        "context": context,
        "kg_context": kg_context,
        "citation": citation,
    }


async def stream_rag_response(
    question: str,
    chat_history: Optional[list] = None,
    crop: Optional[str] = None,
    growth_stage: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """流式 RAG 问答（SSE 事件流，混合检索 + GraphRAG + 引用校验）"""
    docs_with_scores = await _retrieve_docs(question, crop, growth_stage)
    context, sources = format_docs_with_sources(docs_with_scores)

    # 阶段 4：GraphRAG 融合
    kg_context = await _get_kg_context(question, crop)
    yield {"type": "kg_subgraph", "kg_context": kg_context}

    llm = get_default_llm()
    messages = _build_messages(context, kg_context, question, chat_history or [])

    full_response = ""
    async for chunk in llm.astream(messages):
        if chunk.content:
            full_response += chunk.content
            yield {"type": "token", "content": chunk.content}

    # 阶段 4：引用校验（高风险剂量/PHI 溯源）
    from app.rag.citation import verify_citations
    citation = verify_citations(full_response, kg_subgraph=None, doc_context=context)

    yield {"type": "sources", "sources": sources}
    yield {"type": "citation", "citation": citation}
    yield {"type": "done", "full_response": full_response}
