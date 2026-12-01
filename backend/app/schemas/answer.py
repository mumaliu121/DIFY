# -*- coding: utf-8 -*-
"""
KG 与答案相关 Pydantic schemas
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Any, Dict


# === KG 端点 ===

class KGHealthResponse(BaseModel):
    enabled: bool
    neo4j_available: bool
    message: Optional[str] = None


class KGEntityResponse(BaseModel):
    id: str
    label: str
    name: str
    properties: Dict[str, Any] = Field(default_factory=dict)
    confidence: Optional[float] = None


class KGStatsResponse(BaseModel):
    entity_count: int
    triple_count: int


class KGSubgraphResponse(BaseModel):
    nodes: List[Dict[str, Any]] = Field(default_factory=list)
    relationships: List[Dict[str, Any]] = Field(default_factory=list)
    seeded: bool = False
    seed_ids: Optional[List[str]] = None
    seed_entities: Optional[List[Dict[str, Any]]] = None
    reason: Optional[str] = None
    context: Optional[str] = None


# === GraphRAG 答案输出（阶段 4 使用） ===

class AnswerEvidence(BaseModel):
    """引用证据：文档片段引用 或 图谱三元组引用"""
    ref: str = Field(..., description='形如 "doc_id#chunk" 或 "KG:triple_id"')
    kind: str = Field(..., description="doc | kg")
    title: Optional[str] = None


class RagAnswerResponse(BaseModel):
    """结构化答案（LLM 输出 JSON 的解析目标）"""
    answer: str = Field(..., description="自然语言回答")
    evidence: List[AnswerEvidence] = Field(default_factory=list)
    risk_level: str = Field(..., description="low | medium | high")
    follow_up: List[str] = Field(default_factory=list)
    intent: Optional[str] = None
