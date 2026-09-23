/**
 * 动作文件离线校验脚本（不需要浏览器 / 不需要启动后端）
 *
 * 用法:  node web_tool/check_motions.mjs [model3.json 路径]
 * 默认:  live2d-models/阿米娅/阿米娅(1).model3.json
 *
 * 校验内容:
 *  1. model3.json 是合法 JSON
 *  2. Motions 里每个动作文件是否存在、是否合法 motion3.json
 *  3. 每个动作的参数曲线与模型 cdi3.json 参数求交集，输出「实际生效」的曲线数
 *  4. Groups.LipSync / EyeBlink 的 Ids 是否存在于模型参数中
 */

import fs from "node:fs";
import path from "node:path";
import process from "node:process";

const modelPath =
  process.argv[2] ?? "live2d-models/阿米娅/阿米娅(1).model3.json";
const modelDir = path.dirname(modelPath);

const model = JSON.parse(fs.readFileSync(modelPath, "utf8"));
const cdi = JSON.parse(
  fs.readFileSync(path.join(modelDir, model.FileReferences.DisplayInfo), "utf8")
);

// cdi3.json 里的全部参数 ID
const modelParams = new Set(
  (cdi.Parameters ?? []).map((p) => p.Id)
);
const modelParts = new Set((cdi.Parts ?? []).map((p) => p.Id));

let fail = 0;

console.log(`模型: ${modelPath}`);
console.log(`模型参数总数: ${modelParams.size}, 部件总数: ${modelParts.size}`);
console.log("=".repeat(72));

// ---- Motions 校验 ----
const motions = model.FileReferences.Motions ?? {};
if (!Object.keys(motions).length) {
  console.log("❌ 没有注册任何 Motions 动作组！");
  process.exit(1);
}

for (const [group, entries] of Object.entries(motions)) {
  for (const [i, entry] of entries.entries()) {
    const file = path.join(modelDir, entry.File);
    const label = `${group}[${i}] ${entry.File}`;
    try {
      const m = JSON.parse(fs.readFileSync(file, "utf8"));
      const curves = m.Curves ?? [];
      const paramCurves = curves.filter((c) => c.Target === "Parameter");
      const partCurves = curves.filter((c) => c.Target === "Part");
      const live = paramCurves.filter((c) => modelParams.has(c.Id));
      const liveParts = partCurves.filter((c) => modelParts.has(c.Id));
      const dead = paramCurves.filter((c) => !modelParams.has(c.Id));
      const dur = m.Meta?.Duration ?? "?";
      console.log(
        `✅ ${label}\n` +
          `   时长 ${dur}s | 参数曲线 ${paramCurves.length} 条，` +
          `生效 ${live.length} 条，无效 ${dead.length} 条` +
          (partCurves.length
            ? ` | Part 曲线 ${partCurves.length} 条（生效 ${liveParts.length}）`
            : "")
      );
      if (dead.length) {
        console.log(`   ⚠️ 无效参数（模型上不存在，被运行时忽略）: ${dead.map((d) => d.Id).join(", ")}`);
      }
    } catch (e) {
      console.log(`❌ ${label} — 文件缺失或 JSON 损坏: ${e.message}`);
      fail++;
    }
  }
}

// ---- Groups 校验 ----
console.log("=".repeat(72));
for (const g of model.Groups ?? []) {
  const ok = g.Ids.filter((id) => modelParams.has(id));
  const bad = g.Ids.filter((id) => !modelParams.has(id));
  console.log(
    `${bad.length ? "⚠️" : "✅"} Groups.${g.Name}: 有效 ${ok.length} 个` +
      (bad.length ? `，无效: ${bad.join(", ")}` : "")
  );
}

console.log("=".repeat(72));
console.log(fail ? `❌ ${fail} 个动作文件有问题` : "✅ 全部动作文件可正常加载");
process.exit(fail ? 1 : 0);
