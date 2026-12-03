# -*- coding: utf-8 -*-
"""SQLite 轻量迁移 — 补齐阶段 0/1 新增的农业字段

背景：
  app.database.init_db() 用 Base.metadata.create_all，它**只建缺失的表**，
  不会给已存在的表加列。项目从电商版切换过来时，knowledge_documents 表
  仍停留在 product_category 时代，缺少 crop / growth_stage / doc_type，
  导致 /api/kb/* 全部 500（no such column: crop）。
  项目没有 alembic.ini，这里用一个幂等的最小迁移脚本补齐。

用法：
  cd backend && python ../scripts/migrate_db.py
  python ../scripts/migrate_db.py --db backend/data/app.db
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "backend" / "data" / "app.db"

# 表名 → [(列名, 列定义)]
MIGRATIONS: dict[str, list[tuple[str, str]]] = {
    "knowledge_documents": [
        ("crop", "VARCHAR(100)"),
        ("growth_stage", "VARCHAR(100)"),
        ("doc_type", "VARCHAR(50)"),
    ],
}


def existing_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def migrate(db_path: Path) -> int:
    """执行迁移，返回新增列数"""
    if not db_path.exists():
        raise SystemExit(f"数据库不存在: {db_path}")

    added = 0
    conn = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, cols in MIGRATIONS.items():
            if table not in tables:
                print(f"[skip] 表不存在: {table}（首次建表会由 create_all 生成完整结构）")
                continue
            have = existing_columns(conn, table)
            for name, ddl in cols:
                if name in have:
                    print(f"[ok]   {table}.{name} 已存在")
                    continue
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                print(f"[add]  {table}.{name} {ddl}")
                added += 1
        conn.commit()
    finally:
        conn.close()
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description="AgriGraph SQLite 最小迁移")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite 文件路径")
    args = parser.parse_args()

    db_path = Path(args.db)
    print(f"迁移目标: {db_path}")
    added = migrate(db_path)
    print(f"完成：新增 {added} 列")

    # 打印最终结构，便于核对
    conn = sqlite3.connect(db_path)
    try:
        for table in MIGRATIONS:
            if table in {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
                cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
                print(f"[schema] {table}: {', '.join(cols)}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
