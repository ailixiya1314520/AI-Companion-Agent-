"""Smoke test：人格快照 / 心阁衰减的 HTTP 接口（FastAPI TestClient）。

覆盖本轮新增的三个接口与相关改动：

- ``GET  /api/personality``      → 羁绊档位 + 行为包 + 情绪曲线 + 心阁留存
- ``GET  /api/memory/search``    → 召回溯源（FTS5 / 语义 / 双通道）
- ``POST /api/memory/consolidate``→ 梳理心阁（dry_run 与实际删除）
- ``GET  /api/memory``           → 列表带留存率与档位标签
- ``POST /api/pet-tap``          → 返回当前档位的摸头反馈口吻
- ``GET  /api/affinity``         → 带档位进度与档位表

用 ``SimpleNamespace`` 伪造 RuntimeContext，因此不需要真实 conf.yaml。
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import src.lingxi_pet.affinity as affinity_mod  # noqa: E402
import src.lingxi_pet.memory_core as memory_core_mod  # noqa: E402
import src.lingxi_pet.memory_hybrid as memory_hybrid_mod  # noqa: E402
from src.lingxi_pet import routes as routes_mod  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, label: str) -> None:
    if condition:
        print(f"  [ok] {label}")
    else:
        print(f"  [FAIL] {label}")
        FAILURES.append(label)


class FakeServer:
    """只为满足 create_routes 对 server_instance 的最小依赖。"""

    def __init__(self) -> None:
        self.active_connections: list = []


@contextlib.contextmanager
def isolated_state():
    """把心阁 / 羁绊的落盘目录指向临时目录，避免污染项目根。"""
    with tempfile.TemporaryDirectory() as tmp:
        saved = (
            memory_core_mod.STATE_DIR,
            memory_hybrid_mod.STATE_DIR,
            affinity_mod.STATE_DIR,
        )
        managers = dict(memory_core_mod._MANAGERS)
        aff_managers = dict(affinity_mod._MANAGERS)
        memory_core_mod.STATE_DIR = tmp
        memory_hybrid_mod.STATE_DIR = tmp
        affinity_mod.STATE_DIR = tmp
        memory_core_mod._MANAGERS.clear()
        affinity_mod._MANAGERS.clear()
        try:
            yield tmp
        finally:
            (
                memory_core_mod.STATE_DIR,
                memory_hybrid_mod.STATE_DIR,
                affinity_mod.STATE_DIR,
            ) = saved
            memory_core_mod._MANAGERS.clear()
            memory_core_mod._MANAGERS.update(managers)
            affinity_mod._MANAGERS.clear()
            affinity_mod._MANAGERS.update(aff_managers)


def build_client():
    character_config = SimpleNamespace(
        persona_id="api_test",
        persona_name="api_test",
        live2d_model_name="",
        affinity_config=SimpleNamespace(
            enabled=True,
            start_score=20,
            max_score=100,
            base_delta=1,
            behavior_packs=True,
        ),
        memory_config=SimpleNamespace(
            enabled=True,
            backend="fts5",
            recall_top_k=8,
            max_facts=200,
            auto_extract=False,
            keep_recent_on_empty=True,
            prompt_max_chars=1200,
        ),
        pet_mood_config=SimpleNamespace(enabled=True),
        personality_loop_config=SimpleNamespace(proactive_prompt_scoring=True),
    )
    context = SimpleNamespace(character_config=character_config)
    app = FastAPI()
    app.include_router(routes_mod.create_routes(FakeServer(), context))
    return TestClient(app), character_config


def main() -> None:
    # STATE_DIR 已是绝对路径，因此不需要切 cwd
    with isolated_state():
        client, character_config = build_client()

        print("\n[1] GET /api/memory（空库）")
        res = client.get("/api/memory")
        body = res.json()
        check(res.status_code == 200 and body.get("ok"), "接口返回 200 + ok")
        check(body.get("facts") == [], "空库时 facts 为空数组")
        check("decay_model" in body, "返回遗忘曲线参数")
        check(
            body["decay_model"].get("half_life_days", 0) > 0,
            "半衰期为正数（默认 30 天）",
        )

        print("\n[2] POST /api/memory（写一条）")
        res = client.post(
            "/api/memory", json={"text": "用户喜欢草莓口味", "category": "preference"}
        )
        body = res.json()
        check(res.status_code == 200 and body.get("ok"), "写入成功")
        check(body.get("count") == 1, "记忆条数为 1")
        fact = body["facts"][0]
        check(fact.get("retention") is not None, "列表带留存率")
        check(fact.get("stage") in {"鲜活", "稳定", "淡忘", "边缘"}, "列表带档位标签")
        check(
            (fact.get("retention") or 0) > 0.9,
            "刚写入的记忆留存率 > 0.9",
        )

        print("\n[3] GET /api/memory/search（召回溯源）")
        res = client.get("/api/memory/search", params={"q": "草莓"})
        body = res.json()
        check(res.status_code == 200 and body.get("ok"), "检索接口可用")
        check(len(body.get("results", [])) >= 1, "能召回刚写入的记忆")
        prov = body["results"][0]["provenance"]
        check(prov.get("channels") == ["fts5"], "FTS5 通道被标注")
        check(prov.get("retention", 0) > 0.9, "溯源里带留存率")
        check("decay" in prov, "溯源里带衰减明细")

        print("\n[4] GET /api/personality（人格快照）")
        res = client.get("/api/personality")
        body = res.json()
        check(res.status_code == 200 and body.get("ok"), "快照接口可用")
        check(body.get("persona_id") == "api_test", "快照带 persona_id")
        check(
            body.get("bond", {}).get("level") == "眼熟",
            "快照带羁绊档位（初始 20 → 眼熟）",
        )
        tp = body["bond"].get("tier_progress") or {}
        check(0.0 <= tp.get("ratio", -1) <= 1.0, "快照带档位进度比例")
        check(
            body["bond"].get("behavior", {}).get("level") == "眼熟",
            "快照带当前档位行为包",
        )
        check(isinstance(body.get("mood_history"), list), "快照带情绪曲线数组")
        summary = (body.get("memory_decay") or {}).get("summary") or {}
        check(summary.get("count") == 1, "心阁留存统计到 1 条记忆")
        check(
            len((body.get("memory_decay") or {}).get("curve") or []) > 3,
            "心阁区带遗忘曲线参考线",
        )
        check(body.get("memory_count") == 1, "快照带记忆条数")
        check(
            isinstance(body.get("recent_facts"), list),
            "快照带最近召回（可能为空）",
        )

        print("\n[5] 旧查询参数兼容（?conf_uid=）")
        res = client.get("/api/personality", params={"conf_uid": "api_test"})
        check(
            res.status_code == 200 and res.json().get("persona_id") == "api_test",
            "旧参数 conf_uid 仍可用",
        )
        res = client.get("/api/memory", params={"conf_uid": "api_test"})
        check(res.status_code == 200 and res.json().get("ok"), "记忆接口也兼容旧参数")

        print("\n[6] POST /api/memory/consolidate（梳理心阁）")
        res = client.post("/api/memory/consolidate", json={"dry_run": True})
        body = res.json()
        check(res.status_code == 200 and body.get("ok"), "梳理接口可用")
        check(body["report"]["dry_run"] is True, "dry_run 只统计")
        check(body["report"]["forgotten"] == 0, "新记忆不会被误删")
        res = client.post("/api/memory/consolidate", json={"dry_run": False})
        body = res.json()
        check(
            body["report"]["forgotten"] == 0 and body["count"] == 1,
            "正式梳理后记忆仍在",
        )

        print("\n[7] POST /api/pet-tap（档位反馈）")
        res = client.post("/api/pet-tap", json={"x": 0.5, "y": 0.1})
        body = res.json()
        check(res.status_code == 200 and body.get("ok"), "摸头接口可用")
        check(body.get("area") == "head", "上方点击判定为摸头")
        check(body.get("level") == "眼熟", "返回当前档位")
        check(bool(body.get("reaction")), "返回该档位的反馈口吻")
        check("behavior" in body, "返回档位行为包")

        print("\n[8] GET /api/affinity（含进度与档位表）")
        res = client.get("/api/affinity")
        body = res.json()
        check(res.status_code == 200 and body.get("enabled"), "羁绊接口可用")
        check("tier_progress" in body, "带档位进度")
        check(len(body.get("levels") or []) == 6, "带完整六档表")
        check("behavior" in body, "带行为包")

        # 让羁绊升级后，快照里的档位与行为包应同步变化
        print("\n[9] 升级后快照同步")
        affinity_mod.get_affinity_manager(
            "api_test", character_config.affinity_config
        )._score = 95
        body = client.get("/api/personality").json()
        check(body["bond"]["level"] == "挚爱", "涨到 95 分后档位变「挚爱」")
        check(
            body["bond"]["behavior"]["level"] == "挚爱",
            "行为包同步切换到「挚爱」",
        )
        check(body["initiative"] == 5, "快照主动程度为 5")
        check(bool(body["unlocks"]), "快照带解锁项")

    print("\n" + "=" * 60)
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for item in FAILURES:
            print(f"  - {item}")
        sys.exit(1)
    print("=== ALL OK ===")


if __name__ == "__main__":
    main()
