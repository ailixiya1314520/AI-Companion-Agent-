"""Smoke test：记忆遗忘曲线 + 羁绊档位行为包 + 人格快照。

覆盖路线图第 1/2/3 项：

- ``memory_decay``：半衰期、下限、命中巩固、可遗忘判定、预测曲线
- ``MemoryCore`` / ``HybridMemory``：衰减参与排序、召回溯源、梳理归档
- ``bond_behavior``：六档行为包完整性、候选池合并、动作偏好
- ``affinity``：档位进度、行为包注入提示词
- ``personality_loop``：快照字段、档位专属搭话、情绪历史
"""

from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.lingxi_pet.affinity as affinity_mod  # noqa: E402
from src.lingxi_pet.affinity import (  # noqa: E402
    LEVELS,
    AffinityManager,
    get_affinity_manager,
)
from src.lingxi_pet.bond_behavior import (  # noqa: E402
    BOND_BEHAVIORS,
    apply_motion_bias,
    behavior_prompt_block,
    get_behavior,
    merge_proactive_prompts,
    motion_multiplier,
    pick_tap_reaction,
)
from src.lingxi_pet.memory_core import MemoryCore, MemoryFact  # noqa: E402
from src.lingxi_pet.memory_decay import (  # noqa: E402
    DecayModel,
    explain,
    is_forgettable,
    retention,
)
from src.lingxi_pet.memory_hybrid import HybridMemory, fts5_available  # noqa: E402
from src.lingxi_pet.personality_loop import (  # noqa: E402
    PersonalityLoop,
    get_personality_loop,
    rank_prompts,
)
from src.lingxi_pet.pet_mood import PetMood, get_pet_mood_machine  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, label: str) -> None:
    if condition:
        print(f"  [ok] {label}")
    else:
        print(f"  [FAIL] {label}")
        FAILURES.append(label)


@contextlib.contextmanager
def isolated_bond_state():
    """把羁绊状态目录指向临时目录，避免测试污染项目根。"""
    with tempfile.TemporaryDirectory() as tmp:
        original_dir = affinity_mod.STATE_DIR
        original_cache = dict(affinity_mod._MANAGERS)
        affinity_mod.STATE_DIR = tmp
        affinity_mod._MANAGERS.clear()
        try:
            yield tmp
        finally:
            affinity_mod.STATE_DIR = original_dir
            affinity_mod._MANAGERS.clear()
            affinity_mod._MANAGERS.update(original_cache)


def _aged_fact(text: str, days: float, *, hits: int = 0, category: str = "misc"):
    """伪造一条 ``days`` 天前的记忆。"""
    fact = MemoryFact(text=text, category=category)
    anchor = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    fact.added_at = anchor
    fact.last_hit_at = anchor if hits else None
    fact.hits = hits
    return fact


class MemoryCfg:
    """只带当前测试关心的字段；缺的走 DecayModel 默认值。"""

    max_facts = 200
    recall_top_k = 8
    auto_extract = False
    keep_recent_on_empty = True
    prompt_max_chars = 1200


# --------------------------------------------------------------------------- #
def test_decay_math() -> None:
    print("\n[1] 遗忘曲线数学")
    model = DecayModel()
    fresh = _aged_fact("刚说过的事", 0)
    month = _aged_fact("一个月前的事", 30)
    year = _aged_fact("一年前的事", 365)

    check(retention(fresh, model) > 0.99, "新鲜记忆留存率 ≈ 1")
    check(
        abs(retention(month, model) - 0.625) < 0.02,
        f"半衰期 30 天 → 30 天后留存 ≈ 0.625（实际 {retention(month, model):.3f}）",
    )
    check(
        retention(year, model) >= model.floor - 1e-9,
        "再久远的记忆也不会跌破 floor（陪伴场景不该彻底失忆）",
    )
    check(
        retention(year, model) < retention(month, model) < retention(fresh, model),
        "留存率随静置时间单调下降",
    )

    used = _aged_fact("聊过很多次的事", 30, hits=3)
    check(
        retention(used, model) > retention(month, model),
        "命中过的记忆更牢（间隔重复：每召回一次 = 复习一次）",
    )
    check(
        explain(used, model)["effective_half_life_days"] > model.half_life_days,
        "巩固后有效半衰期变长",
    )

    # 可遗忘：未命中 + 足够老 + 权重够低
    check(not is_forgettable(fresh, model), "新鲜记忆不会被清理")
    check(
        not is_forgettable(_aged_fact("一年前", 365, hits=1), model),
        "被召回过的记忆永不清理",
    )
    check(is_forgettable(year, model), "从未被想起、且已淡忘的琐事才可清理")

    off = DecayModel(enabled=False)
    check(retention(year, off) == 1.0, "关闭衰减后留存率恒为 1（旧行为）")


# --------------------------------------------------------------------------- #
def test_memory_core_decay() -> None:
    print("\n[2] MemoryCore：衰减参与排序 + 溯源 + 梳理")
    with tempfile.TemporaryDirectory() as tmp:
        mgr = MemoryCore("decay_test", MemoryCfg())
        mgr._path = os.path.join(tmp, "decay_test.json")

        old = _aged_fact("我喜欢草莓", 300, category="preference")
        new = _aged_fact("我喜欢草莓", 1, category="preference")
        mgr._facts = [old, new]

        results = mgr.search("草莓", top_k=2, min_score=0.0)
        check(
            bool(results) and results[0].id == new.id,
            "同样文本时，久未提起的那条排到后面去",
        )

        explained = mgr.search_explain("草莓", top_k=2)
        check(explained["backend"] == "keyword", "溯源报告带 backend")
        check(
            explained["results"][0]["provenance"]["channels"] == ["keyword"],
            "keyword 后端的召回来源标注正确",
        )
        check(
            "decay" in explained["results"][0]["provenance"],
            "溯源里附带留存率明细",
        )

        report = mgr.consolidate(dry_run=True)
        check(report["dry_run"] is True, "dry_run 只统计不删除")
        check(report["scanned"] >= 2, "统计了扫描条数")

        mgr._facts = [_aged_fact("久远的琐事", 400), _aged_fact("昨天说的", 1)]
        report = mgr.consolidate()
        check(
            report["forgotten"] == 1 and report["kept"] == 1, "梳理后只留下有用的记忆"
        )
        check(len(mgr._facts) == 1, "梳理结果真的落到了内存")

        snapshot = mgr.snapshot(with_decay=True)
        check("decay_model" in snapshot, "快照带衰减模型参数")
        check("decay" in snapshot["facts"][0], "快照每条记忆带衰减解释")


# --------------------------------------------------------------------------- #
def test_hybrid_provenance() -> None:
    print("\n[3] HybridMemory：RRF + 留存率 + 召回来源")
    print(f"  FTS5 available: {fts5_available()}")
    with tempfile.TemporaryDirectory() as tmp:
        mgr = HybridMemory("prov_test", MemoryCfg(), state_dir=tmp, mode="fts5")
        try:
            mgr.add_fact("用户喜欢草莓口味", "preference")
            mgr.add_fact("用户养了一只叫小黑的猫", "event")
            mgr.add_fact("用户最近在学吉他", "event")

            explained = mgr.search_explain("草莓", top_k=3)
            check(explained["backend"] == "fts5", "溯源报告带 backend")
            check(len(explained["results"]) >= 1, "能召回相关记忆")
            top = explained["results"][0]
            check(
                "fts5" in top["provenance"]["channels"],
                "CJK 查询走的是 FTS5 通道",
            )
            check(
                top["provenance"]["keyword_rank"] == 1,
                "BM25 名次被记录下来",
            )
            check(
                top["provenance"]["retention"] > 0.9,
                "刚写入的记忆留存率接近 1",
            )

            before = len(mgr._index.all())
            report = mgr.consolidate(dry_run=True)
            check(
                report["scanned"] == before and report["forgotten"] == 0,
                "新记忆不会被误清理",
            )

            snap = mgr.decay_snapshot(limit=10)
            check(
                snap["summary"]["count"] >= 1 and "curve" in snap,
                "留存分布 + 参考曲线可生成",
            )
            ids = {f["id"] for f in snap["facts"]}
            check(
                ids == {f.id for f in mgr._index.all()},
                "decay_snapshot 覆盖全部记忆",
            )
        finally:
            mgr.close()


# --------------------------------------------------------------------------- #
def test_bond_behavior() -> None:
    print("\n[4] 羁绊档位行为包")
    check(len(BOND_BEHAVIORS) == 6, "六个档位都有行为包")
    check(
        [b.index for b in BOND_BEHAVIORS.values()] == list(range(6)),
        "档位下标连续（0~5）",
    )
    for name, behavior in BOND_BEHAVIORS.items():
        check(
            bool(behavior.address and behavior.style and behavior.reactions),
            f"「{name}」行为包字段完整",
        )

    # 越亲密越主动、话题池越大、解锁越多
    initiatives = [get_behavior(n).initiative for n in BOND_BEHAVIORS]
    check(initiatives == sorted(initiatives), "主动程度随档位单调递增")
    unlocks = [len(get_behavior(n).unlocks) for n in BOND_BEHAVIORS]
    check(unlocks == sorted(unlocks), "解锁项随档位单调递增")
    check(
        len(get_behavior("挚爱").topics) >= len(get_behavior("陌生").topics),
        "高档位话题池不小于低档位",
    )

    # 提示词：只讲行为，不暴露档位
    block = behavior_prompt_block("亲近")
    check("行为准则" in block, "行为包能渲染成提示词")
    check("档位" not in block, "提示词不出现「档位」这类系统概念")
    check(
        block.count("好感度") == 1 and "不要提到" in block,
        "提示词里「好感度」只出现在禁止提及的约束里",
    )
    check("称呼方式" in block and "说话风格" in block, "提示词包含称呼与风格两项行为")

    # 主动搭话候选池随档位增长
    base = ["基础话题 A", "基础话题 B"]
    check(
        merge_proactive_prompts("陌生", base) == base,
        "最低档位只用配置里的基础话题",
    )
    check(
        len(merge_proactive_prompts("挚爱", base)) > len(base),
        "高档位会并入专属搭话指令",
    )

    # 动作偏好
    check(
        motion_multiplier("挚爱", "Happy_Love")
        > motion_multiplier("陌生", "Happy_Love"),
        "同一动作在高档位更受偏爱",
    )
    check(
        motion_multiplier("陌生", "idle_normal")
        > motion_multiplier("挚爱", "idle_normal"),
        "安静类动作在低档位更受偏爱",
    )
    check(
        motion_multiplier("熟悉", "unknowable_group") == 1.0, "无法识别的动作不改变权重"
    )
    weighted = apply_motion_bias("挚爱", ["idle", "Love"])
    check(weighted.count("Love") > weighted.count("idle"), "加权池里偏爱的动作占比更高")

    check("头" in pick_tap_reaction("熟悉", "head"), "摸头反馈与部位对应")
    check(
        pick_tap_reaction("熟悉", "head") != pick_tap_reaction("陌生", "head"),
        "不同档位的摸头反馈不同",
    )


# --------------------------------------------------------------------------- #
def test_affinity_behavior() -> None:
    print("\n[5] 羁绊：档位进度 + 行为包注入")
    cfg = SimpleNamespace(
        enabled=True,
        start_score=20,
        max_score=100,
        base_delta=1,
        behavior_packs=True,
    )
    with isolated_bond_state():
        mgr = AffinityManager("bond_test", cfg)
        progress = mgr.tier_progress()
        check(
            progress["level"] == "眼熟",
            f"初始 20 分落在「眼熟」（实际 {progress['level']}）",
        )
        check(progress["next_level"] == "熟悉", "下一档是「熟悉」")
        check(0.0 <= progress["ratio"] <= 1.0, "进度比例在 0~1 之间")
        check(
            progress["remaining"] == progress["next_threshold"] - progress["score"],
            "还差多少分算得对",
        )

        prompt = mgr.to_prompt()
        check("行为准则" in prompt, "档位行为包被注入系统提示词")
        check("好感度" in prompt, "原有的语气指引仍然保留")

        cfg.behavior_packs = False
        check("行为准则" not in mgr.to_prompt(), "关掉开关后不再注入行为包")

        cfg.behavior_packs = True
        mgr._score = 100
        check(mgr.tier_progress()["max"] is True, "满档时不再有下一档")
        check(mgr.level_name == LEVELS[-1][1], "满档落在最后一档")

        snap = mgr.snapshot()
        check("tier_progress" in snap and "behavior" in snap, "快照带上行为包与进度")
        check(len(snap["levels"]) == len(LEVELS), "快照带上完整档位表")


# --------------------------------------------------------------------------- #
def test_personality_snapshot() -> None:
    print("\n[6] 人格快照：结构 / 情绪历史 / 档位搭话")
    machine = get_pet_mood_machine()
    machine.set_mood("snapshot_test", PetMood.CURIOUS, "用户刚发来消息")
    machine.set_mood("snapshot_test", PetMood.HAPPY, "上一轮对话顺利结束")
    history = machine.history("snapshot_test", limit=10)
    check(len(history) >= 2, "情绪历史被记录下来")
    check(
        [h["mood"] for h in history][-2:] == ["curious", "happy"],
        "情绪历史按时间升序排列",
    )
    check(len(machine.history("snapshot_test", limit=1)) == 1, "limit 生效")

    cfg = SimpleNamespace(
        enabled=True,
        start_score=20,
        max_score=100,
        behavior_packs=True,
        personality_loop_config=SimpleNamespace(proactive_prompt_scoring=True),
        # 未启用的子系统 → 快照里对应字段应为空而不是报错
        pet_mood_config=SimpleNamespace(enabled=True),
    )
    cfg.affinity_config = cfg

    with isolated_bond_state():
        loop = PersonalityLoop()
        payload = loop.personality_payload("snapshot_test", cfg)
        check(payload["persona_id"] == "snapshot_test", "快照带 persona_id")
        check(isinstance(payload["mood_history"], list), "快照带情绪曲线")
        check(payload["bond"]["level"] == "眼熟", "快照带羁绊档位")
        check(
            isinstance(payload["bond"]["tier_progress"], dict),
            "快照带羁绊进度（画进度条用）",
        )
        check(
            payload["bond"]["behavior"]["level"] == "眼熟",
            "快照带当前档位行为包（面板展示称呼/解锁项）",
        )
        check(
            payload["memory_decay"] == {} or "summary" in payload["memory_decay"],
            "心阁区结构稳定",
        )
        check("generated_at" in payload, "快照带生成时间")

        # 档位专属搭话：候选池会被并入当前档位的专属指令
        chosen = loop.select_proactive_prompt(
            "snapshot_test", cfg, ["基础话题 A", "基础话题 B"]
        )
        check(isinstance(chosen, str) and chosen, "主动搭话选择器仍能给出结果")

        # 档位驱动排序：同一组候选，低档位选客套、高档位选亲密
        polite = "保持礼貌地问候一下今天天气。"
        intimate = "撒娇一下，说自己有点想念对方。"

        low = loop.build_snapshot("snapshot_test", character_config=cfg)
        check(low.affinity_level == "眼熟", "初始档位是「眼熟」")
        low_ranked = rank_prompts(low, [polite, intimate])
        check(low_ranked[0][0] == polite, "低档位更偏好日常客套话题")

        get_affinity_manager("snapshot_test", cfg)._score = 95
        high = loop.build_snapshot("snapshot_test", character_config=cfg)
        check(high.affinity_level == "挚爱", "调高分数后档位变成「挚爱」")
        check(high.initiative > low.initiative, "档位升高后主动程度随之升高")
        high_ranked = rank_prompts(high, [polite, intimate])
        check(high_ranked[0][0] == intimate, "高档位更偏好亲密话题（档位驱动排序）")

        # 同一条话题在不同档位拿到的分数：档位越亲密，亲密类话题加权越高
        low_scores = {text: score for text, score in low_ranked}
        high_scores = {text: score for text, score in high_ranked}
        check(
            high_scores[intimate] > low_scores[intimate],
            "同一条亲密话题在高档位分数更高",
        )
        check(
            high_scores[polite] < low_scores[polite],
            "同一条客套话题在高档位分数下降",
        )
        check(high.affinity_tier_index == 5, "tier 下标取到最高档（修复后不为 0）")

    check(get_personality_loop() is get_personality_loop(), "人格闭环是进程级单例")


def main() -> None:
    test_decay_math()
    test_memory_core_decay()
    test_hybrid_provenance()
    test_bond_behavior()
    test_affinity_behavior()
    test_personality_snapshot()

    print("\n" + "=" * 60)
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for item in FAILURES:
            print(f"  - {item}")
        sys.exit(1)
    print("=== ALL OK ===")


if __name__ == "__main__":
    main()
