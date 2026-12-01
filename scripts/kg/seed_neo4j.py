# -*- coding: utf-8 -*-
"""
Neo4j 图谱入库脚本 — 把 data/agri/kg_seed.json 批量写入 Neo4j

用法：
  docker compose up -d neo4j            # 先起 Neo4j
  cd backend
  python ../scripts/kg/seed_neo4j.py

说明：
  - 幂等（MERGE by id），可重复执行
  - 先建约束/索引，再写实体，再写三元组
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.kg import store  # noqa: E402


def main():
    seed_path = ROOT / "data" / "agri" / "kg_seed.json"
    if not seed_path.exists():
        print(f"[seed] 未找到 {seed_path}，请先运行 scripts/generate_agri_data.py")
        return 1

    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    print(f"[seed] 加载 kg_seed.json: {seed['stats']['entity_count']} 实体，"
          f"{seed['stats']['triple_count']} 三元组")

    if not store.is_available():
        print("[seed] Neo4j 不可达。请执行：docker compose up -d neo4j")
        print(f"       连接配置: {__import__('app.config', from_list=['settings']).settings.NEO4J_URI}")
        return 2

    print("[seed] 初始化约束/索引 ...")
    store.init_schema()

    print("[seed] 写入实体 ...")
    ent = store.bulk_upsert_entities(seed["entities"])
    print(f"[seed] 实体写入 {ent} 条")

    print("[seed] 写入三元组 ...")
    tri = store.bulk_upsert_triples(seed["triples"])
    print(f"[seed] 三元组写入 {tri} 条（部分可能因端点缺失跳过）")

    stats = store.get_stats()
    print(f"[seed] Neo4j 当前: 实体 {stats['entity_count']}，三元组 {stats['triple_count']}")
    store.close_driver()
    print("[seed] 完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
