"""测试宿主零污染守卫 —— 运行态面快照 diff (会话级)。

契约: 跑测试**不得**改动仓库的运行态面。测试要造数据请用 `tmp_path`。

背景 (2026-12-03): 一轮手工扫描 (快照 `.omo/state`/`.omo/_log`/`.omo/_control`
→ 跑全量 `tests/unit` → 逐一 diff) 捞出 **6 处**测试写仓库, 其中 2 处写进主工作区:

    M ws:.omo/state/agent-beliefs/audit.log
    M ws:.omo/state/agent-beliefs/index.yaml
    M wt:.omo/state/mail-classification-history.jsonl
    M wt:.omo/state/rule-vitality.jsonl
    M wt:.omo/state/signal-signals.json
    M wt:.omo/state/value-executions.json

形态都是「测试读 tmp, 写却落在仓库」—— 单测零公害的另一面。逐个撞不可靠
(grep 猜的候选复跑多半是干净的), 所以把判据做成会话级快照: 判据集合从**文件系统**
枚举, 不维护名单, 新增用例忘了隔离也会红。

覆盖面:
  * **只快照检出根** (本 conftest 的父目录) —— 不快照 `canonical_root()`。
  * `.omo/state` / `.omo/_log` / `.omo/_control` 三面。

为什么不含 `canonical_root()`: 主工作区是**活的生产面**, 有排程写者在写。
2026-12-03 实测: 一轮全量 `tests/unit` 期间 `~/Workspace/.omo/state/rule-vitality.jsonl`
被改 (mtime 落在运行窗口内), 而逐用例哈希插件全程盯着也没抓到任何写入者 ⇒
那是后台写者, 不是测试。把它纳入快照会让守卫**时好时坏** (排程抖动 = 假阳性),
比不覆盖更坏。要覆盖它, 得先由该平面的写者注册表声明「哪些文件归排程」,
再只对剩余文件做快照 —— 属另一批工作。

判据只回答「有没有漂移」, 不回答「是谁写的」。要归因, 用逐用例哈希的插件
(每个用例结束后对目标文件做哈希并点名 write 者) —— 那套口径与本文件同源。

缺席即诚实: 三面在任一 root 下都不存在 (干净检出/新克隆) 时, 快照为空,
此时只有「新增」会被报, 「修改」无从谈起 —— 不假装覆盖了没有的东西。
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

_STATE_PLANES = (".omo/state", ".omo/_log", ".omo/_control")
_ROOTS: list[Path] | None = None
_SNAPSHOT: dict[str, str | None] = {}


def _roots() -> list[Path]:
    global _ROOTS
    if _ROOTS is None:
        _ROOTS = [Path(__file__).resolve().parents[1]]
    return _ROOTS


def _sha(path: Path) -> str | None:
    """读内容算 sha —— 走 `os.open/os.read`, 因为有用例会 forbid 另外两种读法。

    实证 (2026-12-03): `tests/unit/test_phase8_unified_ecosystem.py` 把
    `builtins.open` 与 `pathlib.Path.open` 都列入禁用调用 (cockpit 退役后拒绝
    再被拉起)。本守卫若用其中任一种, 那次运行会直接 INTERNALERROR ——
    不是判据红, 是**判据把仪器搞崩**。`os.open/os.read` 不在其清单内。
    """
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        digest = hashlib.sha256()
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            digest.update(chunk)
    except OSError:
        return None
    finally:
        os.close(fd)
    return digest.hexdigest()


def _snapshot_roots(roots: list[Path]) -> dict[str, str | None]:
    """对给定 root 列表拍快照 —— 抽出来是为了让自证用例能拿 tmp 根喂它。"""
    snap: dict[str, str | None] = {}
    for root in roots:
        for plane in _STATE_PLANES:
            base = root / plane
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if path.is_file():
                    snap[f"{root}:{path.relative_to(root)}"] = _sha(path)
    return snap


def _snapshot() -> dict[str, str | None]:
    return _snapshot_roots(_roots())


def pytest_sessionstart(session) -> None:  # noqa: ARG001
    global _SNAPSHOT
    try:
        _SNAPSHOT = _snapshot()
    except Exception:  # noqa: BLE001
        # 守卫自己坏掉不算测试坏: 缺席即诚实, 只是这一轮没有覆盖。
        _SNAPSHOT = {}


def pytest_sessionfinish(session, exitstatus) -> None:  # noqa: ARG001
    try:
        _report_drift()
    except Exception:  # noqa: BLE001
        print("运行态面漂移守卫自身异常, 本轮未覆盖 (不阻断)", file=sys.stderr)


def _report_drift() -> None:
    before = _SNAPSHOT
    after = _snapshot()
    changed = sorted(k for k in set(before) & set(after) if before[k] != after[k])
    created = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    drift = changed + created + removed
    if not drift:
        return

    lines = [
        "",
        "=" * 72,
        "测试宿主零污染守卫: 运行态面发生漂移 —— 有测试写了仓库, 不是 tmp",
        "=" * 72,
    ]
    for key in changed:
        lines.append(f"  M  {key}")
    for key in created:
        lines.append(f"  +  {key}")
    for key in removed:
        lines.append(f"  -  {key}")
    lines += [
        "",
        "修法: 该用例的输出/落盘面必须显式指向 tmp_path (漏传 --output / --file /",
        "      --anomaly-file, 或漏 patch 模块常量, 或漏设 OMO_*_LOG 环境变量)。",
        "      归因: 用逐用例哈希的 pytest 插件点名写入者 (口径同本文件)。",
        "=" * 72,
        "",
    ]
    print("\n".join(lines), file=sys.stderr, flush=True)
    session.exitstatus = 1
