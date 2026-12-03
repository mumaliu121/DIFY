# -*- coding: utf-8 -*-
"""混合检索 — 向量 + BM25 双路召回 + RRF 融合 + 可选 Reranker（阶段 3）

设计：
  - 向量路：ChromaDB（语义相似）
  - BM25 路：rank-bm25 关键词检索（对农药名/有效成分等专有名词召回更稳）
  - 双路结果用 RRF（Reciprocal Rank Fusion）融合，不依赖各路分数归一
  - 查询改写：同义词扩展（data/agri/synonyms.json，口语→术语）
  - 可选 Reranker：BGE（API 或本地），未配置时自动跳过

BM25 索引构建：从 ChromaDB 集合的全量文档抽取，进程内缓存。
语料小（57 篇文档切块），全量构建一次即可；文档变更时调 rebuild()。
"""

from typing import Any, Dict, List, Optional, Tuple

from langchain_core.documents import Document

from app.config import settings
# 注意：不在此处顶层 import vector_store（其依赖 chromadb 的 C 扩展，
# 在部分环境编译失败会导致本模块连坐不可导入）。改为惰性导入。

# 项目根目录（backend/ 的上一级），用于定位 data/agri/synonyms.json
import os

_PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)
_SYNONYMS_PATH = os.path.join(_PROJECT_ROOT, "data", "agri", "synonyms.json")


# ============================================================
# 同义词扩展
# ============================================================

_synonyms_cache: Optional[Dict[str, str]] = None


def load_synonyms() -> Dict[str, str]:
    """加载口语→术语同义词表（进程内缓存）"""
    global _synonyms_cache
    if _synonyms_cache is None:
        try:
            with open(_SYNONYMS_PATH, encoding="utf-8") as f:
                import json
                _synonyms_cache = json.load(f)
        except (OSError, json.JSONDecodeError):
            _synonyms_cache = {}
    return _synonyms_cache


def expand_query_with_synonyms(query: str) -> str:
    """同义词扩展：把查询中的口语词替换为术语，增强 BM25 召回。

    例：「打蔫了」→「植株萎蔫 打蔫了」
    只对命中的词追加，不破坏原词（保留原词避免误伤）。
    """
    if not settings.QUERY_REWRITE_ENABLE:
        return query
    syns = load_synonyms()
    if not syns:
        return query
    expanded = query
    for colloq, term in syns.items():
        if colloq in query:
            expanded = f"{expanded} {term}"
    return expanded


# ============================================================
# BM25 索引
# ============================================================


class BM25Index:
    """基于 ChromaDB 全量文档的 BM25 关键词索引（进程内缓存）"""

    def __init__(self) -> None:
        self._built = False
        self._corpus: List[str] = []
        self._bm25: Optional[Any] = None
        self._docs: List[Document] = []

    def _build_corpus(self) -> None:
        """从 ChromaDB 拉全量文档作为 BM25 语料"""
        from app.rag.vector_store import get_vectorstore
        vs = get_vectorstore()
        collection = vs._collection
        raw = collection.get(include=["documents", "metadatas"])
        self._docs = [
            Document(page_content=doc, metadata=meta or {})
            for doc, meta in zip(raw.get("documents", []), raw.get("metadatas", []))
        ]
        self._corpus = [d.page_content for d in self._docs]

    def rebuild(self) -> None:
        """（重新）构建 BM25 索引"""
        self._build_corpus()
        try:
            from rank_bm25 import BM25Okapi
        except ImportError:
            # rank-bm25 未安装时降级为纯向量检索
            self._bm25 = None
            self._built = True
            return
        if not self._corpus:
            self._bm25 = None
            self._built = True
            return
        # 中文按字符 bigram 化提升 BM25 对中文的匹配能力
        tokenized = [self._tokenize(self._with_title_boost(d.page_content)) for d in self._docs]
        self._bm25 = BM25Okapi(tokenized)
        self._built = True

    @staticmethod
    def _with_title_boost(text: str, repeat: int = 3) -> str:
        """标题加权：示例文档很短且模板化，BM25 的长度归一化会让「正文更长的手册」
        输给「只顺带提一句的短文档」。把首行标题重复几次参与分词，
        让文件名/标题命中的文档排到前面（如 pest_late_blight 的「晚疫病防治手册」）。
        """
        lines = text.splitlines()
        title = lines[0].lstrip("# ").strip() if lines else ""
        if not title:
            return text
        return (title + "\n") * max(1, repeat) + text

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        """中文 bigram + 英文单词 切分（无需 jieba，纯标准库）"""
        tokens: List[str] = []
        # 英文/数字连续段
        import re
        tokens.extend(re.findall(r"[a-zA-Z0-9]+", text))
        # 中文 bigram
        han = re.findall(r"[一-鿿]", text)
        for i in range(len(han) - 1):
            tokens.append(han[i] + han[i + 1])
        return tokens

    def search(self, query: str, top_k: int = 20,
               filter_dict: Optional[dict] = None) -> List[Tuple[int, float]]:
        """BM25 检索，返回 [(doc_index, score)]（已按分数降序，截断 top_k）"""
        if not self._built or self._bm25 is None:
            return []
        q_tokens = self._tokenize(query)
        if not q_tokens:
            return []
        scores = self._bm25.get_scores(q_tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        results: List[Tuple[int, float]] = []
        for i in ranked:
            if filter_dict:
                meta = self._docs[i].metadata
                if not all(meta.get(k) == v for k, v in filter_dict.items()):
                    continue
            results.append((i, float(scores[i])))
            if len(results) >= top_k:
                break
        return results


_bm25_index = BM25Index()


def ensure_bm25() -> None:
    """确保 BM25 索引已构建（幂等）"""
    if not _bm25_index._built:
        _bm25_index.rebuild()


def rebuild_bm25() -> None:
    """文档变更（摄入/删除/重建）后手动刷新索引"""
    global _bm25_index
    _bm25_index = BM25Index()
    ensure_bm25()


# ============================================================
# RRF 融合
# ============================================================


def rrf_fuse(
    vector_hits: List[Tuple[Document, float]],
    bm25_hits: List[Tuple[int, float]],
    k: Optional[int] = None,
    weights: Optional[Tuple[float, float]] = None,
) -> List[Tuple[Document, float]]:
    """Reciprocal Rank Fusion：双路按 rank 融合（支持双路权重）。

    score(d) = w_vec/(k+rank_vec) + w_bm25/(k+rank_bm25)
    以 doc_id 为连接键对齐两路；返回 [(Document, fused_score)] 按融合分降序。

    权重说明：
      - 远端语义嵌入是强信号，两路等权（1.0 / 1.0）；
      - 本地哈希嵌入只是词面兜底，若等权会因「短文档余弦偏高」把
        真正的手册类文档挤下去，因此本地模式下调低向量路权重。
    """
    k = k or settings.RRF_K
    w_vec, w_bm25 = weights or (settings.RRF_VECTOR_WEIGHT, settings.RRF_BM25_WEIGHT)

    def _docid(doc: Document) -> str:
        return doc.metadata.get("doc_id") or doc.metadata.get("id") or str(id(doc))

    # doc_id -> (Document, fused_score)
    fused: Dict[str, Tuple[Document, float]] = {}

    # 向量路
    for rank, (doc, _score) in enumerate(vector_hits, start=1):
        key = _docid(doc)
        if key not in fused:
            fused[key] = (doc, 0.0)
        fused[key] = (doc, fused[key][1] + w_vec / (k + rank))

    # BM25 路（按 index 取 Document）
    for rank, (idx, _score) in enumerate(bm25_hits, start=1):
        if idx >= len(_bm25_index._docs):
            continue
        doc = _bm25_index._docs[idx]
        key = _docid(doc)
        if key not in fused:
            fused[key] = (doc, 0.0)
        fused[key] = (doc, fused[key][1] + w_bm25 / (k + rank))

    return sorted(fused.values(), key=lambda x: x[1], reverse=True)


def _fusion_weights() -> Tuple[float, float]:
    """按嵌入模式决定双路权重：本地哈希嵌入 → 向量路降权至 0.3"""
    try:
        from app.rag.embeddings import embedding_mode

        if embedding_mode(resolve=False) == "local":
            return (0.3, settings.RRF_BM25_WEIGHT)
    except Exception:
        pass
    return (settings.RRF_VECTOR_WEIGHT, settings.RRF_BM25_WEIGHT)


# 意图 → 应优先命中的文档类型（docs 入库时写在 metadata.doc_type）
_INTENT_DOC_TYPES = {
    "disease_pest": ("pest_disease",),
    "water_fertilizer": ("water_fertilizer",),
    "standard_policy": ("standard",),
}

# 类型先验的放大系数（只放大命中项，不惩罚其他类型，避免误伤）
_DOC_TYPE_BOOST = 1.3


def _apply_doc_type_prior(query: str, candidates: List[Tuple[Document, float]]):
    """按问题意图给对应 doc_type 的文档加权。

    背景：示例语料里「气象提醒」类短文档常顺带提一句病害名，
    BM25 + 本地向量会把它跟真正的病虫害手册排到同一档；
    用 metadata.doc_type 做类型先验，让手册类文档稳定靠前。
    """
    if not candidates:
        return candidates
    try:
        from app.kg.intent import detect_intent

        intent = detect_intent(query)
    except Exception:
        intent = None
    types = _INTENT_DOC_TYPES.get(intent or "")
    if not types:
        return candidates

    boosted = []
    for doc, score in candidates:
        dt = str((doc.metadata or {}).get("doc_type", ""))
        boosted.append((doc, score * _DOC_TYPE_BOOST if dt in types else score))
    boosted.sort(key=lambda x: x[1], reverse=True)
    return boosted


# ============================================================
# 可选 Reranker
# ============================================================


def rerank(
    query: str,
    candidates: List[Tuple[Document, float]],
    top_k: int,
) -> List[Tuple[Document, float]]:
    """对候选做精排；未配置 Reranker（无 API key 且无本地模型）时原样返回前 top_k 个"""
    if not candidates or len(candidates) <= top_k:
        return candidates[:top_k]

    api_key = settings.RERANKER_API_KEY
    api_base = settings.RERANKER_API_BASE
    model = settings.RERANKER_MODEL

    if not api_key and not api_base:
        # 无 Reranker 配置：跳过精排（RRF 已足够）
        return candidates[:top_k]

    if api_key and api_base:
        # API 精排（DashScope rerank，OpenAI 兼容或原生端点）
        try:
            return _rerank_via_api(query, candidates, top_k, api_key, api_base, model)
        except Exception as e:
            print(f"[Hybrid] Reranker API 失败，回退 RRF 顺序: {e}")
            return candidates[:top_k]

    # 本地 sentence-transformers（可选依赖）
    try:
        return _rerank_local(query, candidates, top_k, model, settings.RERANKER_DEVICE)
    except ImportError:
        print("[Hybrid] 本地 Reranker 依赖未安装（sentence-transformers），回退 RRF 顺序")
        return candidates[:top_k]


def _rerank_via_api(query: str, candidates, top_k: int,
                    api_key: str, api_base: str, model: str) -> List[Tuple[Document, float]]:
    """通过 rerank API 精排（DashScope gte-rerank / 兼容端点）"""
    import httpx

    url = f"{api_base.rstrip('/')}/rerank"
    resp = httpx.post(
        url,
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model or "gte-rerank",
            "query": query,
            "documents": [doc.page_content[:500] for doc, _ in candidates],
            "top_n": top_k,
        },
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    # 兼容不同返回结构：[{index, score}] 或 {results:[{index,score}]}
    items = data.get("results") or data.get("data") or data
    out: List[Tuple[Document, float]] = []
    for it in items[:top_k]:
        idx = it.get("index", 0)
        if idx < len(candidates):
            doc, _ = candidates[idx]
            out.append((doc, float(it.get("score", 0.0))))
    return out


def _rerank_local(query: str, candidates, top_k: int, model: str, device: str) -> List[Tuple[Document, float]]:
    """本地 BGE reranker（sentence-transformers，可选）"""
    from sentence_transformers import CrossEncoder

    enc = CrossEncoder(model, device=device)
    pairs = [(query, doc.page_content[:500]) for doc, _ in candidates]
    scores = enc.predict(pairs)
    ranked = sorted(range(len(candidates)), key=lambda i: scores[i], reverse=True)
    return [(candidates[i][0], float(scores[i])) for i in ranked[:top_k]]


# ============================================================
# 对外入口
# ============================================================


async def hybrid_retrieve(
    query: str,
    top_k: Optional[int] = None,
    crop: Optional[str] = None,
    growth_stage: Optional[str] = None,
    use_reranker: bool = True,
) -> List[Tuple[Document, float]]:
    """混合检索主入口（异步，不阻塞事件循环）。

    向量路 + BM25 路 → RRF 融合 → 可选 Reranker。
    任一路失败时自动降级为另一路，保证可用性。
    """
    import asyncio

    top_k = top_k or settings.RETRIEVAL_TOP_K
    filter_dict = None
    if crop or growth_stage:
        filter_dict = {}
        if crop:
            filter_dict["crop"] = crop
        if growth_stage:
            filter_dict["growth_stage"] = growth_stage

    # 查询改写（同义词扩展）
    expanded = expand_query_with_synonyms(query)

    # 向量路
    from app.rag.retriever import retrieve_with_scores
    vector_hits = await retrieve_with_scores(
        expanded, top_k=settings.VECTOR_TOP_K
    )

    # BM25 路（线程内构建/查询，避免阻塞事件循环）
    bm25_hits: List[Tuple[int, float]] = []
    if settings.HYBRID_ENABLE:
        bm25_hits = await asyncio.to_thread(
            _bm25_search_thread, expanded, settings.BM25_TOP_K, filter_dict
        )

    if settings.HYBRID_ENABLE and (vector_hits or bm25_hits):
        fused = rrf_fuse(vector_hits, bm25_hits, weights=_fusion_weights())
        candidates = fused
    else:
        candidates = vector_hits

    # 类型先验：病害问题优先病虫害手册，水肥问题优先水肥文档
    candidates = _apply_doc_type_prior(expanded, candidates)

    if use_reranker:
        candidates = await asyncio.to_thread(
            rerank, expanded, candidates, settings.RERANK_TOP_K or top_k
        )

    return candidates[:top_k]


def _bm25_search_thread(query: str, top_k: int,
                        filter_dict: Optional[dict]) -> List[Tuple[int, float]]:
    ensure_bm25()
    return _bm25_index.search(query, top_k=top_k, filter_dict=filter_dict)
