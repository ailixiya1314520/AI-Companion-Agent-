"""
混合检索长期记忆后端（Hybrid retrieval long-term memory backend）。

设计目标（解决 ``long_term_memory.py`` 中纯关键词召回的召回率天花板）：

1. **关键词通道（永远启用）**：SQLite FTS5 + BM25 排序
   - Python 标准库 ``sqlite3`` 自带的 FTS5 引擎（编译时含 FTS5；不可用时降级为 LIKE）
   - 中文 / 数字 / 英文都参与分词（unicode61 tokenize）
2. **向量通道（可选）**：
   - 安装 ``sentence-transformers`` 后启用，默认模型为 ``all-MiniLM-L6-v2``
   - 仅对``conf_uid`` 下前 ``max_embed_facts`` 条事实计算 embedding（避免冷启动全表扫）
   - 余弦相似度排序
3. **结果融合**：Reciprocal Rank Fusion（RRF, Cormack 2009）
   - 对每条候选文档 d，score(d) = Σ 1 / (k0 + rank_i)
   - rank_i 是第 i 个通道的排名（1-based，0-based 也可）
   - 默认 k0 = 60，是 RRF 经典默认
5. **存储与向后兼容**：
   - 新的事实写到 ``long_term_memory/<conf_uid>.sqlite``
   - 首次启动时如果只有旧版 ``.json`` 会被导入到 SQLite（一次）
   - 公共 API 与 ``LongTermMemoryManager`` 保持一致，``long_term_memory.py`` 在
     配置 ``backend: fts5 | hybrid`` 时直接返回 ``HybridMemoryManager``

零额外依赖：FTS5 不需要额外装包，向量通道可选。
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from loguru import logger

from .long_term_memory import (
    CATEGORIES,
    STATE_DIR,
    MemoryFact,
    _iso,
    _now,
    _safe_conf_uid,
    _tokenize,
)

# --------------------------------------------------------------------------- #
# FTS5 availability probe
# --------------------------------------------------------------------------- #
_FTS5_PROBED: Optional[bool] = None


def fts5_available() -> bool:
    """探测当前 Python 内置 SQLite 是否含 FTS5 引擎。"""
    global _FTS5_PROBED
    if _FTS5_PROBED is not None:
        return _FTS5_PROBED
    try:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE t USING fts5(x)"
            )
            conn.execute("INSERT INTO t(x) VALUES (?)", ("hello",))
            conn.execute("SELECT x FROM t WHERE t MATCH ?", ("hello",)).fetchall()
            _FTS5_PROBED = True
        finally:
            conn.close()
    except sqlite3.OperationalError:
        _FTS5_PROBED = False
    return _FTS5_PROBED


# --------------------------------------------------------------------------- #
# Reciprocal Rank Fusion
# --------------------------------------------------------------------------- #
def rrf_fuse(
    rankings: Sequence[Sequence[str]],
    k0: int = 60,
) -> Dict[str, float]:
    """Reciprocal Rank Fusion — 把多个 rank list 融合成一个 score dict。

    Args:
        rankings: 每个通道排好序的 fact_id 列表（位置 0 = 最好）
        k0: RRF 常数，越大对单一通道的高排名越不敏感；
             Cormack 2009 原始论文使用 k=60

    Returns:
        ``{fact_id: rrf_score}`` 字典，未在任何列表中出现的 id 不会出现
    """
    fused: Dict[str, float] = {}
    for rank_list in rankings:
        for rank, fid in enumerate(rank_list, start=1):
            fused[fid] = fused.get(fid, 0.0) + 1.0 / (k0 + rank)
    return fused


# --------------------------------------------------------------------------- #
# Optional embedding backend
# --------------------------------------------------------------------------- #
class LocalEmbedder:
    """sentence-transformers 包装层（懒加载）。

    - 仅当用户 ``pip install sentence-transformers`` 才会真正加载模型
    - 提供统一的 ``encode(texts) -> List[List[float]]`` 接口
    - 不可用时所有方法返回 ``None``，调用方应降级到 keyword-only
    """

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self._model: Any = None
        self._available: Optional[bool] = None

    @property
    def available(self) -> bool:
        if self._available is not None:
            return self._available
        try:
            from sentence_transformers import SentenceTransformer  # noqa: F401
        except ImportError:
            self._available = False
            return False
        self._available = True
        return True

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        from sentence_transformers import SentenceTransformer

        # quiet 模式：禁用 huggingface 的 progress bar，避免污染 loguru
        self._model = SentenceTransformer(self.model_name)
        return self._model

    def encode(self, texts: Sequence[str]) -> Optional[List[List[float]]]:
        if not self.available or not texts:
            return None
        try:
            vecs = self._load().encode(
                list(texts),
                convert_to_numpy=True,
                show_progress_bar=False,
                normalize_embeddings=True,
            )
            return [v.tolist() for v in vecs]
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"Local embedder failed ({exc}); fallback to keyword-only")
            return None


# --------------------------------------------------------------------------- #
# SQLite FTS5 store
# --------------------------------------------------------------------------- #
_FACTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    id          TEXT PRIMARY KEY,
    category    TEXT NOT NULL,
    weight      REAL NOT NULL DEFAULT 1.0,
    hits        INTEGER NOT NULL DEFAULT 0,
    added_at    TEXT NOT NULL,
    last_hit_at TEXT,
    text        TEXT NOT NULL,
    fts_text    TEXT NOT NULL DEFAULT ''
);
"""


def _build_fts_schema() -> str:
    if fts5_available():
        # fts_text：用于 FTS5 索引的归一化字符串（CJK 字符已拆分）
        return (
            "CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5("
            "fts_text, category, content=''"
            ");"
        )
    # FTS5 不可用：fallback 到普通表 + LIKE
    return (
        "CREATE TABLE IF NOT EXISTS facts_fts ("
        " fts_text TEXT NOT NULL,"
        " category TEXT NOT NULL"
        ");"
    )


def _sanitize_fts_query(query: str) -> str:
    """把用户的自然语言转成 FTS5 MATCH 安全字符串。

    Python 自带的 SQLite 不带 trigram / ICU 分词器，FTS5 默认按空格切。
    因此需要 **查询端也按字符级归一化**（每个汉字独立 token，英文按词），
    与 ``_normalize_for_fts`` 的索引端保持一致。
    """
    if not query:
        return ""
    tokens = _normalize_for_fts(query).split()
    if not tokens:
        return ""
    safe_parts = [f'"{tok.replace(chr(34), "")}"' for tok in tokens if tok]
    return " ".join(safe_parts)


def _normalize_for_fts(text: str) -> str:
    """把 CJK 字符拆成 token；英文 / 数字保留原样。

    与 ``_sanitize_fts_query`` 配套使用，让中文 / 数字 / 英文在 FTS5 默认
    简单分词下都能被精确检索到。
    """
    if not text:
        return ""
    out: List[str] = []
    for ch in text:
        if "\u4e00" <= ch <= "\u9fff":
            out.append(" ")
            out.append(ch)
            out.append(" ")
        elif ch.isalnum() or ch == "_":
            out.append(ch)
        else:
            out.append(" ")
    return " ".join("".join(out).split())


class SqliteFtsIndex:
    """每个 ``conf_uid`` 一个 SQLite 数据库（``long_term_memory/<uid>.sqlite``）。"""

    def __init__(self, conf_uid: str, state_dir: str = STATE_DIR) -> None:
        self.conf_uid = conf_uid
        self._state_dir = state_dir
        self._path = os.path.join(state_dir, f"{_safe_conf_uid(conf_uid)}.sqlite")
        os.makedirs(state_dir, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._setup()

    def _setup(self) -> None:
        with self._lock:
            self._conn.executescript(_FACTS_SCHEMA + _build_fts_schema())
            self._migrate_add_fts_text_column()

    def _migrate_add_fts_text_column(self) -> None:
        """老版本（v1）只有 ``text``，没有 ``fts_text``；在这里补一列并回填。

        不存在的列才加；已有则跳过。
        """
        cols = {row["name"] for row in self._conn.execute("PRAGMA table_info(facts)")}
        if "fts_text" not in cols:
            try:
                self._conn.execute(
                    "ALTER TABLE facts ADD COLUMN fts_text TEXT NOT NULL DEFAULT ''"
                )
            except sqlite3.OperationalError:
                pass
            # 回填已存在的事实
            for row in self._conn.execute(
                "SELECT id, text FROM facts WHERE fts_text = ''"
            ).fetchall():
                self._conn.execute(
                    "UPDATE facts SET fts_text = ? WHERE id = ?",
                    (_normalize_for_fts(row["text"]), row["id"]),
                )
            self._conn.commit()
        # 重新建 facts_fts 以确保引用新列；先 DROP 再 CREATE
        try:
            self._conn.execute("DROP TABLE IF EXISTS facts_fts")
            self._conn.executescript(_build_fts_schema())
            for row in self._conn.execute(
                "SELECT id, fts_text, category FROM facts"
            ).fetchall():
                self._conn.execute(
                    "INSERT INTO facts_fts(rowid, fts_text, category) "
                    "VALUES ((SELECT rowid FROM facts WHERE id = ?), ?, ?)",
                    (row["id"], row["fts_text"], row["category"]),
                )
            self._conn.commit()
        except sqlite3.OperationalError:
            pass

    # ----- 写入 -----
    def upsert(self, fact: MemoryFact) -> None:
        fts_text = _normalize_for_fts(fact.text)
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO facts "
                "(id, category, weight, hits, added_at, last_hit_at, text, fts_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    fact.id,
                    fact.category,
                    fact.weight,
                    fact.hits,
                    fact.added_at,
                    fact.last_hit_at,
                    fact.text,
                    fts_text,
                ),
            )
            self._reindex(fact, fts_text)
            self._conn.commit()

    def _reindex(self, fact: MemoryFact, fts_text: str) -> None:
        if fts5_available():
            self._conn.execute(
                "INSERT OR REPLACE INTO facts_fts(rowid, fts_text, category) "
                "VALUES ((SELECT rowid FROM facts WHERE id = ?), ?, ?)",
                (fact.id, fts_text, fact.category),
            )
        else:
            self._conn.execute(
                "DELETE FROM facts_fts WHERE rowid IN "
                "(SELECT rowid FROM facts WHERE id = ?)",
                (fact.id,),
            )
            self._conn.execute(
                "INSERT INTO facts_fts(rowid, fts_text, category) "
                "VALUES ((SELECT rowid FROM facts WHERE id = ?), ?, ?)",
                (fact.id, fts_text, fact.category),
            )

    def delete(self, fact_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM facts WHERE id = ?", (fact_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def count(self) -> int:
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]

    def all(self) -> List[MemoryFact]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, category, weight, hits, added_at, last_hit_at, text "
                "FROM facts ORDER BY added_at ASC"
            ).fetchall()
        return [_row_to_fact(r) for r in rows]

    def get(self, fact_id: str) -> Optional[MemoryFact]:
        with self._lock:
            row = self._conn.execute(
                "SELECT id, category, weight, hits, added_at, last_hit_at, text "
                "FROM facts WHERE id = ?",
                (fact_id,),
            ).fetchone()
        return _row_to_fact(row) if row else None

    # ----- 查询 -----
    def bm25_search(self, query: str, limit: int = 100) -> List[Tuple[str, float]]:
        """FTS5 BM25 排序；如果 FTS5 不可用，回退到 LIKE + token overlap 评分。"""
        fts_query = _sanitize_fts_query(query)
        with self._lock:
            if fts5_available() and fts_query:
                rows = self._conn.execute(
                    "SELECT f.id AS id, bm25(facts_fts) AS score "
                    "FROM facts_fts "
                    "JOIN facts f ON f.rowid = facts_fts.rowid "
                    "WHERE facts_fts MATCH ? "
                    "ORDER BY score LIMIT ?",
                    (fts_query, limit),
                ).fetchall()
                # bm25() 在 sqlite 中返回的是负数（越小越好），转成正数 rank score
                return [(r["id"], -float(r["score"])) for r in rows]

            # LIKE fallback：把每个 token 当子串匹配，按命中数打分
            tokens = _tokenize(query)
            if not tokens:
                return []
            scored: List[Tuple[str, float]] = []
            for row in self._conn.execute(
                "SELECT id, text FROM facts"
            ).fetchall():
                hits = sum(1 for t in tokens if t in row["text"])
                if hits > 0:
                    scored.append((row["id"], float(hits)))
            scored.sort(key=lambda x: x[1], reverse=True)
            return scored[:limit]

    def bump_hits(self, fact_ids: Iterable[str]) -> None:
        """命中加权重，刷新 last_hit_at。"""
        ids = list(fact_ids)
        if not ids:
            return
        now = _iso(_now())
        with self._lock:
            qmarks = ",".join("?" for _ in ids)
            self._conn.execute(
                f"UPDATE facts SET hits = hits + 1, "
                f"weight = MIN(2.0, weight + 0.05), last_hit_at = ? "
                f"WHERE id IN ({qmarks})",
                (now, *ids),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass


def _row_to_fact(row: sqlite3.Row) -> MemoryFact:
    return MemoryFact(
        id=row["id"],
        category=row["category"],
        weight=float(row["weight"] or 1.0),
        hits=int(row["hits"] or 0),
        added_at=row["added_at"],
        last_hit_at=row["last_hit_at"],
        text=row["text"],
    )


# --------------------------------------------------------------------------- #
# HybridMemoryManager — public API mirrors LongTermMemoryManager
# --------------------------------------------------------------------------- #
class HybridMemoryManager:
    """混合检索版长期记忆管理器。

    行为与 ``LongTermMemoryManager`` 对齐（同名方法同名行为），
    但内部用 SQLite FTS5 做关键词 + 可选 sentence-transformers 做语义，
    最后用 RRF 融合排序。
    """

    def __init__(
        self,
        conf_uid: str,
        config: Any,
        *,
        state_dir: str = STATE_DIR,
        mode: str = "fts5",
        embedder: Optional[LocalEmbedder] = None,
    ) -> None:
        self.conf_uid = conf_uid
        self._config = config
        self._mode = mode  # "fts5" | "hybrid"
        self._embedder = embedder or LocalEmbedder(
            model_name=getattr(config, "embedding_model", "") or "all-MiniLM-L6-v2"
        )
        self._index = SqliteFtsIndex(conf_uid, state_dir=state_dir)
        self._rrf_k0 = int(getattr(config, "rrf_k0", 60) or 60)
        self._max_embed_facts = int(getattr(config, "max_embed_facts", 500) or 500)

    # ----- IO / 同步 -----
    @property
    def mode(self) -> str:
        return self._mode

    def close(self) -> None:
        self._index.close()

    # ----- 增删改 -----
    def add_fact(
        self,
        text: str,
        category: str = "misc",
        weight: float = 1.0,
        dedupe_threshold: float = 0.85,
    ) -> Optional[MemoryFact]:
        text = (text or "").strip()
        if not text:
            return None
        if category not in CATEGORIES:
            category = "misc"

        max_facts = int(getattr(self._config, "max_facts", 200) or 200)
        existing = self._index.all()

        # 去重：与最相似的已有事实合并
        new_tokens = set(_tokenize(text))
        if new_tokens:
            for fact in existing:
                old_tokens = set(_tokenize(fact.text))
                if not old_tokens:
                    continue
                overlap = new_tokens & old_tokens
                union = new_tokens | old_tokens
                ratio = len(overlap) / max(1, len(union))
                if ratio >= dedupe_threshold and fact.category == category:
                    fact.weight = min(2.0, fact.weight + max(0.1, weight * 0.5))
                    self._index.upsert(fact)
                    return fact

        # 超上限：按 (weight, hits) 升序淘汰
        if len(existing) >= max_facts:
            existing.sort(key=lambda f: (f.weight, f.hits))
            victim = existing[0]
            self._index.delete(victim.id)
            existing = existing[1:]

        fact = MemoryFact(text=text, category=category, weight=float(weight))
        self._index.upsert(fact)
        return fact

    def remove_fact(self, fact_id: str) -> bool:
        return self._index.delete(fact_id)

    # ----- 检索 -----
    def search(
        self,
        query: str,
        top_k: Optional[int] = None,
        min_score: float = 0.0,
    ) -> List[MemoryFact]:
        if not query:
            return []
        top_k = max(1, min(50, int(top_k or getattr(self._config, "recall_top_k", 8) or 8)))

        bm25_hits = self._index.bm25_search(query, limit=100)
        bm25_rank = [fid for fid, _ in bm25_hits]

        vector_rank: Optional[List[str]] = None
        if self._mode == "hybrid" and self._embedder.available:
            vector_rank = self._vector_search(query, limit=100)

        if vector_rank is not None:
            rankings: List[List[str]] = [bm25_rank, vector_rank]
        else:
            rankings = [bm25_rank]

        fused_scores = rrf_fuse(rankings, k0=self._rrf_k0)
        if not fused_scores:
            return []

        # 过滤掉权重过低的事实（min_score 按 RRF score 的数量级选）
        ranked = sorted(fused_scores.items(), key=lambda kv: kv[1], reverse=True)
        out: List[MemoryFact] = []
        for fid, score in ranked:
            if score < min_score and out:
                # 第一条 < min_score：ranked[0] 至少给一条，避免冷启动空指针
                break
            fact = self._index.get(fid)
            if fact is not None:
                out.append(fact)
            if len(out) >= top_k:
                break

        if out:
            self._index.bump_hits(f.id for f in out)
        return out

    def _vector_search(self, query: str, limit: int) -> Optional[List[str]]:
        """在已加载模型的前提下做语义检索，返回 fid 排名。"""
        all_facts = self._index.all()
        if not all_facts:
            return []
        subset = all_facts[: self._max_embed_facts]
        texts = [fact.text for fact in subset]
        vecs = self._embedder.encode([query] + texts)
        if not vecs:
            return None
        q_vec = vecs[0]
        fact_vecs = vecs[1:]

        # 余弦相似度（向量已 normalize，点积即 cos）
        scored: List[Tuple[str, float]] = []
        for fact, v in zip(subset, fact_vecs):
            if not v:
                continue
            sim = sum(a * b for a, b in zip(q_vec, v))
            scored.append((fact.id, sim))
        scored.sort(key=lambda x: x[1], reverse=True)
        return [fid for fid, _ in scored[:limit]]

    # ----- 序列化 / 快照 -----
    def to_prompt(self, facts: List[MemoryFact], max_chars: int = 1200) -> str:
        # 与原版完全一致（保持前端/下游契约）
        if not facts:
            return ""
        lines: List[str] = [
            "\n\n## 你对这位用户的记忆（来自长期记忆，不要复述编号，也不要刻意表现\"我记得\"）"
        ]
        for fact in facts:
            lines.append(f"- [{fact.category}] {fact.text}")
        text = "\n".join(lines)
        if len(text) > max_chars:
            text = text[: max_chars - 3] + "..."
        return text

    def snapshot(self) -> Dict[str, Any]:
        facts = self._index.all()
        return {
            "conf_uid": self.conf_uid,
            "count": len(facts),
            "facts": [fact.to_dict() for fact in facts[-20:]],
            "path": self._index._path,
            "backend": "hybrid" if self._mode == "hybrid" else "fts5",
            "vector_enabled": bool(self._mode == "hybrid" and self._embedder.available),
        }

    # ----- 兼容接口 -----
    def schedule_save(self) -> None:  # SQLite 同步写入，不需要去抖
        return

    def load(self) -> None:  # SQLite 在 open 时就读完了
        return


# --------------------------------------------------------------------------- #
# 从旧 JSON 一次性导入
# --------------------------------------------------------------------------- #
def migrate_json_to_sqlite(
    conf_uid: str,
    *,
    json_path: Optional[str] = None,
    sqlite_path: Optional[str] = None,
) -> int:
    """把 ``long_term_memory/<uid>.json`` 一次性导入到 SQLite，然后保留 JSON 做备份。

    Returns:
        实际导入的条数。
    """
    json_path = json_path or os.path.join(STATE_DIR, f"{_safe_conf_uid(conf_uid)}.json")
    sqlite_path = sqlite_path or os.path.join(STATE_DIR, f"{_safe_conf_uid(conf_uid)}.sqlite")
    if not os.path.exists(json_path):
        return 0
    if os.path.exists(sqlite_path):
        return 0
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        facts = [MemoryFact.from_dict(item) for item in (data.get("facts") or [])]
        if not facts:
            return 0
        index = SqliteFtsIndex(conf_uid)
        for fact in facts:
            index.upsert(fact)
        index.close()
        return len(facts)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"migrate_json_to_sqlite failed for {conf_uid}: {exc}")
        return 0


__all__ = [
    "HybridMemoryManager",
    "LocalEmbedder",
    "SqliteFtsIndex",
    "fts5_available",
    "migrate_json_to_sqlite",
    "rrf_fuse",
]