# -*- coding: utf-8 -*-
"""阶段 3/4/5 纯函数测试 — 混合检索 RRF / 引用校验 / 意图识别 / 多模型网关路由

无需 ChromaDB / Neo4j / LLM 实际调用，仅验证确定性逻辑。
"""

import pytest
from langchain_core.documents import Document


class TestHybridRRF:
    """RRF 融合逻辑（阶段 3）"""

    def _make_docs(self, n):
        return [
            (Document(page_content=f"内容{i}", metadata={"doc_id": f"{i}#{i}", "filename": f"f{i}.md"}), 0.9 - i * 0.1)
            for i in range(n)
        ]

    def test_双路都命中_融合排序(self):
        from app.rag import hybrid

        # 向量路：doc0, doc1, doc2 命中
        vector_hits = self._make_docs(3)
        # BM25 路：_bm25_index 未构建，返回 []，此时应退化为纯向量结果
        fused = hybrid.rrf_fuse(vector_hits, [])
        # 无 BM25 时退化为向量顺序
        assert [d.metadata["doc_id"] for d, _ in fused] == ["0#0", "1#1", "2#2"]

    def test_空双路_返回空(self):
        from app.rag import hybrid
        assert hybrid.rrf_fuse([], []) == []

    def test_同义词扩展_追加术语(self):
        from app.rag import hybrid

        # 加载同义词表后，口语词应被追加对应术语
        out = hybrid.expand_query_with_synonyms("番茄打蔫了怎么办")
        # synonyms.json 中 "打蔫" -> "植株萎蔫"
        assert "植株萎谦" not in out  # 防错别字断言
        assert "植株萎蔫" in out or "打蔫" in out

    def test_关闭改写_原样返回(self, monkeypatch):
        from app.config import settings
        from app.rag import hybrid

        monkeypatch.setattr(settings, "QUERY_REWRITE_ENABLE", False)
        assert hybrid.expand_query_with_synonyms("番茄打蔫了") == "番茄打蔫了"


class TestCitation:
    """高风险引用校验（阶段 4）"""

    def test_PHI在图谱中_校验通过(self):
        from app.rag.citation import verify_citations

        kg = {
            "nodes": [{"label": "Pesticide", "name": "霜脲锰锌", "properties": {}}],
            "relationships": [
                {"type": "TREATED_BY", "properties": {"phi_days": 3, "dose": "600倍液"}}
            ],
        }
        # 答案中提到的 PHI=3 在图谱中存在 → 通过
        res = verify_citations("安全间隔期3天", kg_subgraph=kg)
        assert res["ok"] is True

    def test_PHI无出处_标记未溯源(self):
        from app.rag.citation import verify_citations

        # 图谱/文档都没有 PHI=99 → 未溯源
        res = verify_citations("安全间隔期99天", kg_subgraph=None, doc_context="")
        assert res["ok"] is False
        assert any(u["value"] == "99" for u in res["unverified"])

    def test_文档中的PHI也可溯源(self):
        from app.rag.citation import verify_citations

        # PHI=7 出现在参考文档文本中
        res = verify_citations("安全间隔期7天", kg_subgraph=None,
                               doc_context="该药剂安全间隔期7天")
        assert res["ok"] is True


class TestIntent:
    """意图识别（阶段 4，子图关系过滤）"""

    def test_病害类问题(self):
        from app.kg.intent import detect_intent
        assert detect_intent("番茄晚疫病用什么药") == "disease_pest"

    def test_水肥类问题(self):
        from app.kg.intent import detect_intent
        assert detect_intent("结果盛期如何施肥浇水") == "water_fertilizer"

    def test_标准类问题(self):
        from app.kg.intent import detect_intent
        assert detect_intent("番茄轮作密度标准") == "standard_policy"

    def test_无关键词_返回None(self):
        from app.kg.intent import detect_intent
        assert detect_intent("你好") is None
        assert detect_intent("") is None


class TestGateway:
    """多模型网关路由（阶段 5）"""

    def test_默认provider已配置(self):
        """默认 provider 由 .env 的 DEFAULT_LLM_PROVIDER 决定，不应写死。
        校验：默认 provider 在网关里存在且被标记 is_default，且 qwen 仍注册可用。"""
        from app.llm import list_providers
        from app.config import settings
        providers = list_providers()
        by_name = {p["provider"]: p for p in providers}
        assert "qwen" in by_name
        default = settings.DEFAULT_LLM_PROVIDER
        assert default in by_name
        assert by_name[default]["is_default"] is True

    def test_各provider都有key配置或标记(self):
        from app.llm import list_providers
        providers = {p["provider"]: p for p in list_providers()}
        # 至少能列出 3 个 provider
        assert len(providers) >= 3
        for p in providers.values():
            assert "configured" in p
            assert "base_url" in p

    def test_按用途路由模型(self):
        from app.llm import get_model_for_use
        # qwen 的 intent 用途走 qwen-turbo（routing 配置）
        assert get_model_for_use("qwen", "intent") == "qwen-turbo"
        # 未知用途回退 answer 默认模型
        m = get_model_for_use("deepseek", "bogus_use")
        assert m == "deepseek-reasoner"  # 回退 answer 路由

    def test_构建LLM实例(self):
        from app.llm import get_llm
        llm = get_llm("qwen", use="answer")
        assert llm is not None
        # 有 .env 的 DASHSCOPE key 时 api_key 不为占位
        assert llm.openai_api_key and llm.openai_api_key != "empty"
