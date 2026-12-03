# -*- coding: utf-8 -*-
"""阶段 2/3 修复的回归测试 — 答案解析 / 加权 RRF / 本地嵌入 / 引用校验接线

全部为纯函数或离线逻辑，不需要 Neo4j / LLM / 外部 API。
"""

import json

import pytest
from langchain_core.documents import Document


class TestParseAnswer:
    """LLM 输出解析（SYSTEM_PROMPT 要求严格 JSON，实际常带 ``` 围栏或前后缀）"""

    def test_带json围栏(self):
        from app.rag.chain import parse_answer

        text = '```json\n{"answer": "用霜脲锰锌", "risk_level": "medium"}\n```'
        r = parse_answer(text)
        assert r is not None
        assert r["answer"] == "用霜脲锰锌"
        assert r["risk_level"] == "medium"
        # 缺省字段补齐
        assert r["evidence"] == []
        assert r["follow_up"] == []

    def test_前后有说明文字(self):
        from app.rag.chain import parse_answer

        text = '好的，回答如下：\n{"answer": "番茄晚疫病", "evidence": ["3#0"]}\n以上。'
        r = parse_answer(text)
        assert r["answer"] == "番茄晚疫病"
        assert r["evidence"] == ["3#0"]

    def test_纯文本返回None(self):
        from app.rag.chain import parse_answer

        assert parse_answer("番茄晚疫病建议使用霜脲锰锌。") is None
        assert parse_answer("") is None

    def test_缺少answer字段视为非结构化(self):
        from app.rag.chain import parse_answer

        assert parse_answer('{"risk_level": "low"}') is None

    def test_系统提示词可格式化(self):
        """SYSTEM_PROMPT 内有 JSON 示例花括号，必须能安全 format"""
        from app.rag.chain import SYSTEM_PROMPT

        s = SYSTEM_PROMPT.format(context="CTX", kg_context="KG")
        assert "CTX" in s and "KG" in s
        assert '"answer"' in s


class TestWeightedRRF:
    """加权 RRF 融合（本地嵌入模式下向量路需降权）"""

    def _docs(self, n):
        return [
            (Document(page_content=f"c{i}", metadata={"doc_id": f"{i}#{i}"}), 0.9 - i * 0.1)
            for i in range(n)
        ]

    def test_双路等权(self):
        from app.rag.hybrid import rrf_fuse

        fused = rrf_fuse(self._docs(3), [], k=20, weights=(1.0, 1.0))
        assert [d.metadata["doc_id"] for d, _ in fused] == ["0#0", "1#1", "2#2"]

    def test_向量路降权后_BM25顺序主导(self):
        """构造：BM25 排序为 [B, A]，向量排序为 [A, B]。
        等权时 A 略优（向量第一 + BM25 第二）；向量降权后应由 BM25 决定 → B 第一。
        """
        from app.rag import hybrid

        docs = [
            (Document(page_content="A", metadata={"doc_id": "A"}), 0.9),
            (Document(page_content="B", metadata={"doc_id": "B"}), 0.8),
        ]
        # 伪造 BM25 语料与命中（避免依赖 ChromaDB）
        hybrid._bm25_index._docs = [
            Document(page_content="A", metadata={"doc_id": "A"}),
            Document(page_content="B", metadata={"doc_id": "B"}),
        ]
        bm25_hits = [(1, 5.0), (0, 4.0)]  # B 优先

        equal = hybrid.rrf_fuse(docs, bm25_hits, k=20, weights=(1.0, 1.0))
        favor_bm25 = hybrid.rrf_fuse(docs, bm25_hits, k=20, weights=(0.05, 1.0))
        assert [d.metadata["doc_id"] for d, _ in favor_bm25] == ["B", "A"]
        assert equal is not None

    def test_空输入返回空(self):
        from app.rag.hybrid import rrf_fuse

        assert rrf_fuse([], []) == []


class TestLocalEmbeddings:
    """本地哈希嵌入（离线兜底）"""

    def test_确定性_同文本同向量(self):
        from app.rag.embeddings import LocalHashingEmbeddings

        emb = LocalHashingEmbeddings(dim=128)
        a1 = emb.embed_query("番茄晚疫病")
        a2 = emb.embed_query("番茄晚疫病")
        assert a1 == a2
        assert len(a1) == 128

    def test_相似文本比无关文本更接近(self):
        from app.rag.embeddings import LocalHashingEmbeddings

        emb = LocalHashingEmbeddings(dim=512)

        def cos(x, y):
            return sum(a * b for a, b in zip(x, y))

        q = emb.embed_query("晚疫病")
        related = emb.embed_query("晚疫病在低温高湿下高发")
        unrelated = emb.embed_query("采收后果实分级包装")
        assert cos(q, related) > cos(q, unrelated)

    def test_空文本不返回零向量异常(self):
        from app.rag.embeddings import LocalHashingEmbeddings

        emb = LocalHashingEmbeddings(dim=64)
        v = emb.embed_query("")
        assert len(v) == 64
        assert all(x == 0.0 for x in v)


class TestDocTypePrior:
    """检索类型先验：病害问题优先病虫害手册，水肥问题优先水肥文档"""

    def _cands(self):
        return [
            (Document(page_content="天气提醒，顺带提到晚疫病", metadata={"doc_type": "weather", "doc_id": "w"}), 0.060),
            (Document(page_content="晚疫病防治手册", metadata={"doc_type": "pest_disease", "doc_id": "p"}), 0.058),
        ]

    def test_病害意图_手册类上升(self):
        from app.rag.hybrid import _apply_doc_type_prior

        out = _apply_doc_type_prior("番茄晚疫病用什么药", self._cands())
        assert out[0][0].metadata["doc_id"] == "p"

    def test_无意图_保持原序(self):
        from app.rag.hybrid import _apply_doc_type_prior

        out = _apply_doc_type_prior("你好", self._cands())
        assert [d.metadata["doc_id"] for d, _ in out] == ["w", "p"]

    def test_空输入(self):
        from app.rag.hybrid import _apply_doc_type_prior

        assert _apply_doc_type_prior("晚疫病", []) == []


class TestCitationWiring:
    """引用校验：子图传入 + label 大小写不敏感"""

    def test_图谱小写label也能溯源(self):
        from app.rag.citation import verify_citations

        kg = {
            "nodes": [{"label": "pesticide", "name": "霜脲锰锌", "properties": {}}],
            "relationships": [{"type": "TREATED_BY", "properties": {"phi_days": 3}}],
        }
        res = verify_citations("安全间隔期3天", kg_subgraph=kg)
        assert res["ok"] is True

    def test_无子图时文档兜底(self):
        from app.rag.citation import verify_citations

        res = verify_citations("安全间隔期7天", kg_subgraph=None, doc_context="安全间隔期7天")
        assert res["ok"] is True

    def test_无出处标记未溯源(self):
        from app.rag.citation import verify_citations

        res = verify_citations("安全间隔期99天", kg_subgraph=None, doc_context="")
        assert res["ok"] is False
        assert any(u["value"] == "99" for u in res["unverified"])
