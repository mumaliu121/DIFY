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


def ingest_docs(reset: bool = False) -> int:
    """将农业文档索引进 ChromaDB（复用现有 rag_service 管道）

    reset=True 时先清空向量集合与农业示例文档记录（幂等重灌）。
    """
    sys.path.insert(0, str(BACKEND))
    import asyncio
    from sqlalchemy import select
    from app.database import async_session_factory, init_db
    from app.models.knowledge_document import KnowledgeDocument
    from app.services.rag_service import ingest_document

    async def run():
        await init_db()
        n = 0
        async with async_session_factory() as session:
            if reset:
                # 1) 清空向量集合（--- 会一并清掉人工上传文档的向量 ---）
                from app.rag.vector_store import reset_vectorstore

                reset_vectorstore(delete_collection=True)
                print("[reset] 已删除 ChromaDB 集合，将全量重建")
                # 2) 删除农业示例文档记录（crop=番茄）
                rows = (
                    await session.execute(
                        select(KnowledgeDocument).where(KnowledgeDocument.crop == "番茄")
                    )
                ).scalars().all()
                for row in rows:
                    await session.delete(row)
                await session.flush()
                print(f"[reset] 已清理 {len(rows)} 条农业示例文档记录")

            existing = {
                f for (f,) in (await session.execute(select(KnowledgeDocument.filename))).all()
            }

            for md in sorted(DOCS.glob("*.md")):
                doc_type = infer_doc_type(md.name)
                crop = infer_crop(md.name)
                stage = infer_growth_stage(md.name)

                if md.name in existing:
                    print(f"[skip] {md.name} 已在库中")
                    continue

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
    print(f"[docs] ChromaDB 索引完成: 本次 {total} 篇")

    # 汇总：集合名与向量条数
    try:
        from app.rag.vector_store import collection_count, collection_name

        print(f"[docs] 集合 {collection_name()} 现有向量 {collection_count()} 条")
    except Exception as exc:
        print(f"[docs] 集合统计失败（不影响入库）: {exc}")
    return total


def seed_neo4j() -> tuple:
    """将 kg_seed.json 写入 Neo4j（统一走 kg/store：幂等约束 + :Entity 统一标签）

    注意：不再用裸 Cypher 直接 MERGE——旧实现写入的节点没有 :Entity 标签、
    关系也不是 :REL 类型，导致 kg/store 的子图查询与实体链接全部查不到。
    """
    sys.path.insert(0, str(BACKEND))
    from app.kg import store

    seed = json.loads((AGRI / "kg_seed.json").read_text(encoding="utf-8"))
    ent, tri = store.seed_graph(seed)
    stats = store.get_stats()
    print(f"[kg] Neo4j 入库完成: 实体 {ent}，三元组 {tri}（种子文件含 {len(seed['entities'])} 实体 / {len(seed['triples'])} 三元组）")
    print(f"[kg] Neo4j 实际统计: {stats}")
    return ent, tri


def main():
    parser = argparse.ArgumentParser(description="AgriGraph 示例数据加载器")
    parser.add_argument("--check-only", action="store_true", help="只校验评测集与种子数据")
    parser.add_argument("--skip-docs", action="store_true", help="跳过 ChromaDB 文档索引")
    parser.add_argument("--skip-kg", action="store_true", help="跳过 Neo4j 图谱入库")
    parser.add_argument(
        "--reset-docs",
        action="store_true",
        help="先清空向量集合与农业示例文档记录再重灌（会清掉人工上传文档的向量）",
    )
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
            ingest_docs(reset=args.reset_docs)
        except Exception as exc:
            print(f"[docs] 索引失败（需可用的 embedding 或 EMBEDDING_PROVIDER=local）: {exc}")
    if not args.skip_kg:
        try:
            seed_neo4j()
        except Exception as exc:
            print(f"[kg] Neo4j 入库失败（需 docker compose up -d neo4j）: {exc}")

    print("\n完成。下一步：阶段 2 知识图谱检索 / 阶段 3 RAG 增强")


if __name__ == "__main__":
    main()
