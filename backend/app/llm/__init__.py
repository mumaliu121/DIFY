# -*- coding: utf-8 -*-
"""多模型网关 — provider 路由 + 意图路由 + API key 注入（阶段 5）

设计：
  - 所有 provider 均为 OpenAI 兼容接口（Qwen/DeepSeek/智谱 GLM），统一走 langchain-openai
  - 配置来自 config.py LLM_PROVIDERS（JSON）+ DEFAULT_LLM_PROVIDER
  - API key 注入优先级：环境变量（*_API_KEY）> .env 中该 provider 配置的 api_key > 默认 DASHSCOPE_API_KEY（仅 qwen 兜底）
  - 按用途（intent/extract/answer/long_doc）路由到 provider 配置的 routing 模型

对外统一入口：
  - get_llm(provider, use, streaming) -> ChatOpenAI
  - get_default_llm() -> ChatOpenAI
  - list_providers() -> 已配置且可用的 provider 名称列表（无 key 的标记为未配置）
"""

from typing import Any, Dict, List, Optional

from langchain_openai import ChatOpenAI

from app.config import settings

# 用途别名 → 默认 model 选择键（provider 未配 routing 时用 default_model）
_VALID_USES = ("intent", "extract", "answer", "long_doc")

# API key 环境变量名（按 provider）
_PROVIDER_KEY_ENV = {
    "qwen": "DASHSCOPE_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "zhipu": "ZHIPU_API_KEY",
    "agnes": "AGNES_API_KEY",
}


def _resolve_api_key(provider: str, cfg: Dict[str, Any]) -> str:
    """按优先级解析 provider 的 API key。

    顺序：
      1. 环境变量 / Settings 字段（*_API_KEY，来自 .env 或 process env）
      2. provider 配置内联的 api_key（LLM_PROVIDERS JSON）
      3. qwen 兜底 DASHSCOPE_API_KEY
    说明：AGNES/DEEPSEEK/ZHIPU 的 key 已声明为 Settings 字段（见 config.py），
    .env 加载后存于 settings，这里直接读，避免依赖 pydantic 是否导出到 OS env。
    """
    import os

    env_name = _PROVIDER_KEY_ENV.get(provider)
    if env_name:
        # 优先 Settings 字段（.env 已解析进 settings）
        settings_val = getattr(settings, env_name, "")
        if settings_val:
            return settings_val
        env_val = os.environ.get(env_name) or _env_from_dotenv(env_name)
        if env_val:
            return env_val
    # provider 配置内联的 api_key（来自 LLM_PROVIDERS JSON 或 .env 覆盖）
    if cfg.get("api_key"):
        return cfg["api_key"]
    # qwen 兜底用 .env 的 DASHSCOPE_API_KEY
    if provider == "qwen" and settings.DASHSCOPE_API_KEY:
        return settings.DASHSCOPE_API_KEY
    return ""


def _env_from_dotenv(name: str) -> Optional[str]:
    """从 .env 文件读环境变量（不依赖 python-dotenv 全局加载，按 key 精确查）"""
    import os

    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env")
    try:
        with open(env_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                if k.strip() == name:
                    return v.strip()
    except OSError:
        return None
    return None


def get_provider_config(provider: Optional[str] = None) -> Dict[str, Any]:
    """获取 provider 配置；None → 默认 provider"""
    providers = settings.llm_providers_dict
    name = provider or settings.DEFAULT_LLM_PROVIDER
    cfg = dict(providers.get(name, {}))
    # 默认兜底：未知 provider 用 Qwen 默认值
    if not cfg.get("base_url"):
        cfg["base_url"] = settings.DASHSCOPE_API_BASE
    if not cfg.get("default_model"):
        cfg["default_model"] = settings.LLM_MODEL
    return cfg


def get_model_for_use(provider: Optional[str] = None, use: str = "answer") -> str:
    """按用途取模型名（routing > default_model > 全局 LLM_MODEL）"""
    if use not in _VALID_USES:
        use = "answer"
    cfg = get_provider_config(provider)
    routing = cfg.get("routing") or {}
    return routing.get(use) or cfg.get("default_model") or settings.LLM_MODEL


def list_providers() -> List[Dict[str, Any]]:
    """列出所有 provider 配置状态（含是否有可用 key）"""
    providers = settings.llm_providers_dict
    out = []
    for name in providers:
        cfg = get_provider_config(name)
        key = _resolve_api_key(name, cfg)
        out.append({
            "provider": name,
            "model": cfg.get("default_model") or settings.LLM_MODEL,
            "base_url": cfg.get("base_url") or "",
            "configured": bool(key),
            "is_default": name == settings.DEFAULT_LLM_PROVIDER,
        })
    return out


def get_llm(
    provider: Optional[str] = None,
    use: str = "answer",
    streaming: bool = True,
    temperature: Optional[float] = None,
) -> ChatOpenAI:
    """
    获取指定 provider + 用途的 ChatOpenAI 实例。

    无可用 key 时仍返回实例（调用会失败），由调用方决定是否降级；
    需要严格校验可用性的场景用 list_providers() / is_provider_available()。
    """
    cfg = get_provider_config(provider)
    model = get_model_for_use(provider, use)
    provider_norm = provider or settings.DEFAULT_LLM_PROVIDER
    api_key = _resolve_api_key(provider_norm, cfg)
    return ChatOpenAI(
        model=model,
        api_key=api_key or "empty",  # 空 key 也传占位，避免 OpenAI SDK 报错
        base_url=cfg.get("base_url") or settings.DASHSCOPE_API_BASE,
        temperature=settings.LLM_TEMPERATURE if temperature is None else temperature,
        streaming=streaming,
    )


def get_default_llm(streaming: bool = True, use: str = "answer") -> ChatOpenAI:
    """默认 provider 的 LLM（替代 chain.get_llm）"""
    return get_llm(None, use=use, streaming=streaming)


def is_provider_available(provider: Optional[str] = None) -> bool:
    """该 provider 是否有可用 API key"""
    cfg = get_provider_config(provider)
    return bool(_resolve_api_key(provider or settings.DEFAULT_LLM_PROVIDER, cfg))


def get_llm_by_provider(provider: str, streaming: bool = True) -> ChatOpenAI:
    """向后兼容入口：chain.get_llm_by_provider 调用此函数"""
    return get_llm(provider, use="answer", streaming=streaming)
