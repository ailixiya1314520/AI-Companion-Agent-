# -*- coding: utf-8 -*-
"""一次性脚本：解决工作区残留的 git 合并冲突标记（保留 HEAD / ours 一侧）。"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(r"E:\Open-LLM-VTuber")
BACKUP = Path(r"E:\Open-LLM-VTuber_conflict_backup")
EXCLUDE_DIRS = {
    "GPT-SoVITS-v2-240821", "MeloTTS", ".venv", "venv", "node_modules",
    "frontend", ".git", "logs", "live2d-models", "chat_history",
    "long_term_memory", "characters", "web_tool",
}
EXTS = {".py", ".md", ".toml", ".yaml", ".yml", ".json", ".lock", ".txt"}

re_start = re.compile(r"(?m)^<{7}(?P<label>[^\n]*)\r?\n")
re_divider = re.compile(r"(?m)^={7}\r?\n")
re_end = re.compile(r"(?m)^>{7}[^\n]*\r?\n")
re_base = re.compile(r"(?m)^\|{7}[^\n]*\r?\n")


def read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="surrogateescape")


def write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8", errors="surrogateescape"))


def resolve(text: str, name: str) -> str:
    """反复处理冲突块：保留 ours（HEAD），丢弃 base/theirs。"""
    changed = True
    while changed:
        changed = False
        m = re_start.search(text)
        if not m:
            break
        start, pos = m.start(), m.end()
        base_m = re_base.match(text, pos)
        base_section = ""
        if base_m:
            pos2 = base_m.end()
            div = re_divider.match(text, pos2)
            if div is None:
                print(f"  !! {name}: |{base_m.group(0)[:7]} 后没有 =======，跳过此块")
                break
            base_section = text[pos2:div.start()]
            pos = div.end()
        else:
            div = re_divider.match(text, pos)
            if div is None:
                print(f"  !! {name}: <<<<<<< 后没有 =======，需手工处理")
                break
            pos = div.end()
        end = re_end.search(text, pos)
        if end is None:
            print(f"  !! {name}: ======= 后没有 >>>>>>>，需手工处理")
            break
        theirs = text[pos:end.start()]
        ours = text[m.end():base_m.start() if base_m else div.start() if not base_m else div.start()]
        # ours = 从 <<<<<<< 行尾到 ======= 行首（或 ||||||| 行首）
        seg_end = (base_m.start() if base_m else (div.start() if div else None))
        ours = text[m.end():seg_end]
        text = text[:start] + ours + text[end.end():]
        changed = True
    return text


def main():
    files = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or p.suffix.lower() not in EXTS:
            continue
        if any(part in EXCLUDE_DIRS for part in p.parts):
            continue
        try:
            t = read_text(p)
        except Exception as e:
            print(f"  skip {p}: {e}")
            continue
        if re_start.search(t) and (re_end.search(t) or re_divider.search(t)):
            files.append(p)

    print(f"发现 {len(files)} 个含冲突标记的文件：")
    for p in files:
        print("  " + str(p.relative_to(ROOT)))

    BACKUP.mkdir(parents=True, exist_ok=True)
    for p in files:
        dst = BACKUP / p.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dst)

    print("\n开始处理（保留 HEAD 一侧）……")
    failed = []
    for p in files:
        rel = str(p.relative_to(ROOT))
        text = read_text(p)
        out = resolve(text, rel)
        if re_start.search(out):
            failed.append(rel)
        write_text(p, out)
        print(f"  已处理 {rel}")

    print("\n===== 完成 =====")
    if failed:
        print("仍残留标记，需手工处理：")
        for f in failed:
            print("  " + f)
        sys.exit(1)
    print("全部清理干净；原始文件备份在 " + str(BACKUP))


if __name__ == "__main__":
    main()
