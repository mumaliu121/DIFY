# -*- coding: utf-8 -*-
"""嵌入模型 — 远端 OpenAI 兼容 API + 本地确定性哈希兜底

为什么需要本地兜底：
  本项目所有 provider（DashScope / Agnes）都是外部 HTTP 服务，key 失效时
  ChromaDB 无法写入任何向量 → 文档摄入、向量检索、BM25 语料全部为空，
  整个 RAG 链路「非 LLM 部分」也跟着不可用。
  因此这里提供一种**完全离线、确定性**的字符 n-gram 哈希嵌入，
  保证在没有任何 API key 的机器上也能完成索引与检索。

模式（settings.EMBEDDING_PROVIDER）：
  remote —— 只用远端 API，失败直接抛错
  local  —— 只用本地哈希嵌入
  auto   —— 先探测远端（短超时），不可用则回退 local（默认）

两种模式的向量维度不同（远端典型 1536，本地 512），因此
vector_store 会为 local 使用独立集合名，避免维度冲突。
"""

from __future__ import annotations

import hashlib
import re
import threading
from typing import List, Optional

from langchain_core.embeddings import Embeddings

from app.config import settings

# 本地兜底 / 远端 模式缓存（进程内单例）
_mode: Optional[str] = None
_instance: Optional["Embeddings"] = None
_lock = threading.Lock()

# 远端批量上限（DashScope 兼容接口单批 25 条）
_REMOTE_BATCH = 25

_ASCII_RE = re.compile(r"[a-zA-Z0-9_]+")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")


# ============================================================
# 远端：OpenAI 兼容 /embeddings
# ============================================================


class RemoteEmbeddings(Embeddings):
    """OpenAI 兼容 embeddings（DashScope compatible-mode / Agnes / 任意兼容网关）"""

    def __init__(self, model: str, api_key: str, base_url: str, timeout: int = 60):
        if not api_key:
            raise RuntimeError("未配置 embedding API key")
        from openai import OpenAI

        self.model = model
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)

    def _embed(self, texts: List[str]) -> List[List[float]]:
        out: List[List[float]] = []
        for i in range(0, len(texts), _REMOTE_BATCH):
            batch = texts[i : i + _REMOTE_BATCH]
            resp = self._client.embeddings.create(
                model=self.model, input=batch, encoding_format="float"
            )
            # 按 index 排序，保证与输入顺序一致
            data = sorted(resp.data, key=lambda d: d.index)
            out.extend([list(d.embedding) for d in data])
        return out

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        return self._embed(list(texts))

    def embed_query(self, text: str) -> List[float]:
        return self._embed([text])[0]


# ============================================================
# 本地：字符 n-gram 哈希嵌入（离线、确定性、零依赖）
# ============================================================


class LocalHashingEmbeddings(Embeddings):
    """确定性哈希嵌入：字符 1/2/3-gram → blake2b → 带符号累加 → L2 归一化。

    性质（够用即可）：
      - 完全离线、无模型文件、跨进程完全一致（同样文本→同样向量）
      - 对中文按字/双字/三字切分，词面重合度高的文本余弦相似度高
      - 不是语义嵌入，质量弱于神经模型；用于兜底检索 + BM25 融合
    """

    def __init__(self, dim: int = 512):
        self.dim = max(64, int(dim))

    def _tokens(self, text: str) -> List[str]:
        toks: List[str] = []
        for w in _ASCII_RE.findall(text):
            toks.append(w.lower())
        han = _HAN_RE.findall(text)
        for i, ch in enumerate(han):
            toks.append(ch)
            if i + 1 < len(han):
                toks.append(ch + han[i + 1])
            if i + 2 < len(han):
                toks.append(ch + han[i + 1] + han[i + 2])
        return toks

    def _embed_one(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        for tok in self._tokens(text or ""):
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            # 短 token 权重略高（「番茄」比三字组合更有区分度）
            weight = 1.0 / max(1, len(tok) - 1)
            vec[idx] += sign * weight
        norm = sum(v * v for v in vec) ** 0.5
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> List[float]:
        return self._embed_one(text)


# ============================================================
# 解析与探测
# ============================================================


def _remote_credentials() -> tuple[str, str]:
    """远端 embedding 的 (base_url, api_key)，缺省复用 DashScope 配置"""
    base = settings.EMBEDDING_API_BASE or settings.DASHSCOPE_API_BASE
    key = settings.EMBEDDING_API_KEY or settings.DASHSCOPE_API_KEY
    return base, key


def _build_remote() -> RemoteEmbeddings:
    base, key = _remote_credentials()
    return RemoteEmbeddings(
        model=settings.EMBEDDING_MODEL,
        api_key=key,
        base_url=base,
        timeout=max(30, settings.EMBEDDING_PROBE_TIMEOUT * 5),
    )


def _probe_remote(remote: RemoteEmbeddings) -> None:
    """短超时探测一次远端可用性（失败抛异常）"""
    import openai

    try:
        remote._client.with_options(timeout=settings.EMBEDDING_PROBE_TIMEOUT).embeddings.create(
            model=remote.model, input=["ping"], encoding_format="float"
        )
    except openai.AuthenticationError as exc:
        raise RuntimeError(f"embedding 鉴权失败: {exc}") from exc


def _resolve() -> "Embeddings":
    """按配置解析出可用的嵌入实现（进程内只解析一次）"""
    global _mode, _instance
    if _instance is not None:
        return _instance

    with _lock:
        if _instance is not None:
            return _instance

        provider = (settings.EMBEDDING_PROVIDER or "auto").strip().lower()

        if provider == "local":
            _instance = LocalHashingEmbeddings(settings.EMBEDDING_LOCAL_DIM)
            _mode = "local"
            print(f"[Embeddings] 使用本地哈希嵌入（dim={settings.EMBEDDING_LOCAL_DIM}）")
            return _instance

        if provider == "remote":
            _instance = _build_remote()
            _mode = "remote"
            print(f"[Embeddings] 使用远端嵌入：{settings.EMBEDDING_MODEL}")
            return _instance

        # auto：先探测远端，失败回退本地
        try:
            remote = _build_remote()
            _probe_remote(remote)
            _instance = remote
            _mode = "remote"
            print(f"[Embeddings] 远端嵌入可用：{settings.EMBEDDING_MODEL}")
        except Exception as exc:
            _instance = LocalHashingEmbeddings(settings.EMBEDDING_LOCAL_DIM)
            _mode = "local"
            print(
                f"[Embeddings] 远端嵌入不可用（{type(exc).__name__}: {str(exc)[:120]}）"
                f" → 回退本地哈希嵌入（dim={settings.EMBEDDING_LOCAL_DIM}，集合加后缀 _local）"
            )
        return _instance


def get_embeddings() -> "Embeddings":
    """获取嵌入实现（remote / local，按配置与可用性自动选择）"""
    return _resolve()


def embedding_mode(resolve: bool = True) -> str:
    """当前生效的嵌入模式：remote | local。

    resolve=False 时不触发远端探测（供状态接口使用，避免请求被探测阻塞）。
    """
    if resolve:
        _resolve()
    return _mode or "unresolved"


def embedding_dim() -> Optional[int]:
    """当前嵌入维度（local 已知；remote 未知时返回 None）"""
    if embedding_mode() == "local":
        return settings.EMBEDDING_LOCAL_DIM
    return None


def reset_embeddings() -> None:
    """重置解析结果（测试/切模式用）"""
    global _mode, _instance
    with _lock:
        _mode = None
        _instance = None
