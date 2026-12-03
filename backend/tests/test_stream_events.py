# -*- coding: utf-8 -*-
"""流式链路事件顺序与接线回归（无需真实 LLM / Neo4j）

用假 LLM + 假检索驱动 stream_rag_response，验证：
  1. 先发 sources / kg_subgraph，再发 token（LLM 失败时前端仍能看到检索结果）
  2. JSON 输出被解析成正文，不把 JSON 原样推给前端
  3. 引用校验拿到的是真实子图（剂量/PHI 可溯源）
  4. answer_meta / done 事件字段完整
"""

import pytest
from langchain_core.documents import Document


class _Chunk:
    def __init__(self, content):
        self.content = content


class _FakeLLM:
    """按片段吐出 JSON 答案（模拟大模型结构化输出）"""

    def __init__(self, pieces):
        self._pieces = pieces

    async def astream(self, messages):
        for p in self._pieces:
            yield _Chunk(p)


SUBGRAPH = {
    "nodes": [{"label": "Pesticide", "name": "霜脲锰锌", "properties": {}}],
    "relationships": [
        {"type": "TREATED_BY", "source": "晚疫病", "target": "霜脲锰锌",
         "properties": {"phi_days": 3, "dose": "600倍液"}},
    ],
}

DOCS = [
    (Document(page_content="晚疫病可用霜脲锰锌 600倍液，安全间隔期3天。",
              metadata={"filename": "pest_late_blight.md", "doc_id": "1#0", "chunk_index": 0}), 0.9),
]


async def _fake_retrieve_docs(question, crop, growth_stage):
    return DOCS


async def _fake_retrieve_kg(question, crop):
    return "## 图谱节点\n- Pesticide: 霜脲锰锌", SUBGRAPH, "disease_pest"


@pytest.mark.asyncio
async def test_事件顺序与引用校验(monkeypatch):
    from app.rag import chain

    pieces = [
        '```json\n{"answer": "晚疫病用霜脲锰锌 600倍液，安全间隔期3天。", ',
        '"risk_level": "medium", "evidence": ["1#0"], "follow_up": ["能否混用？"]}\n```',
    ]

    monkeypatch.setattr(chain, "_retrieve_docs", _fake_retrieve_docs)
    monkeypatch.setattr(chain, "_retrieve_kg", _fake_retrieve_kg)
    monkeypatch.setattr(chain, "get_default_llm", lambda streaming=True: _FakeLLM(pieces))

    events = [e async for e in chain.stream_rag_response("番茄晚疫病用什么药")]

    types = [e["type"] for e in events]
    assert types[0] == "sources"
    assert types[1] == "kg_subgraph"
    assert types[-2] == "answer_meta"
    assert types[-1] == "done"
    assert "token" in types

    # 推给前端的正文是解析后的 answer，而不是 JSON 原文
    streamed = "".join(e["content"] for e in events if e["type"] == "token")
    assert streamed.startswith("晚疫病用霜脲锰锌")
    assert "```" not in streamed and '"answer"' not in streamed

    # 引用校验：PHI=3 来自子图 → 可溯源
    citation = next(e["citation"] for e in events if e["type"] == "citation")
    assert citation["ok"] is True

    # 子图事件带出节点，前端可画图
    kg = next(e for e in events if e["type"] == "kg_subgraph")
    assert len(kg["subgraph"]["nodes"]) == 1
    assert kg["intent"] == "disease_pest"

    meta = next(e["meta"] for e in events if e["type"] == "answer_meta")
    assert meta["risk_level"] == "medium"
    assert meta["follow_up"] == ["能否混用？"]
    assert meta["parsed"] is True

    done = events[-1]
    assert done["full_response"].startswith("晚疫病用霜脲锰锌")


@pytest.mark.asyncio
async def test_纯文本输出不丢内容(monkeypatch):
    """模型没按 JSON 输出时，原文必须完整推流（不能被解析吞掉）"""
    from app.rag import chain

    monkeypatch.setattr(chain, "_retrieve_docs", _fake_retrieve_docs)
    monkeypatch.setattr(chain, "_retrieve_kg", _fake_retrieve_kg)
    monkeypatch.setattr(
        chain, "get_default_llm",
        lambda streaming=True: _FakeLLM(["番茄晚疫病", "建议用霜脲锰锌。"]),
    )

    events = [e async for e in chain.stream_rag_response("晚疫病")]
    streamed = "".join(e["content"] for e in events if e["type"] == "token")
    assert streamed == "番茄晚疫病建议用霜脲锰锌。"

    meta = next(e["meta"] for e in events if e["type"] == "answer_meta")
    assert meta["parsed"] is False


@pytest.mark.asyncio
async def test_LLM异常被翻译成可读错误(monkeypatch):
    from app.rag import chain

    class _Boom:
        async def astream(self, messages):
            raise RuntimeError("Error code: 401 - Invalid token")
            yield  # pragma: no cover

    monkeypatch.setattr(chain, "_retrieve_docs", _fake_retrieve_docs)
    monkeypatch.setattr(chain, "_retrieve_kg", _fake_retrieve_kg)
    monkeypatch.setattr(chain, "get_default_llm", lambda streaming=True: _Boom())

    with pytest.raises(RuntimeError) as exc:
        [e async for e in chain.stream_rag_response("晚疫病")]
    assert "鉴权失败" in str(exc.value)
