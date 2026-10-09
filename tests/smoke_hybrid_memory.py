"""Quick smoke test for the hybrid retrieval backend."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.lingxi_pet.long_term_memory import MemoryFact
from src.lingxi_pet.long_term_memory_hybrid import (
    HybridMemoryManager,
    SqliteFtsIndex,
    fts5_available,
    migrate_json_to_sqlite,
    rrf_fuse,
)


def main() -> None:
    print(f"FTS5 available: {fts5_available()}")
    uid = "unit_test_uid"
    state_dir = "."

    # direct index smoke test
    idx = SqliteFtsIndex(uid, state_dir=state_dir)
    samples = [
        ("用户喜欢草莓口味", "preference"),
        ("用户叫小明", "identity"),
        ("用户今天心情不好", "event"),
        ("用户爱吃火锅", "preference"),
        ("用户讨厌香菜", "preference"),
    ]
    for text, cat in samples:
        idx.upsert(MemoryFact(text=text, category=cat, weight=1.0))
    print(f"count after insert: {idx.count()}")
    print(f"BM25('草莓'): {[r[0] for r in idx.bm25_search('草莓', 5)][:3]}")
    print(f"BM25('小明'): {[r[0] for r in idx.bm25_search('小明', 5)][:3]}")

    # RRF sanity
    fused = rrf_fuse([["a", "b", "c", "d"], ["c", "a", "e"]], k0=60)
    print(f"RRF top: {sorted(fused.items(), key=lambda kv: -kv[1])[:5]}")

    # full HybridMemoryManager roundtrip
    cfg = type(
        "C",
        (),
        {
            "max_facts": 200,
            "recall_top_k": 8,
            "rrf_k0": 60,
            "embedding_model": "",
            "max_embed_facts": 500,
        },
    )()
    mgr = HybridMemoryManager(uid, cfg, state_dir=state_dir, mode="fts5")
    hits = mgr.search("草莓")
    print(f"Hybrid search('草莓'): {[(f.text, f.category) for f in hits]}")
    mgr.close()
    idx.close()

    # migration test
    os.makedirs(state_dir, exist_ok=True)
    json_path = os.path.join(state_dir, f"{uid}.json")
    with open(json_path, "w", encoding="utf-8") as f:
        f.write(
            '{"conf_uid":"unit_test_uid","facts":[{"text":"导入测试 1","category":"misc","weight":1.0,"id":"m1","added_at":"2026-01-01T00:00:00","hits":0,"last_hit_at":null}]}'
        )
    sqlite_path = f"{uid}.sqlite"
    n = migrate_json_to_sqlite(uid, json_path=json_path, sqlite_path=sqlite_path)
    print(f"migrate_json_to_sqlite (already migrated): {n}")
    try:
        os.remove(sqlite_path)
    except FileNotFoundError:
        pass
    n = migrate_json_to_sqlite(uid, json_path=json_path, sqlite_path=sqlite_path)
    print(f"migrate_json_to_sqlite (fresh): {n}")
    try:
        os.remove(sqlite_path)
    except FileNotFoundError:
        pass
    try:
        os.remove(json_path)
    except FileNotFoundError:
        pass


if __name__ == "__main__":
    main()
