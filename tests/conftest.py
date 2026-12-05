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
  * **检出根**: 新增 + 修改 + 删除 —— 确定性强, 测试自己的临时面。
  * **canonical_root()** (与检出不同时): **只报新增** (不报修改, 也不报删除)。

为什么主工作区只报新增: 那是**活的生产面**, 写它的大半是**未登记**写者; 连删除也不能报 ——
实测全量 `tests/unit` 期间该面报出的两条漂移是 SQLite 的 `task-queue.sqlite3-wal`
与 `-shm` 被删, 那是瞬时文件自己来去, 不是测试。
2026-12-03 实测: `~/Workspace/.omo/state` 下 128 个文件, 只有 **1 个**被
services.yaml / cron registry 的 `outputs` 覆盖 ⇒ 「从登记 outputs 派生排除名单」
这条设计**前提不成立**。而修改绝大多数来自后台写者 (rule-vitality / agent-beliefs
的写入都落在运行窗口内, 逐用例哈希全程盯着也没抓到写者)。**新增**则不同: 实测
全量 `tests/unit` 跑完主工作区零新增, 而此前那两个漏点里 `anomaly-events.jsonl`
正是被测试创建的 —— 所以新增这一路既干净又有用。

三面: `.omo/state` / `.omo/_log` / `.omo/_control`。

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


def _watched_roots() -> list[tuple[Path, str]]:
    """[(root, 策略)] —— canonical 根 "created" (只报新增); 其它检出 "all"。

    **canonical 的放宽与它是不是检出无关。** 主工作区是活的生产面, 修改绝大多数
    来自后台写者且不可归因 (见模块 docstring), 所以它只报新增。旧实现把
    `canonical != checkout` 时才追加 "created" 条目, 于是**在主工作区里跑测试**
    (最常见的跑法) 时该根只剩 "all" ⇒ 后台写者的修改被报成测试污染, 出现
    「N passed 却 exit 1」: 2026-12-05 实测 `pytest tests/test_agent_clone_hardening.py`
    61 passed / rc=1, 报的是 `.omo/state/agent-beliefs/{audit.log,index.yaml}`
    被后台写者改。worktree 里 checkout != canonical, 策略仍取 "all" (一次性检出,
    修改可归因)。
    """
    checkout = Path(__file__).resolve().parents[1]
    try:
        sys.path.insert(0, str(checkout / "bin" / "lib"))
        from repo_root import canonical_root  # noqa: PLC0415

        canonical: Path | None = Path(canonical_root()).resolve()
    except Exception:
        # 解析不到 canonical (CI / 新克隆: 没有 `~/Workspace`) ⇒ 这里**不是**那个
        # 有后台写者的活生产面 ⇒ 检出仍按 "all" 报, 守卫强度不降。
        canonical = None
    if canonical == checkout:
        # 这里**就是** canonical: 活的生产面, 修改多来自后台写者且不可归因 ⇒ 只报新增。
        return [(checkout, "created")]
    roots = [(checkout, "all")]
    if canonical is not None:
        roots.append((canonical, "created"))
    return roots


def _roots() -> list[Path]:
    global _ROOTS
    if _ROOTS is None:
        _ROOTS = [root for root, _policy in _watched_roots()]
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


def pytest_sessionfinish(session, exitstatus) -> None:
    try:
        _report_drift(session)
    except Exception:  # noqa: BLE001
        print("运行态面漂移守卫自身异常, 本轮未覆盖 (不阻断)", file=sys.stderr)


def _drift(
    before: dict[str, str | None],
    after: dict[str, str | None],
    policy: dict[Path, str],
) -> tuple[list[str], list[str], list[str]]:
    """按 root 的策略算 (修改, 新增, 删除) —— 抽出来给自证用例喂 tmp 根。

    "all"      : 修改 + 新增 + 删除都报 (检出, 确定性强)。
    "created"  : 只报新增 (活的生产面 —— 修改被未登记后台写者主导; 删除被
                  SQLite `-wal`/`-shm` 这类瞬时文件主导, 实测全量跑就报了这两个)。
    """

    def root_of(key: str) -> Path:
        return Path(key.split(":", 1)[0])

    changed, created, removed = [], [], []
    for key in set(after) - set(before):
        created.append(key)
    if any(mode == "all" for mode in policy.values()):
        for key in set(before) & set(after):
            if before[key] != after[key] and policy.get(root_of(key), "all") == "all":
                changed.append(key)
        for key in set(before) - set(after):
            if policy.get(root_of(key), "all") == "all":
                removed.append(key)
    return sorted(changed), sorted(created), sorted(removed)


def _report_drift(session) -> None:
    before = _SNAPSHOT
    after = _snapshot()
    changed, created, removed = _drift(
        before, after, {root: policy for root, policy in _watched_roots()}
    )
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
