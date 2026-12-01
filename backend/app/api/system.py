"""
系统 API — 健康检查 + 多模型网关状态
"""

from fastapi import APIRouter
from app.config import settings

router = APIRouter(tags=["系统"])


@router.get("/api/health")
async def health_check():
    """健康检查 — 返回服务和 API 连接状态"""
    health = {
        "status": "healthy",
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "dashscope": "configured" if settings.DASHSCOPE_API_KEY else "not_configured",
        "chromadb": settings.CHROMA_PERSIST_DIR,
        "database": settings.DATABASE_URL.split("://")[0],
        "kg_enabled": settings.KG_ENABLE,
        "hybrid_enable": settings.HYBRID_ENABLE,
    }
    return health


@router.get("/api/system/providers")
async def llm_providers():
    """多模型网关状态 — 各 provider 是否配置了可用 API key（阶段 5）"""
    from app.llm import list_providers
    return {
        "default_provider": settings.DEFAULT_LLM_PROVIDER,
        "providers": list_providers(),
    }
