# -*- coding: utf-8 -*-
"""答案引用校验 — 高风险字段（剂量/PHI）溯源检查（阶段 4）

设计原则（对应方案「剂量/PHI 必须来自图谱或参考文档，LLM 不得自由生成」）：
  - 从 LLM 答案中提取出现的农药名 / 剂量 / 安全间隔期（PHI）
  - 对照【知识图谱子图】与【参考文档】中是否真的有这些值
  - 命中 → 通过；未命中 → 标记为"未溯源"，提示前端/人工复核

只做校验与标注，不阻断答案（安全侧保留，由调用方决定是否拦截）。
"""

import re
from typing import Any, Dict, List, Optional

# 剂量/PHI 提取正则（中文农技语境）
_PHI_RE = re.compile(r"(?:安全间隔期?|PHI)\s*[::]?\s*(\d+)\s*(?:天|日)")
_DOSE_RE = re.compile(r"(\d+)\s*(?:-|~|—)\s*(\d+)\s*(?:倍|倍液)|(\d+)\s*倍液|浓度\s*(\d+)\s*(?:倍|%|g/亩|mg/kg)")
_PESTICIDE_RE = re.compile(
    r"([一-龥]{2,8}(?:菌清|菌唑|菌酯|锰锌|霉素|灵|净|清|可湿|乳油|水剂|颗粒|悬浮|水分散))"
)


def _collect_kg_values(kg_subgraph: Optional[Dict[str, Any]]) -> Dict[str, set]:
    """从子图抽取合法的高风险值（PHI / 剂量 / 农药名）"""
    out: Dict[str, set] = {"phi": set(), "dose": set(), "pesticide": set()}
    if not kg_subgraph:
        return out
    for rel in kg_subgraph.get("relationships", []):
        props = rel.get("properties", {}) or {}
        if "phi_days" in props:
            out["phi"].add(str(props["phi_days"]))
        if "dose" in props:
            out["dose"].add(str(props["dose"]))
    for node in kg_subgraph.get("nodes", []):
        if str(node.get("label", "")).lower() == "pesticide":
            out["pesticide"].add(node.get("name", ""))
        for p in (node.get("properties", {}) or {}).items():
            if p[0] == "phi_days":
                out["phi"].add(str(p[1]))
    return out


def _collect_doc_values(context: str) -> Dict[str, set]:
    """从参考文档文本抽取出现的 PHI/剂量（字符串匹配兜底）"""
    out: Dict[str, set] = {"phi": set(), "dose": set(), "pesticide": set()}
    if not context:
        return out
    for m in _PHI_RE.finditer(context):
        out["phi"].add(m.group(1))
    for m in _DOSE_RE.finditer(context):
        vals = [g for g in m.groups() if g]
        out["dose"].update(vals)
    return out


def verify_citations(
    answer: str,
    kg_subgraph: Optional[Dict[str, Any]] = None,
    doc_context: Optional[str] = None,
) -> Dict[str, Any]:
    """
    校验答案中的高风险引用是否可溯源。

    返回：
      {
        "ok": bool,                 # 全部高风险值都能溯源时为 True
        "unverified": [ {...} ],    # 未溯源的值列表（kind: phi/dose）
        "kg_refs": [ "农药名/PHI" ],# 图谱侧溯源到的值
      }
    """
    kg_vals = _collect_kg_values(kg_subgraph)
    doc_vals = _collect_doc_values(doc_context or "")

    # 合法值 = 图谱 ∪ 文档
    legit_phi = kg_vals["phi"] | doc_vals["phi"]
    legit_dose = kg_vals["dose"] | doc_vals["dose"]

    unverified: List[Dict[str, Any]] = []

    # 校验答案里提到的 PHI
    for m in _PHI_RE.finditer(answer):
        if m.group(1) not in legit_phi:
            unverified.append({"kind": "phi", "value": m.group(1)})

    # 校验答案里提到的剂量
    for m in _DOSE_RE.finditer(answer):
        key = next((g for g in m.groups() if g), None)
        if key and key not in legit_dose:
            unverified.append({"kind": "dose", "value": key})

    return {
        "ok": not unverified,
        "unverified": unverified,
        "kg_refs": sorted(kg_vals["phi"]) + sorted(kg_vals["pesticide"]),
    }
