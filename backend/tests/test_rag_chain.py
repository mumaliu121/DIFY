"""测试 RAG Chain 组件 — 农业提示模板、文档格式化、图谱上下文"""

import pytest
from langchain_core.documents import Document
from app.rag.chain import (
    format_docs_with_sources,
    format_kg_subgraph,
    SYSTEM_PROMPT,
)


class TestFormatDocs:
    """文档格式化 — format_docs_with_sources"""

    def test_单个文档_格式化正确(self):
        """场景：单个文档 → 返回带来源标记的上下文和来源列表"""
        doc = Document(
            page_content="晚疫病在低温多雨条件下高发，叶背出现白色霉层",
            metadata={
                "filename": "pest_late_blight.md",
                "chunk_index": 3,
                "crop": "番茄",
                "growth_stage": "结果盛期",
                "doc_id": "12#3",
            },
        )
        score = 0.92

        context, sources = format_docs_with_sources([(doc, score)])

        assert "[来源1: pest_late_blight.md]" in context
        assert "晚疫病在低温多雨条件下高发" in context
        assert len(sources) == 1
        assert sources[0]["filename"] == "pest_late_blight.md"
        assert sources[0]["similarity_score"] == 0.92
        assert sources[0]["chunk_index"] == 3
        assert sources[0]["crop"] == "番茄"
        assert sources[0]["doc_id"] == "12#3"

    def test_多个文档_全部编号和排序(self):
        """场景：多个文档 → 每个都有独立的来源编号"""
        docs = [
            (Document(page_content="内容A", metadata={"filename": "pest_late_blight.md", "chunk_index": 0}), 0.95),
            (Document(page_content="内容B", metadata={"filename": "pest_gray_mold.md", "chunk_index": 1}), 0.85),
            (Document(page_content="内容C", metadata={"filename": "water_fert_结果盛期.md", "chunk_index": 2}), 0.75),
        ]

        context, sources = format_docs_with_sources(docs)

        assert "[来源1: pest_late_blight.md]" in context
        assert "[来源2: pest_gray_mold.md]" in context
        assert "[来源3: water_fert_结果盛期.md]" in context
        assert len(sources) == 3
        assert sources[0]["similarity_score"] == 0.95
        assert sources[2]["similarity_score"] == 0.75

    def test_空文档列表_返回空字符串和空列表(self):
        """场景：空文档列表 → 返回空上下文和空来源"""
        context, sources = format_docs_with_sources([])

        assert context == ""
        assert sources == []

    def test_来源文本预览_截断正确(self):
        """场景：chunk 文本超过 300 字 → 预览截断到 300 字"""
        long_text = "A" * 500
        doc = Document(page_content=long_text, metadata={"filename": "pest_leaf_mold.md", "chunk_index": 0})

        _, sources = format_docs_with_sources([(doc, 0.9)])

        assert len(sources[0]["chunk_text"]) == 300  # 预览截断到 300

    def test_相似度分数_保留4位小数(self):
        """场景：浮点相似度分数 → 四舍五入到4位"""
        doc = Document(page_content="test", metadata={"filename": "pest_aphid.md", "chunk_index": 0})

        _, sources = format_docs_with_sources([(doc, 0.12345678)])

        assert sources[0]["similarity_score"] == 0.1235

    def test_缺少元数据_使用默认值(self):
        """场景：文档缺少部分元数据 → 使用默认值填充"""
        doc = Document(page_content="test content", metadata={})

        _, sources = format_docs_with_sources([(doc, 0.8)])

        assert sources[0]["filename"] == "未知文件"
        assert sources[0]["crop"] is None
        assert sources[0]["growth_stage"] is None
        assert sources[0]["chunk_index"] == 0


class TestFormatKgSubgraph:
    """图谱子图格式化 — format_kg_subgraph"""

    def test_空子图_返回占位(self):
        assert format_kg_subgraph({}) == "(无相关图谱数据)"
        assert format_kg_subgraph(None) == "(无相关图谱数据)"

    def test_完整子图_包含节点和关系(self):
        subgraph = {
            "nodes": [
                {"label": "Disease", "name": "晚疫病", "properties": {"type": "disease"}},
            ],
            "relationships": [
                {"source": "晚疫病", "type": "TREATED_BY", "target": "霜脲锰锌"},
            ],
        }
        text = format_kg_subgraph(subgraph)
        assert "晚疫病" in text
        assert "TREATED_BY" in text
        assert "霜脲锰锌" in text


class TestSystemPrompt:
    """系统提示词 — 设施番茄农技助手"""

    def test_系统提示词_包含关键规则(self):
        """场景：提示词包含农业助手约束与双上下文占位符"""
        assert "设施番茄" in SYSTEM_PROMPT
        assert "参考文档" in SYSTEM_PROMPT
        assert "知识图谱" in SYSTEM_PROMPT
        assert "{context}" in SYSTEM_PROMPT
        assert "{kg_context}" in SYSTEM_PROMPT

    def test_提示词_限制不编造信息(self):
        """场景：提示词明确要求不编造信息"""
        assert "不得编造" in SYSTEM_PROMPT or "不要编造" in SYSTEM_PROMPT

    def test_提示词_农药剂量约束(self):
        """场景：高风险字段（剂量/安全间隔期）必须来自图谱或文档"""
        assert "安全间隔期" in SYSTEM_PROMPT

    def test_提示词_JSON输出约束(self):
        """场景：输出结构化 JSON，含 evidence 与 risk_level"""
        assert "evidence" in SYSTEM_PROMPT
        assert "risk_level" in SYSTEM_PROMPT
