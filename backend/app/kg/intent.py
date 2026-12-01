# -*- coding: utf-8 -*-
"""意图识别 — 关键词规则版（阶段 4，供子图关系过滤用）

后续可用 LLM 增强；当前基于关键词 + 同义词，覆盖三类意图：
  disease_pest / water_fertilizer / standard_policy
"""

from typing import Optional

# 意图关键词表（命中任一即归类）
_INTENT_KEYWORDS = {
    "disease_pest": [
        "病", "虫", "叶霉", "灰霉", "白粉", "晚疫", "早疫", "病毒", "蚜",
        "蓟马", "斑潜", "线虫", "落果", "烂果", "萎蔫", "枯", "死苗",
        "霜脲", "精甲霜", "代森锰", "恶霉", "吡虫", "啶虫", "阿维",
        "防治", "用药", "打药", "药剂", "杀菌", "杀虫",
    ],
    "water_fertilizer": [
        "水肥", "施肥", "浇", "水", "肥", "氮", "磷", "钾", "钙", "镁",
        "冲施", "滴灌", "叶面喷", "壮果", "坐果", "膨果", "肥水", "地膜",
    ],
    "standard_policy": [
        "标准", "规程", "规范", "轮作", "密度", "定植", "整枝", "吊蔓",
        "嫁接", "采收", "认证", "绿色", "有机", "面积", "产量", "效益",
    ],
}


def detect_intent(query: str) -> Optional[str]:
    """关键词意图识别：按命中数取最优意图；全不命中返回 None（子图不过滤）"""
    if not query:
        return None
    counts = {}
    for intent, kws in _INTENT_KEYWORDS.items():
        counts[intent] = sum(1 for kw in kws if kw in query)
    best = max(counts, key=lambda i: counts[i])
    if counts[best] == 0:
        return None
    return best
