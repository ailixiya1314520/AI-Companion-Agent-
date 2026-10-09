# FILE: src/lingxi_pet/agent/tools/protocol.py
"""工具调用的「协议层」：提示词生成、流式识别、调用解析。

由于本项目通过通用的 `StatelessLLMInterface` 与各种模型（OpenAI 兼容、Claude、
Ollama、llama.cpp…）通信，这里采用一套与具体供应商无关的文本协议：

    <tool_call>{"name": "工具名", "arguments": {...}}</tool_call>

LLM 输出上述内容即表示「调用工具」；系统执行后再把结果回填给模型。
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

TOOL_CALL_START = "<tool_call>"
TOOL_CALL_END = "</tool_call>"

_TOOL_CALL_BLOCK_RE = re.compile(
    re.escape(TOOL_CALL_START) + r"(.*?)" + re.escape(TOOL_CALL_END),
    re.DOTALL,
)


# --------------------------------------------------------------------------
# 1. 生成工具说明（追加到 system prompt）
# --------------------------------------------------------------------------
def _format_parameters(schema: Dict[str, Any]) -> str:
    properties = (schema or {}).get("properties") or {}
    required = set((schema or {}).get("required") or [])
    if not properties:
        return "（无参数）"

    parts = []
    for name, meta in properties.items():
        meta = meta or {}
        type_name = meta.get("type", "string")
        optional = "" if name in required else "，可选"
        desc = meta.get("description", "")
        enum = meta.get("enum")
        enum_hint = f"，取值: {enum}" if enum else ""
        parts.append(f"{name} ({type_name}{optional}{enum_hint}) {desc}".strip())
    return "; ".join(parts)


def build_tool_system_prompt(registry) -> str:
    """根据注册表生成系统提示词中关于工具的部分。"""
    tools = registry.all()
    if not tools:
        return ""

    lines: List[str] = []
    lines.append("\n\n=== 可用工具 ===")
    lines.append(
        "你可以在需要时调用下列工具来获取信息或执行操作。"
        "当你决定调用工具时，**只输出**下面这种格式的内容，"
        "不要输出任何其它文字、解释或标点："
    )
    lines.append(
        f'{TOOL_CALL_START}{{"name": "工具名", "arguments": {{"参数名": "参数值"}}}}{TOOL_CALL_END}'
    )
    lines.append(
        "系统会执行该工具，并把结果以 <tool_result> 的形式返回给你，"
        "你再基于结果用自然语言回复用户。"
    )
    lines.append("")
    lines.append("可用工具：")
    for tool in tools:
        lines.append(f"- {tool.name}: {tool.description}")
        lines.append(f"  参数: {_format_parameters(tool.parameters)}")
    lines.append("")
    lines.append("调用规则：")
    lines.append(
        "1. 一次只调用一个工具；需要多个信息时先调用最关键的，拿到结果后再继续。"
    )
    lines.append("2. 日常闲聊（打招呼、闲聊、感慨）直接回复即可，不要为了调用而调用。")
    lines.append(
        "3. 工具返回的内容只是给你的参考资料，不要把原始字段、路径或文件名"
        "原样念给用户听，用一句自然的话确认即可。"
    )
    lines.append("4. 如果工具返回错误或没有结果，请如实用自然语言告诉用户，不要编造。")
    lines.append(
        "5. 工具调用本身是静默的：用户看不到 <tool_call> 的内容，"
        "你也不需要在回复里解释「我调用了什么工具」或复述指令。"
    )
    lines.append(
        "6. 你自身无法上网、也无法操作电脑，只有工具能做到。因此遇到"
        "「搜索/搜一下…」「查一下…」「打开某个网站或应用」「在 XX 里搜 YY」"
        "「看看我屏幕上有什么」「看看桌面上有什么」这类请求时，"
        "必须先调用对应工具、拿到结果后再开口；"
        "绝对不能在没调用工具的情况下声称「已经帮你搜好了 / 已经打开了 / 已经查到了」。"
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 2. 流式识别
# --------------------------------------------------------------------------
class ToolCallStreamFilter:
    """在流式输出中识别 `<tool_call>` 前缀。

    在仅看前几个 token 无法判断是普通文本还是工具调用时，会短暂缓存这些 token，
    一旦确定就立刻放行，因此对正常回复的延迟影响可以忽略。
    """

    MODE_UNDECIDED = "undecided"
    MODE_TEXT = "text"
    MODE_TOOL = "tool"

    def __init__(self, start_tag: str = TOOL_CALL_START):
        self._start_tag = start_tag
        self.mode = self.MODE_UNDECIDED
        self._buffer = ""
        # TEXT 模式下「可能是半截标签」的尾巴（如 '<tool_ca'），先扣住不放行
        self._pending = ""
        self.collected = ""

    def feed(self, token: str) -> Optional[str]:
        """喂入一个 token，返回应当透传给用户的文本（没有则返回 None）。"""
        self.collected += token

        if self.mode == self.MODE_TOOL:
            return None
        if self.mode == self.MODE_TEXT:
            return self._feed_text(token)

        # 未判定状态：持续缓冲，直到能区分
        self._buffer += token
        stripped = self._buffer.lstrip()
        if stripped.startswith(self._start_tag):
            self.mode = self.MODE_TOOL
            self._buffer = ""
            return None
        if self._start_tag.startswith(stripped):
            # 仍是 <tool_call> 的前缀，继续等待
            return None

        self.mode = self.MODE_TEXT
        out = self._buffer
        self._buffer = ""
        return out

    # ---------- TEXT 模式 ----------
    def _feed_text(self, token: str) -> Optional[str]:
        """普通文本模式。

        模型并不总是乖乖「只输出工具调用」：更常见的是先说一句
        「好的，我这就帮你打开。」再输出 ``<tool_call>…</tool_call>``。
        只要在文本里发现工具调用开标签，就切换到 TOOL 模式、后续内容不再透传，
        交给上层解析执行，避免「嘴上答应了、实际什么都没做」。
        """
        self._pending += token

        index = self._pending.find(self._start_tag)
        if index != -1:
            head = self._pending[:index]
            self._pending = ""
            self.mode = self.MODE_TOOL
            return head or None

        # 结尾可能是跨 token 的半截标签，先扣住，等下一个 token 再判断
        keep = self._partial_tag_length()
        if keep:
            out = self._pending[:-keep]
            self._pending = self._pending[-keep:]
            return out or None

        out = self._pending
        self._pending = ""
        return out or None

    def _partial_tag_length(self) -> int:
        """结尾处「可能是开标签前缀」的长度；0 表示结尾不是半截标签。"""
        max_len = min(len(self._start_tag) - 1, len(self._pending))
        for length in range(max_len, 0, -1):
            if self._start_tag.startswith(self._pending[-length:]):
                return length
        return 0

    def flush(self) -> Optional[str]:
        """流结束时调用；把仍未放行的缓冲内容视为普通文本放出。"""
        parts: List[str] = []
        if self.mode == self.MODE_TEXT and self._pending:
            parts.append(self._pending)
            self._pending = ""
        if self.mode == self.MODE_UNDECIDED and self._buffer:
            parts.append(self._buffer)
            self._buffer = ""
            self.mode = self.MODE_TEXT
        return "".join(parts) or None

    @property
    def is_tool_call(self) -> bool:
        return self.mode == self.MODE_TOOL


# --------------------------------------------------------------------------
# 2.5 流式剥离混在普通文本里的工具标签块
# --------------------------------------------------------------------------
# 完整的 <tool_call>...</tool_call> / <tool_result>...</tool_result> 块
_TOOL_BLOCK_RE = re.compile(r"<tool_(call|result)>.*?</tool_\1>", re.DOTALL)
# 开标签（兜底剥离用）
_TOOL_OPEN_RE = re.compile(r"<tool_(call|result)>")
# 非标准闭合标签：部分模型会输出自家特殊 token（例如 DeepSeek 的 DSML 标记）。
# 统一按「"<" + 斜杠 开头、内部不含尖括号的一小段」识别。
_ALT_CLOSE_RE = re.compile("<" + "/[^<>\n]{0,64}>")


def strip_tool_blocks(text: str) -> str:
    """剥离文本中的 <tool_call>/<tool_result> 块（用于清洗展示 / 记忆文本）。

    兼容两种异常输出：
    * 闭合标签非标准（例如 DeepSeek 的 DSML 特殊 token）；
    * 干脆没有闭合标签。
    兜底做法：从开标签起，剥到 JSON 对象结束（含其后的异常闭合标签）。
    """
    if not text or "<tool_" not in text:
        return text

    cleaned = _TOOL_BLOCK_RE.sub("", text)
    if "<tool_" not in cleaned:
        return cleaned

    out: List[str] = []
    pos = 0
    while True:
        match = _TOOL_OPEN_RE.search(cleaned, pos)
        if match is None:
            out.append(cleaned[pos:])
            break
        out.append(cleaned[pos : match.start()])
        rest = cleaned[match.end() :]
        json_text = _extract_first_json_object(rest)
        if json_text is None:
            # 没有 JSON：只丢掉开标签本身，别把标签念给用户
            pos = match.end()
            continue
        consumed = rest.find(json_text) + len(json_text)
        alt = _ALT_CLOSE_RE.match(rest, consumed)
        if alt:
            consumed = alt.end()
        pos = match.end() + consumed
    return "".join(out)


class ToolTagScrubber:
    """流式剥离混在普通文本里的 <tool_call>/<tool_result> 块。

    有些模型不守规矩，会在一段自然语言中间夹带工具标签原文，导致
    「把打开指令念给用户听」。这里在 token 流上做剥离：

    - OUTSIDE 状态：放行普通文本；遇到 ``<tool_call>`` / ``<tool_result>``
      的开头（含跨 token 拼出来的半截标签）就进入 INSIDE；
    - INSIDE 状态：全部扣在缓冲里，直到匹配到对应的闭合标签后整块丢弃；
    - 缓冲超过 ``MAX_BUFFER`` 仍没等到闭合标签，认定是普通文本放行。
    """

    # 缓冲超过这个长度还没见到闭合标签，就认定是普通文本，全部放行
    MAX_BUFFER = 4000
    _OPEN_RE = re.compile(r"</?(tool_call|tool_result)>")
    _CLOSE = {"tool_call": "</tool_call>", "tool_result": "</tool_result>"}

    def __init__(self):
        self._buf = ""
        self._inside: str | None = None  # 当前所在的块名（None = 在块外）

    def feed(self, token: str) -> str:
        self._buf += token
        out: list[str] = []
        while True:
            if self._inside:
                close = self._CLOSE[self._inside]
                idx = self._buf.find(close)
                # 兼容非标准闭合标签（如 DeepSeek 的 DSML 特殊 token）
                alt = _ALT_CLOSE_RE.search(self._buf)
                alt_end = alt.end() if alt else -1
                cut = -1
                if idx != -1 and (alt_end == -1 or idx < alt_end):
                    cut = idx + len(close)
                elif alt_end != -1:
                    cut = alt_end
                if cut != -1:
                    # 整块（含闭合标签）丢弃，继续处理后面的内容
                    self._buf = self._buf[cut:]
                    self._inside = None
                    continue
                if len(self._buf) > self.MAX_BUFFER:
                    # 等不到闭合标签：当作普通文本放行
                    out.append(self._buf)
                    self._buf = ""
                    self._inside = None
                return "".join(out)

            # ---- 块外：找标签开头 ----
            m = self._OPEN_RE.search(self._buf)
            if m:
                out.append(self._buf[: m.start()])
                rest = self._buf[m.end() :]
                if m.group(0).startswith("</"):
                    # 孤立的闭合标签，直接丢弃
                    self._buf = rest
                    continue
                self._inside = m.group(1)
                self._buf = rest
                continue

            # 结尾可能有一个跨 token 的半截标签（如 '<tool_ca'），先扣住
            idx = self._buf.rfind("<")
            if idx != -1:
                tail = self._buf[idx:]
                if (
                    "<tool_call>".startswith(tail)
                    or "<tool_result>".startswith(tail)
                    or "</tool_call>".startswith(tail)
                    or "</tool_result>".startswith(tail)
                ):
                    out.append(self._buf[:idx])
                    self._buf = tail
                    return "".join(out)
            out.append(self._buf)
            self._buf = ""
            return "".join(out)

    def flush(self) -> str:
        out, self._buf = self._buf, ""
        inside, self._inside = self._inside, None
        if inside:
            # 流结束时还卡在块里：宁可不放，也不要把标签原文吐给用户
            return ""
        return strip_tool_blocks(out)


# --------------------------------------------------------------------------
# 3. 调用解析
# --------------------------------------------------------------------------
def _extract_first_json_object(text: str) -> Optional[str]:
    """从文本中提取第一个完整的 JSON 对象（考虑嵌套与字符串）。"""
    start = text.find("{")
    if start == -1:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def _parse_one(payload: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    payload = payload.strip()
    if not payload:
        return None

    # 去掉可能出现的 ```json 代码块包裹
    if payload.startswith("```"):
        payload = re.sub(r"^```[a-zA-Z]*\s*", "", payload)
        payload = re.sub(r"\s*```$", "", payload)

    data: Any = None
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        candidate = _extract_first_json_object(payload)
        if candidate:
            try:
                data = json.loads(candidate)
            except json.JSONDecodeError:
                return None

    if not isinstance(data, dict):
        return None

    name = data.get("name") or data.get("tool") or data.get("function")
    arguments = data.get("arguments", data.get("parameters", data.get("args", {})))

    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except json.JSONDecodeError:
            arguments = {}

    if not isinstance(name, str) or not name:
        return None
    if not isinstance(arguments, dict):
        arguments = {}

    return name, arguments


def extract_tool_calls(text: str) -> List[Tuple[str, Dict[str, Any]]]:
    """从模型输出中解析出所有工具调用。"""
    if not text or TOOL_CALL_START not in text:
        return []

    # 不依赖闭合标签：模型可能输出非标准闭合标签或干脆不闭合。
    # 统一「从每个开标签之后提取第一个完整 JSON 对象」。
    starts = [m.start() for m in re.finditer(re.escape(TOOL_CALL_START), text)]
    calls: List[Tuple[str, Dict[str, Any]]] = []
    for index, start in enumerate(starts):
        begin = start + len(TOOL_CALL_START)
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        candidate = _extract_first_json_object(text[begin:end])
        if candidate is None:
            continue
        parsed = _parse_one(candidate)
        if parsed is not None:
            calls.append(parsed)
    return calls


def format_tool_result(name: str, result: str) -> str:
    """把工具执行结果包装成回填给模型的消息内容。"""
    return (
        f"<tool_result>\n"
        f"<name>{name}</name>\n"
        f"<content>\n{result}\n</content>\n"
        f"</tool_result>"
    )
