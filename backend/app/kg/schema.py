# -*- coding: utf-8 -*-
"""
知识图谱本体定义 — AgriGraph Copilot

统一节点标签策略：所有实体用统一 Neo4j 标签 :Entity，
实体类型存在属性 n.label 中（便于跨类型查询与可视化）。
三元组用关系类型（Neo4j REL type）表达，三元组 id 存在 r.id。
"""

# === 实体类型（19 类） ===
ENTITY_LABELS = [
    "Crop",                # 作物
    "Variety",             # 品种
    "GrowthStage",         # 生育期
    "Disease",             # 病害（传染性）
    "Pest",                # 虫害
    "PhysiologicalDisorder",  # 生理性病害
    "Symptom",             # 症状
    "Pathogen",            # 病原体
    "Pesticide",           # 农药/制剂
    "ActiveIngredient",    # 有效成分
    "Fertilizer",          # 肥料
    "Nutrient",            # 养分
    "Soil",                # 土壤类型
    "Weather",             # 天气
    "Season",              # 季节
    "Region",              # 地区
    "Standard",            # 标准
    "Practice",            # 农艺措施
    "MonitoringDevice",    # 监测设备
]

# 高风险实体类型：其属性（剂量/PHI）必须来自登记数据，LLM 不可自由生成
HIGH_RISK_LABELS = {"Pesticide", "Fertilizer"}

# === 关系类型 ===
RELATION_TYPES = {
    "HAS_VARIETY":       ("Crop", "Variety"),
    "HAS_STAGE":         ("Crop", "GrowthStage"),
    "HAS_SYMPTOM":       ("Disease|Pest|PhysiologicalDisorder", "Symptom"),
    "CAUSES":            ("Pathogen", "Disease|Pest"),
    "TREATED_BY":        ("Disease|Pest|PhysiologicalDisorder", "Pesticide"),
    "PREVENTED_BY":      ("Disease|Pest", "Practice"),
    "HAS_SAFETY_INTERVAL": ("Pesticide", "Pesticide"),
    "REGISTERED_FOR":    ("Pesticide", "Crop"),
    "CONTAINS_INGREDIENT": ("Pesticide", "ActiveIngredient"),
    "ANTAGONISTIC_WITH": ("Pesticide", "Pesticide"),
    "APPLIES_TO":        ("Fertilizer", "GrowthStage"),
    "SUPPLIES":          ("Fertilizer", "Nutrient"),
    "PREDISPOSES":       ("Weather", "Disease|Pest"),
    "SEASONAL_RISK":     ("Weather", "GrowthStage"),
    "REGIONAL_RISK":     ("Weather", "Region"),
    "OCCURS_ON":         ("Symptom", "Crop"),
    "STAGE_PATTERNS":    ("Symptom", "GrowthStage"),
    "SUITABLE_PERIOD":   ("Variety", "GrowthStage"),
    "COVERS":            ("Standard", "Practice"),
    "GUIDES_STAGE":      ("Standard", "GrowthStage"),
    "ROTATES_WITH":      ("Crop", "Crop"),
    "CULTIVATES":        ("Region", "Crop"),
    "IN_SEASON":         ("Season", "GrowthStage"),
    "MONITORS":          ("MonitoringDevice", "Disease|Pest"),
    "DOSE_SCHEDULED":    ("Pesticide", "GrowthStage"),
}

# 关系允许的属性（校验用）
RELATION_PROPS = {
    "TREATED_BY": ["crop", "tier", "dose", "phi_days", "risk_level"],
    "HAS_SAFETY_INTERVAL": ["phi_days", "risk"],
    "REGISTERED_FOR": ["dose", "phi_days", "risk_level"],
    "ANTAGONISTIC_WITH": ["note"],
    "APPLIES_TO": ["rate", "soil", "fertilizer_type"],
    "PREDISPOSES": [],
    "ROTATES_WITH": ["years"],
    "DOSE_SCHEDULED": ["target", "phase"],
    "SEASONAL_RISK": ["risk"],
    "REGIONAL_RISK": ["note"],
}

# 高风险字段：只允许从登记数据（kg_seed 精选条目 / 人工复核）写入
HIGH_RISK_FIELDS = {"phi_days", "dose"}

# === Neo4j 约束与索引 ===
CONSTRAINTS = [
    "CREATE CONSTRAINT entity_unique IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT rel_unique IF NOT EXISTS FOR ()-[r:REL]-() REQUIRE r.id IS UNIQUE",
]

INDEXES = [
    "CREATE INDEX entity_name_lookup IF NOT EXISTS FOR (n:Entity) ON (n.name)",
    "CREATE INDEX entity_label_lookup IF NOT EXISTS FOR (n:Entity) ON (n.label)",
    "CREATE INDEX entity_type_name IF NOT EXISTS FOR (n:Entity) ON (n.label, n.name)",
]


def is_valid_triple_shape(head_label: str, relation: str, tail_label: str) -> bool:
    """校验三元组的实体类型组合是否在本体内"""
    spec = RELATION_TYPES.get(relation)
    if spec is None:
        return False
    head_ok = head_label in spec[0].split("|")
    tail_ok = tail_label in spec[1].split("|")
    return head_ok and tail_ok


def allowed_relation_props(relation: str) -> set:
    """返回某关系允许的属性名集合（未定义的关系允许任意属性）"""
    if relation in RELATION_PROPS:
        return set(RELATION_PROPS[relation])
    return set()
