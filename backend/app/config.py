"""
应用配置管理 — 使用 pydantic-settings 从 .env 文件和环境变量加载配置
"""

from pydantic_settings import BaseSettings
from typing import List, Dict, Any, Optional
import os
import json


class Settings(BaseSettings):
    """应用全局配置"""

    # === 应用 ===
    APP_NAME: str = "AgriGraph Copilot"
    APP_VERSION: str = "2.0.0"
    DEBUG: bool = True

    # === 阿里云百炼 DashScope API（默认 LLM 提供商） ===
    DASHSCOPE_API_KEY: str = ""
    DASHSCOPE_API_BASE: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    LLM_MODEL: str = "qwen-plus"
    EMBEDDING_MODEL: str = "text-embedding-v2"
    LLM_TEMPERATURE: float = 0.3

    # === 多模型网关 ===
    # 支持 OpenAI 兼容接口：DeepSeek / 智谱 GLM / Qwen
    # 格式：JSON 字符串，键为 provider 名称
    LLM_PROVIDERS: str = json.dumps({
        "qwen": {
            "api_key": "",
            "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
            "default_model": "qwen-plus",
            "routing": {
                "intent": "qwen-turbo",
                "extract": "qwen-plus",
                "answer": "qwen-plus",
                "long_doc": "qwen-long"
            }
        },
        "deepseek": {
            "api_key": "",
            "base_url": "https://api.deepseek.com",
            "default_model": "deepseek-chat",
            "routing": {
                "intent": "deepseek-chat",
                "extract": "deepseek-chat",
                "answer": "deepseek-reasoner",
                "long_doc": "deepseek-chat"
            }
        },
        "zhipu": {
            "api_key": "",
            "base_url": "https://open.bigmodel.cn/api/paas/v4",
            "default_model": "glm-4-flash",
            "routing": {
                "intent": "glm-4-flash",
                "extract": "glm-4-flash",
                "answer": "glm-4-plus",
                "long_doc": "glm-4-long"
            }
        },
        "agnes": {
            "api_key": "",
            "base_url": "https://apihub.agnes-ai.com/v1",
            "default_model": "agnes-2.5-flash",
            "routing": {
                "intent": "agnes-2.5-flash",
                "extract": "agnes-2.5-flash",
                "answer": "agnes-3.0-flash",
                "long_doc": "agnes-3.0-flash"
            }
        }
    })
    DEFAULT_LLM_PROVIDER: str = "qwen"

    # === 数据库 ===
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/app.db"

    # === JWT ===
    JWT_SECRET: str = "change-this-to-a-random-string-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440  # 24小时

    # === ChromaDB ===
    CHROMA_PERSIST_DIR: str = "./data/chromadb"
    CHROMA_COLLECTION_NAME: str = "agri_kb"

    # === 知识图谱（Neo4j） ===
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "your_password"
    KG_ENABLE: bool = True

    # === Reranker ===
    RERANKER_MODEL: str = "BAAU/bge-reranker-v2-m3"
    RERANKER_DEVICE: str = "cpu"
    RERANKER_API_KEY: str = ""  # 如果使用 DashScope rerank API
    RERANKER_API_BASE: str = ""  # 如果使用 DashScope rerank API
    RERANK_TOP_K: int = 5

    # === RAG 参数 ===
    CHUNK_SIZE: int = 800
    CHUNK_OVERLAP: int = 100
    RETRIEVAL_TOP_K: int = 5
    RETRIEVAL_SCORE_THRESHOLD: float = 0.4
    CHAT_HISTORY_WINDOW: int = 10

    # === 混合检索 ===
    HYBRID_ENABLE: bool = True
    BM25_TOP_K: int = 20
    VECTOR_TOP_K: int = 20
    RRF_K: int = 60
    QUERY_REWRITE_ENABLE: bool = True

    # === 文件上传 ===
    MAX_UPLOAD_SIZE_MB: int = 50
    ALLOWED_EXTENSIONS: str = "txt,md,pdf,docx,csv,xlsx"

    # === CORS ===
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000,http://localhost:8501"

    # === Admin 种子数据 ===
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "123456"

    @property
    def allowed_extensions_list(self) -> List[str]:
        return [ext.strip() for ext in self.ALLOWED_EXTENSIONS.split(",")]

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",")]

    @property
    def llm_providers_dict(self) -> Dict[str, Dict[str, Any]]:
        """解析 LLM_PROVIDERS JSON 为 dict"""
        if not self.LLM_PROVIDERS:
            return {}
        try:
            return json.loads(self.LLM_PROVIDERS)
        except json.JSONDecodeError:
            return {}

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


# 全局单例
settings = Settings()
