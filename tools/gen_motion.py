#!/usr/bin/env python3
"""Live2D 动作(.motion3.json)生成器 —— 用参数曲线关键帧手工"做"动作。

原理：.motion3.json 就是纯 JSON，Curves 里每个参数一条时间轴，
按关键帧插值驱动模型。没有 Cubism Editor 也能用脚本合成。

用法：
    # 用内置预设生成（输出到模型 motion 目录）
    python tools/gen_motion.py arm_wave  "live2d-models/阿米娅/motion/arm_wave_01.motion3.json"
    python tools/gen_motion.py body_bounce "live2d-models/阿米娅/motion/body_bounce_01.motion3.json"

    # 自定义曲线：--curve 参数ID:基准值:振幅:周期秒:相位秒[:最小:最大]
    python tools/gen_motion.py custom out.motion3.json \
        --duration 3.0 --fps 30 \
        --curve "ParamBodyAngleZ:-4.3:6:1.5:0" \
        --curve "ParamAngleZ:-11.6:8:1.5:0.6"

生成后还要两步接线（缺一不可）：
  1. 在 <模型>.model3.json 的 FileReferences.Motions 里加组：
     "ArmWave": [{"File": "motion/arm_wave_01.motion3.json"}]
  2. 在 model_dict.json 该模型条目里：
     - motionMap 加 "wave_arm": "ArmWave"        -> LLM 可输出 [motion:wave_arm]
     - tapMotions.body/head 加 "ArmWave": 权重    -> 点击可随机触发
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

# ----------------------------------------------------------------------------
# 内置预设。每条曲线: (参数ID, 基准值, 振幅, 周期秒, 相位秒)
# 波形 v(t) = base + amp * sin(2π (t - phase) / period)
# 周期必须是整周期闭合（脚本自动取 duration 内整数个周期），保证 Loop 无缝。
# 参数基准值/取值范围来自 live2d-models/阿米娅/阿米娅(1).cdi3.json + 实测。
# 注意：该模型的 moc3 没有手臂/腿部绑定参数（ParamArmLA / ParamLeg 等均不存在），
# 所以这里用身体摆动 ParamBodyAngleX/Y/Z + 头部 + 头发做"挥动/蹦跳"的观感。
# ----------------------------------------------------------------------------
PRESETS: dict[str, dict] = {
    "arm_wave": {
        "duration": 3.0,
        "fps": 30,
        "curves": [
            ("ParamBodyAngleZ", -4.3, 6.0, 1.5, 0.0),  # 身体左右摆（挥手的主视觉）
            ("ParamAngleZ", -11.6, 8.0, 1.5, 0.6),  # 头部跟着歪
            ("ParamBodyAngleX", -6.0, 4.0, 3.0, 0.0),  # 身体前后转
            ("ParamHairSide", 0.0, 0.6, 1.5, 1.2),  # 侧发随动
            ("ParamBreath", 0.5, 0.5, 3.0, 0.0),  # 呼吸
        ],
    },
    "body_bounce": {
        "duration": 2.0,
        "fps": 30,
        "curves": [
            ("ParamBodyAngleY", -8.0, 12.0, 1.0, 0.0, -10.0, 4.0),  # 前倾回弹（蹦跳感）
            ("ParamAngleY", -9.0, 5.0, 1.0, 0.3),  # 点头
            ("ParamBodyAngleX", -6.0, 3.0, 2.0, 0.0),
            ("ParamBreath", 0.5, 0.5, 1.0, 0.0),
        ],
    },
}


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def build_motion(curves: list[tuple], duration: float, fps: float) -> dict:
    """把正弦曲线离散成逐帧线性关键帧，输出 motion3.json 结构。"""
    step = 1.0 / fps
    n_frames = int(round(duration * fps))  # 闭合循环：末帧=首帧值不写入
    out_curves = []
    total_segments = 0
    total_points = 0

    for spec in curves:
        param_id, base, amp, period, phase = spec[:5]
        lo = spec[5] if len(spec) > 5 else None
        hi = spec[6] if len(spec) > 6 else None
        # 整周期化：period -> duration / round(duration / period)，保证循环无缝
        cycles = max(1, round(duration / period))
        eff_period = duration / cycles

        segments: list[float] = []
        for i in range(n_frames):
            t = i * step
            v = base + amp * math.sin(2 * math.pi * (t - phase) / eff_period)
            if lo is not None and hi is not None:
                v = clamp(v, lo, hi)
            if i == 0:
                segments.extend([0.0, v])
            else:
                segments.extend([0, t, v])  # 0 = 线性插值
        n_pts = n_frames
        out_curves.append({"Target": "Parameter", "Id": param_id, "Segments": segments})
        total_segments += n_frames - 1
        total_points += n_pts

    return {
        "Version": 3,
        "Meta": {
            "Duration": duration,
            "Fps": fps,
            "Loop": True,
            "CurveCount": len(out_curves),
            "TotalSegmentCount": total_segments,
            "TotalPointCount": total_points,
            "PhysicsSettingsCount": 0,
            "UserDataCount": 0,
            "TotalUserDataSize": 0,
        },
        "Curves": out_curves,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("preset", help=f"预设名: {', '.join(PRESETS)} 或 custom")
    parser.add_argument("output", help="输出 .motion3.json 路径")
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--fps", type=float, default=None)
    parser.add_argument(
        "--curve",
        action="append",
        default=[],
        help="参数ID:基准:振幅:周期:相位[:下限:上限]（preset=custom 时必填，"
        "也可叠加在预设上）",
    )
    args = parser.parse_args()

    if args.preset == "custom":
        if not args.curve:
            parser.error("custom 预设至少需要一条 --curve")
        curves = [
            tuple(float(x) if i else x for i, x in enumerate(c.split(":")))
            for c in args.curve
        ]
        # 首字段保持字符串
        curves = [
            (c[0], *(float(x) for x in c[1:]))
            for c in curves  # type: ignore
        ]
        duration = args.duration or 3.0
        fps = args.fps or 30
    else:
        preset = PRESETS.get(args.preset)
        if preset is None:
            parser.error(f"未知预设 {args.preset}，可选: {', '.join(PRESETS)}")
        curves = list(preset["curves"])
        duration = args.duration or preset["duration"]
        fps = args.fps or preset["fps"]
        for c in args.curve:
            parts = c.split(":")
            pid = parts[0]
            vals = [float(x) for x in parts[1:]]
            curves.append((pid, *vals))  # type: ignore

    motion = build_motion(curves, duration, fps)  # type: ignore[arg-type]
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(motion, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"OK: {out}  ({motion['Meta']['CurveCount']} curves, "
        f"{motion['Meta']['Duration']}s @ {motion['Meta']['Fps']}fps)"
    )
    print(
        "别忘了接线: model3.json 的 FileReferences.Motions 加组 + "
        "model_dict.json 的 motionMap/tapMotions"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
