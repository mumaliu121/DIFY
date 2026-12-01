# -*- coding: utf-8 -*-
"""
从农业 Markdown 文档自动抽取三元组（候选）并校验，输出 JSON 供人工复核后入图。

设计（对应方案「LLM 抽取只做候选，高风险字段白名单校验」）：
  文档 → 分块 → LLM 抽取候选三元组 → 规则校验（本体 + PHI/剂量白名单）
       → 输出 candidates.json（复核清单）
  复核通过后：python scripts/kg/review_to_seed.py 将合格项并入 kg_seed.json

用法：
  cd backend
  python ../scripts/kg/extract_from_docs.py --docs ../../data/agri/docs --out ../candidates.json

说明：
  - 依赖后端环境与 DASHSCOPE_API_KEY（默认 LLM 网关）
  - 默认对每篇文档的前 N 块执行（--max-chunks 控制，避免全量高成本）
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.kg import extractor, store  # noqa: E402
from app.rag.loader import load_document  # noqa: E402
from app.rag.splitter import get_text_splitter  # noqa: E402


def build_whitelists(seed: dict) -> tuple:
    """从种子登记数据构建 PHI/剂量白名单（高风险字段只认登记值）"""
    phi, dose = set(), set()
    for t in seed.get("triples", []):
        p = t.get("properties", {})
        if "phi_days" in p:
            phi.add(str(p["phi_days"]))
        if "dose" in p:
            dose.add(str(p["dose"]))
    return phi, dose


def main():
    parser = argparse.ArgumentParser(description="文档 → LLM 三元组候选抽取")
    parser.add_argument("--docs", required=True, help="农业文档目录")
    parser.add_argument("--out", required=True, help="输出候选 JSON")
    parser.add_argument("--max-chunks", type=int, default=4, help="每篇文档最多抽取块数")
    parser.add_argument("--min-confidence", type=float, default=0.6)
    parser.add_argument("--dry-run", action="store_true", help="不调 LLM，只演示管道")
    args = parser.parse_args()

    seed_path = ROOT / "data" / "agri" / "kg_seed.json"
    seed = json.loads(seed_path.read_text(encoding="utf-8")) if seed_path.exists() else {"triples": []}
    phi_wl, dose_wl = build_whitelists(seed)
    print(f"[extract] 白名单: PHI {len(phi_wl)} 个值，剂量 {len(dose_wl)} 个值")

    docs_dir = Path(args.docs).resolve()
    splitter = get_text_splitter()

    all_candidates = []
    for md in sorted(docs_dir.glob("*.md")):
        doc_id = f"doc:{md.name}"
        raw_docs = load_document(str(md))
        chunks = splitter.split_documents(raw_docs)[: args.max_chunks]
        if args.dry_run:
            print(f"[extract] dry-run: {md.name} → {len(chunks)} 块")
            continue
        for i, chunk in enumerate(chunks):
            text = chunk.page_content
            triples = extractor.extract_triples_from_text(
                text,
            )
            # 校验（高风险白名单）
            validated = extractor.validate_candidates(
                [
                    {
                        "head": t["head"],
                        "tail": t["tail"],
                        "relation": t["relation"],
                        "properties": t.get("properties", {}),
                        "confidence": t.get("confidence", 0),
                    }
                    for t in triples
                ],
                whitelist_phi=phi_wl,
                whitelist_dose=dose_wl,
                min_confidence=args.min_confidence,
            )
            for t in validated:
                t["source_doc_id"] = doc_id
                t["chunk_index"] = i
                all_candidates.append(t)
        print(f"[extract] {md.name}: 候选 {sum(1 for t in all_candidates if t['source_doc_id'] == doc_id)} 条")

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(all_candidates, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[extract] 共 {len(all_candidates)} 条候选 → {out_path}")
    print("[extract] 下一步：人工/规则复核后执行 scripts/kg/review_to_seed.py 并入 kg_seed")


if __name__ == "__main__":
    main()
