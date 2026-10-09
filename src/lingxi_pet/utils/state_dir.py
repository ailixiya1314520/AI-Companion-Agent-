"""运行时状态目录的统一解析 + 旧目录自动迁移。

设计目标（灵汐桌宠的「状态层约定」）：

1. 所有持久化状态都落在 ``项目根 / <name>``，不受启动时 cwd 影响
   （历史 bug：cwd 不可写时状态会散落到临时目录里）；
2. 目录改名后老用户的数据不能丢 —— 首次解析时把旧目录整体搬到新目录；
3. 顺便把历史上落在 cwd 下的相对目录也捞回来。

用法::

    from .utils.state_dir import resolve_state_dir

    STATE_DIR = resolve_state_dir("bond_state", legacy=("affinity_state",))
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional, Union

from loguru import logger

#: 项目根目录（``src/lingxi_pet/utils/state_dir.py`` → 上溯三级）
PROJECT_ROOT: Path = Path(__file__).resolve().parents[3]


def project_root() -> Path:
    """返回项目根目录（绝对路径）。"""
    return PROJECT_ROOT


def resolve_state_dir(
    name: str,
    legacy: Iterable[str] = (),
    *,
    root: Optional[Union[str, Path]] = None,
    migrate: bool = True,
) -> str:
    """把 ``name`` 解析成绝对状态目录，并在需要时接管旧目录。

    Args:
        name: 新目录名（相对项目根）。
        legacy: 旧目录名列表，按优先级排列；命中第一个存在的即迁移。
        root: 覆盖项目根（测试用）。
        migrate: 是否执行旧目录接管。

    Returns:
        绝对路径字符串；若目录不可创建则退回原来的相对名（保证不抛异常）。
    """
    base = Path(root) if root is not None else PROJECT_ROOT
    target = base / name

    if migrate and not target.exists():
        for old_name in legacy:
            if _adopt_legacy_dir(base, old_name, target):
                break

    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # 只读盘等极端情况：降级为相对路径，绝不中断启动
        logger.warning(
            f"state dir '{name}' is not writable, fallback to relative: {exc}"
        )
        return name
    return str(target)


def _adopt_legacy_dir(base: Path, legacy_name: str, target: Path) -> bool:
    """把旧目录的内容搬到新目录；成功返回 True。

    同时检查「项目根 / 旧名」与「cwd / 旧名」两个位置，
    因为早期版本用的是相对路径。
    """
    candidates = [base / legacy_name]
    cwd_candidate = Path.cwd() / legacy_name
    if cwd_candidate != candidates[0]:
        candidates.append(cwd_candidate)

    for candidate in candidates:
        if not candidate.is_dir():
            continue
        try:
            if not target.exists():
                candidate.rename(target)
            else:
                # 新目录已存在（另一个进程先建了）：逐个文件搬，不覆盖已有文件
                for item in candidate.iterdir():
                    dest = target / item.name
                    if dest.exists():
                        continue
                    item.rename(dest)
                try:
                    candidate.rmdir()
                except OSError:
                    pass
            logger.info(f"state dir migrated: {candidate.name} -> {target.name}")
            return True
        except OSError as exc:
            logger.warning(f"failed to migrate state dir {candidate}: {exc}")
    return False
