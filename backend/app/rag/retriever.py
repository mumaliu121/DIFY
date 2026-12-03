# -*- coding: utf-8 -*-
"""检索器 — ChromaDB 相似搜索（异步化，不阻塞事件循环）

分数语义差异（重要）：
  远端神经嵌入（text-embedding-v2）的相关度落在 0~1，0.4 阈值有意义；
  本地哈希嵌入是稀疏词面向量，短查询 vs 长文档的余弦天然很小（~0.15），
  同一阈值会把结果全部过滤掉。因此本地模式改为「按距离排序 + 伪相关度」，
  不做绝对阈值过滤，排序质量交给 BM25 + RRF 融合。
"""

import asyncio
from typing import List, Optional

from langchain_core.documents import Document

from app.config import settings
from app.rag.embeddings import embedding_mode
from app.rag.vector_store import get_vectorstore

# ChromaDB 并发检索锁（限制同时检索数，避免文件I/O竞争）
_search_semaphore = asyncio.Semaphore(10)


def use_absolute_threshold() -> bool:
    """是否使用绝对相关度阈值（仅远端语义嵌入适用）"""
    return embedding_mode() != "local"


async def _search_async(query: str, top_k: int, filter_dict: Optional[dict] = None):
    """在独立线程中执行 ChromaDB 检索，避免阻塞事件循环。

    返回 [(Document, score)]，score 越大越相关。
    """
    vectorstore = get_vectorstore()

    if not use_absolute_threshold():
        # 本地哈希嵌入：用 L2 距离排序，转成 1/(1+d) 作为展示用伪相关度
        def _run_local():
            if filter_dict:
                hits = vectorstore.similarity_search_with_score(query, k=top_k, filter=filter_dict)
            else:
                hits = vectorstore.similarity_search_with_score(query, k=top_k)
            return [(doc, 1.0 / (1.0 + float(score))) for doc, score in hits]

        async with _search_semaphore:
            return await asyncio.to_thread(_run_local)

    kwargs = {"k": top_k}
    if filter_dict:
        kwargs["filter"] = filter_dict

    async with _search_semaphore:
        return await asyncio.to_thread(
            vectorstore.similarity_search_with_relevance_scores,
            query, **kwargs
        )


async def retrieve_similar_chunks(
    query: str,
    top_k: Optional[int] = None,
    score_threshold: Optional[float] = None,
    crop: Optional[str] = None,
    growth_stage: Optional[str] = None,
) -> List[Document]:
    """从向量存储中检索与查询最相似的文档片段（异步）"""
    top_k = top_k or settings.RETRIEVAL_TOP_K
    score_threshold = score_threshold or settings.RETRIEVAL_SCORE_THRESHOLD

    filter_dict = None
    if crop or growth_stage:
        filter_dict = {}
        if crop:
            filter_dict["crop"] = crop
        if growth_stage:
            filter_dict["growth_stage"] = growth_stage

    results_with_scores = await _search_async(query, top_k, filter_dict)

    if use_absolute_threshold():
        results_with_scores = [(d, s) for d, s in results_with_scores if s >= score_threshold]

    return [doc for doc, _ in results_with_scores]


async def retrieve_with_scores(
    query: str,
    top_k: Optional[int] = None,
    score_threshold: Optional[float] = None,
) -> List[tuple]:
    """检索并返回 (Document, score) 元组，用于引用展示（异步）"""
    try:
        top_k = top_k or settings.RETRIEVAL_TOP_K
        score_threshold = score_threshold or settings.RETRIEVAL_SCORE_THRESHOLD

        results_with_scores = await _search_async(query, top_k)

        if use_absolute_threshold():
            return [(doc, score) for doc, score in results_with_scores if score >= score_threshold]
        return [(doc, score) for doc, score in results_with_scores]
    except Exception as e:
        print(f"[Retriever] 检索异常: {e}")
        return []
