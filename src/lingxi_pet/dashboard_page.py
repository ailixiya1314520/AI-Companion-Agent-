# FILE: src/lingxi_pet/dashboard_page.py
"""灵汐桌宠统一状态面板（/pet/dashboard）。

一个自包含的 HTML 页面，把散落在各 API 里的「她」的状态聚合成一屏可视化：

    /api/affinity    → 羁绊档位、分数、进度、等级表
    /api/pet-mood    → 当前情绪
    /api/xp          → 等级 / XP / 成就
    /api/memory      → 记忆列表、遗忘曲线、留存率、分类分布
    /api/personality → 情绪历史曲线、最近召回、羁绊行为包
    /api/reminders   → 提醒列表

设计要点：

- 图表用 Chart.js v4（本地 ``frontend/libs/chart.umd.js``，离线可用，
  由 routes.py 的 ``/pet/dashboard/chart.umd.js`` 用 FileResponse 直出）；
- 所有卡片独立容错：某个子系统未启用时显示「未启用」，不影响其它卡片；
- 30 秒自动轮询，可手动刷新；数据为空时各图表区显示占位文案。

按 ``skill/conventions.md``，这是 Fork 新增模块，对外只暴露
``DASHBOARD_PAGE`` 字符串。
"""

from __future__ import annotations

DASHBOARD_PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>灵汐 · 状态面板</title>
<script src="chart.umd.js"></script>
<style>
  :root {
    --bg: #0f1220;
    --card: #181c2f;
    --card2: #1e2340;
    --border: #2a3055;
    --text: #e8eaf6;
    --muted: #8a91b8;
    --accent: #7c6cf0;
    --accent2: #4fd1c5;
    --pink: #f06fb4;
    --gold: #f0c66f;
    --ok: #5ee6a8;
    --warn: #f0a35e;
    --bad: #f06f6f;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: "Segoe UI", "Microsoft YaHei", system-ui, sans-serif;
    min-height: 100vh;
    padding: 24px;
  }
  header {
    display: flex; align-items: center; gap: 16px; flex-wrap: wrap;
    margin-bottom: 20px;
  }
  header h1 {
    font-size: 22px; font-weight: 700; letter-spacing: 1px;
    background: linear-gradient(90deg, var(--accent), var(--pink));
    -webkit-background-clip: text; background-clip: text; color: transparent;
  }
  header .sub { color: var(--muted); font-size: 13px; }
  header .spacer { flex: 1; }
  .btn {
    background: var(--card2); color: var(--text); border: 1px solid var(--border);
    border-radius: 8px; padding: 8px 14px; font-size: 13px; cursor: pointer;
    transition: all .15s;
  }
  .btn:hover { border-color: var(--accent); }
  .btn.on { border-color: var(--accent2); color: var(--accent2); }
  #updated { color: var(--muted); font-size: 12px; }
  #wsStatus {
    font-size: 12px; padding: 4px 10px; border-radius: 20px;
    border: 1px solid var(--border); color: var(--muted);
  }
  #wsStatus.live { color: var(--ok); border-color: var(--ok); }
  #wsStatus.down { color: var(--warn); border-color: var(--warn); }
  .report-title { font-size: 17px; font-weight: 700; color: var(--pink); }
  .report-summary { font-size: 13.5px; line-height: 1.7; }
  .report-meta { color: var(--muted); font-size: 12px; }
  .report-highlight { font-size: 13px; padding: 7px 10px; background: var(--card2); border-radius: 8px; }
  .report-quote { font-size: 13px; font-style: italic; color: var(--gold); padding: 8px 12px; border-left: 3px solid var(--gold); background: rgba(240,198,111,.07); border-radius: 0 8px 8px 0; }
  .report-wish { font-size: 12.5px; color: var(--accent2); }
  .btn.primary { border-color: var(--accent); color: var(--accent); }
  .btn:disabled { opacity: .5; cursor: wait; }

  .stats {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 14px; margin-bottom: 18px;
  }
  .stat {
    background: var(--card); border: 1px solid var(--border); border-radius: 14px;
    padding: 16px 18px; position: relative; overflow: hidden;
  }
  .stat::before {
    content: ""; position: absolute; left: 0; top: 0; bottom: 0; width: 4px;
    background: var(--accent);
  }
  .stat.c2::before { background: var(--accent2); }
  .stat.c3::before { background: var(--pink); }
  .stat.c4::before { background: var(--gold); }
  .stat .label { color: var(--muted); font-size: 12px; margin-bottom: 6px; }
  .stat .value { font-size: 26px; font-weight: 700; }
  .stat .value small { font-size: 13px; color: var(--muted); font-weight: 400; margin-left: 6px; }
  .stat .foot { color: var(--muted); font-size: 12px; margin-top: 6px; }

  .grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
    gap: 14px;
  }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 14px;
    padding: 18px; display: flex; flex-direction: column; gap: 10px;
  }
  .card h2 { font-size: 15px; font-weight: 600; display: flex; align-items: center; gap: 8px; }
  .card h2 .tag {
    font-size: 11px; font-weight: 400; color: var(--muted);
    background: var(--card2); border-radius: 6px; padding: 2px 8px;
  }
  .card .empty { color: var(--muted); font-size: 13px; padding: 24px 0; text-align: center; }
  .chartbox { position: relative; height: 240px; }
  .chartbox.tall { height: 280px; }

  .bar {
    height: 10px; background: var(--card2); border-radius: 6px; overflow: hidden;
  }
  .bar > i {
    display: block; height: 100%; border-radius: 6px;
    background: linear-gradient(90deg, var(--accent), var(--pink));
    transition: width .5s ease;
  }
  .bar > i.teal { background: linear-gradient(90deg, var(--accent2), #4f9df0); }

  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { text-align: left; color: var(--muted); font-weight: 500; padding: 6px 8px; border-bottom: 1px solid var(--border); }
  td { padding: 7px 8px; border-bottom: 1px solid rgba(42,48,85,.5); vertical-align: top; }
  tr:last-child td { border-bottom: none; }
  .pill {
    display: inline-block; font-size: 11px; border-radius: 20px;
    padding: 2px 10px; background: var(--card2); border: 1px solid var(--border);
  }
  .pill.ret-high { color: var(--ok); border-color: var(--ok); }
  .pill.ret-mid  { color: var(--warn); border-color: var(--warn); }
  .pill.ret-low  { color: var(--bad); border-color: var(--bad); }
  .scroll { max-height: 300px; overflow-y: auto; }
  .scroll::-webkit-scrollbar { width: 8px; }
  .scroll::-webkit-scrollbar-thumb { background: var(--border); border-radius: 4px; }

  .levels { display: flex; gap: 6px; flex-wrap: wrap; }
  .levels span {
    font-size: 12px; padding: 3px 10px; border-radius: 6px;
    background: var(--card2); color: var(--muted); border: 1px solid var(--border);
  }
  .levels span.now { color: var(--text); border-color: var(--accent); background: rgba(124,108,240,.18); font-weight: 600; }

  .mood-emoji { font-size: 34px; }
  .kv { display: grid; grid-template-columns: auto 1fr; gap: 4px 14px; font-size: 13px; }
  .kv b { color: var(--muted); font-weight: 500; }
  .fact { font-size: 13px; padding: 8px 10px; background: var(--card2); border-radius: 8px; }
  .fact .meta { color: var(--muted); font-size: 11px; margin-top: 3px; }
  .footer { margin-top: 24px; text-align: center; color: var(--muted); font-size: 12px; }
</style>
</head>
<body>

<header>
<h1>灵汐 · 状态面板</h1>
<span class="sub" id="persona">—</span>
<span class="spacer"></span>
<span id="wsStatus">连接中…</span>
<span id="updated"></span>
<button class="btn" id="autoBtn" title="实时推送不可用时每 30 秒轮询">轮询备用：开</button>
<button class="btn" id="refreshBtn">立即刷新</button>
</header>

<section class="stats">
  <div class="stat">
    <div class="label">羁绊档位</div>
    <div class="value" id="stBond">—</div>
    <div class="foot" id="stBondFoot">—</div>
  </div>
  <div class="stat c2">
    <div class="label">成长等级</div>
    <div class="value" id="stXp">—</div>
    <div class="foot" id="stXpFoot">—</div>
  </div>
  <div class="stat c3">
    <div class="label">当前情绪</div>
    <div class="value"><span class="mood-emoji" id="stMoodEmoji">～</span> <span id="stMood" style="font-size:20px">—</span></div>
    <div class="foot" id="stMoodFoot">—</div>
  </div>
  <div class="stat c4">
    <div class="label">长期记忆</div>
    <div class="value" id="stMem">—</div>
    <div class="foot" id="stMemFoot">—</div>
  </div>
  <div class="stat">
    <div class="label">连续陪伴</div>
    <div class="value" id="stStreak">—</div>
    <div class="foot" id="stStreakFoot">—</div>
  </div>
</section>

<section class="grid">

  <div class="card">
    <h2>羁绊进度 <span class="tag">/api/affinity</span></h2>
    <div id="bondBody"><div class="empty">加载中…</div></div>
  </div>

  <div class="card">
    <h2>成长进度 <span class="tag">/api/xp</span></h2>
    <div id="xpBody"><div class="empty">加载中…</div></div>
  </div>

  <div class="card">
    <h2>情绪曲线 <span class="tag">最近 40 次变化 · /api/personality</span></h2>
    <div class="chartbox"><canvas id="moodChart"></canvas></div>
  </div>

  <div class="card">
    <h2>记忆遗忘曲线 <span class="tag">/api/memory</span></h2>
    <div class="chartbox"><canvas id="decayChart"></canvas></div>
    <div id="decaySummary" class="kv"></div>
  </div>

  <div class="card">
    <h2>记忆留存 TOP <span class="tag">按留存率排序</span></h2>
    <div class="chartbox"><canvas id="retentionChart"></canvas></div>
  </div>

  <div class="card">
    <h2>记忆分类分布 <span class="tag">doughnut</span></h2>
    <div class="chartbox"><canvas id="categoryChart"></canvas></div>
  </div>

  <div class="card" style="grid-column: 1 / -1;">
    <h2>记忆库 <span class="tag" id="memTag">—</span>
      <span style="flex:1"></span>
      <button class="btn primary" id="exportMdBtn" title="导出「关系资产」档案：全部记忆 + 留存率 + 本周回忆周报">📤 导出关系资产</button>
      <button class="btn" id="exportJsonBtn" title="导出全部记忆的 JSON 结构化备份">JSON 备份</button>
    </h2>
    <div class="scroll" id="memBody"><div class="empty">加载中…</div></div>
  </div>

  <div class="card">
    <h2>最近召回 <span class="tag">她刚刚想起了什么 · /api/personality</span></h2>
    <div id="recentBody"><div class="empty">加载中…</div></div>
  </div>

  <div class="card">
    <h2>提醒 <span class="tag">/api/reminders</span></h2>
    <div id="remBody"><div class="empty">加载中…</div></div>
  </div>

  <div class="card" style="grid-column: 1 / -1;">
    <h2>本周回忆 <span class="tag" id="reportTag">LLM 总结最近 7 天聊天</span>
      <span style="flex:1"></span>
      <button class="btn primary" id="reportBtn">生成本周回忆</button>
    </h2>
    <div id="reportBody"><div class="empty">加载中…</div></div>
  </div>

  <div class="card" style="grid-column: 1 / -1;">
    <h2>对话统计 <span class="tag" id="statsTag">/api/stats</span></h2>
    <div class="kv" id="statsSummary"></div>
  </div>

  <div class="card">
    <h2>活跃时段 <span class="tag">24 小时消息分布</span></h2>
    <div class="chartbox"><canvas id="hourlyChart"></canvas></div>
  </div>

  <div class="card">
    <h2>最近 30 天 <span class="tag">每日消息量</span></h2>
    <div class="chartbox"><canvas id="trendChart"></canvas></div>
  </div>

</section>

<div class="footer">灵汐桌宠 · 状态面板 · 数据来自本机 12393 端口服务，不会上传</div>

<script>
"use strict";

// ---------------- 工具 ----------------
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g,
  (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct = (x) => Math.round((Number(x) || 0) * 100) + "%";

const MOOD_INFO = {
  excited:  { emoji: "🤩", label: "兴奋", score: 5, color: "#f0c66f" },
  happy:    { emoji: "😊", label: "开心", score: 4, color: "#5ee6a8" },
  curious:  { emoji: "🤔", label: "好奇", score: 3, color: "#4fd1c5" },
  thinking: { emoji: "💭", label: "思考", score: 3, color: "#7c6cf0" },
  idle:     { emoji: "😌", label: "悠闲", score: 2, color: "#8a91b8" },
  concerned:{ emoji: "🥺", label: "关切", score: 1, color: "#f06fb4" },
};
const moodInfo = (m) => MOOD_INFO[m] || { emoji: "～", label: m || "—", score: 2, color: "#8a91b8" };

const CHART_DEFAULTS = {
  responsive: true,
  maintainAspectRatio: false,
  plugins: {
    legend: { labels: { color: "#8a91b8", font: { size: 11 } } },
    tooltip: { backgroundColor: "#1e2340", borderColor: "#2a3055", borderWidth: 1 }
  },
  scales: {
    x: { ticks: { color: "#8a91b8", font: { size: 10 } }, grid: { color: "rgba(42,48,85,.4)" } },
    y: { ticks: { color: "#8a91b8", font: { size: 10 } }, grid: { color: "rgba(42,48,85,.4)" } }
  }
};

const charts = {};
function makeChart(id, config) {
  if (charts[id]) charts[id].destroy();
  const el = $(id);
  if (!el || typeof Chart === "undefined") return null;
  charts[id] = new Chart(el, config);
  return charts[id];
}

async function fetchJson(url) {
  try {
    const r = await fetch(url, { cache: "no-store" });
    return await r.json();
  } catch (e) { return { __error: String(e) }; }
}

function tsLabel(ts) {
  if (!ts) return "";
  const d = new Date(Number(ts) * 1000);
  return d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

// ---------------- 渲染 ----------------
function renderBond(aff) {
  const el = $("bondBody");
  if (!aff || aff.__error || aff.enabled === false) {
    el.innerHTML = '<div class="empty">羁绊系统未启用</div>';
    $("stBond").textContent = "未启用";
    $("stBondFoot").textContent = "conf.yaml → affinity_config.enabled";
    return;
  }
  // tier_progress 是 dict：{level, index, ratio, max, into, remaining, ...}
  const tp = aff.tier_progress;
  const prog = typeof tp === "number"
    ? tp
    : Number(tp && (tp.ratio ?? tp.progress ?? 0)) || 0;
  const maxed = !!(tp && tp.max);
  el.innerHTML = `
    <div class="kv">
      <b>当前分数</b><span>${esc(aff.score)} / ${esc(aff.max_score)}</span>
      <b>档位进度</b><span>${maxed ? "已到最高档 🎉" : pct(prog)}</span>
      ${aff.hint ? `<b>提示</b><span>${esc(aff.hint)}</span>` : ""}
      ${aff.last_interaction ? `<b>最近互动</b><span>${esc(aff.last_interaction)}</span>` : ""}
    </div>
    <div class="bar"><i style="width:${maxed ? 100 : pct(prog)}"></i></div>
    <div class="levels">${(aff.levels || []).map((l, i) =>
      `<span class="${i === aff.tier_index ? "now" : ""}">${esc(l.name)}<small style="color:var(--muted)"> ${l.threshold}</small></span>`
    ).join("")}</div>`;
  $("stBond").innerHTML = `${esc(aff.level)}<small>${esc(aff.score)} 分</small>`;
  $("stBondFoot").textContent = maxed ? "已到最高档" : `距下一档 ${pct(prog)}`;
  if (aff.persona_id) $("persona").textContent = "角色：" + aff.persona_id;
}

function renderXp(xp) {
  const el = $("xpBody");
  if (!xp || xp.__error || xp.enabled === false) {
    el.innerHTML = '<div class="empty">成长系统未启用</div>';
    $("stXp").textContent = "未启用";
    $("stXpFoot").textContent = "conf.yaml → xp_config.enabled";
    return;
  }
  const prog = Number(xp.progress_to_next) || 0;
  const achs = xp.achievements || [];
  el.innerHTML = `
    <div class="kv">
      <b>总 XP</b><span>${esc(xp.total_xp)}</span>
      <b>下一级还需</b><span>${esc(xp.xp_to_next)} XP（${pct(prog)}）</span>
      ${xp.last_seen_date ? `<b>最近活跃</b><span>${esc(xp.last_seen_date)}</span>` : ""}
    </div>
    <div class="bar"><i class="teal" style="width:${pct(prog)}"></i></div>
    <div>${achs.length
      ? achs.map((a) => `<span class="pill" style="margin:2px 4px 2px 0;color:var(--gold)">🏅 ${esc(a)}</span>`).join("")
      : '<span style="color:var(--muted);font-size:12px">暂无成就</span>'}</div>`;
  $("stXp").innerHTML = `Lv.${esc(xp.level)}<small>/${esc(xp.max_level)}</small>`;
  $("stXpFoot").textContent = `${esc(xp.total_xp)} XP · ${achs.length} 个成就`;
}

function renderMood(pers, mood) {
  const m = (mood && mood.enabled !== false) ? mood.mood : (pers && pers.mood);
  const reason = (mood && mood.reason) || (pers && pers.mood_reason) || "";
  const info = moodInfo(m);
  $("stMoodEmoji").textContent = info.emoji;
  $("stMood").textContent = info.label;
  $("stMoodFoot").textContent = reason ? esc(reason) : "—";
}

function renderMoodChart(pers) {
  const hist = (pers && pers.mood_history) || [];
  if (!hist.length) return;
  const labels = hist.map((h) => tsLabel(h.ts));
  const data = hist.map((h) => moodInfo(h.mood).score);
  const pointColors = hist.map((h) => moodInfo(h.mood).color);
  makeChart("moodChart", {
    type: "line",
    data: {
      labels,
      datasets: [{
        label: "情绪强度",
        data,
        borderColor: "#7c6cf0",
        backgroundColor: "rgba(124,108,240,.15)",
        fill: true, tension: .35,
        pointBackgroundColor: pointColors, pointRadius: 4,
      }]
    },
    options: {
      ...CHART_DEFAULTS,
      scales: {
        ...CHART_DEFAULTS.scales,
        y: {
          ...CHART_DEFAULTS.scales.y,
          min: 0, max: 5.5,
          ticks: { ...CHART_DEFAULTS.scales.y.ticks, stepSize: 1,
            callback: (v) => ({1:"关切",2:"悠闲",3:"好奇",4:"开心",5:"兴奋"}[v] || "") }
        }
      }
    }
  });
}

function renderMemory(mem) {
  const el = $("memBody");
  if (!mem || mem.__error || mem.ok === false || mem.enabled === false) {
    el.innerHTML = `<div class="empty">${esc((mem && (mem.error || "长期记忆未启用")) || "长期记忆未启用")}</div>`;
    $("stMem").textContent = "未启用";
    $("stMemFoot").textContent = "conf.yaml → memory_config.enabled";
    $("memTag").textContent = "—";
    return;
  }
  $("stMem").innerHTML = `${esc(mem.count)}<small>条</small>`;
  $("stMemFoot").textContent = `backend: ${esc(mem.backend || "?")}${mem.vector_enabled ? " · 向量" : ""}`;
  $("memTag").textContent = `${mem.count} 条 · ${mem.backend || ""}`;

  const facts = mem.facts || [];
  if (!facts.length) {
    el.innerHTML = '<div class="empty">还没有记忆，和她多聊几句吧</div>';
  } else {
    el.innerHTML = `<table>
      <thead><tr><th>记忆</th><th>分类</th><th>召回</th><th>留存</th><th>阶段</th></tr></thead>
      <tbody>${facts.slice(0, 60).map((f) => {
        const r = Number(f.retention);
        const cls = r >= 0.75 ? "ret-high" : r >= 0.4 ? "ret-mid" : "ret-low";
        return `<tr>
          <td style="max-width:420px">${esc(f.text)}</td>
          <td><span class="pill">${esc(f.category)}</span></td>
          <td>${esc(f.hits ?? 0)} 次</td>
          <td><span class="pill ${cls}">${(r * 100).toFixed(0)}%</span></td>
          <td style="color:var(--muted)">${esc(f.stage || "—")}</td>
        </tr>`;
      }).join("")}</tbody></table>`;
  }

  // 遗忘曲线：[{day, retention}, ...]
  const curve = mem.curve || [];
  if (curve.length) {
    const cData = curve.map((p) => (typeof p === "number" ? p : p.retention));
    const cLabels = curve.map((p, i) => (typeof p === "number" ? `${i * 2}天` : `${p.day}天`));
    makeChart("decayChart", {
      type: "line",
      data: {
        labels: cLabels,
        datasets: [{
          label: "留存率（无召回时）",
          data: cData,
          borderColor: "#f06fb4",
          backgroundColor: "rgba(240,111,180,.12)",
          fill: true, tension: .3, pointRadius: 0,
        }]
      },
      options: {
        ...CHART_DEFAULTS,
        scales: { ...CHART_DEFAULTS.scales,
          y: { ...CHART_DEFAULTS.scales.y, min: 0, max: 1, ticks: { ...CHART_DEFAULTS.scales.y.ticks, callback: (v) => v * 100 + "%" } } }
      }
    });
  }
  const ds = mem.decay_summary || {};
  const dm = mem.decay_model || {};
  const active = (ds.fresh || 0) + (ds.stable || 0);
  $("decaySummary").innerHTML = `
    <b>半衰期</b><span>${esc(dm.half_life_days ?? "—")} 天</span>
    <b>留存下限</b><span>${pct(dm.floor ?? "—")}</span>
    <b>活跃记忆</b><span>${esc(active)} 条（新鲜 ${esc(ds.fresh ?? 0)} / 稳固 ${esc(ds.stable ?? 0)}）</span>
    <b>消退中</b><span>${esc(ds.fading ?? 0)} 条 · 微弱 ${esc(ds.faint ?? 0)} 条</span>`;

  // 留存 TOP
  const top = facts.slice().filter((f) => f.retention != null)
    .sort((a, b) => (b.effective_weight || 0) - (a.effective_weight || 0)).slice(0, 12);
  if (top.length) {
    makeChart("retentionChart", {
      type: "bar",
      data: {
        labels: top.map((f) => f.text.length > 14 ? f.text.slice(0, 14) + "…" : f.text),
        datasets: [{
          label: "有效权重",
          data: top.map((f) => Number((f.effective_weight || 0).toFixed(2))),
          backgroundColor: top.map((f) => {
            const r = Number(f.retention);
            return r >= 0.75 ? "#5ee6a8" : r >= 0.4 ? "#f0a35e" : "#f06f6f";
          }),
          borderRadius: 4,
        }]
      },
      options: { ...CHART_DEFAULTS, indexAxis: "y",
        plugins: { ...CHART_DEFAULTS.plugins, legend: { display: false } } }
    });
  }

  // 分类分布
  const byCat = {};
  facts.forEach((f) => { byCat[f.category || "misc"] = (byCat[f.category || "misc"] || 0) + 1; });
  const cats = Object.entries(byCat);
  if (cats.length) {
    makeChart("categoryChart", {
      type: "doughnut",
      data: {
        labels: cats.map(([k]) => k),
        datasets: [{
          data: cats.map(([, v]) => v),
          backgroundColor: ["#7c6cf0", "#4fd1c5", "#f06fb4", "#f0c66f", "#5ee6a8", "#f0a35e", "#4f9df0", "#f06f6f"],
          borderWidth: 0,
        }]
      },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: "right", labels: { color: "#8a91b8", font: { size: 11 } } } } }
    });
  }
}

function renderRecent(pers) {
  const el = $("recentBody");
  const facts = (pers && pers.recent_facts) || [];
  if (!facts.length) {
    el.innerHTML = '<div class="empty">暂无召回记录（先和她聊几句）</div>';
    return;
  }
  el.innerHTML = facts.slice(0, 10).map((f) => {
    const text = typeof f === "string" ? f : (f.text || JSON.stringify(f));
    const meta = typeof f === "object" ? [f.category, f.hits != null ? `召回 ${f.hits} 次` : ""].filter(Boolean).join(" · ") : "";
    return `<div class="fact">${esc(text)}${meta ? `<div class="meta">${esc(meta)}</div>` : ""}</div>`;
  }).join("");
}

function renderReminders(rem) {
  const el = $("remBody");
  if (!rem || rem.__error || rem.enabled === false) {
    el.innerHTML = '<div class="empty">提醒系统未启用</div>';
    return;
  }
  const items = (rem.reminders || []).filter((r) => (r.status || "active") === "active");
  if (!items.length) {
    el.innerHTML = '<div class="empty">没有待办提醒</div>';
    return;
  }
  el.innerHTML = `<table>
    <thead><tr><th>内容</th><th>触发时间</th><th>重复</th></tr></thead>
    <tbody>${items.map((r) => `<tr>
      <td>${esc(r.content || r.text || "")}</td>
      <td style="color:var(--muted)">${esc(r.fire_at || "")}</td>
      <td><span class="pill">${esc(r.repeat_rule || "none")}</span></td>
    </tr>`).join("")}</tbody></table>`;
}

function renderStats(stats) {
  const summary = $("statsSummary");
  if (!stats || stats.__error || stats.ok === false) {
    summary.innerHTML = `<div class="empty">${esc((stats && stats.error) || "统计不可用")}</div>`;
    $("stStreak").textContent = "—";
    $("stStreakFoot").textContent = "尚无聊天记录";
    return;
  }
  const peak = stats.peak_hour != null ? `${stats.peak_hour}:00-${stats.peak_hour + 1}:00` : "—";
  summary.innerHTML = `
    <b>总消息</b><span>${esc(stats.total_messages)} 条（用户 ${esc(stats.user_messages)} / 她 ${esc(stats.ai_messages)}）</span>
    <b>会话数</b><span>${esc(stats.sessions)} 个</span>
    <b>活跃天数</b><span>${esc(stats.active_days)} 天 · 最长连续 ${esc(stats.longest_streak)} 天</span>
    <b>今日消息</b><span>${stats.chatted_today ? esc(stats.today_messages) + " 条 ✨" : "还没聊过，去找她说句话吧"}</span>
    <b>最活跃时段</b><span>${esc(peak)}</span>
    <b>平均句长</b><span>${esc(stats.user_avg_length)} 字</span>
    <b>初次相遇</b><span>${esc(stats.first_chat || "—")}</span>`;

  const streak = Number(stats.current_streak) || 0;
  $("stStreak").innerHTML = `${streak}<small>天</small>`;
  $("stStreakFoot").textContent = streak > 0
    ? (stats.chatted_today ? "今天已互动，继续保持" : "昨天聊过，今天还没来")
    : `历史最长连续 ${stats.longest_streak} 天`;

  // 24h 活跃分布
  if (Array.isArray(stats.hourly) && stats.hourly.length === 24) {
    makeChart("hourlyChart", {
      type: "bar",
      data: {
        labels: Array.from({ length: 24 }, (_, i) => i + "点"),
        datasets: [{
          label: "消息数",
          data: stats.hourly,
          backgroundColor: stats.hourly.map((v) =>
            v === Math.max(...stats.hourly) && v > 0 ? "#f0c66f" : "rgba(124,108,240,.75)"),
          borderRadius: 4,
        }]
      },
      options: { ...CHART_DEFAULTS,
        plugins: { ...CHART_DEFAULTS.plugins, legend: { display: false } } }
    });
  }

  // 近 30 天趋势
  const trend = stats.daily_trend || [];
  if (trend.length) {
    makeChart("trendChart", {
      type: "line",
      data: {
        labels: trend.map((d) => d.date),
        datasets: [{
          label: "每日消息数",
          data: trend.map((d) => d.count),
          borderColor: "#4fd1c5",
          backgroundColor: "rgba(79,209,197,.15)",
          fill: true, tension: .3, pointRadius: 2,
        }]
      },
      options: { ...CHART_DEFAULTS,
        plugins: { ...CHART_DEFAULTS.plugins, legend: { display: false } },
        scales: { ...CHART_DEFAULTS.scales,
          y: { ...CHART_DEFAULTS.scales.y, beginAtZero: true } } }
    });
  }
}

// ---------------- 主流程 ----------------
let autoTimer = null;

async function refresh() {
  $("updated").textContent = "刷新中…";
  const [aff, mood, xp, mem, pers, rem, stats] = await Promise.all([
    fetchJson("/api/affinity"),
    fetchJson("/api/pet-mood"),
    fetchJson("/api/xp"),
    fetchJson("/api/memory"),
    fetchJson("/api/personality"),
    fetchJson("/api/reminders"),
    fetchJson("/api/stats"),
  ]);
  try {
    renderBond(aff);
    renderXp(xp);
    renderMood(pers, mood);
    renderMoodChart(pers);
    renderMemory(mem);
    renderRecent(pers);
    renderReminders(rem);
    renderStats(stats);
    $("updated").textContent = "更新于 " + new Date().toLocaleTimeString("zh-CN");
  } catch (e) {
    $("updated").textContent = "渲染出错：" + e;
  }
}

$("refreshBtn").addEventListener("click", () => throttledRefresh(true));

// ---------------- 关系资产导出 ----------------
$("exportMdBtn").addEventListener("click", () => {
  window.location.href = "/api/memory/export?format=markdown";
});
$("exportJsonBtn").addEventListener("click", () => {
  window.location.href = "/api/memory/export?format=json";
});

// ---------------- 本周回忆 ----------------
function renderReport(rep) {
  const el = $("reportBody");
  const btn = $("reportBtn");
  btn.disabled = false; btn.textContent = "生成本周回忆";
  if (!rep || rep.__error) {
    el.innerHTML = '<div class="empty">周报接口不可用</div>';
    return;
  }
  if (!rep.ok) {
    const snap = rep.snapshot || {};
    const noMsg = rep.reason === "no_messages";
    el.innerHTML = noMsg
      ? '<div class="empty">这一周还没有聊天记录，先去陪她聊几句吧</div>'
      : `<div class="empty">${snap.week_messages != null
          ? `本周已有 ${esc(snap.week_messages)} 条聊天记录，点右上角按钮让她写一份回忆吧`
          : esc(rep.error || "还没有本周回忆，点右上角按钮生成")}</div>`;
    return;
  }
  const parts = [];
  if (rep.title) parts.push(`<div class="report-title">${esc(rep.title)}</div>`);
  if (rep.summary) parts.push(`<div class="report-summary">${esc(rep.summary)}</div>`);
  if (Array.isArray(rep.highlights) && rep.highlights.length) {
    parts.push(`<div>${rep.highlights.map((h) =>
      `<div class="report-highlight" style="margin:4px 0">✦ ${esc(h)}</div>`).join("")}</div>`);
  }
  if (rep.mood) parts.push(`<div class="report-meta">这周的心情：${esc(rep.mood)}</div>`);
  if (rep.favorite_quote)
    parts.push(`<div class="report-quote">「${esc(rep.favorite_quote)}」</div>`);
  if (rep.next_week) parts.push(`<div class="report-wish">下周的小愿望：${esc(rep.next_week)}</div>`);
  parts.push(`<div class="report-meta">生成于 ${esc(rep.generated_at || "")} · 本周 ${esc(rep.week_messages ?? "?")} 条消息</div>`);
  el.innerHTML = parts.join("");
}

async function loadReport() {
  renderReport(await fetchJson("/api/weekly-report"));
}

async function generateReport() {
  const btn = $("reportBtn");
  btn.disabled = true; btn.textContent = "她正在回忆这周…（约需几秒）";
  $("reportBody").innerHTML = '<div class="empty">正在翻阅这一周的对话…</div>';
  try {
    const r = await fetch("/api/weekly-report", { method: "POST" });
    renderReport(await r.json());
  } catch (e) {
    btn.disabled = false; btn.textContent = "生成本周回忆";
    $("reportBody").innerHTML = `<div class="empty">生成失败：${esc(e)}</div>`;
  }
}

$("reportBtn").addEventListener("click", generateReport);
loadReport();

// ---------------- 实时推送（WS，替代轮询；断线自动回退轮询） ----------------
let ws = null, wsRetry = 0, wsAlive = false;
let lastRefreshTs = 0;

function setWsStatus() {
  const el = $("wsStatus");
  if (wsAlive) {
    el.textContent = "● 实时推送"; el.className = "live";
    el.title = "数据变化时立即更新，无需轮询";
  } else {
    el.textContent = "○ 轮询模式"; el.className = "down";
    el.title = "实时推送不可用，每 30 秒轮询一次";
  }
}

// 轮询备用开关：WS 在线时不轮询，掉线后（且备用开着）恢复轮询
function applyAuto() {
  if (autoTimer) { clearInterval(autoTimer); autoTimer = null; }
  if (autoOn && !wsAlive) autoTimer = setInterval(refresh, 30000);
  const btn = $("autoBtn");
  btn.textContent = autoOn ? "轮询备用：开" : "轮询备用：关";
  btn.classList.toggle("on", autoOn);
  if (!autoOn && !wsAlive) {
    // 备用也被用户关掉且没有实时通道：至少 5 分钟兜底刷一次
    autoTimer = setInterval(refresh, 300000);
  }
}

let autoOn = true;

function throttledRefresh(force) {
  const now = Date.now();
  if (!force && now - lastRefreshTs < 2000) return;
  lastRefreshTs = now;
  refresh();
}

function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  try { ws = new WebSocket(`${proto}://${location.host}/ws/dashboard`); }
  catch (e) { setWsStatus(); scheduleWsRetry(); return; }

  ws.onopen = () => { wsAlive = true; wsRetry = 0; setWsStatus(); applyAuto(); };
  ws.onmessage = (ev) => {
    let msg = null;
    try { msg = JSON.parse(ev.data); } catch (e) { return; }
    if (msg.type === "batch" && Array.isArray(msg.events) && msg.events.length) {
      throttledRefresh(false);  // 数据变了，节流刷新
    }
  };
  ws.onclose = () => { wsAlive = false; setWsStatus(); applyAuto(); scheduleWsRetry(); };
  ws.onerror = () => { try { ws.close(); } catch (e) {} };
}

function scheduleWsRetry() {
  const delay = Math.min(30000, 3000 * Math.pow(2, wsRetry++));
  setTimeout(() => { if (!wsAlive) connectWs(); }, delay);
}

$("autoBtn").addEventListener("click", () => { autoOn = !autoOn; applyAuto(); });

applyAuto();      // 初始：WS 未连上时先走轮询备用
setWsStatus();
connectWs();
refresh();
</script>
</body>
</html>
"""

__all__ = ["DASHBOARD_PAGE"]
