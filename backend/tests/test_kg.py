# -*- coding: utf-8 -*-
"""KG 模块单元测试 — 本体校验 / 三元组抽取校验 / 子图格式化（纯函数，无需 Neo4j）"""

import pytest

from app.kg import schema, extractor, subgraph, entity_link


class TestSchema:
    """本体定义校验"""

    def test_关系类型两端合法(self):
        assert schema.is_valid_triple_shape("Crop", "HAS_STAGE", "GrowthStage")
        assert schema.is_valid_triple_shape("Disease", "HAS_SYMPTOM", "Symptom")
        assert schema.is_valid_triple_shape("Pesticide", "REGISTERED_FOR", "Crop")

    def test_关系类型两端非法(self):
        # Crop 不能作为 TREATED_BY 的头
        assert not schema.is_valid_triple_shape("Crop", "TREATED_BY", "Pesticide")
        # 未知关系
        assert not schema.is_valid_triple_shape("Crop", "BOGUS_REL", "Crop")

    def test_高风险字段集合(self):
        assert "phi_days" in schema.HIGH_RISK_FIELDS
        assert "dose" in schema.HIGH_RISK_FIELDS

    def test_约束语句幂等标记(self):
        assert all("IF NOT EXISTS" in c for c in schema.CONSTRAINTS)
        assert all("IF NOT EXISTS" in i for i in schema.INDEXES)


class TestExtractorParse:
    """LLM 输出 JSON 解析"""

    def test_解析裸JSON数组(self):
        raw = '[{"head": {"name": "番茄", "label": "Crop"}, "relation": "HAS_STAGE", ' \
              '"tail": {"name": "苗期", "label": "GrowthStage"}, "confidence": 0.9}]'
        arr = extractor._parse_json_array(raw)
        assert len(arr) == 1
        assert arr[0]["head"]["name"] == "番茄"

    def test_解析带markdown代码块(self):
        raw = '```json\n[{"head": {"name": "a", "label": "Crop"}, "relation": "HAS_STAGE", ' \
              '"tail": {"name": "b", "label": "GrowthStage"}, "confidence": 0.9}]\n```'
        arr = extractor._parse_json_array(raw)
        assert len(arr) == 1

    def test_非JSON返回空(self):
        assert extractor._parse_json_array("这段输出没有 JSON") == []
        assert extractor._parse_json_array("") == []

    def test_JSON对象包裹也能提取(self):
        raw = '前缀废话 [{"head": {"name": "x", "label": "Crop"}, "relation": "HAS_STAGE", ' \
              '"tail": {"name": "y", "label": "GrowthStage"}, "confidence": 0.8}] 后缀废话'
        arr = extractor._parse_json_array(raw)
        assert len(arr) == 1


class TestExtractorValidate:
    """候选三元组规则校验（高风险字段白名单）"""

    def _cand(self, head_label, head_name, rel, tail_label, tail_name, props=None, conf=0.9):
        return {
            "head": {"name": head_name, "label": head_label},
            "tail": {"name": tail_name, "label": tail_label},
            "relation": rel,
            "properties": props or {},
            "confidence": conf,
        }

    def test_合法三元组通过(self):
        c = [self._cand("Crop", "番茄", "HAS_STAGE", "GrowthStage", "苗期")]
        out = extractor.validate_candidates(c)
        assert len(out) == 1

    def test_非法实体类型丢弃(self):
        c = [self._cand("BogusLabel", "x", "HAS_STAGE", "GrowthStage", "苗期")]
        out = extractor.validate_candidates(c)
        assert out == []

    def test_两端类型不匹配丢弃(self):
        # Crop 不是 TREATED_BY 的合法头
        c = [self._cand("Crop", "番茄", "TREATED_BY", "Pesticide", "代森锰锌")]
        out = extractor.validate_candidates(c)
        assert out == []

    def test_低置信度丢弃(self):
        c = [self._cand("Crop", "番茄", "HAS_STAGE", "GrowthStage", "苗期", conf=0.3)]
        out = extractor.validate_candidates(c, min_confidence=0.6)
        assert out == []

    def test_高风险PHI白名单过滤(self):
        # phi_days=7 在白名单 → 保留；phi_days=99 不在 → 剥离
        c1 = [self._cand("Pesticide", "代森锰锌", "HAS_SAFETY_INTERVAL", "Pesticide", "代森锰锌",
                         props={"phi_days": 7})]
        out1 = extractor.validate_candidates(c1, whitelist_phi={"3", "5", "7", "10", "14", "21"})
        assert out1[0]["properties"]["phi_days"] == 7

        c2 = [self._cand("Pesticide", "代森锰锌", "HAS_SAFETY_INTERVAL", "Pesticide", "代森锰锌",
                         props={"phi_days": 99})]
        out2 = extractor.validate_candidates(c2, whitelist_phi={"3", "5", "7"})
        assert "phi_days" not in out2[0]["properties"]  # 非法 PHI 被剥离

    def test_转seed格式(self):
        c = [self._cand("Crop", "番茄", "HAS_STAGE", "GrowthStage", "苗期")]
        valid = extractor.validate_candidates(c)
        seed = extractor.to_seed_format(valid, source_doc_id="doc_1")
        assert seed[0]["source"] == "entity_番茄"
        assert seed[0]["target"] == "entity_苗期"
        assert seed[0]["relation"] == "HAS_STAGE"
        assert seed[0]["source_doc_id"] == "doc_1"


class TestSubgraphContext:
    """子图 → LLM 文本上下文（纯函数）"""

    def test_空子图(self):
        ctx = subgraph.get_subgraph_as_context({"nodes": [], "relationships": []})
        assert "图谱节点" in ctx
        assert "暂无关系数据" in ctx

    def test_含高风险属性的关系被标注(self):
        sub = {
            "nodes": [
                {"id": "pesticide_代森锰锌", "label": "Pesticide", "name": "代森锰锌",
                 "properties": {}},
                {"id": "node:late_blight", "label": "Disease", "name": "晚疫病",
                 "properties": {}},
            ],
            "relationships": [
                {"id": "t1", "type": "TREATED_BY", "source": "晚疫病", "target": "代森锰锌",
                 "properties": {"phi_days": 3, "dose": "600-800倍液", "risk_level": "low"}},
            ],
        }
        ctx = subgraph.get_subgraph_as_context(sub)
        assert "晚疫病" in ctx
        assert "TREATED_BY" in ctx
        assert "phi_days=3" in ctx

    def test_意图关系过滤表(self):
        assert "TREATED_BY" in subgraph.INTENT_REL_TYPES["disease_pest"]
        assert "APPLIES_TO" in subgraph.INTENT_REL_TYPES["water_fertilizer"]
        assert subgraph._intent_rel_types(None) is None
        assert subgraph._intent_rel_types("unknown_intent") is None


class TestEntityLinkKeywords:
    """查询关键词切分（纯函数）"""

    def test_中文词切分(self):
        toks = entity_link.extract_keywords_from_query("番茄叶片发黄怎么办")
        assert "番茄" in toks
        assert "叶片发黄" in toks

    def test_中英混合(self):
        toks = entity_link.extract_keywords_from_query("PHI 是多久 qwen")
        assert "PHI" in toks
        assert "qwen" in toks

    def test_单字不匹配(self):
        # 单个中文字符不作为 token（要求 >=2 字）
        toks = entity_link.extract_keywords_from_query("a 番茄 b")
        assert "a" not in toks
        assert "b" not in toks
        assert "番茄" in toks
