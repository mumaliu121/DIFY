# -*- coding: utf-8 -*-
"""
实体链接 — 从用户问题/文档中识别图谱实体

两级策略：
  1. 精确/模糊名称匹配（查 Neo4j，快、确定性高）
  2. 症状关键词扫描（从症状库中扫出问题中出现的症状词）
阶段 5 可用 LLM 增强（意图 + 实体联合识别）。
"""

from typing import Any, Dict, List, Optional

from app.kg import store, schema


def extract_keywords_from_query(query: str) -> List[str]:
    """粗粒度分词：中英文混合切分。

    策略（确定性、无分词库）：
      - 英文/数字连续段整体作为 token
      - 中文段输出 2/3/4 字 n-gram 滑窗（覆盖「番茄」「叶片发黄」等词根与词组）
    实体链接时这些 token 会逐一到 Neo4j 名称库匹配，命中即收录。
    """
    import re

    tokens: List[str] = []
    segs = re.findall(r"[一-龥]+|[a-zA-Z0-9]+", query)
    for seg in segs:
        if seg[0].isascii():
            if len(seg) >= 2:  # 单字母/单数字不作 token
                tokens.append(seg)
            continue
        length = len(seg)
        for n in (2, 3, 4):
            for i in range(length - n + 1):
                tokens.append(seg[i : i + n])
    # 去重保序
    seen = set()
    out = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def link_entities_from_query(
    query: str,
    labels: Optional[List[str]] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """
    从查询文本中链接图谱实体。
    返回命中的实体列表（含 matched_by: 'name' | 'symptom_scan'）。
    """
    tokens = extract_keywords_from_query(query)
    found: Dict[str, Dict[str, Any]] = {}

    # 1. 按 token 精确匹配实体名
    for tok in tokens:
        rows = store.find_entities(tok, label=None, limit=5)
        for r in rows:
            if labels and r["label"] not in labels:
                continue
            if r["name"] == tok or tok in r["name"] or r["name"] in tok:
                r = dict(r)
                r["matched_by"] = "name"
                r["match_token"] = tok
                found[r["id"]] = r

    # 2. 症状扫描：问题中出现整句症状描述（如"叶片发黄"），扫 Symptom 库
    for tok in tokens:
        syms = store.find_entities(tok, label="Symptom", limit=5)
        for s in syms:
            if s["id"] not in found:
                s = dict(s)
                s["matched_by"] = "symptom_scan"
                s["match_token"] = tok
                found[s["id"]] = s

    return list(found.values())[:limit]


def resolve_symptoms_to_targets(symptom_entities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    症状 → 目标（病害/虫害）：走 HAS_SYMPTOM 关系反向查询。
    输入症状实体，输出关联的 Disease/Pest/PhysiologicalDisorder 节点。

    注意：store 统一用 :Entity 标签 + n.label 存类型，
    早期写法 `(t:Disease|Pest|...)` 在本体下永远匹配不到（死代码），这里按 label 判断。
    """
    ids = [s["id"] for s in symptom_entities]
    if not ids:
        return []
    return store.run_cypher(
        """
        MATCH (t:Entity)-[r:REL]->(s:Entity)
        WHERE s.id IN $ids
          AND r.type = 'HAS_SYMPTOM'
          AND t.label IN ['Disease', 'Pest', 'PhysiologicalDisorder']
        RETURN DISTINCT t
        """,
        ids=ids,
    )


def get_seed_entities_for_query(
    query: str,
    crop: Optional[str] = None,
    max_entities: int = 6,
) -> List[Dict[str, Any]]:
    """
    问答场景入口：从问题出发，取 1-2 跳子图的种子实体。
    命中实体 → 直接作为种子；无命中 → 用 crop 作为兜底种子。
    """
    entities = link_entities_from_query(query)
    if not entities and crop:
        crop_rows = store.find_entities(crop, label="Crop", limit=1)
        if crop_rows:
            entities = crop_rows
    return entities[:max_entities]
