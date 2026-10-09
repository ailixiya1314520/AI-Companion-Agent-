"""Smoke test: all new modules can be imported & wired without error."""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Use temp dir so we don't pollute the real long_term_memory/
TMP = tempfile.mkdtemp(prefix="pet_smoke_")
os.chdir(TMP)

print("=== imports ===")
from src.lingxi_pet.affinity import (
    add_listener as add_affinity_listener,
)
from src.lingxi_pet.long_term_memory import (
    _resolve_backend,
)
from src.lingxi_pet.long_term_memory_hybrid import (
    HybridMemoryManager,
    rrf_fuse,
)
from src.lingxi_pet.personality_loop import (
    PersonalitySnapshot,
    get_personality_loop,
    rank_prompts,
)
from src.lingxi_pet.xp_system import get_xp_system

print("OK")

print()
print("=== _resolve_backend dispatch ===")


class _C:
    pass


c = _C()
c.backend = "keyword"
assert _resolve_backend(c) == "keyword", _resolve_backend(c)
c.backend = "fts5"
assert _resolve_backend(c) == "fts5"
c.backend = "hybrid"
assert _resolve_backend(c) == "hybrid"
c.backend = "garbage"
assert _resolve_backend(c) == "keyword"
print("OK")

print()
print("=== HybridMemoryManager roundtrip ===")
cfg = type(
    "C",
    (),
    {
        "backend": "fts5",
        "max_facts": 200,
        "recall_top_k": 8,
        "rrf_k0": 60,
        "embedding_model": "all-MiniLM-L6-v2",
        "max_embed_facts": 500,
        "enabled": True,
        "keep_recent_on_empty": True,
        "auto_extract": True,
        "prompt_max_chars": 1200,
    },
)()
mgr = HybridMemoryManager("smoke_uid", cfg, mode="fts5")
mgr.add_fact("用户喜欢草莓口味", "preference")
mgr.add_fact("用户叫小明", "identity")
mgr.add_fact("用户爱吃火锅", "preference")
mgr.add_fact("用户讨厌香菜", "preference")
hits = mgr.search("草莓")
print(f"search('草莓'): {[(f.text, f.category) for f in hits]}")
assert any("草莓" in f.text for f in hits)
hits = mgr.search("小明")
print(f"search('小明'): {[(f.text, f.category) for f in hits]}")
assert any("小明" in f.text for f in hits)
mgr.close()
print("OK")

print()
print("=== RRF fusion ===")
fused = rrf_fuse([["a", "b", "c"], ["c", "a", "d"]], k0=60)
top = sorted(fused.items(), key=lambda kv: -kv[1])
print(f"top: {top[:3]}")
assert top[0][0] in {"a", "c"}  # both appear in both lists
print("OK")

print()
print("=== PersonalitySnapshot assembly ===")
snap = PersonalitySnapshot(
    conf_uid="smoke_uid",
    mood="happy",
    affinity_score=42,
    affinity_level="熟悉",
    affinity_tier_index=2,
    xp_level=5,
    just_leveled_up=True,
    recent_facts=[{"text": "用户喜欢草莓口味", "category": "preference"}],
)
d = snap.to_dict()
print(f"snapshot dict keys: {sorted(d.keys())}")
print(f"just_leveled_up: {d['just_leveled_up']}")
print("OK")

print()
print("=== rank_prompts ordering ===")
candidates = [
    "用户已经安静很久了，开心地打个招呼吧",  # happy aligned
    "用户可能在学习或工作，轻轻问一句进展",  # curious aligned
    "随便找个话题开场",
]
ranked = rank_prompts(snap, candidates)
print("ranked:")
for prompt, score in ranked:
    print(f"  {score:.3f}  {prompt}")
# The 'happy' aligned prompt should score highest when mood=happy
assert "开心" in ranked[0][0], (
    f"expected happy-aligned prompt to win, got: {ranked[0][0]}"
)
print("OK")

print()
print("=== XP listener wiring ===")
xp = get_xp_system()
fired = []
xp.add_listener(lambda conf_uid, payload: fired.append((conf_uid, payload)))
state = xp.get_state("smoke_uid")
initial_level = state.level
# give it enough XP to level up at least once
xp.record_event(
    "smoke_uid", "chat_message", config=None, content="a long message" * 5, extra_xp=200
)
print(
    f"after 200 XP event: level={xp.get_state('smoke_uid').level}, fired={len(fired)}"
)
assert len(fired) >= 1
print("OK")

print()
print("=== Affinity tier_change event ===")
fired_aff = []
add_affinity_listener(lambda conf_uid, payload: fired_aff.append(payload))


class AffCfg:
    enabled = True
    start_score = 0
    max_score = 100
    base_delta = 1
    long_message_chars = 30
    long_message_bonus = 1
    positive_bonus = 100
    negative_penalty = 50
    daily_decay = 0
    max_decay = 5
    positive_keywords = ["love you"]
    negative_keywords = []


from src.lingxi_pet.affinity import get_affinity_manager

amgr = get_affinity_manager("smoke_uid_aff", AffCfg())
amgr.load()
amgr.register_user_message("i love you")  # +1 base + 100 positive = big jump
print(f"score after big positive: {amgr.score}, fired events: {len(fired_aff)}")
assert amgr.score >= 35  # should be in '熟悉' tier or above
print("OK")

print()
print("=== PersonalityLoop.build_snapshot (smoke, no LLM) ===")
loop = get_personality_loop()


class _CC:
    conf_uid = "smoke_uid"

    def __init__(self):
        from src.lingxi_pet.config_manager.companion import (
            LongTermMemoryConfig,
            PersonalityLoopConfig,
        )

        self.personality_loop_config = PersonalityLoopConfig()
        self.long_term_memory_config = LongTermMemoryConfig(backend="fts5")
        self.affinity_config = AffCfg()
        from src.lingxi_pet.config_manager.companion import (
            PetMoodConfig,
            XPSystemConfig,
        )

        self.xp_config = XPSystemConfig()
        self.pet_mood_config = PetMoodConfig()


snap = loop.build_snapshot("smoke_uid", query="草莓", character_config=_CC())
print(
    f"snapshot: mood={snap.mood}, level={snap.xp_level}, affinity={snap.affinity_level}"
)
print(f"recent_facts: {len(snap.recent_facts)} items")
print("OK")

print()
print("=== ALL OK ===")
