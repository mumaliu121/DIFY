# -*- coding: utf-8 -*-
"""
LangChain RAG 链 — 设施番茄农技助手

阶段 0：重写 SYSTEM_PROMPT 为农业场景
阶段 4：增加 GraphRAG 融合
阶段 5：支持多模型选择
修复：子图传入引用校验 / JSON 答案解析 / 事件顺序（先 sources 后 token）
"""

import json
import re
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.config import settings
from app.llm import get_llm as gateway_get_llm
from app.llm import get_llm_by_provider as gateway_get_llm_by_provider
from app.llm import is_provider_available

# === 阶段 0：农业系统 Prompt 骨架 ===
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
{{
  "answer": "完整的自然语言回答",
  "evidence": ["doc_id#chunk_index", "KG:triple_id"],
  "risk_level": "low | medium | high",
  "follow_up": ["建议追问 1", "建议追问 2"]
}}

## 参考文档
{context}

## 知识图谱子图
{kg_context}
"""


# ============================================================
# 格式化
# ============================================================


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
            "similarity_score": round(float(score), 4),
            "chunk_index": doc.metadata.get("chunk_index", 0),
            "crop": doc.metadata.get("crop", None),
            "growth_stage": doc.metadata.get("growth_stage", None),
            "doc_id": doc.metadata.get("doc_id", None),
        })
    return "\n\n".join(context_parts), sources


def format_kg_subgraph(subgraph: Optional[Dict[str, Any]]) -> str:
    """将知识图谱子图格式化为 LLM 可读的 context 字符串"""
    if not subgraph or not subgraph.get("nodes"):
        return "(无相关图谱数据)"

    lines = []
    for node in subgraph.get("nodes", []):
        lines.append(f"- {node.get('label')}: {node.get('name')}")
        for prop, value in (node.get("properties") or {}).items():
            if prop not in ("name", "label"):
                lines.append(f"    {prop}: {value}")
    for rel in subgraph.get("relationships", []):
        lines.append(f"- {rel.get('source')} -[{rel.get('type')}]-> {rel.get('target')}")
    return "\n".join(lines) if lines else "(无相关图谱数据)"


# ============================================================
# LLM 选择
# ============================================================


def get_llm() -> ChatOpenAI:
    """获取默认 LLM（走多模型网关）"""
    return gateway_get_llm(use="answer", streaming=False)


def get_default_llm(streaming: bool = True) -> ChatOpenAI:
    """默认 provider 的 LLM（别名，供 chain 内部调用）"""
    return gateway_get_llm(use="answer", streaming=streaming)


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
    msgs: list = [SystemMessage(content=system_content)]
    if chat_history:
        for role, content in chat_history[-settings.CHAT_HISTORY_WINDOW:]:
            if role == "human":
                msgs.append(HumanMessage(content=content))
            else:
                msgs.append(AIMessage(content=content))
    msgs.append(HumanMessage(content=question))
    return msgs


# ============================================================
# 检索 + 图谱
# ============================================================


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


async def _retrieve_kg(question: str, crop: Optional[str]) -> Tuple[str, Optional[Dict[str, Any]], Optional[str]]:
    """GraphRAG：意图 → 子图 → LLM 上下文。

    返回 (kg_context 文本, 子图原始 dict, 意图)。
    子图 dict 要留给 citation 校验（此前传 None 导致只查文档不查图谱）。
    """
    if not settings.KG_ENABLE:
        return "(图谱功能已关闭)", None, None
    try:
        from app.kg.intent import detect_intent
        from app.kg.subgraph import get_subgraph_for_query

        intent = detect_intent(question)
        subgraph = await get_subgraph_for_query(question, crop=crop, intent=intent)
        return format_kg_subgraph(subgraph), subgraph, intent
    except Exception as e:
        print(f"[Chain] 图谱上下文获取失败: {e}")
        return "(图谱模块不可用)", None, None


# ============================================================
# 答案解析
# ============================================================


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    return s.strip()


def parse_answer(text: str) -> Optional[Dict[str, Any]]:
    """把模型输出解析成结构化答案（容忍 ```json 围栏与前后缀说明）。

    返回 dict（含 answer/evidence/risk_level/follow_up）或 None（非 JSON）。
    """
    if not text:
        return None
    s = _strip_code_fence(text)
    candidates = [s]
    i, j = s.find("{"), s.rfind("}")
    if i != -1 and j > i:
        candidates.append(s[i : j + 1])
    for cand in candidates:
        try:
            obj = json.loads(cand)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(obj, dict) and isinstance(obj.get("answer"), str):
            obj.setdefault("evidence", [])
            obj.setdefault("risk_level", "low")
            obj.setdefault("follow_up", [])
            return obj
    return None


def _chunk_text(text: str, size: int = 24) -> List[str]:
    """把答案切成小片，保持 SSE 流式观感"""
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]


def _llm_error_message(exc: Exception) -> str:
    """把 LLM 异常翻译成可操作的提示（401/网络/其他）"""
    name = type(exc).__name__
    text = str(exc)
    lowered = text.lower()
    if "401" in text or "invalid token" in lowered or "incorrect api key" in lowered or name == "AuthenticationError":
        return (
            f"LLM 鉴权失败（provider={settings.DEFAULT_LLM_PROVIDER}）：{text[:200]} "
            f"→ 请检查 backend/.env 中该 provider 的 API key，"
            f"或用 DEFAULT_LLM_PROVIDER 切换到可用的 provider。"
        )
    if "timeout" in lowered or "connection" in lowered or name in ("APIConnectionError", "APITimeoutError"):
        return f"LLM 网络不可达（provider={settings.DEFAULT_LLM_PROVIDER}）：{text[:200]}"
    return f"LLM 调用失败（{name}）：{text[:300]}"


# ============================================================
# 对外入口
# ============================================================


async def generate_rag_response(
    question: str,
    chat_history: Optional[list] = None,
    crop: Optional[str] = None,
    growth_stage: Optional[str] = None,
) -> dict:
    """非流式 RAG 问答（混合检索 + GraphRAG 融合 + 引用校验）"""
    from app.rag.citation import verify_citations

    docs_with_scores = await _retrieve_docs(question, crop, growth_stage)
    context, sources = format_docs_with_sources(docs_with_scores)
    kg_context, kg_subgraph, intent = await _retrieve_kg(question, crop)

    llm = get_default_llm(streaming=False)
    messages = _build_messages(context, kg_context, question, chat_history or [])
    try:
        response = await llm.ainvoke(messages)
    except Exception as exc:
        raise RuntimeError(_llm_error_message(exc)) from exc
    raw = response.content if isinstance(response.content, str) else str(response.content)

    parsed = parse_answer(raw) if settings.ANSWER_FORMAT == "json" else None
    answer_text = parsed["answer"] if parsed else raw

    citation = verify_citations(answer_text, kg_subgraph=kg_subgraph, doc_context=context)

    return {
        "answer": answer_text,
        "raw": raw,
        "sources": sources,
        "context": context,
        "kg_context": kg_context,
        "kg_subgraph": kg_subgraph or {},
        "intent": intent,
        "citation": citation,
        "meta": {
            "risk_level": (parsed or {}).get("risk_level"),
            "evidence": (parsed or {}).get("evidence", []),
            "follow_up": (parsed or {}).get("follow_up", []),
            "parsed": bool(parsed),
        },
    }


async def stream_rag_response(
    question: str,
    chat_history: Optional[list] = None,
    crop: Optional[str] = None,
    growth_stage: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """流式 RAG 问答（SSE 事件流）。

    事件顺序（重要）：
      sources → kg_subgraph → token* → citation → answer_meta → done
    先发检索结果，LLM 调用失败时前端仍能看到「命中了哪些文档/子图」。
    """
    from app.rag.citation import verify_citations

    docs_with_scores = await _retrieve_docs(question, crop, growth_stage)
    context, sources = format_docs_with_sources(docs_with_scores)
    yield {"type": "sources", "sources": sources}

    kg_context, kg_subgraph, intent = await _retrieve_kg(question, crop)
    yield {
        "type": "kg_subgraph",
        "kg_context": kg_context,
        "subgraph": kg_subgraph or {},
        "intent": intent,
    }

    llm = get_default_llm(streaming=True)
    messages = _build_messages(context, kg_context, question, chat_history or [])

    # 流式策略：首字符是 "{"（或 ```json 围栏）→ 视为 JSON 输出，
    # 缓冲后解析再推正文；否则边收边推（保留真实首字延迟）
    buffer = ""
    decided = False
    passthrough = False

    try:
        async for chunk in llm.astream(messages):
            content = chunk.content
            if not content:
                continue
            if not decided:
                buffer += content
                stripped = buffer.lstrip()
                if not stripped:
                    continue
                # 只看到 "```" 还判断不出是不是 JSON 围栏，再等一点内容
                if stripped.startswith("```") and len(stripped) < 16 and "\n" not in stripped:
                    continue
                decided = True
                passthrough = not (stripped.startswith("{") or stripped.startswith("```"))
                if passthrough:
                    yield {"type": "token", "content": buffer}
                continue
            if passthrough:
                yield {"type": "token", "content": content}
            else:
                buffer += content
    except Exception as exc:
        raise RuntimeError(_llm_error_message(exc)) from exc

    parsed = parse_answer(buffer) if settings.ANSWER_FORMAT == "json" else None

    if passthrough:
        answer_text = buffer
    elif parsed:
        answer_text = parsed["answer"]
        # JSON 模式下正文此前没推过，这里补推
        for piece in _chunk_text(answer_text):
            yield {"type": "token", "content": piece}
    else:
        # 模型没按 JSON 输出（或解析失败）：原样推送，避免丢内容；带围栏时去掉围栏
        answer_text = _strip_code_fence(buffer) if buffer.lstrip().startswith("```") else buffer
        for piece in _chunk_text(answer_text):
            yield {"type": "token", "content": piece}

    citation = verify_citations(answer_text, kg_subgraph=kg_subgraph, doc_context=context)
    yield {"type": "citation", "citation": citation}

    yield {
        "type": "answer_meta",
        "meta": {
            "risk_level": (parsed or {}).get("risk_level"),
            "evidence": (parsed or {}).get("evidence", []),
            "follow_up": (parsed or {}).get("follow_up", []),
            "parsed": bool(parsed),
            "intent": intent,
            "answer_format": settings.ANSWER_FORMAT,
        },
    }
    yield {"type": "done", "full_response": answer_text}
