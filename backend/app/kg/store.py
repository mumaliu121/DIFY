# -*- coding: utf-8 -*-
"""
Neo4j 知识图谱存储层 — 单例 Driver + 约束初始化 + 批量读写

统一标签策略：节点 :Entity {id, label, name, properties}
             关系 :REL{type} {id, properties}
"""

from typing import Any, Dict, List, Optional, Tuple

from neo4j import GraphDatabase, Driver
from app.config import settings
from app.kg import schema

_driver: Optional[Driver] = None
_schema_ready = False


def get_driver() -> Driver:
    """获取 Neo4j Driver 单例"""
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
        )
    return _driver


def close_driver():
    global _driver, _schema_ready
    if _driver is not None:
        _driver.close()
        _driver = None
        _schema_ready = False


def init_schema() -> None:
    """建约束与索引（幂等）"""
    global _schema_ready
    if _schema_ready:
        return
    driver = get_driver()
    with driver.session() as session:
        for stmt in schema.CONSTRAINTS:
            session.run(stmt)
        for stmt in schema.INDEXES:
            session.run(stmt)
    _schema_ready = True


def is_available() -> bool:
    """探测 Neo4j 是否可连接（不抛异常）"""
    try:
        driver = get_driver()
        with driver.session() as session:
            session.run("RETURN 1")
        return True
    except Exception:
        return False


# ============================================================
# 批量读写
# ============================================================

# 保留属性名（与 Entity/REL 的内置属性冲突，摊平时需加前缀避开）
_RESERVED = {"id", "label", "name", "source", "confidence", "version", "type"}
_PFX = "p_"  # 摊平后实体/关系属性统一前缀，例如 p_phi_days


def _flatten_props(props: Dict[str, Any]) -> Dict[str, Any]:
    """把 properties dict 摊平成 Neo4j 标量属性（键加 p_ 前缀避开保留名）。

    Neo4j 属性值只能是基本类型或其数组，不能存嵌套 Map；
    因此不把整个 dict 存进一个属性列，而是逐项摊平。
    非标量值（dict/list）序列化为 JSON 字符串兜底。
    """
    import json

    out: Dict[str, Any] = {}
    for k, v in (props or {}).items():
        key = f"{_PFX}{k}" if k not in _RESERVED else f"{_PFX}{k}"
        if isinstance(v, (dict, list)):
            v = json.dumps(v, ensure_ascii=False)
        out[key] = v
    return out


def bulk_upsert_entities(entities: List[Dict[str, Any]]) -> int:
    """批量写入实体（MERGE by id，属性摊平存储）"""
    driver = get_driver()
    n = 0
    with driver.session() as session:
        for e in entities:
            # 摊平属性 → p_xxx
            flat = _flatten_props(e.get("properties", {}))
            # 基础 SET 子句
            base = ("SET node.label = $label, node.name = $name, "
                    "node.source = $source, node.confidence = $conf, node.version = $ver")
            extra = ", ".join(f"node.{k} = ${k}" for k in flat)
            cypher = (
                "MERGE (node:Entity {id: $id}) "
                + base + (f" , {extra}" if extra else "")
            )
            params = {
                "id": e["id"],
                "label": e["label"],
                "name": e["name"],
                "source": e.get("source", "seed"),
                "conf": e.get("confidence", 0.9),
                "ver": e.get("version", "1.0.0"),
            }
            params.update(flat)
            session.run(cypher, **params)
            n += 1
    return n


def bulk_upsert_triples(triples: List[Dict[str, Any]]) -> int:
    """批量写入三元组（MERGE 端点 + 关系，属性摊平存储）"""
    driver = get_driver()
    n = 0
    with driver.session() as session:
        for t in triples:
            flat = _flatten_props(t.get("properties", {}))
            base = ("SET r.source_doc_id = $sdoc, r.confidence = $conf, r.version = $ver, "
                    "r.source_label = a.label, r.target_label = b.label")
            extra = ", ".join(f"r.{k} = ${k}" for k in flat)
            cypher = (
                "MATCH (a:Entity {id: $src}), (b:Entity {id: $dst}) "
                "MERGE (a)-[r:REL {id: $tid, type: $rel}]->(b) "
                + base + (f" , {extra}" if extra else "")
                + " RETURN r"
            )
            params = {
                "src": t["source"],
                "dst": t["target"],
                "tid": t["id"],
                "rel": t["relation"],
                "sdoc": t.get("source_doc_id", "seed"),
                "conf": t.get("confidence", 0.9),
                "ver": t.get("version", "1.0.0"),
            }
            params.update(flat)
            # MATCH 端点不存在 → 无结果（跳过）；存在 → MERGE 写入并计数
            if session.run(cypher, **params).single():
                n += 1
    return n


def seed_graph(seed: Dict[str, Any]) -> Tuple[int, int]:
    """一次性入库 kg_seed.json（实体 + 三元组）"""
    init_schema()
    ent = bulk_upsert_entities(seed["entities"])
    tri = bulk_upsert_triples(seed["triples"])
    return ent, tri


# ============================================================
# 查询
# ============================================================

def find_entities(name_query: str, label: Optional[str] = None, limit: int = 10) -> List[Dict[str, Any]]:
    """按名称模糊查实体（实体链接的基础）

    label 大小写不敏感：本体里是 Crop/Disease/Pesticide 这类首字母大写，
    而前端下拉/调用方常传小写 crop/disease，此前精确匹配导致「选了类型就查不到」。
    """
    driver = get_driver()
    cypher = "MATCH (n:Entity) WHERE toLower(n.name) CONTAINS toLower($q)"
    params: Dict[str, Any] = {"q": name_query}
    if label:
        cypher += " AND toLower(n.label) = toLower($label)"
        params["label"] = label
    cypher += " RETURN n LIMIT $limit"
    params["limit"] = limit
    with driver.session() as session:
        result = session.run(cypher, **params)
        return [_row_to_entity(rec["n"]) for rec in result]


def get_subgraph(entity_ids: List[str], hops: int = 2, rel_types: Optional[List[str]] = None,
                 limit: int = 300) -> Dict[str, Any]:
    """取 1-N 跳子图，返回 {nodes, relationships}（可直接 JSON 序列化展示/喂 LLM）

    注意两个实现要点：
      - 节点用 nodes(p) 收集（变量长路径的中段节点也包含），避免关系引用的节点缺失
      - 关系过滤放在 UNWIND 之后按单条 rel 判断（变量长路径中 r.type 是列表，
        直接 r.type IN $rels 语义错误）
    """
    driver = get_driver()
    params: Dict[str, Any] = {"ids": entity_ids, "limit": limit}
    if rel_types:
        params["rels"] = rel_types

    if rel_types:
        # 带关系类型过滤：关系类型谓词放在 MATCH 的关系模式内（any()），
        # 变量长路径 + 顶层 WHERE 在 Neo4j 里语法非法（UNWIND 后不能再 WHERE 过滤 rel）
        pred = f"any(t IN relationships(p) WHERE t.type IN $rels)"
        node_cypher = f"""
        MATCH p = (a:Entity)-[rr:REL*1..{hops}]-(b:Entity)
        WHERE a.id IN $ids AND ({pred})
        UNWIND nodes(p) AS n
        RETURN DISTINCT n
        """
        rel_cypher = f"""
        MATCH p = (a:Entity)-[rr:REL*1..{hops}]-(b:Entity)
        WHERE a.id IN $ids AND ({pred})
        UNWIND relationships(p) AS rel
        WITH DISTINCT rel, startNode(rel) AS sn, endNode(rel) AS en
        WHERE rel.type IN $rels
        RETURN rel, sn, en
        LIMIT $limit
        """
    else:
        node_cypher = f"""
        MATCH p = (a:Entity)-[rr:REL*1..{hops}]-(b:Entity)
        WHERE a.id IN $ids
        UNWIND nodes(p) AS n
        RETURN DISTINCT n
        """
        rel_cypher = f"""
        MATCH p = (a:Entity)-[rr:REL*1..{hops}]-(b:Entity)
        WHERE a.id IN $ids
        UNWIND relationships(p) AS rel
        WITH DISTINCT rel, startNode(rel) AS sn, endNode(rel) AS en
        RETURN rel, sn, en
        LIMIT $limit
        """
    with driver.session() as session:
        node_rows = session.run(node_cypher, **params)
        rel_rows = session.run(rel_cypher, **params)

        # 去重节点（按业务 id）
        seen = set()
        uniq_nodes = []
        for rec in node_rows:
            nd = _row_to_entity(rec["n"])
            if nd["id"] is not None and nd["id"] not in seen:
                seen.add(nd["id"])
                uniq_nodes.append(nd)

        # 关系：rel + 完整端点节点（变量长路径里 UNWIND 出的关系只有 id，端点需单独取）
        rels = []
        for rec in rel_rows:
            rel = _row_to_rel(rec["rel"])
            sn = _row_to_entity(rec["sn"])
            en = _row_to_entity(rec["en"])
            rel["source_id"] = sn.get("id")
            rel["target_id"] = en.get("id")
            rel["source"] = sn.get("name")
            rel["target"] = en.get("name")
            rels.append(rel)
            if len(rels) >= limit:
                break

    return {"nodes": uniq_nodes[:limit], "relationships": rels}


def run_cypher(cypher: str, **params) -> List[Dict[str, Any]]:
    """通用 Cypher 查询，返回 node/rel dict 列表（Node/Relationship 已转 plain dict）"""
    driver = get_driver()
    with driver.session() as session:
        result = session.run(cypher, **params)
        out = []
        for rec in result:
            row: Dict[str, Any] = {}
            for k in rec:
                v = rec[k]
                # Node / Relationship → plain dict；普通值原样保留
                if hasattr(v, "id") and hasattr(v, "labels"):
                    row[k] = _row_to_entity(v)
                elif hasattr(v, "type") and hasattr(v, "start_node"):
                    row[k] = _row_to_rel(v)
                else:
                    row[k] = v
            out.append(row)
        return out


def _row_to_entity(node: Any) -> Dict[str, Any]:
    """neo4j Node / plain dict → 实体 dict（properties 由 p_* 摊平键重建）"""
    d = _to_plain_dict(node)
    return {
        "id": d.get("id"),
        "label": d.get("label"),
        "name": d.get("name"),
        "properties": _unflatten(d),
        "confidence": d.get("confidence"),
    }


def _row_to_rel(rel: Any) -> Dict[str, Any]:
    """neo4j Relationship / plain dict → 关系 dict

    Relationship 对象的 start_node/end_node 是 Node 属性（不在 dict() 输出里），
    需显式取出并展开。
    """
    d = _to_plain_dict(rel)
    # Relationship 专属：展开端点节点
    for attr, key in (("start_node", "start_node"), ("end_node", "end_node")):
        node = getattr(rel, attr, None)
        if node is not None:
            nd = _to_plain_dict(node)
            d[key] = nd
            d.setdefault("id", getattr(rel, "id", None))
    return {
        "id": d.get("id"),
        "type": d.get("type"),
        "source": (d.get("start_node") or {}).get("name"),
        "target": (d.get("end_node") or {}).get("name"),
        "source_id": (d.get("start_node") or {}).get("id"),
        "target_id": (d.get("end_node") or {}).get("id"),
        "properties": _unflatten(d),
        "confidence": d.get("confidence"),
    }


def _to_plain_dict(obj: Any) -> Dict[str, Any]:
    """把 neo4j Node/Relationship（或已是 dict）统一转成可用 dict。

    dict(Node)  → {element_id, id, labels, 各属性}
    dict(Rel)   → {element_id, id, type, 各属性}（不含端点，端点另取）
    """
    if isinstance(obj, (tuple, list)):
        obj = obj[0] if obj else {}
    if isinstance(obj, dict):
        return dict(obj)
    try:
        return dict(obj)
    except (TypeError, AttributeError):
        return {k: v for k, v in vars(obj).items() if not k.startswith("_")} if hasattr(obj, "__dict__") else {}


def _unflatten(record: Dict[str, Any]) -> Dict[str, Any]:
    """把摊平的 p_xxx 键还原成 properties dict（去掉 p_ 前缀）。

    兼容旧数据：若存在 properties（Map）直接返回其内容。
    """
    import json

    props: Dict[str, Any] = {}
    # 旧格式：直接存 Map
    legacy = record.get("properties")
    if isinstance(legacy, dict) and legacy:
        props.update(legacy)
    # 新格式：p_ 前缀摊平
    for k, v in record.items():
        if k.startswith(_PFX):
            key = k[len(_PFX):]
            # 摊平时把 dict/list 序列化成 JSON 字符串，读回时还原
            if isinstance(v, str):
                stripped = v.strip()
                if stripped.startswith("{") or stripped.startswith("["):
                    try:
                        v = json.loads(stripped)
                    except json.JSONDecodeError:
                        pass
            props[key] = v
    return props


def get_stats() -> Dict[str, Any]:
    """图谱统计：实体/三元组数量"""
    driver = get_driver()
    with driver.session() as session:
        ent = session.run("MATCH (n:Entity) RETURN count(n) AS c").single()["c"]
        tri = session.run("MATCH ()-[r:REL]->() RETURN count(r) AS c").single()["c"]
    return {"entity_count": ent, "triple_count": tri}


def get_node_detail(entity_id: str, hops: int = 2) -> Dict[str, Any]:
    """单实体详情 + 邻居（1-hop 关系）"""
    driver = get_driver()
    with driver.session() as session:
        row = session.run(
            "MATCH (n:Entity {id: $id}) RETURN n, labels(n) AS ls",
            id=entity_id,
        ).single()
        if row is None:
            return {}
        ent = _row_to_entity(row["n"])
        nbr = session.run(
            """
            MATCH (n:Entity {id: $id})-[r:REL]-(m:Entity)
            RETURN r AS rel, m.name AS other, m.label AS olabel
            LIMIT 50
            """,
            id=entity_id,
        )
        ent["neighbors"] = [
            {**_row_to_rel(r["rel"]), "other": r["other"], "other_label": r["olabel"]}
            for r in nbr
        ]
    return ent
