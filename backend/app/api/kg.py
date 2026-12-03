# -*- coding: utf-8 -*-
"""
知识图谱 API — 子图检索 / 实体查询 / 图谱统计

端点：
  GET /api/kg/health        图谱可用性探测（公开）
  GET /api/kg/entities?q=   实体搜索（登录）
  GET /api/kg/subgraph      实体子图（登录，?ids=a,b&hops=2&intent=）
  GET /api/kg/query         问题驱动子图（登录，?q=...&crop=...&intent=...）
  GET /api/kg/stats         图谱统计（admin）
"""

from fastapi import APIRouter, Depends, Query, HTTPException
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.core.dependencies import get_current_user, get_admin_user
from app.models.user import User
from app.kg import store, subgraph, entity_link
from app.schemas.answer import KGSubgraphResponse, KGEntityResponse, KGStatsResponse, KGHealthResponse

import asyncio

router = APIRouter(prefix="/api/kg", tags=["知识图谱"])


@router.get("/health", response_model=KGHealthResponse)
async def kg_health():
    """图谱可用性（Neo4j 是否连接 + 是否启用）"""
    available = await asyncio.to_thread(store.is_available)
    return KGHealthResponse(
        enabled=settings.KG_ENABLE,
        neo4j_available=available,
        message="ok" if available else "neo4j_unreachable: run `docker compose up -d neo4j`",
    )


@router.get("/entities", response_model=list)
async def kg_search_entities(
    q: str = Query(..., min_length=1),
    label: Optional[str] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
):
    """按名称模糊搜索实体"""
    if not await asyncio.to_thread(store.is_available):
        raise HTTPException(status_code=503, detail="Neo4j 不可用")
    rows = await asyncio.to_thread(store.find_entities, q, label, limit)
    return rows


@router.get("/subgraph")
async def kg_subgraph(
    ids: str = Query(..., description="逗号分隔的实体 id，如 crop_番茄,symptom_叶片发黄"),
    hops: int = Query(2, ge=1, le=3),
    intent: Optional[str] = Query(None, description="意图过滤关系类型: disease_pest/water_fertilizer/standard_policy"),
    limit: int = Query(120, ge=1, le=300),
    current_user: User = Depends(get_current_user),
):
    """取多个实体的 1-N 跳子图"""
    entity_ids = [x.strip() for x in ids.split(",") if x.strip()]
    if not entity_ids:
        raise HTTPException(status_code=400, detail="ids 不能为空")
    if not await asyncio.to_thread(store.is_available):
        raise HTTPException(status_code=503, detail="Neo4j 不可用")
    return await asyncio.to_thread(
        subgraph.get_subgraph_for_entities, entity_ids, hops, intent, limit
    )


@router.get("/query")
async def kg_query(
    q: str = Query(..., min_length=1, description="自然语言问题或关键词"),
    crop: Optional[str] = Query(None, description="作物（无实体命中时兜底种子）"),
    intent: Optional[str] = Query(None),
    hops: int = Query(2, ge=1, le=3),
    current_user: User = Depends(get_current_user),
):
    """
    问题驱动子图检索（GraphRAG 入口）：
    实体链接 → 1-2 跳子图 → 子图文本上下文。
    返回 subgraph + context（可直接喂 LLM）。
    """
    result = await subgraph.get_subgraph_for_query(q, crop=crop, intent=intent, hops=hops)
    result["context"] = subgraph.get_subgraph_as_context(result)
    return result


@router.get("/stats", response_model=KGStatsResponse)
async def kg_stats(current_user: User = Depends(get_admin_user)):
    """图谱统计"""
    if not await asyncio.to_thread(store.is_available):
        raise HTTPException(status_code=503, detail="Neo4j 不可用")
    stats = await asyncio.to_thread(store.get_stats)
    return KGStatsResponse(**stats)
