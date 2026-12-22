# 文件: src/lingxi_pet/routes.py

import json
import os
from datetime import datetime
from urllib.parse import quote

# 核心改动 2: 保持这个类型检查导入，它不会导致循环
from typing import TYPE_CHECKING, Any, Dict, Optional
from uuid import uuid4

import numpy as np
from fastapi import APIRouter, Body, File, Response, UploadFile, WebSocket
from fastapi.responses import FileResponse, HTMLResponse
from loguru import logger
from starlette.websockets import WebSocketDisconnect

if TYPE_CHECKING:
    from .server import WebSocketServer

from .affinity import get_affinity_manager
from .bond_behavior import get_behavior, pick_tap_reaction
from .dashboard_page import DASHBOARD_PAGE
from .desktop_awareness import get_desktop_snapshot
from .language_settings import (
    describe_engines,
    load_settings,
    options_payload,
    update_settings,
)
from .memory_core import get_long_term_manager
from .conversation_stats import build_stats
from .dashboard_ws import dashboard_ws_endpoint
from .personality_loop import get_personality_loop
from .pet_mood import get_pet_mood_machine
from .reminder_scheduler import get_reminder_scheduler, parse_natural_reminder
from .runtime_context import RuntimeContext
from .weekly_report import generate_weekly_report, load_weekly_report, week_snapshot
from .ws_gateway import WsGateway
from .xp_system import get_xp_system

# 桌宠窗口的固定标题，启动器靠它定位窗口（必须与 desktop_pet.py 保持一致）
PET_WINDOW_TITLE = "AI Companion Agent 桌宠"

# ---------------------------------------------------------------------------
# 桌宠模式桥接垫片
#
# 前端产物里，布局分支由 Electron 的 IPC 事件决定：
#   const isElectron = window.api !== undefined
#   ipcRenderer.on("mode-changed", (e, mode) => setMode(mode))
#   mode === "pet" 时会渲染 <Live2D isPet /> + <InputSubtitle isPet />
#                    （即只有人物 + 输入框 + 麦克风按钮）
#
# 我们在 /pet 页面里先注入这个垫片，把 Electron 的桥接 API 用纯 Web 的方式
# 模拟出来，于是无需重新编译前端就能进入真正的“桌宠模式”。
# ---------------------------------------------------------------------------
PET_BRIDGE_SHIM = """
<!-- AI Companion Agent 桌宠模式桥接垫片（后端 /pet 路由注入） -->
<script>
(function () {
  var MODE = "pet";
  var channels = Object.create(null);

  function listen(channel, cb) {
    if (typeof cb !== "function") { return function () {}; }
    (channels[channel] || (channels[channel] = [])).push(cb);
    // 注册的同时立刻派发一次「当前模式」，让 React 首屏就切到 pet 布局
    if (channel === "mode-changed" || channel === "pre-mode-changed") {
      setTimeout(function () { try { cb({}, MODE); } catch (err) { console.error(err); } }, 0);
    }
    return function () {};
  }

  window.electron = window.electron || {};
  window.electron.ipcRenderer = {
    on: listen,
    once: listen,
    addListener: listen,
    off: function () {},
    removeListener: function () {},
    removeAllListeners: function (channel) {
      if (channel) { delete channels[channel]; } else { channels = Object.create(null); }
    },
    send: function () {},
    sendSync: function () { return null; },
    invoke: function () { return Promise.resolve(null); }
  };
  // 前端 TitleBar 会直接读 window.electron.process.platform，缺了会直接抛异常
  window.electron.process = {
    platform: "win32",
    versions: { electron: "0.0.0", chrome: "", node: "" }
  };
  window.electron.app = { getVersion: function () { return Promise.resolve("web"); } };

  function noop() { return undefined; }

  window.api = new Proxy({}, {
    has: function () { return true; },
    get: function (target, prop) {
      if (prop === "onModeChanged") {
        return function (cb) {
          if (typeof cb === "function") {
            setTimeout(function () { try { cb(MODE); } catch (err) {} }, 0);
          }
          return function () {};
        };
      }
      if (typeof prop === "string" && prop.indexOf("on") === 0) {
        return function () { return function () {}; };
      }
      return noop;
    }
  });

  // ---------------------------------------------------------------------------
  // 人物大小 / 位置：推动 & 缩放
  //   - 出场大小：URL 参数 ?scale=（默认 0.65）；对 Live2D 画布整体做 CSS
  //     缩放，锚点在底部中央，人物始终「站」在窗口底部；
  //   - 滚轮：放大 / 缩小人物（0.15~2.5）；
  //   - 按住拖动：在窗口内推动人物（拖动期间暂时关掉 pywebview 的窗口级
  //     easy_drag，否则窗口会跟着一起动；松手恢复）；
  //   - Ctrl + 拖动：移动整个桌宠窗口；
  //   - 双击人物：恢复出场大小和位置；
  //   - 调整结果存 localStorage（petModelTransform），下次启动自动还原。
  // ---------------------------------------------------------------------------
  var petScale = parseFloat(new URLSearchParams(location.search).get("scale"));
  if (!(petScale > 0.05 && petScale < 2)) { petScale = 0.65; }
  var modelTf = { s: petScale, dx: 0, dy: 0 };
  try {
    var savedTf = JSON.parse(localStorage.getItem("petModelTransform") || "null");
    if (savedTf && isFinite(savedTf.s) && savedTf.s > 0.05 && savedTf.s < 3 &&
        isFinite(savedTf.dx) && isFinite(savedTf.dy)) {
      modelTf = { s: savedTf.s, dx: savedTf.dx, dy: savedTf.dy };
    }
  } catch (err) { /* localStorage 不可用就用出场默认 */ }

  var modelStyle = document.createElement("style");
  if (document.head) { document.head.appendChild(modelStyle); }
  else { document.addEventListener("DOMContentLoaded", function () { document.head.appendChild(modelStyle); }); }
  function paintModelTf() {
    modelStyle.textContent = "#root canvas{transform:translate(" + modelTf.dx.toFixed(1) +
      "px," + modelTf.dy.toFixed(1) + "px) scale(" + modelTf.s.toFixed(4) +
      ");transform-origin:50% 100%;}";
  }
  function saveModelTf() {
    try { localStorage.setItem("petModelTransform", JSON.stringify(modelTf)); } catch (err) {}
  }
  function resetModelTf() {
    modelTf = { s: petScale, dx: 0, dy: 0 };
    saveModelTf();
    paintModelTf();
  }
  paintModelTf();

  function pyApi() {
    return (window.pywebview && window.pywebview.api) || null;
  }
  function setWindowDrag(on) {
    try {
      var a = pyApi();
      if (a && a.pet_set_window_drag) { a.pet_set_window_drag(!!on); }
    } catch (err) { /* 浏览器模式没有桥，忽略 */ }
  }

  // 滚轮缩放。capture + stopPropagation：拦在 React 自带的 scrollToResize
  // 之前，避免「滚一下缩两下」；只在画布上生效（对话框 / 输入框上滚动不动人物）
  document.addEventListener("wheel", function (e) {
    var t = e.target;
    if (!t || t.tagName !== "CANVAS") { return; }
    e.preventDefault();
    e.stopPropagation();
    var factor = e.deltaY < 0 ? 1.08 : 1 / 1.08;
    var ns = modelTf.s * factor;
    if (ns < 0.15 || ns > 2.5) { return; }
    modelTf.s = ns;
    paintModelTf();
    saveModelTf();
  }, { capture: true, passive: false });

  // 拖动：普通拖 = 推动人物；Ctrl 拖 = 移动窗口。
  // 移动超过 4px 才算拖动，纯点击（触发动作）不受影响。
  var modelDrag = null;
  document.addEventListener("pointerdown", function (e) {
    var t = e.target;
    if (e.button !== 0 || !t || t.tagName !== "CANVAS") { return; }
    try { t.setPointerCapture(e.pointerId); } catch (err) {}
    modelDrag = {
      isWin: e.ctrlKey,
      sx: e.clientX, sy: e.clientY,
      dx0: modelTf.dx, dy0: modelTf.dy,
      lx: e.clientX, ly: e.clientY,
      moved: false, raf: 0, pend: null
    };
    // 立刻关掉窗口级 easy_drag：再晚一点的话，第一下鼠标移动会把窗口也拖走
    setWindowDrag(false);
  }, true);
  document.addEventListener("pointermove", function (e) {
    if (!modelDrag) { return; }
    var dx = e.clientX - modelDrag.sx;
    var dy = e.clientY - modelDrag.sy;
    if (!modelDrag.moved) {
      if (Math.abs(dx) < 4 && Math.abs(dy) < 4) { return; }
      modelDrag.moved = true;
    }
    if (modelDrag.isWin) {
      // Ctrl 拖动：移动整个窗口（rAF 节流，每帧最多一次原生调用）
      modelDrag.pend = { dx: e.clientX - modelDrag.lx, dy: e.clientY - modelDrag.ly };
      modelDrag.lx = e.clientX; modelDrag.ly = e.clientY;
      if (!modelDrag.raf) {
        modelDrag.raf = requestAnimationFrame(function () {
          if (!modelDrag) { return; }
          modelDrag.raf = 0;
          var p = modelDrag.pend;
          if (p) {
            modelDrag.pend = null;
            var a = pyApi();
            if (a && a.pet_move_by) { a.pet_move_by(p.dx, p.dy); }
          }
        });
      }
    } else {
      // 推动人物：直接平移画布
      modelTf.dx = modelDrag.dx0 + dx;
      modelTf.dy = modelDrag.dy0 + dy;
      paintModelTf();
    }
  }, true);
  function endModelDrag() {
    if (!modelDrag) { return; }
    if (modelDrag.raf) { cancelAnimationFrame(modelDrag.raf); }
    if (modelDrag.moved) {
      window.__petSuppressTap = Date.now();
      if (!modelDrag.isWin) { saveModelTf(); }
    }
    setWindowDrag(true);
    modelDrag = null;
  }
  document.addEventListener("pointerup", endModelDrag, true);
  document.addEventListener("pointercancel", endModelDrag, true);
  window.addEventListener("blur", endModelDrag);

  // 双击人物：恢复出场大小和位置
  document.addEventListener("dblclick", function (e) {
    var t = e.target;
    if (!t || t.tagName !== "CANVAS") { return; }
    resetModelTf();
  }, true);

  // 首次使用提示（只显示一次）
  try {
    if (!localStorage.getItem("petGestureHintShown")) {
      localStorage.setItem("petGestureHintShown", "1");
      setTimeout(function () {
        var tip = document.createElement("div");
        tip.className = "pet-gesture-hint";
        tip.textContent = "拖动＝推动她 · 滚轮＝缩放 · 双击＝复位 · Ctrl 拖动＝移动窗口";
        document.body.appendChild(tip);
        requestAnimationFrame(function () { tip.classList.add("on"); });
        setTimeout(function () {
          tip.classList.remove("on");
          setTimeout(function () { tip.remove(); }, 400);
        }, 6000);
      }, 2500);
    }
  } catch (err) { /* localStorage 不可用就算了 */ }

  // 关闭桌宠（透明无边框窗口没有标题栏和关闭按钮）：
  //   - 500ms 内连按两次 Esc
  //   - 或 Ctrl+Q
  // 依赖 pywebview 注入的 window.pywebview.api.pet_close()；浏览器模式下载是空操作。
  var lastEsc = 0;
  function closePet() {
    try {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.pet_close) {
        window.pywebview.api.pet_close();
      }
    } catch (err) { console.error("pet_close failed", err); }
  }
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      var now = Date.now();
      if (now - lastEsc < 500) { closePet(); }
      lastEsc = now;
    } else if (e.ctrlKey && (e.key === "q" || e.key === "Q")) {
      closePet();
    }
  });

  // ---------------------------------------------------------------------------
  // 点击模型触发动作：
  //   点到 Live2D 画布（即人物身上）→ 把点击位置（相对画布的 0~1 坐标）发给
  //   /api/pet-tap，后端据此区分「摸头 / 戳身体」，用各自的动作池抽一个动作
  //   广播回来，前端收到后立刻切换动作。700ms 防抖，避免连点刷屏。
  // ---------------------------------------------------------------------------
  var lastPetTap = 0;
  document.addEventListener("pointerup", function (e) {
    var target = e.target;
    if (!target || target.tagName !== "CANVAS") { return; }
    var now = Date.now();
    if (now - lastPetTap < 700) { return; }
    // 刚完成一次拖动（推动人物 / 移动窗口）不算点击，避免拖着走还触发动作
    if (window.__petSuppressTap && now - window.__petSuppressTap < 400) { return; }
    lastPetTap = now;
    var payload = {};
    try {
      var r = target.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        payload = {
          x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)),
          y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))
        };
      }
    } catch (err) { /* 拿不到坐标就退回随机动作 */ }
    try {
      fetch("/api/pet-tap", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      }).catch(function () {});
    } catch (err) { /* 浏览器模式忽略 */ }
  }, true);
  // ---------------------------------------------------------------------------
  // 对话框（字幕 + 输入面板）自由拖动 / 缩放
  //   - 面板顶部中央有一条小把手，按住即可把整个对话框拖到屏幕任意位置；
  //   - 右下角是浏览器原生 resize 把手，拖拽即可放大/缩小面板；
  //   - 双击顶部把手恢复默认位置（底部居中）；
  //   - 位置与大小存 localStorage，下次启动自动还原。
  // 定位不依赖 Chakra 的哈希类名（css-xxxx 每次重新构建会变），
  // 而是从输入框往上找「同时包含 Close subtitle 按钮」的那个祖先容器。
  // ---------------------------------------------------------------------------
  (function () {
    var LS_KEY = "petDialogGeom_v1";
    var DEFAULT_BOTTOM_GAP = 120; // 默认贴底时的留白，与原布局观感一致

    function findPanel() {
      var input = document.querySelector("input[placeholder]");
      if (!input) { return null; }
      var el = input;
      while (el && el !== document.body) {
        if (el.querySelector('[aria-label="Close subtitle"]')) { return el; }
        el = el.parentElement;
      }
      return null;
    }

    function readGeom() {
      try { return JSON.parse(localStorage.getItem(LS_KEY) || "null"); }
      catch (err) { return null; }
    }
    function writeGeom(g) {
      // 内容还没渲染完时量到的高度不可信，太小就不落盘
      if (!g || !g.w || !g.h || g.w < 200 || g.h < 90) { return; }
      try { localStorage.setItem(LS_KEY, JSON.stringify(g)); } catch (err) {}
    }

    function currentGeom(panel) {
      var r = panel.getBoundingClientRect();
      return {
        x: Math.round(r.left), y: Math.round(r.top),
        w: Math.round(r.width), h: Math.round(r.height)
      };
    }

    function defaultGeom(panel) {
      var g = currentGeom(panel);
      // h 传 0 = 高度自适应内容（此时输入行可能还没渲染，量到的高度不可信）
      return {
        x: Math.max(0, Math.round((window.innerWidth - g.w) / 2)),
        y: Math.max(0, window.innerHeight - g.h - DEFAULT_BOTTOM_GAP),
        w: g.w, h: 0
      };
    }

    // 是否具备「窗口控制能力」：pywebview 模式下对话框才能拖出窗口 / 脱离应用
    function apiReady() {
      return !!(window.pywebview && window.pywebview.api);
    }

    // 整块屏幕（视口坐标系）：屏幕坐标减去窗口在屏幕上的位置。
    // 有 pywebview 时按这个范围限制，而不是按窗口范围 —— 否则对话框永远
    // 出不了人物框（窗口不会因为面板挪动而变大，形成死锁）。
    function screenBox() {
      var sc = window.screen || {};
      var left = typeof sc.availLeft === "number" ? sc.availLeft : 0;
      var top = typeof sc.availTop === "number" ? sc.availTop : 0;
      var w = sc.availWidth || window.innerWidth;
      var h = sc.availHeight || window.innerHeight;
      return {
        x0: left - window.screenX, y0: top - window.screenY,
        x1: left + w - window.screenX, y1: top + h - window.screenY
      };
    }

    // 限制面板至少留 60px 在允许范围内，避免被拖没影了
    function clamp(g) {
      var box = apiReady()
        ? screenBox()
        : { x0: 0, y0: 0, x1: window.innerWidth, y1: window.innerHeight };
      var keep = 60;
      g.w = Math.min(Math.max(g.w, 200), Math.max(200, box.x1 - box.x0));
      if (g.h) {
        g.h = Math.min(Math.max(g.h, 110), Math.max(110, box.y1 - box.y0));
      }
      g.x = Math.min(Math.max(g.x, box.x0 - g.w + keep), Math.max(box.x0, box.x1 - keep));
      g.y = Math.min(Math.max(g.y, box.y0), Math.max(box.y0, box.y1 - 48));
      return g;
    }

    function apply(panel, g) {
      panel.classList.add("pet-dlg-free");
      panel.style.left = g.x + "px";
      panel.style.top = g.y + "px";
      panel.style.width = g.w + "px";
      panel.style.height = g.h ? g.h + "px" : "";
    }

    function setup() {
      var panel = findPanel();
      if (!panel || panel.__petDlgFree) { return !!panel; }
      panel.__petDlgFree = true;

      apply(panel, clamp(readGeom() || defaultGeom(panel)));

      // 「拖出人物框」提示条：拖动中一旦越出窗口边界就提示松手会脱离
      var hint = document.createElement("div");
      hint.className = "pet-detach-hint";
      hint.textContent = "松手 → 变成独立窗口，可放到屏幕任意位置";
      document.body.appendChild(hint);
      function paintDetachHint(on) {
        document.documentElement.classList.toggle("pet-dlg-willdetach", !!on);
      }
      // 面板（含四边 24px 余量）是否已经越出当前窗口
      function isOutside() {
        var m = 24;
        var r = panel.getBoundingClientRect();
        return (
          r.left < -m || r.top < -m ||
          r.right > window.innerWidth + m || r.bottom > window.innerHeight + m
        );
      }

      // 拖动：只有按在「顶部把手」（即面板本身暴露的伪元素区域）上才生效，
      // 不影响输入框 / 按钮 / 关闭字幕按钮的正常点击。
      // 面板可以拖到窗口外（整块屏幕范围），松手时自动「脱离应用」
      // 变成独立置顶小窗 —— 窗口本体无法承载越界内容，脱离才能真正全屏移动。
      // 用 Pointer Events + setPointerCapture：不加 capture 的话，光标一旦
      // 拖出窗口边界，mousemove 就不再派发，对话框永远出不了窗口。
      // capture 之后指针事件会一直跟到窗口外，越界松手即可触发「脱离」。
      panel.addEventListener("pointerdown", function (e) {
        if (e.button !== 0 || e.target !== panel) { return; }
        e.preventDefault();
        e.stopPropagation(); // 同时避免触发 pywebview 的窗口级 easy_drag
        try { panel.setPointerCapture(e.pointerId); } catch (err) {}
        var start = currentGeom(panel);
        var sx = e.clientX, sy = e.clientY;
        var moved = false;
        function onMove(ev) {
          moved = true;
          apply(panel, clamp({
            x: start.x + (ev.clientX - sx),
            y: start.y + (ev.clientY - sy),
            w: start.w, h: start.h
          }));
          paintDetachHint(isOutside());
        }
        function onUp(ev) {
          panel.removeEventListener("pointermove", onMove, true);
          panel.removeEventListener("pointerup", onUp, true);
          panel.removeEventListener("pointercancel", onUp, true);
          var outside = moved && isOutside();
          paintDetachHint(false);
          var r = panel.getBoundingClientRect();
          if (outside && apiReady() && window.pywebview.api.pet_detach_chat) {
            try {
              window.pywebview.api.pet_detach_chat(
                Math.round(window.screenX + r.left),
                Math.round(window.screenY + r.top),
                Math.round(r.width),
                Math.round(r.height)
              );
            } catch (err) { /* 忽略：老版本 API 不存在 */ }
          }
          // 面板收回窗口内（脱离后它会被自动隐藏；没脱离时避免半截在屏幕外）
          apply(panel, clamp({
            x: Math.min(Math.max(r.left, 0), Math.max(0, window.innerWidth - r.width - 8)),
            y: Math.min(Math.max(r.top, 0), Math.max(0, window.innerHeight - r.height - 8)),
            w: r.width, h: r.height
          }));
          writeGeom(currentGeom(panel));
        }
        panel.addEventListener("pointermove", onMove, true);
        panel.addEventListener("pointerup", onUp, true);
        panel.addEventListener("pointercancel", onUp, true);
      }, true);

      // 双击把手 → 清除记忆，恢复默认位置
      panel.addEventListener("dblclick", function (e) {
        if (e.target !== panel) { return; }
        try { localStorage.removeItem(LS_KEY); } catch (err) {}
        apply(panel, defaultGeom(panel));
      });

      // 右下角原生 resize 结束后保存尺寸
      if (window.ResizeObserver) {
        var t = 0;
        new ResizeObserver(function () {
          clearTimeout(t);
          t = setTimeout(function () {
            // 内容被截断说明高度还不是自然值（多半是内容还没渲染完），先不落盘
            if (panel.scrollHeight > panel.clientHeight + 2) { return; }
            writeGeom(currentGeom(panel));
          }, 200);
        }).observe(panel);
      }

      // 用户主动操作（拖动 / 原生缩放）结束后无条件保存一次
      panel.addEventListener("pointerup", function () {
        setTimeout(function () { writeGeom(currentGeom(panel)); }, 60);
      });

      // 浏览器窗口尺寸变化时把面板拉回可视区
      window.addEventListener("resize", function () {
        apply(panel, clamp(currentGeom(panel)));
      });
      // 面板几何变化后通知窗口控制模块刷新「可点区域」
      panel.addEventListener("pointerup", function () {
        try { window.dispatchEvent(new Event("pet-dlg-geom")); } catch (err) {}
      });

      // React 重渲染理论上会保留内联样式，这里兜底每 2s 检查一次
      setInterval(function () {
        if (getComputedStyle(panel).position !== "fixed") {
          apply(panel, clamp(readGeom() || defaultGeom(panel)));
        }
      }, 2000);
      return true;
    }

    // 前端是异步渲染的，轮询等 pet 布局出现（最多 20s）
    var tries = 0;
    (function wait() {
      if (setup()) { return; }
      if (++tries > 200) { return; }
      setTimeout(wait, 100);
    })();
  })();

  // ---------------------------------------------------------------------------
  // 窗口控制（仅 pywebview 模式可用；浏览器模式下自动隐藏）
  //   - 👻 右上角圆钮：鼠标穿透开关 —— 开启后整个桌宠窗口点击全穿透，
  //     不挡下面任何应用。开启后按钮本身依然点得到：后端会持续上报
  //     「自带 UI 的可点区域」，光标进入这些区域时自动临时恢复可点击，
  //     所以不会出现「开了就关不掉」（Ctrl+Alt+X 全局热键是双保险）
  //   - 💬 聊天按钮：打开 / 收回独立聊天窗（对话框脱离应用）
  //   - ◢ 右下角把手：按住拖动缩放整个桌宠窗口（无边框窗口没有系统边框）
  //   - ⛶ 对话框右上角小钮 / 把对话框拖出人物框：拆成独立聊天窗
  // ---------------------------------------------------------------------------
  (function () {
    function api() {
      return (window.pywebview && window.pywebview.api) || null;
    }
    var CT_KEY = "petClickThrough";

    var tries = 0;
    (function waitApi() {
      // api 就绪后还要等 document.body —— pywebview 可能在页面解析早期就注入桥
      if (api() && document.body) { init(); return; }
      if (++tries > 300) { if (api()) { init(); } return; }
      setTimeout(waitApi, 100);
    })();

    var initRetries = 0;
    function init() {
      if (!api() || !document.body) { return; } // 浏览器模式：无窗口控制
      try {
        initInner();
      } catch (err) {
        // 任何一步失败都不能让整个窗口控制哑掉：清掉半成品重试，并把错误
        // 回传给后端日志（pet_log），方便远程定位
        try { window.__petInitErr = String((err && err.message) || err); } catch (e) {}
        try { api().pet_log("pet 窗口控制初始化失败: " + window.__petInitErr); } catch (e) {}
        Array.prototype.forEach.call(
          document.querySelectorAll(".pet-win-btn, .pet-win-grip, .pet-lang-panel"),
          function (el) { el.remove(); }
        );
        if (++initRetries <= 10) { setTimeout(init, 1000); }
      }
    }

    function initInner() {

      // ---- 鼠标穿透开关 ------------------------------------------------
      var ctBtn = document.createElement("div");
      ctBtn.className = "pet-win-btn";
      ctBtn.title = "鼠标穿透：开启后点击穿过桌宠，不挡下面的应用（Ctrl+Alt+X 切换）";
      ctBtn.textContent = "👻";
      ctBtn.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      document.body.appendChild(ctBtn);
      function paintCt(on) {
        ctBtn.classList.toggle("on", !!on);
        ctBtn.title = on
          ? "穿透已开启：点击会穿过桌宠（鼠标移到本按钮上仍可点击）。Ctrl+Alt+X 也能切换"
          : "鼠标穿透：开启后点击穿过桌宠，不挡下面的应用（Ctrl+Alt+X 切换）";
      }
      var ctOn = false;
      // 用后端返回的真实结果校准按钮，避免「以为开了其实没开 / 以为关了其实还开着」
      function applyCt(next) {
        var p = api().pet_set_click_through(next);
        if (!p || !p.then) { return; }
        p.then(function (res) {
          if (res !== "on" && res !== "off") { paintCt(false); ctOn = false; return; }
          ctOn = res === "on";
          paintCt(ctOn);
          try { localStorage.setItem(CT_KEY, ctOn ? "1" : "0"); } catch (err) {}
        }).catch(function () {});
      }
      ctBtn.addEventListener("click", function () { applyCt(!ctOn); });
      try { ctOn = localStorage.getItem(CT_KEY) === "1"; } catch (err) {}
      paintCt(ctOn);
      // 上次开着穿透的话，启动后恢复（以真实结果为准）
      applyCt(ctOn);
      // 再向后端核对一次（例如上个进程留下的状态）
      api().pet_get_click_through().then(function (state) {
        var real = state === "on";
        if (real !== ctOn) { ctOn = real; paintCt(real); }
      }).catch(function () {});

      // ---- 聊天窗按钮（对话框脱离 / 收回）------------------------------
      var chatBtn = document.createElement("div");
      chatBtn.className = "pet-win-btn pet-win-btn-chat";
      chatBtn.textContent = "💬";
      chatBtn.title = "把对话框拆成独立小窗（可放到屏幕任意位置）";
      chatBtn.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      document.body.appendChild(chatBtn);
      var chatOpen = false;
      chatBtn.addEventListener("click", function () {
        if (chatOpen) {
          api().pet_attach_chat();
          chatOpen = false;
          paintChat(false);
        } else {
          api().pet_detach_chat();
          chatOpen = true;
          paintChat(true);
        }
      });
      function paintChat(open) {
        chatBtn.classList.toggle("on", !!open);
        chatBtn.title = open
          ? "收回独立聊天窗（内嵌对话框会自动回来）"
          : "把对话框拆成独立小窗（可放到屏幕任意位置）";
        // 独立窗开着时隐藏内嵌对话框，避免两个界面重复显示同一段对话
        document.documentElement.classList.toggle("pet-dlg-detached", !!open);
      }

      // ---- 语言设置按钮（🌐）：回复语言 / 语音语言 / 识别语言 -------------
      // 语言会立即生效（回复语言走动态提示词，语音语言直接改 TTS 引擎字段），
      // 选择结果由后端持久化在 language_state/pet_language.json。
      var langBtn = document.createElement("div");
      langBtn.className = "pet-win-btn pet-win-btn-lang";
      langBtn.textContent = "🌐";
      langBtn.title = "语言设置：回复语言 / 语音语言 / 识别语言";
      langBtn.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      document.body.appendChild(langBtn);

      var langPanel = document.createElement("div");
      langPanel.className = "pet-lang-panel";
      document.body.appendChild(langPanel);
      var langOpen = false;

      // 面板数据缓存：POST 的响应也带 options，缺字段时用缓存兜底，
      // 避免「点一下 chip 面板选项全没了」
      var langCache = null;
      function renderLanguage(data) {
        data = data || {};
        if (data.options) { langCache = data; }
        var src = langCache || data;
        var settings = data.settings || {};
        var options = src.options || {};
        var engines = src.engines || data.engines || {};
        var rows = [
          { key: "reply_language", label: "回复语言（文字）" },
          { key: "speech_language", label: "语音语言（发音）" },
          { key: "asr_language", label: "识别语言（麦克风）" }
        ];
        var html = '<div class="pet-lang-title">🌐 语言设置</div>';
        rows.forEach(function (row) {
          html += '<div class="pet-lang-row"><div class="pet-lang-label">' + row.label + "</div>";
          html += '<div class="pet-lang-chips">';
          (options[row.key] || []).forEach(function (opt) {
            var on = (settings[row.key] || "") === opt.value ? " on" : "";
            html += '<div class="pet-lang-chip' + on + '" data-key="' + row.key +
                    '" data-value="' + opt.value + '">' + opt.label + "</div>";
          });
          html += "</div></div>";
        });
        var notes = [];
        var tts = engines.tts || {};
        var asr = engines.asr || {};
        notes.push("语音引擎：" + (tts.provider || "-") +
                   (tts.switchable ? "（可切换）" : "（不支持切换，仅保存设置）"));
        notes.push("识别引擎：" + (asr.provider || "-") +
                   (asr.switchable ? "（可切换）" : "（自动识别）"));
        if (settings.speech_language && settings.reply_language !== "auto" &&
            settings.speech_language !== settings.reply_language) {
          notes.push("提示：语音语言与回复语言不一致时发音会不自然。");
        }
        html += '<div class="pet-lang-note">' + notes.join("<br>") + "</div>";
        langPanel.innerHTML = html;
      }

      function loadLanguage() {
        fetch("/api/language").then(function (r) { return r.json(); }).then(function (data) {
          if (data && data.ok) { renderLanguage(data); }
          else { langPanel.innerHTML = '<div class="pet-lang-note">读取语言设置失败</div>'; }
        }).catch(function () {
          langPanel.innerHTML = '<div class="pet-lang-note">读取语言设置失败（后端没在跑？）</div>';
        });
      }

      function paintLang(open) {
        langOpen = !!open;
        langPanel.classList.toggle("open", langOpen);
        langBtn.classList.toggle("on", langOpen);
        if (langOpen) { loadLanguage(); }
        setTimeout(reportRects, 60);
      }

      langBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        paintLang(!langOpen);
      });
      langPanel.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      langPanel.addEventListener("click", function (e) {
        var chip = e.target && e.target.closest ? e.target.closest(".pet-lang-chip") : null;
        if (!chip) { return; }
        var patch = {};
        patch[chip.getAttribute("data-key")] = chip.getAttribute("data-value") || "";
        // 先本地高亮，避免网络往返期间界面没反应
        var siblings = chip.parentNode ? chip.parentNode.children : [];
        Array.prototype.forEach.call(siblings, function (el) { el.classList.remove("on"); });
        chip.classList.add("on");
        fetch("/api/language", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(patch)
        }).then(function (r) { return r.json(); }).then(function (data) {
          if (data && data.ok) { renderLanguage(data); }
        }).catch(function () {});
      });
      // 点空白处 / Esc 收起面板
      document.addEventListener("pointerdown", function (e) {
        if (!langOpen) { return; }
        if (langPanel.contains(e.target) || langBtn.contains(e.target)) { return; }
        paintLang(false);
      }, true);
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && langOpen) { paintLang(false); }
      });

      // ---- 记忆按钮（🧠）：查看 / 添加 / 删除长期记忆 ----------------------
      // 记忆存在 memory_vault/<persona_id>.json；模型对话中也会通过
      // remember_fact / recall_memory / forget_memory 工具读写同一份存储。
      var memBtn = document.createElement("div");
      memBtn.className = "pet-win-btn pet-win-btn-mem";
      memBtn.textContent = "✨";
      memBtn.title = "人格快照：关系进度 / 情绪曲线 / 心阁留存与召回溯源";
      memBtn.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      document.body.appendChild(memBtn);

      var memPanel = document.createElement("div");
      memPanel.className = "pet-lang-panel pet-mem-panel";
      document.body.appendChild(memPanel);
      var memOpen = false;

      var MEM_CATS = [
        { v: "misc", t: "其他" }, { v: "identity", t: "身份" },
        { v: "preference", t: "偏好" }, { v: "event", t: "事件" },
        { v: "relationship", t: "关系" }, { v: "task", t: "待办" }
      ];
      var memCache = null;
      // 人格快照数据源：
      //   /api/personality   → 关系档位 + 情绪曲线 + 心阁留存分布
      //   /api/memory        → 记忆列表（带留存率）
      //   /api/memory/search → 召回溯源（她为什么会想起这件事）
      var psCache = null;
      var psSearch = null;
      var psArmed = false;
      var psTip = "";
      var MOOD_H = { excited: 100, happy: 84, curious: 62, concerned: 46, idle: 30 };
      var MOOD_T = { excited: "兴奋", happy: "开心", curious: "好奇", concerned: "担心", idle: "平静" };

      function escHtml(s) {
        return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
          return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
        });
      }
      function pct(v) {
        var n = Number(v);
        if (!isFinite(n)) { return 0; }
        return Math.max(0, Math.min(100, Math.round(n * 100)));
      }

      // ---- 人格快照卡片：关系 / 情绪 / 心阁 -----------------------------
      function renderPsCard() {
        var p = psCache;
        if (!p) { return ""; }
        var html = "";

        var bond = p.bond || {};
        if (bond.level) {
          var tp = bond.tier_progress || {};
          html += '<div class="pet-ps-card"><div class="pet-ps-title">✨ 你们的关系<span>' +
                  escHtml(bond.level) + " · " + pct(tp.ratio) + "%</span></div>";
          html += '<div class="pet-ps-bar"><i style="width:' + pct(tp.ratio) + '%"></i></div>';
          html += '<div class="pet-ps-line">' + (tp.max
            ? "已经是最亲密的阶段了"
            : "距下一阶段还差 " + (tp.remaining != null ? tp.remaining : "-") + " 点") + "</div>";
          var beh = bond.behavior || {};
          if (beh.address) {
            html += '<div class="pet-ps-line">相处方式：' + escHtml(beh.address) + "</div>";
          }
          var unlocks = beh.unlocks || [];
          if (unlocks.length) {
            html += '<div class="pet-ps-tags">' + unlocks.map(function (u) {
              return '<span class="pet-ps-tag ghost">' + escHtml(u) + "</span>";
            }).join("") + "</div>";
          }
          html += "</div>";
        }

        var hist = p.mood_history || [];
        html += '<div class="pet-ps-card"><div class="pet-ps-title">💗 情绪曲线<span>' +
                escHtml(MOOD_T[p.mood] || p.mood || "-") + "</span></div>";
        if (hist.length) {
          html += '<div class="pet-ps-curve">';
          hist.slice(-24).forEach(function (h) {
            var hh = MOOD_H[h.mood] || 30;
            html += '<i style="height:' + hh + '%" title="' +
                    escHtml((MOOD_T[h.mood] || h.mood) + " · " + (h.reason || "")) + '"></i>';
          });
          html += "</div>";
          var lastMood = hist[hist.length - 1];
          if (lastMood && lastMood.reason) {
            html += '<div class="pet-ps-line">' + escHtml(lastMood.reason) + "</div>";
          }
        } else {
          html += '<div class="pet-ps-line">还没有情绪变化记录，聊几句就有了。</div>';
        }
        html += "</div>";

        var md = p.memory_decay || {};
        var sum = md.summary || {};
        var model = md.model || {};
        html += '<div class="pet-ps-card"><div class="pet-ps-title">🧠 心阁留存<span>' +
                (p.memory_count || 0) + " 条记忆</span></div>";
        html += '<div class="pet-ps-stats">' +
          '<div class="pet-ps-stat"><b>' + pct(sum.avg_retention) + '%</b><i>平均留存</i></div>' +
          '<div class="pet-ps-stat"><b>' + (sum.fresh || 0) + '</b><i>鲜活</i></div>' +
          '<div class="pet-ps-stat"><b>' + (sum.fading || 0) + '</b><i>淡忘</i></div>' +
          '<div class="pet-ps-stat"><b>' + (sum.forgettable || 0) + '</b><i>可清理</i></div>' +
          "</div>";
        html += '<div class="pet-ps-line">半衰期 ' +
                (model.half_life_days != null ? model.half_life_days : "-") +
                " 天 · 被想起一次就更牢一点</div>";
        html += "</div>";
        return html;
      }

      function renderSearchResult() {
        if (!psSearch) { return ""; }
        var rs = psSearch.results || [];
        var html = '<div class="pet-ps-line">⚡ 召回溯源 · 「' + escHtml(psSearch.query || "") + "」</div>";
        if (!rs.length) {
          return html + '<div class="pet-lang-note">没有想起与这句话相关的事。</div>';
        }
        rs.forEach(function (r) {
          var prov = r.provenance || {};
          var ch = prov.channels || [];
          var cls = ch.length > 1 ? "both" : (ch[0] === "vector" ? "vector" : "fts5");
          var label = ch.length > 1 ? "双通道" : (ch[0] === "vector" ? "语义" : "关键词");
          html += '<div class="pet-mem-item"><span class="pet-ps-prov ' + cls + '">' + label +
                  '</span><span class="pet-mem-text">' + escHtml(r.text) + '</span>' +
                  '<span class="pet-ps-score">' +
                  (r.score != null ? Number(r.score).toFixed(2) : "") + "</span></div>";
        });
        return html;
      }

      function renderFacts(data) {
        var facts = data.facts || [];
        var catMap = {};
        MEM_CATS.forEach(function (c) { catMap[c.v] = c.t; });
        if (data.error) {
          return '<div class="pet-lang-note">' + escHtml(data.error) + "</div>";
        }
        if (!facts.length) {
          return '<div class="pet-lang-note">还没有记忆。和她聊天时她会自动记住你的名字和喜好，也可以在下面手动添加。</div>';
        }
        var html = '<div class="pet-mem-list">';
        facts.forEach(function (f) {
          var retain = f.retention != null
            ? '<span class="pet-ps-retain" title="留存 ' + pct(f.retention) + "%（" +
              escHtml(f.stage || "") + '）"><i style="width:' + pct(f.retention) + '%"></i></span>'
            : "";
          html += '<div class="pet-mem-item"><span class="pet-mem-cat">' +
                  escHtml(catMap[f.category] || f.category) +
                  '</span><span class="pet-mem-text">' + escHtml(f.text) + "</span>" +
                  retain +
                  '<span class="pet-mem-del" data-id="' + escHtml(f.id) + '" title="删除">✕</span></div>';
        });
        return html + "</div>";
      }

      function renderMemory(data) {
        data = data || {};
        if (data.facts) { memCache = data; }
        var src = memCache || data;
        var facts = src.facts || [];
        var html = '<div class="pet-lang-title">✨ 人格与记忆 <span class="pet-mem-count">' +
                   (src.count != null ? src.count : facts.length) + " 条</span></div>";
        html += renderPsCard();
        html += '<div class="pet-mem-add"><input class="pet-mem-input" ' +
                'placeholder="手动记一条…（回车添加）" maxlength="120">' +
                '<select class="pet-mem-cat">' +
                MEM_CATS.map(function (c) {
                  return '<option value="' + c.v + '">' + c.t + "</option>";
                }).join("") + "</select></div>";
        html += '<div class="pet-ps-row"><input class="pet-mem-input pet-ps-search-input" ' +
                'placeholder="回想一下…（她为什么会想起这件事）" maxlength="60">' +
                '<div class="pet-ps-btn pet-ps-search-btn">回想</div></div>';
        html += psSearch ? renderSearchResult() : renderFacts(src);
        html += '<div class="pet-ps-row">' +
                '<div class="pet-ps-btn pet-ps-forget' + (psArmed ? " on" : "") + '">' +
                (psArmed ? "确认清理" : "梳理心阁") + "</div></div>";
        if (psTip) { html += '<div class="pet-lang-note">' + escHtml(psTip) + "</div>"; }
        memPanel.innerHTML = html;
      }

      function loadMemory() {
        Promise.all([
          fetch("/api/memory").then(function (r) { return r.json(); }).catch(function () { return null; }),
          fetch("/api/personality").then(function (r) { return r.json(); }).catch(function () { return null; })
        ]).then(function (res) {
          var mem = res[0];
          var per = res[1];
          psCache = per && per.ok ? per : null;
          renderMemory(mem && mem.ok
            ? mem
            : { error: (mem && mem.error) || "读取记忆失败（后端没在跑？）" });
          setTimeout(reportRects, 60);
        });
      }

      function doMemSearch() {
        var inp = memPanel.querySelector(".pet-ps-search-input");
        var q = inp ? inp.value.trim() : "";
        if (!q) { psSearch = null; renderMemory(null); return; }
        fetch("/api/memory/search?q=" + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(function (data) {
            if (data && data.ok) { psSearch = data; psTip = ""; }
            else { psSearch = null; psTip = (data && data.error) || "检索失败"; }
            renderMemory(null);
            setTimeout(reportRects, 60);
          })
          .catch(function () { psTip = "检索失败"; renderMemory(null); });
      }

      function doMemForget() {
        fetch("/api/memory/consolidate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dry_run: !psArmed })
        }).then(function (r) { return r.json(); }).then(function (data) {
          if (!data || !data.ok) {
            psArmed = false;
            psTip = (data && data.error) || "梳理失败";
            renderMemory(null);
            return;
          }
          var n = (data.report || {}).forgotten || 0;
          if (!psArmed) {
            psArmed = true;
            psTip = n
              ? "有 " + n + " 条已经淡忘、且从没被想起过的记忆可以清理，点「确认清理」执行。"
              : "没有需要清理的记忆，都被好好记着呢。";
            renderMemory(data);
          } else {
            psArmed = false;
            psTip = n ? "已清理 " + n + " 条淡忘的记忆。" : "没有需要清理的记忆。";
            psSearch = null;
            loadMemory();
          }
          setTimeout(reportRects, 60);
        }).catch(function () {
          psArmed = false; psTip = "梳理失败"; renderMemory(null);
        });
      }

      function paintMem(open) {
        memOpen = !!open;
        memPanel.classList.toggle("open", memOpen);
        memBtn.classList.toggle("on", memOpen);
        if (memOpen) { loadMemory(); }
        setTimeout(reportRects, 60);
      }

      memBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        paintMem(!memOpen);
      });
      memPanel.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      memPanel.addEventListener("click", function (e) {
        var t = e.target;
        if (!t || !t.closest) { return; }
        var del = t.closest(".pet-mem-del");
        if (del) {
          fetch("/api/memory/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: del.getAttribute("data-id") })
          }).then(function (r) { return r.json(); }).then(function (data) {
            if (data && data.ok) {
              psSearch = null;
              renderMemory(data);
              setTimeout(reportRects, 60);
            }
          }).catch(function () {});
          return;
        }
        if (t.closest(".pet-ps-search-btn")) { doMemSearch(); return; }
        if (t.closest(".pet-ps-forget")) { doMemForget(); return; }
      });
      // 面板里的输入框 / 下拉框：按键事件不要冒泡触发全局快捷键
      memPanel.addEventListener("keydown", function (e) { e.stopPropagation(); });
      // 回车：检索框 → 回想；添加框 → 记一条
      memPanel.addEventListener("keyup", function (e) {
        if (e.key !== "Enter") { return; }
        var t = e.target;
        if (t && t.classList && t.classList.contains("pet-ps-search-input")) {
          doMemSearch();
          return;
        }
        var input = memPanel.querySelector(".pet-mem-input:not(.pet-ps-search-input)");
        if (!input || !input.value.trim()) { return; }
        var cat = memPanel.querySelector(".pet-mem-cat");
        fetch("/api/memory", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: input.value.trim(),
            category: cat ? cat.value : "misc"
          })
        }).then(function (r) { return r.json(); }).then(function (data) {
          if (data && data.ok) {
            psSearch = null;
            renderMemory(data);
            setTimeout(reportRects, 60);
          }
        }).catch(function () {});
      });
      // 点空白处 / Esc 收起面板
      document.addEventListener("pointerdown", function (e) {
        if (!memOpen) { return; }
        if (memPanel.contains(e.target) || memBtn.contains(e.target)) { return; }
        paintMem(false);
      }, true);
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && memOpen) { paintMem(false); }
      });

      // ---- 全身视图按钮（🧍）：拉高窗口展示完整人物 ----------------------
      // 桌宠窗口默认是个小窗，人物在窗口里只露出上半身。点这个按钮：
      // 1. 记住当前窗口几何和人物缩放 / 位移；
      // 2. 把窗口拉高到接近整屏（保持底边和右边缘不动，人物继续「站」在
      //    屏幕右下角），人物变换复位为铺满画布；
      // 3. 再点一次全部还原。浏览器模式（没有 pywebview 桥）只做变换复位。
      var fullBtn = document.createElement("div");
      fullBtn.className = "pet-win-btn pet-win-btn-full";
      fullBtn.textContent = "🧍";
      fullBtn.title = "全身视图：拉高窗口展示完整人物（再点一次还原）";
      fullBtn.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
      document.body.appendChild(fullBtn);

      var fullBody = false;
      var fullSaved = null; // { geom: [x, y, w, h], tf: { s, dx, dy } }

      function paintFull(on) {
        fullBody = !!on;
        fullBtn.classList.toggle("on", fullBody);
      }

      function enterFullBody() {
        fullSaved = { tf: { s: modelTf.s, dx: modelTf.dx, dy: modelTf.dy } };
        // 人物变换复位：让画布（=窗口）以 1:1 铺满，配合拉高的窗口看到全身
        modelTf = { s: 1, dx: 0, dy: 0 };
        paintModelTf();
        var a = pyApi();
        if (a && a.pet_get_geometry && a.pet_set_geometry) {
          a.pet_get_geometry().then(function (g) {
            if (!g || g.length !== 4) { return; }
            fullSaved.geom = g;
            var availH = (window.screen && window.screen.availHeight) || (g[1] + g[3]);
            var newH = Math.max(g[3], Math.round(availH - 16));
            var newY = g[1] + g[3] - newH;
            if (newY < 0) { newY = 0; newH = g[1] + g[3]; }
            // 宽度按新高度适当加宽（人物高瘦，但窗口太窄会显挤），保持右边缘不动
            var newW = Math.max(g[2], Math.min(Math.round(newH * 0.46), g[2] + 120));
            var newX = g[0] + (g[2] - newW);
            a.pet_set_geometry(newX, newY, newW, newH).then(function () {
              setTimeout(reportRects, 250);
            });
          }).catch(function () {});
        }
        paintFull(true);
        setTimeout(reportRects, 60);
      }

      function exitFullBody() {
        if (fullSaved && fullSaved.tf) {
          modelTf = fullSaved.tf;
          paintModelTf();
        }
        var a = pyApi();
        if (a && a.pet_set_geometry && fullSaved && fullSaved.geom) {
          var g = fullSaved.geom;
          a.pet_set_geometry(g[0], g[1], g[2], g[3]).then(function () {
            setTimeout(reportRects, 250);
          });
        }
        fullSaved = null;
        paintFull(false);
        setTimeout(reportRects, 60);
      }

      fullBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        if (fullBody) { exitFullBody(); } else { enterFullBody(); }
      });

      // ---- 上报「自带 UI 可点区域」+ 同步聊天窗状态 ----------------------
      // 穿透模式下后端靠这些矩形做悬停探测：光标压到按钮/对话框上时窗口
      // 临时恢复可点击，于是穿透开着也能点自己的按钮和输入框。
      function reportRects() {
        if (!api().pet_set_interactive_rects) { return; }
        var rects = [];
        function push(el, pad) {
          if (!el) { return; }
          var r = el.getBoundingClientRect();
          if (r.width > 0 && r.height > 0) {
            rects.push([
              Math.round(r.left - pad), Math.round(r.top - pad),
              Math.round(r.width + pad * 2), Math.round(r.height + pad * 2)
            ]);
          }
        }
        push(ctBtn, 6);
        push(chatBtn, 6);
        push(langBtn, 6);
        push(memBtn, 6);
        push(fullBtn, 6);
        push(grip, 6);
        var panel = document.querySelector(".pet-dlg-free");
        if (panel && !document.documentElement.classList.contains("pet-dlg-detached")) {
          push(panel, 8);
        }
        // 语言 / 记忆面板打开着时也算可点区域，否则穿透模式下点不到面板
        if (langOpen) { push(langPanel, 8); }
        if (memOpen) { push(memPanel, 8); }
        try { api().pet_set_interactive_rects(rects); } catch (err) {}
      }
      function syncChatState() {
        api().pet_chat_open().then(function (state) {
          var open = state === "on";
          if (open !== chatOpen) { chatOpen = open; paintChat(open); }
          reportRects();
        }).catch(function () { reportRects(); });
      }
      window.addEventListener("resize", function () { setTimeout(reportRects, 120); });
      window.addEventListener("pet-dlg-geom", function () { setTimeout(reportRects, 120); });
      syncChatState();
      setInterval(syncChatState, 1200);

      // ---- 窗口缩放把手（右下角）---------------------------------------
      var grip = document.createElement("div");
      grip.className = "pet-win-grip";
      grip.title = "拖动调整桌宠窗口大小";
      document.body.appendChild(grip);
      grip.addEventListener("pointerdown", function (e) {
        e.preventDefault();
        e.stopPropagation(); // 别触发 easy_drag
        grip.setPointerCapture(e.pointerId);
        var last = { x: e.clientX, y: e.clientY };
        var pending = null;
        grip.addEventListener("pointermove", function onMove(ev) {
          pending = { dx: ev.clientX - last.x, dy: ev.clientY - last.y };
          last = { x: ev.clientX, y: ev.clientY };
          // rAF 节流：每帧最多调一次原生 resize
          if (!onMove._raf) {
            onMove._raf = requestAnimationFrame(function () {
              onMove._raf = null;
              if (pending) { api().pet_resize_by(pending.dx, pending.dy); pending = null; }
            });
          }
        });
        grip.addEventListener("pointerup", function onUp() {
          grip.removeEventListener("pointermove", onMove);
          grip.removeEventListener("pointerup", onUp);
        });
      });

      // ---- 对话框「脱离」按钮 -------------------------------------------
      var detTries = 0;
      (function waitPanel() {
        var panel = document.querySelector(".pet-dlg-free");
        if (panel && !panel.__petDetach) {
          panel.__petDetach = true;
          var btn = document.createElement("div");
          btn.className = "pet-dlg-detach";
          btn.title = "把对话框拆成独立小窗，可以拖到任意地方";
          btn.textContent = "⛶";
          btn.addEventListener("pointerdown", function (e) { e.stopPropagation(); });
          btn.addEventListener("click", function (e) {
            e.stopPropagation();
            api().pet_detach_chat();
          });
          panel.appendChild(btn);
        } else if (++detTries <= 200) {
          setTimeout(waitPanel, 100);
        }
      })();

      // 所有控件就位后登记一次可点区域（此时 grip / 按钮都已创建）
      setTimeout(reportRects, 300);
    }
  })();
})();
</script>
<style>
  html, body, #root {
    margin: 0; padding: 0; height: 100%; overflow: hidden;
    /* 透明背景：配合 pywebview 的 transparent 窗口，让人物直接浮在桌面上 */
    background: transparent !important;
  }

  /* ==================== 对话框：二次元美化 ==================== */
  /* 对话框自由化：脱离原布局流，位置/尺寸完全由 JS 控制 */
  .pet-dlg-free {
    position: fixed !important;
    inset: auto !important;
    transform: none !important;
    margin: 0 !important;
    overflow: auto !important;   /* resize 生效的前提 */
    resize: both !important;     /* 右下角出现原生缩放把手 */
    z-index: 40 !important;
    /* 樱花粉 × 薰衣草紫的糖果系玻璃拟态 */
    border-radius: 22px !important;
    border: 2px solid rgba(255, 173, 210, .85) !important;
    background:
      radial-gradient(130% 90% at 0% 0%, rgba(255, 214, 236, .55), transparent 60%),
      radial-gradient(130% 90% at 100% 100%, rgba(212, 226, 255, .55), transparent 60%),
      linear-gradient(160deg, rgba(255, 246, 252, .94), rgba(246, 243, 255, .90)) !important;
    box-shadow:
      0 12px 36px rgba(255, 122, 182, .30),
      0 4px 12px rgba(130, 110, 200, .18),
      inset 0 1px 0 rgba(255, 255, 255, .9) !important;
    backdrop-filter: blur(12px) saturate(1.25);
    -webkit-backdrop-filter: blur(12px) saturate(1.25);
    animation: petDlgPop .38s cubic-bezier(.34, 1.56, .64, 1);
  }
  @keyframes petDlgPop {
    from { opacity: 0; transform: translateY(16px) scale(.94); }
    to   { opacity: 1; transform: none; }
  }
  /* 顶部中央拖动把手（点击目标是面板本身，JS 里据此判断） */
  .pet-dlg-free::before {
    content: "";
    position: absolute;
    top: 0; left: 50%;
    transform: translateX(-50%);
    width: 132px; height: 16px;
    cursor: move;
    z-index: 5;
    border-radius: 0 0 10px 10px;
    background: linear-gradient(rgba(255, 158, 199, .45), rgba(255, 158, 199, .08));
  }
  .pet-dlg-free::after {
    content: "";
    position: absolute;
    top: 6px; left: 50%;
    transform: translateX(-50%);
    width: 44px; height: 4px;
    border-radius: 2px;
    background: linear-gradient(90deg, #ff9ec7, #b6a8f0);
    pointer-events: none;
  }
  /* 输入框 / 按钮：圆角胶囊化 + 悬停弹跳 */
  .pet-dlg-free input, .pet-dlg-free textarea {
    border-radius: 999px !important;
    border: 1.5px solid rgba(255, 170, 210, .60) !important;
    background: rgba(255, 255, 255, .80) !important;
    color: #5b4a55 !important;
  }
  .pet-dlg-free input:focus, .pet-dlg-free textarea:focus {
    border-color: #ff8fc0 !important;
    box-shadow: 0 0 0 3px rgba(255, 143, 192, .25) !important;
  }
  .pet-dlg-free button {
    border-radius: 999px !important;
    transition: transform .15s ease, filter .15s ease;
  }
  .pet-dlg-free button:hover { transform: scale(1.10); }
  .pet-dlg-free button:active { transform: scale(.94); }
  /* 字幕正文颜色适配浅色玻璃底 */
  .pet-dlg-free, .pet-dlg-free * { color: #5b4a55; }
  /* 可爱粉紫滚动条 */
  .pet-dlg-free::-webkit-scrollbar { width: 8px; height: 8px; }
  .pet-dlg-free::-webkit-scrollbar-track { background: transparent; }
  .pet-dlg-free::-webkit-scrollbar-thumb {
    background: linear-gradient(#ffb3d4, #c9bcff);
    border-radius: 4px;
  }

  /* 对话框「脱离」按钮（右上角小圆钮） */
  .pet-dlg-detach {
    position: absolute;
    top: 5px; right: 7px;
    width: 26px; height: 26px;
    border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 13px; line-height: 1;
    cursor: pointer; user-select: none;
    color: #d96a9b;
    background: rgba(255, 255, 255, .85);
    border: 1.5px solid rgba(255, 158, 199, .65);
    box-shadow: 0 2px 8px rgba(255, 122, 176, .25);
    z-index: 6;
    transition: transform .15s ease;
  }
  .pet-dlg-detach:hover { transform: scale(1.12) rotate(-6deg); }

  /* 拖出人物框时的提示条 */
  .pet-detach-hint {
    position: fixed;
    left: 50%; bottom: 10px;
    transform: translateX(-50%) translateY(12px);
    padding: 6px 14px;
    font-size: 12px;
    white-space: nowrap;
    color: #d96a9b;
    background: rgba(255, 255, 255, .92);
    border: 1.5px solid rgba(255, 158, 199, .8);
    border-radius: 999px;
    box-shadow: 0 6px 20px rgba(255, 122, 176, .35);
    opacity: 0; pointer-events: none;
    transition: opacity .18s ease, transform .18s ease;
    z-index: 70;
  }
  .pet-dlg-willdetach .pet-detach-hint {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }
  /* 拖动越界时把对话框描边点亮，暗示「松手即脱离」 */
  .pet-dlg-willdetach .pet-dlg-free {
    border-color: #ff7ab0 !important;
    box-shadow:
      0 0 0 3px rgba(255, 143, 192, .35),
      0 12px 36px rgba(255, 122, 182, .40) !important;
  }
  /* 独立聊天窗开着时：隐藏内嵌对话框（对话内容在独立窗里看） */
  .pet-dlg-detached .pet-dlg-free { visibility: hidden !important; }

  /* 首次使用的手势提示条（拖动 / 滚轮 / 双击 / Ctrl 拖动） */
  .pet-gesture-hint {
    position: fixed;
    left: 50%; bottom: 10px;
    transform: translateX(-50%) translateY(12px);
    padding: 6px 14px;
    font-size: 12px;
    white-space: nowrap;
    color: #fff;
    background: rgba(255, 122, 176, .92);
    border-radius: 999px;
    box-shadow: 0 6px 20px rgba(255, 122, 176, .35);
    opacity: 0; pointer-events: none;
    transition: opacity .25s ease, transform .25s ease;
    z-index: 70;
  }
  .pet-gesture-hint.on {
    opacity: 1;
    transform: translateX(-50%) translateY(0);
  }

  /* ==================== 窗口级控件 ==================== */
  /* 右上角：鼠标穿透开关 + 聊天窗开关 */
  .pet-win-btn {
    position: fixed;
    top: 8px; right: 8px;
    width: 34px; height: 34px;
    border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 16px; line-height: 1;
    cursor: pointer; user-select: none; z-index: 60;
    background: rgba(255, 255, 255, .55);
    border: 1.5px solid rgba(255, 158, 199, .75);
    backdrop-filter: blur(8px);
    box-shadow: 0 3px 12px rgba(255, 122, 176, .30);
    transition: transform .15s ease, box-shadow .15s ease;
  }
  .pet-win-btn-chat { right: 50px; }
  .pet-win-btn:hover { transform: scale(1.12); }
  .pet-win-btn.on {
    background: linear-gradient(135deg, #ffd1e6, #e6dcff);
    box-shadow: 0 0 0 3px rgba(255, 143, 192, .35), 0 3px 12px rgba(255, 122, 176, .35);
  }
  .pet-win-btn-lang { right: 92px; }

  /* 语言设置面板（🌐 按钮弹出）：回复语言 / 语音语言 / 识别语言 */
  .pet-lang-panel {
    position: fixed;
    top: 50px; right: 8px;
    width: 218px;
    padding: 12px 12px 10px;
    border-radius: 16px;
    display: none;
    z-index: 65;
    background: linear-gradient(160deg, rgba(255, 246, 252, .97), rgba(246, 243, 255, .95));
    border: 2px solid rgba(255, 173, 210, .85);
    box-shadow:
      0 12px 32px rgba(255, 122, 182, .30),
      0 4px 12px rgba(130, 110, 200, .18);
    backdrop-filter: blur(12px) saturate(1.2);
    -webkit-backdrop-filter: blur(12px) saturate(1.2);
  }
  .pet-lang-panel.open {
    display: block;
    animation: petDlgPop .28s cubic-bezier(.34, 1.56, .64, 1);
  }
  .pet-lang-title {
    font-size: 13px; font-weight: 700; color: #d96a9b; margin-bottom: 8px;
  }
  .pet-lang-row { margin-bottom: 9px; }
  .pet-lang-label { font-size: 11px; color: #a98aa0; margin-bottom: 4px; }
  .pet-lang-chips { display: flex; flex-wrap: wrap; gap: 4px; }
  .pet-lang-chip {
    padding: 3px 9px; font-size: 11px; border-radius: 999px;
    cursor: pointer; user-select: none; color: #7a6470;
    background: rgba(255, 255, 255, .85);
    border: 1.5px solid rgba(255, 170, 210, .6);
    transition: transform .12s ease, background .12s ease;
  }
  .pet-lang-chip:hover { transform: scale(1.06); }
  .pet-lang-chip.on {
    color: #fff; border-color: transparent;
    background: linear-gradient(135deg, #ff9ec7, #b6a8f0);
    box-shadow: 0 2px 8px rgba(255, 122, 176, .35);
  }
  .pet-lang-note { margin-top: 6px; font-size: 10px; line-height: 1.55; color: #b394ae; }

  /* ✨ 人格快照按钮位置（👻 8px / 💬 50px / 🌐 92px 之后） */
  .pet-win-btn-mem { right: 134px; }
  /* 🧍 全身视图按钮位置 */
  .pet-win-btn-full { right: 176px; }

  /* 记忆面板（复用语言面板底子，加列表 / 添加行样式） */
  .pet-mem-panel { width: 236px; }
  .pet-mem-count { float: right; font-size: 10px; color: #b394ae; font-weight: 400; }
  .pet-mem-add { display: flex; gap: 4px; margin-top: 8px; }
  .pet-mem-input {
    flex: 1; min-width: 0; padding: 5px 8px; font-size: 11px;
    border-radius: 8px; border: 1.5px solid rgba(255, 170, 210, .6);
    background: rgba(255, 255, 255, .9); color: #7a6470; outline: none;
  }
  .pet-mem-input:focus { border-color: #ff9ec7; }
  .pet-mem-cat {
    padding: 4px 4px; font-size: 11px; border-radius: 8px; color: #7a6470;
    border: 1.5px solid rgba(255, 170, 210, .6);
    background: rgba(255, 255, 255, .9); outline: none;
  }
  .pet-mem-list { margin-top: 8px; max-height: 260px; overflow-y: auto; }
  .pet-mem-item {
    display: flex; align-items: center; gap: 5px;
    padding: 4px 2px; font-size: 11px; line-height: 1.4;
    border-bottom: 1px dashed rgba(255, 170, 210, .35);
  }
  .pet-mem-cat {
    flex: none; padding: 1px 6px; font-size: 9px; border-radius: 999px;
    color: #fff; background: linear-gradient(135deg, #f0a5c8, #c3b4f0);
  }
  .pet-mem-text { flex: 1; min-width: 0; color: #5b4a55; word-break: break-all; }
  .pet-mem-del {
    flex: none; width: 16px; height: 16px; line-height: 14px; text-align: center;
    font-size: 10px; border-radius: 50%; cursor: pointer; color: #c99aa8;
    transition: transform .12s ease, color .12s ease;
  }
  .pet-mem-del:hover { transform: scale(1.2); color: #e0567a; }

  /* 人格快照：关系 / 情绪 / 心阁留存 */
  .pet-ps-card {
    margin-top: 8px; padding: 8px 9px; border-radius: 12px;
    background: rgba(255, 255, 255, .72);
    border: 1.5px solid rgba(255, 170, 210, .45);
  }
  .pet-ps-title {
    display: flex; justify-content: space-between; align-items: baseline;
    font-size: 11px; font-weight: 700; color: #d96a9b;
  }
  .pet-ps-title span { font-size: 9px; font-weight: 400; color: #b394ae; }
  .pet-ps-curve { display: flex; align-items: flex-end; gap: 2px; height: 26px; margin-top: 7px; }
  .pet-ps-curve i {
    flex: 1; min-width: 2px; border-radius: 2px 2px 0 0;
    background: linear-gradient(180deg, #ffb3d4, #c9b6f5);
  }
  .pet-ps-bar {
    height: 7px; margin-top: 6px; border-radius: 999px; overflow: hidden;
    background: rgba(255, 170, 210, .25);
  }
  .pet-ps-bar i {
    display: block; height: 100%; border-radius: 999px;
    background: linear-gradient(90deg, #ff9ec7, #b6a8f0);
    transition: width .45s ease;
  }
  .pet-ps-line { margin-top: 5px; font-size: 10px; line-height: 1.55; color: #7a6470; }
  .pet-ps-tags { display: flex; flex-wrap: wrap; gap: 3px; margin-top: 5px; }
  .pet-ps-tag {
    padding: 1px 6px; font-size: 9px; border-radius: 999px; color: #fff;
    background: linear-gradient(135deg, #f0a5c8, #c3b4f0);
  }
  .pet-ps-tag.ghost {
    color: #b394ae; background: rgba(255, 255, 255, .9);
    border: 1px solid rgba(255, 170, 210, .5);
  }
  .pet-ps-stats { display: flex; gap: 4px; margin-top: 7px; }
  .pet-ps-stat {
    flex: 1; padding: 3px 0; border-radius: 8px; text-align: center;
    background: rgba(255, 255, 255, .85);
  }
  .pet-ps-stat b { display: block; font-size: 12px; color: #d96a9b; }
  .pet-ps-stat i { font-size: 8px; font-style: normal; color: #b394ae; }
  .pet-ps-retain {
    flex: none; width: 28px; height: 4px; border-radius: 999px; overflow: hidden;
    background: rgba(255, 170, 210, .25);
  }
  .pet-ps-retain i { display: block; height: 100%; background: #ff9ec7; }
  .pet-ps-row { display: flex; gap: 4px; margin-top: 7px; }
  .pet-ps-btn {
    flex: none; padding: 4px 8px; font-size: 10px; border-radius: 8px;
    cursor: pointer; user-select: none; color: #d96a9b;
    background: rgba(255, 255, 255, .9);
    border: 1.5px solid rgba(255, 170, 210, .6);
  }
  .pet-ps-btn:hover { border-color: #ff9ec7; }
  .pet-ps-btn.on {
    color: #fff; border-color: transparent;
    background: linear-gradient(135deg, #ff9ec7, #b6a8f0);
  }
  .pet-ps-prov {
    flex: none; padding: 0 5px; font-size: 8px; border-radius: 999px;
    line-height: 15px; height: 15px;
  }
  .pet-ps-prov.fts5 { color: #2f7d6b; background: rgba(120, 220, 190, .32); }
  .pet-ps-prov.vector { color: #6a4fb2; background: rgba(190, 170, 250, .32); }
  .pet-ps-prov.both { color: #b5622b; background: rgba(255, 200, 150, .38); }
  .pet-ps-score { flex: none; font-size: 9px; color: #b394ae; }

  /* 右下角：窗口缩放把手（条纹斜纹 + 发光） */
  .pet-win-grip {
    position: fixed;
    right: 0; bottom: 0;
    width: 26px; height: 26px;
    cursor: nwse-resize; z-index: 60;
    border-top-left-radius: 10px;
    background:
      repeating-linear-gradient(135deg,
        rgba(255, 158, 199, .85) 0 2.5px,
        rgba(255, 255, 255, .25) 2.5px 6px);
    box-shadow: -2px -2px 10px rgba(255, 122, 176, .25);
    border-top: 1.5px solid rgba(255, 158, 199, .6);
    border-left: 1.5px solid rgba(255, 158, 199, .6);
  }
  .pet-win-grip:hover { filter: brightness(1.15); }
</style>

<script>
/* ---------------------------------------------------------------------------
 * 视线模式切换（点击模型切换）：
 *   follow = 眼睛/头看向鼠标
 *   normal = 正常模式（视线回中，模型自由播放 idle / 动作）
 *
 * 实现要点：前端产物没有暴露模型实例，但 bundle 把 PIXI 挂到了 window。
 * 这里 patch PIXI.Container.prototype.addChild 抓到 Live2DModel（首个带
 * internalModel.motionManager 的子节点），然后：
 *   - follow 模式：自己监听 pointermove 调 model.focus（与 autoFocus 双保险）
 *   - normal 模式：把 model.focus 换成空函数吞掉 autoFocus 的自动跟随，
 *     再把 focusController 归位到 (0,0)，视线立即回正
 * 单击（位移 < 8px、按压 < 600ms）即切换，切换时播一个动作反馈。
 * 调试口：window.petGaze.mode() / toggle() / set('follow'|'normal')
 * --------------------------------------------------------------------------- */
(function () {
  "use strict";
  var mode = "follow";            // 默认看鼠标
  var model = null;
  var origFocus = null;
  var tipTimer = null;

  function toast(text) {
    try {
      var el = document.getElementById("pet-gaze-tip");
      if (!el) {
        el = document.createElement("div");
        el.id = "pet-gaze-tip";
        el.style.cssText = [
          "position:fixed", "top:12px", "left:50%", "transform:translateX(-50%)",
          "padding:5px 14px", "border-radius:999px", "font-size:12px",
          "color:#fff", "pointer-events:none", "z-index:99999",
          "opacity:0", "transition:opacity .25s ease",
          "background:linear-gradient(135deg,rgba(255,122,176,.92),rgba(182,168,240,.92))",
          "box-shadow:0 4px 14px rgba(255,122,176,.4)", "white-space:nowrap"
        ].join(";");
        document.body.appendChild(el);
      }
      el.textContent = text;
      requestAnimationFrame(function () { el.style.opacity = "1"; });
      clearTimeout(tipTimer);
      tipTimer = setTimeout(function () { el.style.opacity = "0"; }, 1500);
    } catch (err) { /* 忽略 UI 失败 */ }
  }

  function playGroup(group) {
    try {
      if (model && typeof model.motion === "function") {
        model.motion(group, undefined, 3); // 3 = FORCE
      }
    } catch (err) { /* 模型未就绪时忽略 */ }
  }

  function applyMode(announce) {
    if (!model || !origFocus) { return; }
    if (mode === "follow") {
      model.focus = origFocus;                    // 恢复跟随
    } else {
      model.focus = function () {};               // 吞掉 autoFocus 自动跟随
      try { model.internalModel.focusController.focus(0, 0); } catch (err) {}
    }
    if (announce !== false) {
      toast(mode === "follow" ? "👀 跟随鼠标" : "💤 正常模式");
    }
  }

  function toggle() {
    mode = mode === "follow" ? "normal" : "follow";
    applyMode();
    // 切到跟随 → 打招呼；切回正常 → 点头确认
    playGroup(mode === "follow" ? "Greeting" : "Nod");
  }

  window.petGaze = {
    mode: function () { return mode; },
    toggle: toggle,
    set: function (m) {
      if (m === "follow" || m === "normal") { mode = m; applyMode(); }
    }
  };

  function toRendererXY(e) {
    var canvas = document.getElementById("canvas") ||
                 document.querySelector("canvas");
    if (!canvas) { return { x: e.clientX, y: e.clientY }; }
    var r = canvas.getBoundingClientRect();
    if (!r.width || !r.height) { return { x: e.clientX, y: e.clientY }; }
    // css 坐标 → pixi renderer 全局坐标（与 tap / focus 使用的坐标系一致）
    return {
      x: (e.clientX - r.left) * (canvas.width / r.width),
      y: (e.clientY - r.top) * (canvas.height / r.height)
    };
  }

  window.addEventListener("pointermove", function (e) {
    if (!model || mode !== "follow" || !origFocus) { return; }
    var p = toRendererXY(e);
    origFocus.call(model, p.x, p.y);
  }, { passive: true });

  // 单击切换（拖动窗口 / 长按不算）
  var downX = 0, downY = 0, downT = 0;
  window.addEventListener("pointerdown", function (e) {
    downX = e.clientX; downY = e.clientY; downT = Date.now();
  }, true);
  window.addEventListener("pointerup", function (e) {
    if (!model) { return; }
    if (Math.hypot(e.clientX - downX, e.clientY - downY) > 8) { return; }
    if (Date.now() - downT > 600) { return; }
    toggle();
  }, true);

  // 轮询等 bundle 暴露 PIXI → patch addChild 抓模型实例
  var timer = setInterval(function () {
    if (!window.PIXI || !window.PIXI.Container) { return; }
    clearInterval(timer);
    if (window.PIXI.Container.prototype.__petGazePatched) { return; }
    window.PIXI.Container.prototype.__petGazePatched = true;
    var origAdd = window.PIXI.Container.prototype.addChild;
    window.PIXI.Container.prototype.addChild = function (child) {
      var result = origAdd.apply(this, arguments);
      try {
        if (!model && child && child.internalModel &&
            child.internalModel.motionManager) {
          model = child;
          origFocus = child.focus.bind(child);
          applyMode(false);
          console.log("[pet-gaze] model captured, mode =", mode);
        }
      } catch (err) { /* 忽略 */ }
      return result;
    };
  }, 60);
})();
</script>
"""


# ---------------------------------------------------------------------------
# 独立聊天窗页面（/pet/chat）
#
# 「对话框脱离应用」：桌宠主窗口里的对话框只是浮层，拖不出窗口边界；
# 点击脱离按钮后，这里提供一个真正独立的置顶小窗：
# - 自己连一条 /client-ws?no_greeting=1（不重复问候、不重复排主动搭话）；
# - 桌宠主窗口和本窗口同 persona_id，后端广播的回复两边都能收到；
# - 纯静态 HTML，无构建依赖，二次元风格与 /pet 对话框一致。
# ---------------------------------------------------------------------------
PET_CHAT_PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>灵汐 · 对话</title>
<style>
  :root {
    --pink: #ff9ec7; --pink-deep: #ff7ab0; --purple: #b6a8f0;
    --bg1: #fff5fa; --bg2: #f4f1ff; --ink: #5b4a55;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; }
  body {
    font-family: "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif;
    color: var(--ink);
    background:
      radial-gradient(60% 40% at 100% 0%, rgba(255, 190, 222, .35), transparent 70%),
      radial-gradient(50% 40% at 0% 100%, rgba(190, 200, 255, .35), transparent 70%),
      linear-gradient(165deg, var(--bg1), var(--bg2));
    display: flex; flex-direction: column; overflow: hidden;
  }
  /* 樱花飘落 */
  .petals { position: fixed; inset: 0; pointer-events: none; overflow: hidden; }
  .petal {
    position: absolute; top: -20px;
    width: 12px; height: 12px; border-radius: 12px 2px 12px 2px;
    background: linear-gradient(135deg, #ffd1e6, #ffb3d4);
    opacity: .7; animation: fall linear infinite;
  }
  @keyframes fall {
    to { transform: translateY(110vh) rotate(360deg); }
  }

  header {
    display: flex; align-items: center; gap: 10px;
    padding: 12px 16px;
    background: rgba(255,255,255,.55);
    backdrop-filter: blur(10px);
    border-bottom: 2px solid rgba(255, 158, 199, .35);
    box-shadow: 0 4px 16px rgba(255, 122, 176, .15);
  }
  .avatar {
    width: 40px; height: 40px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 22px;
    background: linear-gradient(135deg, #ffd9ec, #d9d4ff);
    border: 2px solid #fff;
    box-shadow: 0 2px 8px rgba(255, 122, 176, .35);
    animation: breathe 3s ease-in-out infinite;
  }
  @keyframes breathe { 50% { transform: scale(1.07); } }
  .who { flex: 1; min-width: 0; }
  .who .name { font-weight: 700; font-size: 15px; }
  .who .status { font-size: 11px; color: #a08aa0; display: flex; gap: 6px; align-items: center; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: #bbb; }
  .dot.on { background: #6fd69a; box-shadow: 0 0 6px #6fd69a; }
  .mood-chip {
    font-size: 11px; padding: 3px 10px; border-radius: 999px;
    background: rgba(255, 158, 199, .18); border: 1px solid rgba(255, 158, 199, .5);
    color: #d96a9b; white-space: nowrap;
  }
  #attach, #lang, #mem {
    width: 30px; height: 30px; flex: none;
    border-radius: 50%; cursor: pointer;
    border: 1.5px solid rgba(255, 158, 199, .7);
    background: rgba(255, 255, 255, .85);
    color: #d96a9b; font-size: 15px; line-height: 1;
    box-shadow: 0 2px 8px rgba(255, 122, 176, .25);
    transition: transform .15s ease;
  }
  #attach:hover, #lang:hover, #mem:hover { transform: scale(1.1) rotate(-8deg); }
  #lang.on, #mem.on { background: linear-gradient(135deg, #ffd1e6, #e6dcff); }

  /* 语言设置面板（独立聊天窗版） */
  #langPanel {
    position: fixed; top: 56px; right: 10px; width: 208px;
    padding: 12px; border-radius: 16px; display: none; z-index: 40;
    background: linear-gradient(160deg, rgba(255, 246, 252, .98), rgba(246, 243, 255, .96));
    border: 2px solid rgba(255, 173, 210, .85);
    box-shadow: 0 12px 32px rgba(255, 122, 182, .30);
  }
  #langPanel.open { display: block; }
  .lang-row { margin-bottom: 9px; }
  .lang-label { font-size: 11px; color: #a98aa0; margin-bottom: 4px; }
  .lang-chips { display: flex; flex-wrap: wrap; gap: 4px; }
  .lang-chip {
    padding: 3px 9px; font-size: 11px; border-radius: 999px; cursor: pointer;
    user-select: none; color: #7a6470; background: rgba(255, 255, 255, .9);
    border: 1.5px solid rgba(255, 170, 210, .6);
  }
  .lang-chip.on {
    color: #fff; border-color: transparent;
    background: linear-gradient(135deg, #ff9ec7, #b6a8f0);
  }
  .lang-note { margin-top: 6px; font-size: 10px; line-height: 1.55; color: #b394ae; }

  /* 记忆面板（独立聊天窗版） */
  #memPanel {
    position: fixed; top: 56px; right: 10px; width: 236px;
    padding: 12px; border-radius: 16px; display: none; z-index: 40;
    background: linear-gradient(160deg, rgba(255, 246, 252, .98), rgba(246, 243, 255, .96));
    border: 2px solid rgba(255, 173, 210, .85);
    box-shadow: 0 12px 32px rgba(255, 122, 182, .30);
  }
  #memPanel.open { display: block; }
  #memPanel .mem-title { font-size: 12px; font-weight: 700; color: #d96a9b; }
  #memPanel .mem-count { float: right; font-size: 10px; color: #b394ae; font-weight: 400; }
  .mem-add { display: flex; gap: 4px; margin-top: 8px; }
  .mem-input {
    flex: 1; min-width: 0; padding: 5px 8px; font-size: 11px;
    border-radius: 8px; border: 1.5px solid rgba(255, 170, 210, .6);
    background: rgba(255, 255, 255, .9); color: #7a6470; outline: none;
  }
  .mem-input:focus { border-color: #ff9ec7; }
  .mem-cat-select {
    padding: 4px; font-size: 11px; border-radius: 8px; color: #7a6470;
    border: 1.5px solid rgba(255, 170, 210, .6);
    background: rgba(255, 255, 255, .9); outline: none;
  }
  .mem-list { margin-top: 8px; max-height: 300px; overflow-y: auto; }
  .mem-item {
    display: flex; align-items: center; gap: 5px;
    padding: 4px 2px; font-size: 11px; line-height: 1.4;
    border-bottom: 1px dashed rgba(255, 170, 210, .35);
  }
  .mem-tag {
    flex: none; padding: 1px 6px; font-size: 9px; border-radius: 999px;
    color: #fff; background: linear-gradient(135deg, #f0a5c8, #c3b4f0);
  }
  .mem-text { flex: 1; min-width: 0; color: #5b4a55; word-break: break-all; }
  .mem-del {
    flex: none; width: 16px; height: 16px; line-height: 14px; text-align: center;
    font-size: 10px; border-radius: 50%; cursor: pointer; color: #c99aa8;
    transition: transform .12s ease, color .12s ease;
  }
  .mem-del:hover { transform: scale(1.2); color: #e0567a; }
  #memPanel .mem-note { margin-top: 6px; font-size: 10px; line-height: 1.55; color: #b394ae; }

  /* 人格快照：关系 / 情绪 / 心阁留存 */
  .ps-card {
    margin-top: 8px; padding: 8px 9px; border-radius: 12px;
    background: rgba(255, 255, 255, .72);
    border: 1.5px solid rgba(255, 170, 210, .45);
  }
  .ps-card-title {
    display: flex; justify-content: space-between; align-items: baseline;
    font-size: 11px; font-weight: 700; color: #d96a9b;
  }
  .ps-card-title span { font-size: 9px; font-weight: 400; color: #b394ae; }
  .ps-curve { display: flex; align-items: flex-end; gap: 2px; height: 26px; margin-top: 7px; }
  .ps-curve i {
    flex: 1; min-width: 2px; border-radius: 2px 2px 0 0;
    background: linear-gradient(180deg, #ffb3d4, #c9b6f5);
  }
  .ps-bar {
    height: 7px; margin-top: 6px; border-radius: 999px; overflow: hidden;
    background: rgba(255, 170, 210, .25);
  }
  .ps-bar i {
    display: block; height: 100%; border-radius: 999px;
    background: linear-gradient(90deg, #ff9ec7, #b6a8f0);
    transition: width .45s ease;
  }
  .ps-line { margin-top: 5px; font-size: 10px; line-height: 1.55; color: #7a6470; }
  .ps-tags { display: flex; flex-wrap: wrap; gap: 3px; margin-top: 5px; }
  .ps-tag {
    padding: 1px 6px; font-size: 9px; border-radius: 999px; color: #fff;
    background: linear-gradient(135deg, #f0a5c8, #c3b4f0);
  }
  .ps-tag.ghost {
    color: #b394ae; background: rgba(255, 255, 255, .9);
    border: 1px solid rgba(255, 170, 210, .5);
  }
  .ps-stats { display: flex; gap: 4px; margin-top: 7px; }
  .ps-stat {
    flex: 1; padding: 3px 0; border-radius: 8px; text-align: center;
    background: rgba(255, 255, 255, .85);
  }
  .ps-stat b { display: block; font-size: 12px; color: #d96a9b; }
  .ps-stat i { font-size: 8px; font-style: normal; color: #b394ae; }
  .ps-retain {
    flex: none; width: 28px; height: 4px; border-radius: 999px; overflow: hidden;
    background: rgba(255, 170, 210, .25);
  }
  .ps-retain i { display: block; height: 100%; background: #ff9ec7; }
  .ps-row { display: flex; gap: 4px; margin-top: 7px; }
  .ps-btn {
    flex: none; padding: 4px 8px; font-size: 10px; border-radius: 8px;
    cursor: pointer; user-select: none; color: #d96a9b;
    background: rgba(255, 255, 255, .9);
    border: 1.5px solid rgba(255, 170, 210, .6);
  }
  .ps-btn:hover { border-color: #ff9ec7; }
  .ps-btn.on { color: #fff; border-color: transparent; background: linear-gradient(135deg, #ff9ec7, #b6a8f0); }
  .ps-prov {
    flex: none; padding: 0 5px; font-size: 8px; border-radius: 999px;
    line-height: 15px; height: 15px;
  }
  .ps-prov.fts5 { color: #2f7d6b; background: rgba(120, 220, 190, .32); }
  .ps-prov.vector { color: #6a4fb2; background: rgba(190, 170, 250, .32); }
  .ps-prov.both { color: #b5622b; background: rgba(255, 200, 150, .38); }
  .ps-score { flex: none; font-size: 9px; color: #b394ae; }

  #msgs {
    flex: 1; overflow-y: auto; padding: 16px 14px 8px;
    display: flex; flex-direction: column; gap: 12px;
  }
  #msgs::-webkit-scrollbar { width: 8px; }
  #msgs::-webkit-scrollbar-thumb { background: rgba(255, 158, 199, .45); border-radius: 4px; }

  .row { display: flex; animation: pop .3s cubic-bezier(.34,1.56,.64,1); }
  .row.user { justify-content: flex-end; }
  @keyframes pop { from { opacity: 0; transform: translateY(10px) scale(.95); } }

  .bubble {
    max-width: 76%; padding: 9px 14px; font-size: 14px; line-height: 1.55;
    white-space: pre-wrap; word-break: break-word; position: relative;
  }
  .row.ai .bubble {
    background: rgba(255,255,255,.9);
    border: 1.5px solid rgba(255, 158, 199, .55);
    border-radius: 4px 18px 18px 18px;
    box-shadow: 0 3px 10px rgba(255, 122, 176, .15);
  }
  .row.user .bubble {
    background: linear-gradient(135deg, #ffd1e6, #e6dcff);
    border: 1.5px solid rgba(182, 168, 240, .55);
    border-radius: 18px 4px 18px 18px;
    box-shadow: 0 3px 10px rgba(150, 130, 220, .18);
  }
  .who-said { font-size: 10px; color: #b89ab0; margin: 0 6px 3px; }
  .row.ai .who-said { align-self: flex-start; }
  .row.user .who-said { text-align: right; }

  .typing { display: inline-flex; gap: 4px; padding: 12px 14px; }
  .typing i {
    width: 7px; height: 7px; border-radius: 50%; background: #ff9ec7;
    animation: blink 1.2s infinite;
  }
  .typing i:nth-child(2) { animation-delay: .2s; }
  .typing i:nth-child(3) { animation-delay: .4s; }
  @keyframes blink { 30% { opacity: .25; transform: translateY(-3px); } }

  .sys {
    align-self: center; font-size: 11px; color: #b394ae;
    background: rgba(255,255,255,.5); border-radius: 999px; padding: 3px 12px;
  }

  footer {
    display: flex; gap: 8px; padding: 10px 12px 14px;
    background: rgba(255,255,255,.5); backdrop-filter: blur(10px);
    border-top: 2px solid rgba(255, 158, 199, .3);
  }
  #input {
    flex: 1; border: 1.5px solid rgba(255, 158, 199, .55); border-radius: 999px;
    padding: 9px 16px; font-size: 14px; outline: none; background: #fff;
    font-family: inherit; color: var(--ink);
  }
  #input:focus { border-color: var(--pink-deep); box-shadow: 0 0 0 3px rgba(255, 158, 199, .22); }
  #send {
    border: none; width: 42px; height: 42px; border-radius: 50%; cursor: pointer;
    background: linear-gradient(135deg, var(--pink), var(--purple));
    color: #fff; font-size: 17px;
    box-shadow: 0 4px 12px rgba(255, 122, 176, .45);
    transition: transform .15s;
  }
  #send:hover { transform: scale(1.1) rotate(-8deg); }
  #send:active { transform: scale(.95); }
  #send:disabled { opacity: .5; cursor: default; transform: none; }
</style>
</head>
<body>
  <div class="petals" id="petals"></div>
  <header>
    <div class="avatar">🌸</div>
    <div class="who">
      <div class="name" id="name">灵汐</div>
      <div class="status"><span class="dot" id="dot"></span><span id="statusText">连接中…</span></div>
    </div>
    <div class="mood-chip" id="mood" style="display:none"></div>
    <button id="mem" title="人格快照：关系进度 / 情绪曲线 / 心阁留存与召回溯源">✨</button>
    <button id="lang" title="语言设置：回复语言 / 语音语言 / 识别语言">🌐</button>
    <button id="attach" title="收回对话框（回到桌宠窗口里）">⇱</button>
  </header>
  <div id="langPanel"></div>
  <div id="memPanel"></div>
  <div id="msgs"></div>
  <footer>
    <input id="input" placeholder="和她说点什么吧～" autocomplete="off" maxlength="2000">
    <button id="send" title="发送">✈</button>
  </footer>
<script>
(function () {
  var msgs = document.getElementById("msgs");
  var input = document.getElementById("input");
  var sendBtn = document.getElementById("send");
  var dot = document.getElementById("dot");
  var statusText = document.getElementById("statusText");
  var nameEl = document.getElementById("name");
  var moodEl = document.getElementById("mood");
  var typingRow = null;
  var lastUserText = "";

  // 樱花
  (function petals() {
    var box = document.getElementById("petals");
    for (var i = 0; i < 9; i++) {
      var p = document.createElement("div");
      p.className = "petal";
      p.style.left = (Math.random() * 100) + "%";
      p.style.animationDuration = (7 + Math.random() * 8) + "s";
      p.style.animationDelay = (-Math.random() * 10) + "s";
      p.style.transform = "scale(" + (0.6 + Math.random() * 0.8) + ")";
      box.appendChild(p);
    }
  })();

  function scrollBottom() { msgs.scrollTop = msgs.scrollHeight; }

  function addSys(text) {
    var d = document.createElement("div");
    d.className = "sys"; d.textContent = text;
    msgs.appendChild(d); scrollBottom();
  }

  function addBubble(text, who) {
    hideTyping();
    var row = document.createElement("div");
    row.className = "row " + who;
    var col = document.createElement("div");
    col.style.display = "flex"; col.style.flexDirection = "column";
    col.style.maxWidth = "100%";
    var said = document.createElement("div");
    said.className = "who-said";
    said.textContent = who === "user" ? "你" : (nameEl.textContent || "灵汐");
    var b = document.createElement("div");
    b.className = "bubble"; b.textContent = text;
    col.appendChild(said); col.appendChild(b); row.appendChild(col);
    msgs.appendChild(row); scrollBottom();
    return b;
  }

  function showTyping() {
    if (typingRow) { return; }
    typingRow = document.createElement("div");
    typingRow.className = "row ai";
    typingRow.innerHTML = '<div class="bubble typing"><i></i><i></i><i></i></div>';
    msgs.appendChild(typingRow); scrollBottom();
  }
  function hideTyping() {
    if (typingRow && typingRow.parentNode) { typingRow.parentNode.removeChild(typingRow); }
    typingRow = null;
  }

  // ---- WebSocket ----------------------------------------------------------
  var proto = location.protocol === "https:" ? "wss://" : "ws://";
  // no_greeting=1：桌宠主窗口已经问候过、排过主动搭话，这里只做展示 + 收发
  var ws = new WebSocket(proto + location.host + "/client-ws?no_greeting=1");
  var connected = false;

  ws.onopen = function () { /* 等 full-text 确认后再亮绿灯 */ };
  ws.onclose = function () {
    connected = false; dot.className = "dot";
    statusText.textContent = "连接断开了，重启桌宠试试～"; sendBtn.disabled = true;
  };
  ws.onerror = function () { statusText.textContent = "连接出错"; };

  ws.onmessage = function (ev) {
    var data;
    try { data = JSON.parse(ev.data); } catch (err) { return; }
    switch (data.type) {
      case "full-text":
        if (!connected) {
          connected = true; dot.className = "dot on";
          statusText.textContent = "在线"; sendBtn.disabled = false;
        }
        break;
      case "set-model-and-conf":
        if (data.persona_name) { nameEl.textContent = data.persona_name; document.title = data.persona_name + " · 对话"; }
        break;
      case "pet-mood":
        if (data.mood) {
          moodEl.style.display = ""; moodEl.textContent = "心情 · " + data.mood;
        }
        break;
      case "user-input-transcription":
        // 自己发出的那句话（语音转写/文本回显）。文本输入时本地已加过气泡，
        // 只在内容对不上时才补一条（比如桌宠窗口语音输入的转写）。
        if (data.text && data.text !== lastUserText) { addBubble(data.text, "user"); }
        lastUserText = data.text || "";
        showTyping();
        break;
      case "audio":
        if (data.display_text && data.display_text.text) {
          addBubble(data.display_text.text, "ai");
        }
        break;
      case "backend-synth-complete":
        // 语音在桌宠主窗口播放；这里立刻回执，避免后端等播放完成信号超时
        if (ws.readyState === 1) {
          ws.send(JSON.stringify({ type: "frontend-playback-complete" }));
        }
        hideTyping();
        break;
      case "control":
        if (data.text === "interrupt") { hideTyping(); }
        break;
    }
  };

  function doSend() {
    var text = input.value.trim();
    if (!text || ws.readyState !== 1) { return; }
    ws.send(JSON.stringify({ type: "text-input", text: text }));
    lastUserText = text;
    addBubble(text, "user");
    input.value = "";
    showTyping();
  }
  sendBtn.addEventListener("click", doSend);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter") { e.preventDefault(); doSend(); }
  });

  // ---- 语言设置（与桌宠内嵌对话框共用 /api/language）--------------------
  var langBtn = document.getElementById("lang");
  var langPanel = document.getElementById("langPanel");
  var langOpen = false;

  var langCache = null;
  function renderLang(data) {
    data = data || {};
    if (data.options) { langCache = data; }
    var src = langCache || data;
    var settings = data.settings || {};
    var options = src.options || {};
    var rows = [
      { key: "reply_language", label: "回复语言（文字）" },
      { key: "speech_language", label: "语音语言（发音）" },
      { key: "asr_language", label: "识别语言（麦克风）" }
    ];
    var html = "";
    rows.forEach(function (row) {
      html += '<div class="lang-row"><div class="lang-label">' + row.label + "</div>";
      html += '<div class="lang-chips">';
      (options[row.key] || []).forEach(function (opt) {
        var on = (settings[row.key] || "") === opt.value ? " on" : "";
        html += '<div class="lang-chip' + on + '" data-key="' + row.key +
                '" data-value="' + opt.value + '">' + opt.label + "</div>";
      });
      html += "</div></div>";
    });
    html += '<div class="lang-note">选择后立即生效，并会记住到下次启动。</div>';
    langPanel.innerHTML = html;
  }

  function loadLang() {
    fetch("/api/language").then(function (r) { return r.json(); }).then(function (data) {
      if (data && data.ok) { renderLang(data); }
      else { langPanel.innerHTML = '<div class="lang-note">读取语言设置失败</div>'; }
    }).catch(function () {
      langPanel.innerHTML = '<div class="lang-note">读取语言设置失败（后端没在跑？）</div>';
    });
  }

  langBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    langOpen = !langOpen;
    langPanel.classList.toggle("open", langOpen);
    langBtn.classList.toggle("on", langOpen);
    if (langOpen) { loadLang(); }
  });
  langPanel.addEventListener("click", function (e) {
    var chip = e.target && e.target.closest ? e.target.closest(".lang-chip") : null;
    if (!chip) { return; }
    var patch = {};
    patch[chip.getAttribute("data-key")] = chip.getAttribute("data-value") || "";
    var siblings = chip.parentNode ? chip.parentNode.children : [];
    Array.prototype.forEach.call(siblings, function (el) { el.classList.remove("on"); });
    chip.classList.add("on");
    fetch("/api/language", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch)
    }).then(function (r) { return r.json(); }).then(function (data) {
      if (data && data.ok) { renderLang(data); }
    }).catch(function () {});
  });
  document.addEventListener("pointerdown", function (e) {
    if (!langOpen) { return; }
    if (langPanel.contains(e.target) || langBtn.contains(e.target)) { return; }
    langOpen = false;
    langPanel.classList.remove("open");
    langBtn.classList.remove("on");
  }, true);

  // ---- 人格快照 + 长期记忆（与桌宠内嵌对话框共用 /api/memory）----------
  // 数据来源：
  //   /api/personality  → 关系档位 + 情绪曲线 + 心阁留存分布
  //   /api/memory       → 记忆列表（带留存率）
  //   /api/memory/search→ 召回溯源（为什么想起这件事）
  var memBtn = document.getElementById("mem");
  var memPanel = document.getElementById("memPanel");
  var memOpen = false;

  var MEM_CATS = [
    { v: "misc", t: "其他" }, { v: "identity", t: "身份" },
    { v: "preference", t: "偏好" }, { v: "event", t: "事件" },
    { v: "relationship", t: "关系" }, { v: "task", t: "待办" }
  ];
  // 情绪 → 曲线柱高（%）
  var MOOD_H = { excited: 100, happy: 84, curious: 62, concerned: 46, idle: 30 };
  var MOOD_T = { excited: "兴奋", happy: "开心", curious: "好奇", concerned: "担心", idle: "平静" };

  var psCache = null;    // /api/personality
  var memCache = null;   // /api/memory
  var psSearch = null;   // /api/memory/search 结果
  var psArmed = false;   // 「梳理」二次确认
  var psTip = "";        // 面板底部提示

  function escHtml(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function pct(v) {
    var n = Number(v);
    if (!isFinite(n)) { return 0; }
    return Math.max(0, Math.min(100, Math.round(n * 100)));
  }

  function renderPsCard() {
    var p = psCache;
    if (!p) { return ""; }
    var html = "";

    // ---- 关系（羁绊档位 + 行为包） ----
    var bond = p.bond || {};
    if (bond.level) {
      var tp = bond.tier_progress || {};
      html += '<div class="ps-card"><div class="ps-card-title">✨ 你们的关系<span>' +
              escHtml(bond.level) + " · " + pct(tp.ratio) + "%</span></div>";
      html += '<div class="ps-bar"><i style="width:' + pct(tp.ratio) + '%"></i></div>';
      html += '<div class="ps-line">' + (tp.max
        ? "已经是最亲密的阶段了"
        : "距下一阶段还差 " + (tp.remaining != null ? tp.remaining : "-") + " 点") + "</div>";
      var beh = bond.behavior || {};
      if (beh.address) {
        html += '<div class="ps-line">相处方式：' + escHtml(beh.address) + "</div>";
      }
      var unlocks = beh.unlocks || [];
      if (unlocks.length) {
        html += '<div class="ps-tags">' + unlocks.map(function (u) {
          return '<span class="ps-tag ghost">' + escHtml(u) + "</span>";
        }).join("") + "</div>";
      }
      html += "</div>";
    }

    // ---- 情绪曲线 ----
    var hist = p.mood_history || [];
    html += '<div class="ps-card"><div class="ps-card-title">💗 情绪曲线<span>' +
            escHtml(MOOD_T[p.mood] || p.mood || "-") + "</span></div>";
    if (hist.length) {
      html += '<div class="ps-curve">';
      hist.slice(-24).forEach(function (h) {
        var hh = MOOD_H[h.mood] || 30;
        html += '<i style="height:' + hh + '%" title="' +
                escHtml((MOOD_T[h.mood] || h.mood) + " · " + (h.reason || "")) + '"></i>';
      });
      html += "</div>";
      var lastMood = hist[hist.length - 1];
      if (lastMood && lastMood.reason) {
        html += '<div class="ps-line">' + escHtml(lastMood.reason) + "</div>";
      }
    } else {
      html += '<div class="ps-line">还没有情绪变化记录，聊几句就有了。</div>';
    }
    html += "</div>";

    // ---- 心阁留存 ----
    var md = p.memory_decay || {};
    var sum = md.summary || {};
    var model = md.model || {};
    html += '<div class="ps-card"><div class="ps-card-title">🧠 心阁留存<span>' +
            (p.memory_count || 0) + " 条记忆</span></div>";
    html += '<div class="ps-stats">' +
      '<div class="ps-stat"><b>' + pct(sum.avg_retention) + '%</b><i>平均留存</i></div>' +
      '<div class="ps-stat"><b>' + (sum.fresh || 0) + '</b><i>鲜活</i></div>' +
      '<div class="ps-stat"><b>' + (sum.fading || 0) + '</b><i>淡忘</i></div>' +
      '<div class="ps-stat"><b>' + (sum.forgettable || 0) + '</b><i>可清理</i></div>' +
      "</div>";
    html += '<div class="ps-line">半衰期 ' +
            (model.half_life_days != null ? model.half_life_days : "-") +
            " 天 · 被想起一次就更牢一点</div>";
    html += "</div>";
    return html;
  }

  function renderSearchResult() {
    if (!psSearch) { return ""; }
    var rs = psSearch.results || [];
    var html = '<div class="ps-line">⚡ 召回溯源 · 「' + escHtml(psSearch.query || "") + "」</div>";
    if (!rs.length) {
      return html + '<div class="mem-note">没有想起与这句话相关的事。</div>';
    }
    rs.forEach(function (r) {
      var prov = r.provenance || {};
      var ch = prov.channels || [];
      var cls = ch.length > 1 ? "both" : (ch[0] === "vector" ? "vector" : "fts5");
      var label = ch.length > 1 ? "双通道" : (ch[0] === "vector" ? "语义" : "关键词");
      html += '<div class="mem-item"><span class="ps-prov ' + cls + '">' + label +
              '</span><span class="mem-text">' + escHtml(r.text) + '</span>' +
              '<span class="ps-score">' +
              (r.score != null ? Number(r.score).toFixed(2) : "") + "</span></div>";
    });
    return html;
  }

  function renderFacts(data) {
    var facts = data.facts || [];
    var catMap = {};
    MEM_CATS.forEach(function (c) { catMap[c.v] = c.t; });
    if (data.error) {
      return '<div class="mem-note">' + escHtml(data.error) + "</div>";
    }
    if (!facts.length) {
      return '<div class="mem-note">还没有记忆。和她聊天时她会自动记住你的名字和喜好，也可以手动添加。</div>';
    }
    var html = '<div class="mem-list">';
    facts.forEach(function (f) {
      var retain = f.retention != null
        ? '<span class="ps-retain" title="留存 ' + pct(f.retention) + "%（" +
          escHtml(f.stage || "") + '）"><i style="width:' + pct(f.retention) + '%"></i></span>'
        : "";
      html += '<div class="mem-item"><span class="mem-tag">' +
              escHtml(catMap[f.category] || f.category) + '</span><span class="mem-text">' +
              escHtml(f.text) + "</span>" + retain +
              '<span class="mem-del" data-id="' + escHtml(f.id) + '" title="删除">✕</span></div>';
    });
    return html + "</div>";
  }

  function renderMem(data) {
    if (data && data.facts) { memCache = data; }
    var src = memCache || data || {};
    var facts = src.facts || [];
    var catMap = {};
    MEM_CATS.forEach(function (c) { catMap[c.v] = c.t; });
    var html = '<div class="mem-title">✨ 人格与记忆 <span class="mem-count">' +
               (src.count != null ? src.count : facts.length) + " 条</span></div>";

    html += renderPsCard();

    html += '<div class="mem-add"><input class="mem-input" ' +
            'placeholder="手动记一条…（回车添加）" maxlength="120">' +
            '<select class="mem-cat-select">' +
            MEM_CATS.map(function (c) {
              return '<option value="' + c.v + '">' + c.t + "</option>";
            }).join("") + "</select></div>";

    html += '<div class="ps-row"><input class="mem-input ps-search-input" ' +
            'placeholder="回想一下…（她为什么会想起这件事）" maxlength="60">' +
            '<div class="ps-btn ps-search-btn">回想</div></div>';

    html += psSearch ? renderSearchResult() : renderFacts(src);

    html += '<div class="ps-row">' +
            '<div class="ps-btn ps-forget' + (psArmed ? " on" : "") + '">' +
            (psArmed ? "确认清理" : "梳理心阁") + "</div></div>";
    if (psTip) { html += '<div class="mem-note">' + escHtml(psTip) + "</div>"; }
    memPanel.innerHTML = html;
  }

  function loadMem() {
    Promise.all([
      fetch("/api/memory").then(function (r) { return r.json(); }).catch(function () { return null; }),
      fetch("/api/personality").then(function (r) { return r.json(); }).catch(function () { return null; })
    ]).then(function (res) {
      var mem = res[0];
      var per = res[1];
      psCache = per && per.ok ? per : null;
      renderMem(mem && mem.ok
        ? mem
        : { error: (mem && mem.error) || "读取记忆失败（后端没在跑？）" });
    });
  }

  function doSearch() {
    var inp = memPanel.querySelector(".ps-search-input");
    var q = inp ? inp.value.trim() : "";
    if (!q) { psSearch = null; renderMem(null); return; }
    fetch("/api/memory/search?q=" + encodeURIComponent(q))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data && data.ok) {
          psSearch = data; psTip = "";
        } else {
          psSearch = null; psTip = (data && data.error) || "检索失败";
        }
        renderMem(null);
      })
      .catch(function () { psTip = "检索失败"; renderMem(null); });
  }

  function doForget() {
    fetch("/api/memory/consolidate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dry_run: !psArmed })
    }).then(function (r) { return r.json(); }).then(function (data) {
      if (!data || !data.ok) {
        psArmed = false;
        psTip = (data && data.error) || "梳理失败";
        renderMem(null);
        return;
      }
      var n = (data.report || {}).forgotten || 0;
      if (!psArmed) {
        psArmed = true;
        psTip = n
          ? "有 " + n + " 条已经淡忘、且从没被想起过的记忆可以清理，点「确认清理」执行。"
          : "没有需要清理的记忆，都被好好记着呢。";
        renderMem(data);
        return;
      }
      psArmed = false;
      psTip = n ? "已清理 " + n + " 条淡忘的记忆。" : "没有需要清理的记忆。";
      psSearch = null;
      loadMem();
    }).catch(function () {
      psArmed = false; psTip = "梳理失败"; renderMem(null);
    });
  }

  memBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    memOpen = !memOpen;
    memPanel.classList.toggle("open", memOpen);
    memBtn.classList.toggle("on", memOpen);
    if (memOpen) { loadMem(); }
  });
  memPanel.addEventListener("click", function (e) {
    var t = e.target;
    if (!t || !t.closest) { return; }
    var del = t.closest(".mem-del");
    if (del) {
      fetch("/api/memory/delete", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: del.getAttribute("data-id") })
      }).then(function (r) { return r.json(); }).then(function (data) {
        if (data && data.ok) { psSearch = null; renderMem(data); }
      }).catch(function () {});
      return;
    }
    if (t.closest(".ps-search-btn")) { doSearch(); return; }
    if (t.closest(".ps-forget")) { doForget(); return; }
  });
  memPanel.addEventListener("keydown", function (e) { e.stopPropagation(); });
  memPanel.addEventListener("keyup", function (e) {
    if (e.key !== "Enter") { return; }
    var t = e.target;
    if (t && t.classList && t.classList.contains("ps-search-input")) {
      doSearch();
      return;
    }
    var inp = memPanel.querySelector(".mem-input:not(.ps-search-input)");
    if (!inp || !inp.value.trim()) { return; }
    var cat = memPanel.querySelector(".mem-cat-select");
    fetch("/api/memory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: inp.value.trim(), category: cat ? cat.value : "misc" })
    }).then(function (r) { return r.json(); }).then(function (data) {
      if (data && data.ok) { psSearch = null; renderMem(data); }
    }).catch(function () {});
  });
  document.addEventListener("pointerdown", function (e) {
    if (!memOpen) { return; }
    if (memPanel.contains(e.target) || memBtn.contains(e.target)) { return; }
    memOpen = false;
    memPanel.classList.remove("open");
    memBtn.classList.remove("on");
  }, true);

  // 收回对话框：交给启动器关掉本窗口，桌宠里的内嵌对话框会自动回来
  var attachBtn = document.getElementById("attach");
  attachBtn.addEventListener("click", function () {
    var api = window.pywebview && window.pywebview.api;
    if (api && api.chat_attach) {
      api.chat_attach();
      return;
    }
    try { window.close(); } catch (err) {}
  });
  input.focus();
})();
</script>
</body>
</html>
"""


# 函数签名保持不变，它已经接收了 server_instance
def create_routes(
    server_instance: "WebSocketServer", default_context_cache: RuntimeContext
) -> APIRouter:
    router = APIRouter()
    # 正确的代码行，同时传递了 server_instance 和 default_context_cache
    ws_handler = WsGateway(
        server_instance=server_instance, default_context_cache=default_context_cache
    )

    # NEW: Dedicated endpoint for broadcast clients
    @router.websocket("/ws/subtitles")
    async def websocket_broadcast_endpoint(websocket: WebSocket):
        """A dedicated, simple endpoint for external clients like subtitles and command listeners."""
        await websocket.accept()
        server_instance.active_connections.append(websocket)
        logger.info(
            f"New broadcast client connected: {websocket.client}, total broadcast clients: {len(server_instance.active_connections)}"
        )
        try:
            # Simply wait until the client disconnects
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            logger.info(f"Broadcast client disconnected: {websocket.client}")
        finally:
            if websocket in server_instance.active_connections:
                server_instance.active_connections.remove(websocket)

    @router.websocket("/client-ws")
    async def websocket_endpoint(websocket: WebSocket):
        """WebSocket endpoint for client connections"""
        await websocket.accept()
        # 注意：业务前端不加入广播列表 (active_connections)，
        # 该列表仅供 /ws/subtitles 这类只读广播订阅端使用。
        logger.info("新的业务前端 (/client-ws) 已连接")

        client_uid = str(uuid4())

        # /pet/chat 独立聊天窗会带 ?no_greeting=1：
        # 桌宠主窗口已经问候过、排过主动搭话，这里只做展示与收发，
        # 避免开一次聊天窗就重复说一遍开场白。
        secondary_display = websocket.query_params.get("no_greeting") == "1"

        try:
            # 原有的业务逻辑
            await ws_handler.handle_new_connection(
                websocket,
                client_uid,
                greeting=not secondary_display,
                schedule_proactive=not secondary_display,
                secondary_display=secondary_display,
            )
            await ws_handler.handle_websocket_communication(websocket, client_uid)
        except WebSocketDisconnect:
            # 断开连接的处理会在 finally 块中进行
            pass
        except Exception as e:
            logger.error(f"WebSocket连接出错: {e}")
            raise
        finally:
            await ws_handler.handle_disconnect(client_uid)
            logger.info(f"业务前端 (/client-ws) {client_uid} 已断开")

    @router.get("/pet", response_class=HTMLResponse)
    async def desktop_pet_page():
        """
        桌宠模式页面。

        直接返回前端产物 index.html，并在 <head> 里注入 Electron 桥接垫片，
        同时把窗口标题固定成 PET_WINDOW_TITLE，方便启动器定位窗口。
        """
        index_path = os.path.join("frontend", "index.html")
        try:
            with open(index_path, "r", encoding="utf-8") as f:
                html = f.read()
        except OSError as e:
            logger.error(f"无法读取前端页面 {index_path}: {e}")
            return HTMLResponse(
                content="<h1>frontend/index.html not found</h1>", status_code=404
            )

        # 固定窗口标题
        title_tag = f"<title>{PET_WINDOW_TITLE}</title>"
        if "<title>" in html and "</title>" in html:
            start = html.index("<title>")
            end = html.index("</title>", start) + len("</title>")
            html = html[:start] + title_tag + html[end:]
        else:
            html = html.replace("<head>", f"<head>\n    {title_tag}", 1)

        # 注入桥接垫片：放在 <head> 最前面，保证早于前端脚本执行
        if "<head>" in html:
            html = html.replace("<head>", "<head>" + PET_BRIDGE_SHIM, 1)
        else:
            html = PET_BRIDGE_SHIM + html

        return HTMLResponse(content=html)

    @router.get("/pet/chat", response_class=HTMLResponse)
    async def desktop_pet_chat_page():
        """独立聊天窗（对话框脱离桌宠应用后的落点）。"""
        return HTMLResponse(content=PET_CHAT_PAGE)

    @router.get("/pet/dashboard", response_class=HTMLResponse)
    async def desktop_pet_dashboard_page():
        """统一状态面板：羁绊 / 情绪 / XP / 记忆遗忘曲线 / 人格 / 提醒一屏可视化。

        页面自包含（dashboard_page.py 里的 HTML 字符串），数据全部来自
        已有的 /api/* 接口；图表库走下面的本地静态路由，离线可用。
        """
        return HTMLResponse(content=DASHBOARD_PAGE)

    @router.get("/pet/dashboard/chart.umd.js")
    async def dashboard_chart_lib():
        """面板用的 Chart.js v4（本地 frontend/libs/chart.umd.js，不走 CDN）。"""
        path = os.path.join("frontend", "libs", "chart.umd.js")
        if not os.path.isfile(path):
            return Response(status_code=404)
        return FileResponse(path, media_type="application/javascript")

    def _pick_persona_id(
        persona_id: Optional[str] = None, legacy: Optional[str] = None
    ) -> Optional[str]:
        """解析角色标识；兼容旧参数名 —— 老前端 / 老脚本仍在传 ``conf_uid``。"""
        return persona_id or legacy

    @router.get("/api/affinity")
    async def get_affinity(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """查看某个角色的好感度状态（便于调试与外部展示）。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "affinity_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False}
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        manager = get_affinity_manager(uid, config)
        return {"enabled": True, **manager.snapshot()}

    @router.get("/api/pet-mood")
    async def get_pet_mood(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """查看桌宠情绪状态（便于前端做表情切换）。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "pet_mood_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False}
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        state = get_pet_mood_machine().get_state(uid)
        return {"enabled": True, **state.to_dict()}

    @router.get("/api/xp")
    async def get_xp(persona_id: Optional[str] = None, conf_uid: Optional[str] = None):
        """查看某个角色的 XP / 等级 / 成就快照。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "xp_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False}
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        snapshot = get_xp_system().snapshot(uid, config=config)
        return {"enabled": True, **snapshot}

    # 点击点落在画布纵向这个比例以内算「摸头」，之外算「戳身体」
    TAP_HEAD_MAX_Y = 0.45

    def _resolve_tap_area(payload: Optional[dict]) -> Optional[str]:
        """把前端上报的点击坐标换算成命中部位（head / body）。

        模型文件里没有 HitAreas（阿米娅这种）时，纯前端做不了命中测试，
        这里用画布纵向比例兜底：上半部分算头，其余算身体。
        """
        if not isinstance(payload, dict):
            return None
        try:
            y = float(payload.get("y"))
        except (TypeError, ValueError):
            return "body" if payload.get("area") else None
        if y < 0:
            y = 0.0
        if y > 1:
            y = 1.0
        return "head" if y <= TAP_HEAD_MAX_Y else "body"

    @router.get("/api/language")
    async def get_language():
        """当前语言设置 + 引擎是否支持运行时切换（对话框 🌐 面板用）。"""
        return {
            "ok": True,
            "settings": load_settings(),
            "options": options_payload(),
            "engines": describe_engines(default_context_cache),
        }

    @router.post("/api/language")
    async def set_language(payload: Optional[dict] = Body(default=None)):
        """修改语言设置：立即生效（提示词 + TTS/ASR 引擎）并落盘。

        body 例：``{"reply_language": "zh", "speech_language": "zh", "asr_language": ""}``
        """
        if not isinstance(payload, dict):
            return {"ok": False, "error": "请求体必须是 JSON 对象"}
        settings, applied = update_settings(default_context_cache, payload)
        return {
            "ok": True,
            "settings": settings,
            # 带上 options：前端会直接用这个响应重渲染面板
            "options": options_payload(),
            "applied": applied,
            "engines": describe_engines(default_context_cache),
        }

    # ------------------------------------------------------------------ #
    # 长期记忆：查看 / 添加 / 删除（对话框 🧠 面板用）                     #
    # ------------------------------------------------------------------ #

    def _memory_manager(persona_id: Optional[str] = None):
        """取当前角色的长期记忆管理器；未启用时返回 (None, 原因)。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "memory_config", None)
        if config is None or not getattr(config, "enabled", True):
            return (
                None,
                "长期记忆未启用（conf.yaml 里 memory_config.enabled）",
            )
        return (
            get_long_term_manager(persona_id or character_config.persona_id, config),
            "",
        )

    def _memory_payload(manager) -> dict:
        snapshot = manager.snapshot(with_decay=True)
        facts = list(reversed(snapshot.get("facts", [])))
        model = snapshot.get("decay_model", {})
        items = []
        for f in facts:
            decay = f.get("decay") or {}
            stage = decay.get("stage") or {}
            items.append(
                {
                    "id": f.get("id", ""),
                    "category": f.get("category", "misc"),
                    "text": f.get("text", ""),
                    "added_at": f.get("added_at", ""),
                    "hits": f.get("hits", 0),
                    "retention": decay.get("retention"),
                    "effective_weight": decay.get("effective_weight"),
                    "stage": stage.get("label", ""),
                    "stage_key": stage.get("key", ""),
                }
            )
        try:
            decay_summary = manager.decay_snapshot(limit=20)
        except Exception:  # noqa: BLE001
            decay_summary = {}
        return {
            "count": snapshot.get("count", len(items)),
            "backend": snapshot.get("backend", ""),
            "vector_enabled": snapshot.get("vector_enabled"),
            "decay_model": model,
            "decay_summary": decay_summary.get("summary", {}),
            "curve": decay_summary.get("curve", []),
            "facts": items,
        }

    @router.get("/api/memory")
    async def get_memory(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """长期记忆列表（🧠 面板用）：全部记忆，最新在前。"""
        manager, reason = _memory_manager(_pick_persona_id(persona_id, conf_uid))
        if manager is None:
            return {"ok": False, "enabled": False, "error": reason}
        return {"ok": True, "enabled": True, **_memory_payload(manager)}

    @router.post("/api/memory")
    async def add_memory(payload: Optional[dict] = Body(default=None)):
        """手动添加一条记忆。body 例：``{"text": "...", "category": "preference"}``"""
        if not isinstance(payload, dict):
            return {"ok": False, "error": "请求体必须是 JSON 对象"}
        text = str(payload.get("text") or "").strip()
        if not text:
            return {"ok": False, "error": "内容不能为空"}
        category = str(payload.get("category") or "misc").strip().lower()
        if category not in (
            "identity",
            "preference",
            "event",
            "relationship",
            "task",
            "misc",
        ):
            category = "misc"

        manager, reason = _memory_manager(
            _pick_persona_id(payload.get("persona_id"), payload.get("conf_uid"))
        )
        if manager is None:
            return {"ok": False, "enabled": False, "error": reason}
        fact = manager.add_fact(text=text[:200], category=category, weight=1.2)
        if fact is None:
            return {"ok": False, "error": "内容没有有效信息，没有写入"}
        return {"ok": True, "fact": fact.to_dict(), **_memory_payload(manager)}

    @router.post("/api/memory/delete")
    async def delete_memory(payload: Optional[dict] = Body(default=None)):
        """删除一条记忆。body 例：``{"id": "<fact id>"}``"""
        if not isinstance(payload, dict):
            return {"ok": False, "error": "请求体必须是 JSON 对象"}
        fact_id = str(payload.get("id") or "").strip()
        if not fact_id:
            return {"ok": False, "error": "缺少 id"}

        manager, reason = _memory_manager(
            _pick_persona_id(payload.get("persona_id"), payload.get("conf_uid"))
        )
        if manager is None:
            return {"ok": False, "enabled": False, "error": reason}
        removed = manager.remove_fact(fact_id)
        if not removed:
            return {"ok": False, "error": "没有找到这条记忆（可能已被删除）"}
        return {"ok": True, **_memory_payload(manager)}

    @router.get("/api/memory/search")
    async def search_memory(
        q: str = "",
        top_k: int = 8,
        persona_id: Optional[str] = None,
        conf_uid: Optional[str] = None,
    ):
        """带召回来源的检索：这条记忆是命中关键词、还是被向量捞上来的。

        面板用它解释「她为什么会突然想起这件事」，也是调 RRF 权重的入口。
        返回结构与 backend 无关（keyword / fts5 / hybrid 同构）。
        """
        manager, reason = _memory_manager(_pick_persona_id(persona_id, conf_uid))
        if manager is None:
            return {"ok": False, "enabled": False, "error": reason}
        if not (q or "").strip():
            return {"ok": False, "error": "缺少查询内容 q"}

        explainer = getattr(manager, "search_explain", None)
        if explainer is None:  # 理论上不会发生：两个后端都实现了
            facts = manager.search(q, top_k=top_k)
            return {
                "ok": True,
                "backend": "keyword",
                "query": q,
                "results": [
                    {
                        "id": f.id,
                        "category": f.category,
                        "text": f.text,
                        "provenance": {"channels": ["keyword"]},
                    }
                    for f in facts
                ],
            }
        return {"ok": True, **explainer(q, top_k=top_k)}

    @router.post("/api/memory/consolidate")
    async def consolidate_memory(payload: Optional[dict] = Body(default=None)):
        """梳理心阁：清掉已经淡忘、且从未被召回过的记忆。

        body 例：``{"dry_run": true}``（只统计不删除）。
        凡是被召回过的记忆（hits > 0）一律保留。
        """
        payload = payload if isinstance(payload, dict) else {}
        manager, reason = _memory_manager(
            _pick_persona_id(payload.get("persona_id"), payload.get("conf_uid"))
        )
        if manager is None:
            return {"ok": False, "enabled": False, "error": reason}
        dry_run = bool(payload.get("dry_run", False))
        try:
            report = manager.consolidate(dry_run=dry_run)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"memory consolidate failed: {exc}")
            return {"ok": False, "error": f"梳理失败：{exc}"}
        return {"ok": True, "report": report, **_memory_payload(manager)}

    @router.get("/api/memory/export")
    async def export_memory(
        format: str = "markdown",
        persona_id: Optional[str] = None,
        conf_uid: Optional[str] = None,
    ):
        """一键导出「关系资产档案」。

        ``?format=markdown``（默认）→ 人类可读的关系档案（记忆按分类分组 +
        留存率 + 本周回忆周报）；``?format=json`` → 完整结构化备份。
        返回附件下载，不会写进任何远端。
        """
        character_config = default_context_cache.character_config
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        manager, reason = _memory_manager(uid)
        if manager is None:
            return {"ok": False, "enabled": False, "error": reason}

        payload = _memory_payload(manager)
        facts = payload.get("facts", [])
        generated = datetime.now().strftime("%Y-%m-%d %H:%M")

        if format == "json":
            body = json.dumps(
                {
                    "persona_id": uid,
                    "exported_at": generated,
                    "count": payload.get("count"),
                    "backend": payload.get("backend"),
                    "facts": facts,
                },
                ensure_ascii=False,
                indent=2,
            )
            filename = f"关系资产_{uid}_{datetime.now():%Y%m%d}.json"
            return Response(
                content=body,
                media_type="application/json; charset=utf-8",
                headers={
                    "Content-Disposition": (
                        f"attachment; filename*=UTF-8''{quote(filename)}"
                    )
                },
            )

        # ---- Markdown「关系资产」档案 ----
        CATEGORY_TITLES = {
            "identity": "🪪 身份与称呼",
            "preference": "💖 喜好与偏好",
            "event": "📅 一起经历的事",
            "relationship": "🤝 关系相关",
            "task": "📌 约定与任务",
            "misc": "🗂 其他",
        }
        grouped: Dict[str, list] = {}
        for f in facts:
            grouped.setdefault(f.get("category", "misc"), []).append(f)

        lines = [
            f"# 关系资产档案 · {uid}",
            "",
            f"> 导出时间：{generated} ｜ 记忆总数：{payload.get('count', len(facts))} 条"
            f" ｜ 存储后端：{payload.get('backend') or '-'}"
            f"（vector={'开' if payload.get('vector_enabled') else '关'}）",
            "",
        ]

        for key, title in CATEGORY_TITLES.items():
            items = grouped.get(key)
            if not items:
                continue
            lines.append(f"## {title}（{len(items)} 条）")
            lines.append("")
            for f in items:
                retention = f.get("retention")
                ret_txt = (
                    f"留存 {round(float(retention) * 100)}%"
                    if retention is not None
                    else ""
                )
                meta = " ｜ ".join(
                    part
                    for part in (
                        f.get("stage"),
                        f"召回 {f.get('hits', 0)} 次",
                        ret_txt,
                        str(f.get("added_at") or ""),
                    )
                    if part
                )
                lines.append(f"- {f.get('text', '')}")
                if meta:
                    lines.append(f"  - *{meta}*")
            lines.append("")

        # 附上周报（有缓存才放，不现场调 LLM）
        weekly = load_weekly_report(uid)
        if weekly.get("ok"):
            lines += [
                "---",
                "",
                "## 本周回忆（最近一期周报）",
                "",
                f"*生成于 {weekly.get('generated_at', '')} · "
                f"本周 {weekly.get('week_messages', '?')} 条消息*",
                "",
                weekly.get("summary", ""),
            ]
            highlights = weekly.get("highlights") or []
            if highlights:
                lines.append("")
                lines.extend(f"- ✨ {h}" for h in highlights)
            if weekly.get("favorite_quote"):
                lines.append("")
                lines.append(f"> 「{weekly.get('favorite_quote')}」")
            if weekly.get("next_week"):
                lines.append("")
                lines.append(f"下周的小愿望：{weekly.get('next_week')}")
            lines.append("")

        lines += [
            "---",
            "",
            f"*本档案由灵汐桌宠自动整理 · 数据仅存于本机*",
        ]

        body = "\n".join(lines)
        filename = f"关系资产_{uid}_{datetime.now():%Y%m%d}.md"
        return Response(
            content=body,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": (
                    f"attachment; filename*=UTF-8''{quote(filename)}"
                )
            },
        )

    # ------------------------------------------------------------------ #
    # 人格快照：羁绊 / 情绪曲线 / 心阁留存（可视化面板用）                #
    # ------------------------------------------------------------------ #
    @router.get("/api/stats")
    async def get_conversation_stats(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """对话统计：消息量 / 会话数 / 连续陪伴天数 / 24h 活跃分布 / 近 30 天趋势。

        只读扫描 ``chat_history/<uid>/*.json``，供状态面板「对话统计」卡片使用。
        """
        character_config = default_context_cache.character_config
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        return build_stats(uid)

    @router.get("/api/weekly-report")
    async def get_weekly_report(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """本周回忆周报（读缓存，不调 LLM）。"""
        character_config = default_context_cache.character_config
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        cached = load_weekly_report(uid)
        # 缓存未命中时附带本周快照（消息量），前端好显示「可生成」
        if not cached.get("ok"):
            cached["snapshot"] = week_snapshot(uid)
        return cached

    @router.post("/api/weekly-report")
    async def create_weekly_report(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """生成（重新生成）本周回忆周报 —— 会调用一次 LLM，可能要等几秒。"""
        character_config = default_context_cache.character_config
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        return await generate_weekly_report(
            uid, character_config, force=True
        )

    @router.websocket("/ws/dashboard")
    async def websocket_dashboard_endpoint(websocket: WebSocket):
        """状态面板的实时推送通道：affinity / mood / xp 事件 → WS 广播。"""
        await dashboard_ws_endpoint(websocket)

    @router.get("/api/personality")
    async def get_personality(
        persona_id: Optional[str] = None, conf_uid: Optional[str] = None
    ):
        """一份完整的人格快照。

        结构（任何一段失败都不会让整体 500）：

        - ``mood`` / ``mood_history``：当前情绪 + 最近 40 次变化（画曲线）
        - ``bond``：羁绊分数、档位、到下一档的进度、当前档位行为包
        - ``memory_decay``：留存率分布、遗忘曲线参考线、按有效权重排序的记忆
        - ``recent_facts``：带留存率的最近召回（用于说明「她刚想起了什么」）
        """
        character_config = default_context_cache.character_config
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        try:
            payload = get_personality_loop().personality_payload(uid, character_config)
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"personality payload failed: {exc}")
            return {"ok": False, "error": f"构建人格快照失败：{exc}"}
        return {"ok": True, "enabled": True, **payload}

    @router.post("/api/pet-tap")
    async def pet_tap(payload: Optional[dict] = Body(default=None)):
        """桌宠被点击：记录 XP（如启用）并按点击部位触发一个 Live2D 动作反馈。

        body 可选：``{"x": 0.5, "y": 0.2}``（相对画布的 0~1 坐标）。
        给了坐标 → 摸头 / 戳身体用各自的 tapMotions 动作池；没给 → 退回随机动作。
        """
        character_config = default_context_cache.character_config
        persona_id = character_config.persona_id
        xp_config = getattr(character_config, "xp_config", None)
        if xp_config is not None and getattr(xp_config, "enabled", True):
            try:
                get_xp_system().record_event(
                    persona_id=persona_id, event_name="tap_pet", config=xp_config
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning(f"pet-tap xp record failed: {exc}")
        area = _resolve_tap_area(payload)
        group = await ws_handler._trigger_random_motion(persona_id, area=area)

        # 羁绊档位行为包：不同亲密度有不同反应口吻（返回给前端做气泡文案）
        bond: Dict[str, Any] = {}
        try:
            aff_config = getattr(character_config, "affinity_config", None)
            if aff_config is not None and getattr(aff_config, "enabled", True):
                manager = get_affinity_manager(persona_id, aff_config)
                level = manager.level_name
                bond = {
                    "level": level,
                    "tier_progress": manager.tier_progress(),
                    "reaction": pick_tap_reaction(level, area),
                }
                if getattr(aff_config, "behavior_packs", True):
                    bond["behavior"] = get_behavior(level).to_dict()
        except Exception as exc:  # noqa: BLE001
            logger.warning(f"pet-tap bond behavior failed: {exc}")
        return {"ok": True, "motion": group, "area": area, **bond}

    @router.get("/api/reminders")
    async def list_reminders(
        persona_id: Optional[str] = None,
        conf_uid: Optional[str] = None,
        include_done: bool = False,
    ):
        """列出某个角色的提醒。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "reminder_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False}
        scheduler = get_reminder_scheduler()
        uid = _pick_persona_id(persona_id, conf_uid) or character_config.persona_id
        items = scheduler.list(uid, include_done=include_done)
        return {
            "enabled": True,
            "reminders": [r.to_dict() for r in items],
            "max_reminders_per_user": getattr(config, "max_reminders_per_user", 20),
        }

    @router.post("/api/reminders")
    async def create_reminder(payload: dict):
        """手动创建一条提醒（通常由前端或外部脚本调用）。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "reminder_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False, "error": "reminder disabled"}
        uid = character_config.persona_id
        text = (payload or {}).get("text", "")
        fire_at = (payload or {}).get("fire_at", "")
        repeat = (payload or {}).get("repeat_rule", "none")
        if not text or not fire_at:
            return {"error": "缺少 text 或 fire_at"}
        # 试一下自然语言解析：text 里若包含「半小时后」等也能直接解析
        if not fire_at and text:
            parsed = parse_natural_reminder(text)
            if parsed is None:
                return {"error": "解析失败"}
            fire_at = parsed["fire_at"]
            text = parsed["content"]
            repeat = parsed.get("repeat_rule", repeat)
        scheduler = get_reminder_scheduler()
        reminder = scheduler.schedule(
            persona_id=uid,
            fire_at=fire_at,
            content=text,
            repeat_rule=repeat,
        )
        return {"enabled": True, "reminder": reminder.to_dict()}

    @router.delete("/api/reminders/{reminder_id}")
    async def cancel_reminder(reminder_id: str):
        """取消某条提醒。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "reminder_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False, "error": "reminder disabled"}
        ok = get_reminder_scheduler().cancel(character_config.persona_id, reminder_id)
        return {"enabled": True, "cancelled": ok}

    @router.get("/api/desktop")
    async def get_desktop_state():
        """查看当前桌面感知快照（方便调试）。"""
        character_config = default_context_cache.character_config
        config = getattr(character_config, "desktop_awareness_config", None)
        if config is None or not getattr(config, "enabled", True):
            return {"enabled": False}
        snap = get_desktop_snapshot()
        return {"enabled": True, **snap.as_dict()}

    # 其他路由保持不变
    @router.get("/web-tool")
    async def web_tool_redirect():
        return Response(status_code=302, headers={"Location": "/web-tool/index.html"})

    @router.get("/web_tool")
    async def web_tool_redirect_alt():
        return Response(status_code=302, headers={"Location": "/web-tool/index.html"})

    @router.post("/asr")
    async def transcribe_audio(file: UploadFile = File(...)):
        logger.info(f"Received audio file for transcription: {file.filename}")
        try:
            # ... 此处前面的音频处理代码不变 ...
            contents = await file.read()
            # 修复：硬编码 44 字节的 WAV header 在有 fmt 扩展块时会切掉音频数据。
            # 这里通过 RIFF 头解析真正的数据块偏移。
            if len(contents) < 12:
                raise ValueError("Invalid WAV file: File too small")
            if contents[:4] != b"RIFF" or contents[8:12] != b"WAVE":
                raise ValueError("Invalid WAV file: Missing RIFF/WAVE magic")
            header_size = 12  # RIFF + WAVE 标识符
            while header_size + 8 <= len(contents):
                subchunk_id = contents[header_size : header_size + 4]
                subchunk_size = int.from_bytes(
                    contents[header_size + 4 : header_size + 8],
                    "little",
                )
                # fmt 块可能含扩展，所以数据块必须精确切到 "data" 之后
                if subchunk_id == b"data":
                    header_size += 8
                    break
                header_size += 8 + subchunk_size + (subchunk_size % 2)
            else:
                raise ValueError("Invalid WAV file: no 'data' chunk found")
            if len(contents) <= header_size:
                raise ValueError("Invalid WAV file: data chunk is empty")
            audio_data = contents[header_size:]
            if len(audio_data) % 2 != 0:
                raise ValueError("Invalid audio data: Buffer size must be even")
            try:
                audio_array = (
                    np.frombuffer(audio_data, dtype=np.int16).astype(np.float32)
                    / 32768.0
                )
            except ValueError as e:
                raise ValueError(
                    f"Audio format error: {str(e)}. Please ensure the file is 16-bit PCM WAV format."
                )
            if len(audio_array) == 0:
                raise ValueError("Empty audio data")

            text = await default_context_cache.asr_engine.async_transcribe_np(
                audio_array
            )
            logger.info(f"Transcription result: {text}")

            # 核心改动 3: 直接使用 server_instance 调用 broadcast 方法
            if text:
                # 不再调用 broadcast_message(...)
                # 而是直接调用 server_instance 上的方法
                await server_instance.broadcast({"type": "user_speech", "text": text})

            return {"text": text}
        except ValueError as e:
            logger.error(f"Audio format error: {e}")
            return Response(
                content=json.dumps({"error": str(e)}),
                status_code=400,
                media_type="application/json",
            )
        except Exception as e:
            logger.error(f"Error during transcription: {e}")
            return Response(
                content=json.dumps(
                    {"error": "Internal server error during transcription"}
                ),
                status_code=500,
                media_type="application/json",
            )

    # tts-ws 路由保持不变
    @router.websocket("/tts-ws")
    async def tts_endpoint(websocket: WebSocket):
        # ... 此函数代码不变 ...
        await websocket.accept()
        logger.info("TTS WebSocket connection established")
        try:
            while True:
                data = await websocket.receive_json()
                text = data.get("text")
                if not text:
                    continue
                logger.info(f"Received text for TTS: {text}")
                sentences = [s.strip() for s in text.split(".") if s.strip()]
                try:
                    for sentence in sentences:
                        sentence = sentence + "."
                        file_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{str(uuid4())[:8]}"
                        audio_path = (
                            await default_context_cache.tts_engine.async_generate_audio(
                                text=sentence, file_name_no_ext=file_name
                            )
                        )
                        logger.info(
                            f"Generated audio for sentence: {sentence} at: {audio_path}"
                        )
                        await websocket.send_json(
                            {
                                "status": "partial",
                                "audioPath": audio_path,
                                "text": sentence,
                            }
                        )
                    await websocket.send_json({"status": "complete"})
                except Exception as e:
                    logger.error(f"Error generating TTS: {e}")
                    await websocket.send_json({"status": "error", "message": str(e)})
        except WebSocketDisconnect:
            logger.info("TTS WebSocket client disconnected")
        except Exception as e:
            logger.error(f"Error in TTS WebSocket connection: {e}")
            await websocket.close()

    return router
