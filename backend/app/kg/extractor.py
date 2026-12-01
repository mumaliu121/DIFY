# -*- coding: utf-8 -*-
"""
LLM 三元组抽取器 — 从文档/问答中提取 (head, relation, tail) 候选三元组

设计原则（对应方案「LLM 抽取只做候选，高风险字段必须规则/人工复核」）：
  - LLM 输出 JSON 三元组候选
  - 规则校验器过滤：
      * 实体类型必须在本体内（schema.is_valid_triple_shape）
      * 高风险字段（phi_days / dose）白名单校验——只保留在登记数据中出现过的值
      * 置信度低于阈值丢弃
  - 每条候选保留 source_doc_id / confidence / version，便于溯源与去重
"""

import json
import re
from typing import Any, Dict, List, Optional

from app.kg import schema
from app.config import settings

# === 抽取 Prompt ===
EXTRACT_PROMPT = """你是农业知识图谱三元组抽取器。
从【文本】中抽取结构化的 (头实体, 关系, 尾实体) 三元组。

## 实体类型（只能使用以下 label）
{labels}

## 关系类型（只能使用以下 relation）
{relations}

## 规则
1. 只抽取【文本】中明确出现或可直接推断的事实，不要臆测
2. 农药的剂量(dose)和安全间隔期(phi_days, 单位天)如果文本有则填，没有则留空，不要编造
3. 每条三元组给 confidence（0-1，直接陈述=0.9，推断=0.6）
4. 严格输出 JSON 数组，无其他内容

## 输出格式
[
  {{"head": {{"name": "番茄", "label": "Crop"}},
    "relation": "HAS_STAGE",
    "tail": {{"name": "结果盛期", "label": "GrowthStage"}},
    "properties": {{"note": "可选"}},
    "confidence": 0.9}}
]

【文本】
{text}"""


def build_extract_prompt(text: str, max_text_len: int = 3000) -> str:
    """构造抽取 Prompt"""
    labels = ", ".join(schema.ENTITY_LABELS)
    relations = ", ".join(schema.RELATION_TYPES.keys())
    return EXTRACT_PROMPT.format(
        labels=labels, relations=relations, text=text[:max_text_len]
    )


def _parse_json_array(raw: str) -> List[Dict[str, Any]]:
    """从 LLM 输出中提取 JSON 数组（容忍 ```json 包裹与前后杂讯）"""
    raw = raw.strip()
    # 去掉 markdown 代码块
    raw = re.sub(r"^```(json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    # 找到第一个 [ ... ]
    m = re.search(r"\[.*\]", raw, re.DOTALL)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
        return arr if isinstance(arr, list) else []
    except json.JSONDecodeError:
        return []


def validate_candidates(
    candidates: List[Dict[str, Any]],
    whitelist_phi: Optional[set] = None,
    whitelist_dose: Optional[set] = None,
    min_confidence: float = 0.6,
) -> List[Dict[str, Any]]:
    """
    规则校验 LLM 候选三元组，返回合格三元组。
    whitelist_phi / whitelist_dose：登记数据中的合法值集合（高风险白名单）。
    """
    valid: List[Dict[str, Any]] = []
    for c in candidates:
        if not isinstance(c, dict):
            continue
        head, tail, rel = c.get("head"), c.get("tail"), c.get("relation")
        if not head or not tail or not rel:
            continue
        if head.get("label") not in schema.ENTITY_LABELS:
            continue
        if tail.get("label") not in schema.ENTITY_LABELS:
            continue
        # 实体类型组合校验（已知关系的两端类型）
        if rel in schema.RELATION_TYPES:
            if not schema.is_valid_triple_shape(head["label"], rel, tail["label"]):
                continue
        conf = float(c.get("confidence", 0.0))
        if conf < min_confidence:
            continue

        props = dict(c.get("properties") or {})
        # 高风险字段白名单校验（剂量/PHI 只保留登记数据中的值）
        if whitelist_phi is not None and "phi_days" in props:
            v = props["phi_days"]
            ok = (str(v) in whitelist_phi) or (isinstance(v, int) and v in whitelist_phi)
            if not ok:
                props.pop("phi_days", None)  # 不合法则剥离该高风险字段
        if whitelist_dose is not None and "dose" in props:
            if str(props["dose"]) not in whitelist_dose:
                props.pop("dose", None)

        valid.append({
            "head": {"name": head.get("name"), "label": head["label"]},
            "tail": {"name": tail.get("name"), "label": tail["label"]},
            "relation": rel,
            "properties": props,
            "confidence": conf,
        })
    return valid


def extract_triples_from_text(text: str, llm=None) -> List[Dict[str, Any]]:
    """
    端到端：文本 → LLM 候选 → 规则校验 → 合格三元组。
    llm：可注入的 LLM 调用器（fn(prompt)->str），默认用网关默认模型。
    返回候选三元组（未入图），入图由 caller 负责。
    """
    prompt = build_extract_prompt(text)
    if llm is None:
        from app.rag.chain import get_llm
        raw = get_llm().invoke(prompt).content
    else:
        raw = llm(prompt)
    candidates = _parse_json_array(raw)
    return validate_candidates(candidates)


def to_seed_format(triples: List[Dict[str, Any]], source_doc_id: str,
                   version: str = "1.0.0") -> List[Dict[str, Any]]:
    """把校验后的三元组转成 kg_seed 入库格式（id 用 头_关系_尾 拼接去重）"""
    out = []
    for t in triples:
        tid = f"t_{t['head']['label']}_{t['head']['name']}_{t['relation']}_{t['tail']['name']}"
        out.append({
            "id": tid,
            "source": f"entity_{t['head']['name']}",
            "target": f"entity_{t['tail']['name']}",
            "relation": t["relation"],
            "properties": t.get("properties", {}),
            "source_doc_id": source_doc_id,
            "confidence": t.get("confidence", 0.8),
            "version": version,
        })
    return out
