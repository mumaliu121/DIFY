# -*- coding: utf-8 -*-
"""
子图检索 — 问答场景的 GraphRAG 入口

流程：
  问题/实体 → 实体链接（entity_link） → 1-2 跳子图（store.get_subgraph）
  → 可选：按意图过滤关系类型（病害走 TREATED_BY/PREDISPOSES，水肥走 APPLIES_TO/SUPPLIES）
  → 子图 dict（可 JSON 序列化，供 chain.py 的 format_kg_subgraph 或前端可视化）
"""

import asyncio
from typing import Any, Dict, List, Optional

from app.kg import entity_link, store, schema
from app.config import settings

# 意图 → 优先关系类型（未命中意图时不带过滤）
INTENT_REL_TYPES: Dict[str, List[str]] = {
    "disease_pest": ["TREATED_BY", "HAS_SYMPTOM", "PREDISPOSES", "PREVENTED_BY",
                     "HAS_SAFETY_INTERVAL", "REGISTERED_FOR", "CAUSES", "ANTAGONISTIC_WITH"],
    "water_fertilizer": ["APPLIES_TO", "SUPPLIES", "DOSE_SCHEDULED", "STAGE_PATTERNS"],
    "standard_policy": ["COVERS", "GUIDES_STAGE", "ROTATES_WITH"],
}


def _intent_rel_types(intent: Optional[str]) -> Optional[List[str]]:
    if not intent:
        return None
    return INTENT_REL_TYPES.get(intent)


def get_subgraph_for_entities(
    entity_ids: List[str],
    hops: int = 2,
    intent: Optional[str] = None,
    limit: int = 120,
) -> Dict[str, Any]:
    """同步子图检索（供 API/前端；异步场景用 get_subgraph_for_query）"""
    if not entity_ids:
        return {"nodes": [], "relationships": [], "seeded": False}

    rel_types = _intent_rel_types(intent)
    sub = store.get_subgraph(entity_ids, hops=hops, rel_types=rel_types, limit=limit)
    sub["seeded"] = True
    sub["seed_ids"] = entity_ids
    return sub


async def get_subgraph_for_query(
    question: str,
    crop: Optional[str] = None,
    intent: Optional[str] = None,
    hops: int = 2,
) -> Dict[str, Any]:
    """
    问答入口（异步，不阻塞事件循环）。
    Neo4j 驱动为同步 API，用 to_thread 包装。
    不可用时返回空子图（优雅降级，RAG 仍可工作）。
    """
    if not settings.KG_ENABLE:
        return {"nodes": [], "relationships": [], "seeded": False, "reason": "kg_disabled"}

    if not store.is_available():
        return {"nodes": [], "relationships": [], "seeded": False, "reason": "neo4j_unavailable"}

    seeds = entity_link.get_seed_entities_for_query(question, crop=crop)
    seed_ids = [s["id"] for s in seeds]
    if not seed_ids:
        return {"nodes": [], "relationships": [], "seeded": False, "reason": "no_entities"}

    sub = await asyncio.to_thread(
        get_subgraph_for_entities, seed_ids, hops, intent,
    )
    sub["seed_entities"] = seeds
    return sub


def get_subgraph_as_context(subgraph: Dict[str, Any], max_nodes: int = 40,
                            max_rels: int = 60) -> str:
    """子图 → LLM 可读的紧凑文本上下文（供 GraphRAG 融合）"""
    lines: List[str] = []

    lines.append("## 图谱节点")
    for n in subgraph.get("nodes", [])[:max_nodes]:
        prop_items = [
            f"{k}={v}" for k, v in (n.get("properties") or {}).items()
            if k in ("phi_days", "dose", "risk_level", "type", "soil", "rate", "note")
        ]
        extra = " (" + ", ".join(prop_items) + ")" if prop_items else ""
        lines.append(f"- [{n.get('label')}] {n.get('name')}{extra}")

    lines.append("## 图谱关系")
    for r in subgraph.get("relationships", [])[:max_rels]:
        props = r.get("properties") or {}
        extra = ""
        if "phi_days" in props or "dose" in props or "risk_level" in props:
            extra = " [" + ", ".join(f"{k}={v}" for k, v in props.items()) + "]"
        lines.append(f"- {r.get('source')} -[:{r.get('type')}]-> {r.get('target')}{extra}")

    if not subgraph.get("relationships"):
        lines.append("(该子图暂无关系数据)")
    return "\n".join(lines)
