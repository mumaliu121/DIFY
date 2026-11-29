# -*- coding: utf-8 -*-
"""
阶段 1 — 示例数据加载器

将 data/agri/ 下的示例数据加载进系统：
  1. 农业文档 (docs/*.md) → ChromaDB 向量索引（crop/growth_stage/doc_type 元数据）
  2. kg_seed.json → Neo4j 知识图谱（实体 + 三元组）
  3. 校验 golden_set.jsonl 可读

用法：
  cd backend
  python ../scripts/load_sample_data.py [--skip-docs] [--skip-kg] [--skip-neo4j]

说明：
  - 文档索引走现有 rag_service 管道（需 DASHSCOPE_API_KEY）
  - 图谱入库需 Neo4j（docker compose up -d neo4j）
  - 单独校验评测集：python ../scripts/load_sample_data.py --check-only
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGRI = ROOT / "data" / "agri"
DOCS = AGRI / "docs"
BACKEND = ROOT / "backend"

# 文档类型推断
def infer_doc_type(filename: str) -> str:
    if filename.startswith("pest_"):
        return "pest_disease"
    if filename.startswith("water_fert_"):
        return "water_fertilizer"
    if filename.startswith("standard_"):
        return "standard"
    if filename.startswith("weather_"):
        return "weather"
    if filename in ("soil_management.md", "rotation_plan.md"):
        return "soil"
    return "manual"

def infer_crop(filename: str) -> str:
    return "番茄"  # 冷启动作物：设施番茄

def infer_growth_stage(filename: str) -> str:
    if filename.startswith("water_fert_"):
        return filename[12:-3]  # water_fert_结果盛期.md → 结果盛期
    return None


def load_golden_set() -> int:
    """校验黄金评测集可读，返回条数"""
    path = AGRI / "eval" / "golden_set.jsonl"
    required = {"id", "question", "intent", "expected_keywords", "risk_level"}
    count = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            missing = required - set(rec.keys())
            if missing:
                raise ValueError(f"评测集记录 {rec.get('id')} 缺字段: {missing}")
            count += 1
    print(f"[check] 黄金评测集: {count} 条，字段完整")
    return count


def ingest_docs() -> int:
    """将农业文档索引进 ChromaDB（复用现有 rag_service 管道）"""
    sys.path.insert(0, str(BACKEND))
    import asyncio
    from app.database import async_session_factory, init_db
    from app.models.knowledge_document import KnowledgeDocument
    from app.services.rag_service import ingest_document

    async def run():
        await init_db()
        n = 0
        async with async_session_factory() as session:
            for md in sorted(DOCS.glob("*.md")):
                doc_type = infer_doc_type(md.name)
                crop = infer_crop(md.name)
                stage = infer_growth_stage(md.name)

                # 创建文档记录
                kb_doc = KnowledgeDocument(
                    filename=md.name,
                    file_type=md.suffix.lstrip("."),
                    file_size=md.stat().st_size,
                    chunk_count=0,
                    status="processing",
                    crop=crop,
                    growth_stage=stage,
                    doc_type=doc_type,
                    uploaded_by=1,
                )
                session.add(kb_doc)
                await session.flush()

                # 摄入（分块 + 向量索引 + 状态更新）
                await ingest_document(
                    file_path=str(md),
                    filename=md.name,
                    crop=crop,
                    kb_doc_id=kb_doc.id,
                    db=session,
                    growth_stage=stage,
                    doc_type=doc_type,
                )
                n += 1
                print(f"[ingest] {md.name} → doc_type={doc_type} crop={crop} stage={stage}")
            await session.commit()
        return n

    total = asyncio.run(run())
    print(f"[docs] ChromaDB 索引完成: {total} 篇")
    return total


def seed_neo4j() -> tuple:
    """将 kg_seed.json 写入 Neo4j"""
    sys.path.insert(0, str(BACKEND))
    from neo4j import GraphDatabase
    from app.config import settings

    seed = json.loads((AGRI / "kg_seed.json").read_text(encoding="utf-8"))

    driver = GraphDatabase.driver(
        settings.NEO4J_URI,
        auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
    )
    with driver.session() as session:
        # 建索引
        session.run(
            "CREATE INDEX entity_lookup IF NOT EXISTS "
            "FOR (e) ON (e.label, e.name)"
        )
        # 写实体
        for e in seed["entities"]:
            session.run(
                """
                MERGE (n {id: $id})
                SET n.label = $label, n.name = $name,
                    n.properties = $props, n.source = $source,
                    n.confidence = $conf, n.version = $ver
                """,
                id=e["id"], label=e["label"], name=e["name"],
                props=e.get("properties", {}), source=e.get("source", "seed"),
                conf=e.get("confidence", 0.9), ver=e.get("version", "1.0.0"),
            )
        # 写三元组
        for t in seed["triples"]:
            session.run(
                """
                MATCH (a {id: $src}), (b {id: $dst})
                MERGE (a)-[r:$rel]->(b)
                SET r.id = $tid, r.properties = $props,
                    r.source_doc_id = $sdoc, r.confidence = $conf, r.version = $ver
                """,
                src=t["source"], dst=t["target"], rel=t["relation"],
                tid=t["id"], props=t.get("properties", {}),
                sdoc=t.get("source_doc_id", "seed"),
                conf=t.get("confidence", 0.9), ver=t.get("version", "1.0.0"),
            )
        # 统计
        stats = session.run(
            "MATCH (n) RETURN count(n) AS nodes; "
            "MATCH ()-[r]->() RETURN count(r) AS rels;"
        ).data()
    driver.close()
    print(f"[kg] Neo4j 入库完成: 实体 {seed['stats']['entity_count']}，三元组 {seed['stats']['triple_count']}")
    print(f"[kg] Neo4j 实际: {stats}")
    return seed["stats"]["entity_count"], seed["stats"]["triple_count"]


def main():
    parser = argparse.ArgumentParser(description="AgriGraph 示例数据加载器")
    parser.add_argument("--check-only", action="store_true", help="只校验评测集与种子数据")
    parser.add_argument("--skip-docs", action="store_true", help="跳过 ChromaDB 文档索引")
    parser.add_argument("--skip-kg", action="store_true", help="跳过 Neo4j 图谱入库")
    args = parser.parse_args()

    print("=" * 50)
    print("阶段 1 数据加载")
    print("=" * 50)

    load_golden_set()
    seed = json.loads((AGRI / "kg_seed.json").read_text(encoding="utf-8"))
    print(f"[check] kg_seed.json: 实体 {len(seed['entities'])}，三元组 {len(seed['triples'])}")

    if args.check_only:
        return

    if not args.skip_docs:
        try:
            ingest_docs()
        except Exception as exc:
            print(f"[docs] 索引失败（需后端环境与 DASHSCOPE_API_KEY）: {exc}")
    if not args.skip_kg:
        try:
            seed_neo4j()
        except Exception as exc:
            print(f"[kg] Neo4j 入库失败（需 docker compose up -d neo4j）: {exc}")

    print("\n完成。下一步：阶段 2 知识图谱检索 / 阶段 3 RAG 增强")


if __name__ == "__main__":
    main()
