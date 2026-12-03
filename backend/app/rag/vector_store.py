# -*- coding: utf-8 -*-
"""向量存储 — ChromaDB 持久化，按嵌入模式隔离集合

集合命名：
  remote 嵌入 → agri_kb
  local  哈希嵌入 → agri_kb_local
两种嵌入维度不同（1536 vs 512），分开存避免维度冲突；
切换嵌入模式后需要重新摄入（scripts/load_sample_data.py --reset-docs）。
"""

from typing import Optional

from langchain_chroma import Chroma

from app.config import settings
from app.rag.embeddings import embedding_mode, get_embeddings

_vectorstore: Optional[Chroma] = None
_collection: Optional[str] = None


def collection_name() -> str:
    """当前嵌入模式对应的 Chroma 集合名"""
    base = settings.CHROMA_COLLECTION_NAME
    return f"{base}_local" if embedding_mode() == "local" else base


def get_vectorstore() -> Chroma:
    """获取 ChromaDB 向量存储实例（懒加载单例，模式切换时自动重建）"""
    global _vectorstore, _collection
    name = collection_name()
    if _vectorstore is None or _collection != name:
        _vectorstore = Chroma(
            collection_name=name,
            embedding_function=get_embeddings(),
            persist_directory=settings.CHROMA_PERSIST_DIR,
        )
        _collection = name
    return _vectorstore


def reset_vectorstore(delete_collection: bool = False) -> None:
    """重置向量存储实例。

    delete_collection=True 时同时删除底层集合（重建索引用，避免旧向量残留）。
    """
    global _vectorstore, _collection
    if delete_collection and _vectorstore is not None:
        try:
            _vectorstore.delete_collection()
        except Exception as exc:  # 集合不存在等情况忽略
            print(f"[VectorStore] 删除集合失败（可忽略）: {exc}")
    _vectorstore = None
    _collection = None


def collection_count() -> int:
    """当前集合内向量条数（探测用，异常时返回 -1）"""
    try:
        return get_vectorstore()._collection.count()
    except Exception as exc:
        print(f"[VectorStore] 集合计数失败: {exc}")
        return -1
