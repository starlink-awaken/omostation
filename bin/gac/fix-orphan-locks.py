#!/usr/bin/env python3
"""fix-orphan-locks.py — 清理无对应 run 的孤儿锁.

判据 (BET-Y2Q4-T10-386) —— 孤儿 ⇔ 「run 记录不可见」**且**「锁可证明已死」:

* **run 记录不可见**: ``lock.run_id`` 既不在「可解析的 run 记录 run_id 集合」里, 也不在
  「run 记录文件名主干」集合里。run 记录的文件名就是 ``<run_id>.yaml``, 所以文件名主干
  是一条不依赖解析的持有者证据 —— 半写 / 损坏的 run 文件不该让自己的锁变成孤儿
  (``lifecycle.py`` 的 run 记录写入是非原子的)。
* **锁可证明已死**: ``expires_at`` 已过期 **且** 心跳缺失或陈旧 (默认 4h, 对齐 omo 侧
  ``lifecycle_locks._HEARTBEAT_STALE_SECONDS``)。只看 ``expires_at`` 会误杀「TTL 到期但
  仍在心跳」的长跑 run —— 与 PITFALL-COO-008 记的「心跳闲置一小时的活 run 被判成僵尸」是
  同一类错判, 只是方向相反。归档就是把别人的锁撤走 = 接管 scope, 方向上必须比锁引擎本身
  更保守 (``lock_scopes_past_expiry`` 的 fail-closed 同构)。
* **不可归属的锁** (没有 ``run_id``) 一律归档: 活的持有者写出的锁必带 ``run_id``
  (``acquire_locks`` 的 payload 第一字段), 且 ``release_locks`` 按 ``run_id`` 匹配 ⇒ 这种锁
  永远不会被正常释放。

旧判据只看「run 记录可见与否」, 于是 ``start`` 里「先加锁、后写 run 记录」那个窗口中的
活锁会被归档 ⇒ 同 scope 的第二个 run 得以进入 ⇒ 两条 run 在同一路径上并行。

另一项职责 (BET-Y2Q4-T10-388) —— **误归档检测与显式恢复**: 归档面 ``locks/.archive/``
里若存在「持有者 run 仍 active」的锁, 说明清扫器撤走的是一把活锁。只读报告把它列出来
(可观测), 显式开关 ``--restore-misarchived --apply`` 可以把它放回活锁面; 恢复有两道护栏:
只恢复 TTL 仍有效的锁, 且**不覆盖**已被他人占用的 scope 路径。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

WORKSPACE = Path(__file__).resolve().parents[2]

DEFAULT_HEARTBEAT_STALE_SECONDS = 14400  # 4h — 对齐 omo 侧 _HEARTBEAT_STALE_SECONDS


def _parse_timestamp(value: object) -> datetime | None:
    """解析锁文件里的时间戳; 解析不出或没有时区 ⇒ None (不可证明)。

    YAML 会把不带引号的 ISO 时间戳直接解析成 ``datetime``（``yaml.safe_dump`` 写出的锁
    带引号, 是字符串), 两种形态都要认。
    """
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return None
        return value.astimezone(UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _load_run_visibility(runs_dir: Path) -> tuple[set[str], set[str]]:
    """返回 (可解析的 run_id 集合, run 记录文件名主干集合)。

    两者的并集才是「run 记录可见」的判定面: 文件名主干覆盖解析失败的 run 文件,
    解析出的 run_id 覆盖文件名与 run_id 不一致的历史形态。
    """
    parsed_ids: set[str] = set()
    stems: set[str] = set()
    if not runs_dir.is_dir():
        return parsed_ids, stems
    for run_file in sorted(runs_dir.glob("*.yaml")):
        stems.add(run_file.stem)
        try:
            payload = yaml.safe_load(run_file.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        run_id = payload.get("run_id")
        if isinstance(run_id, str) and run_id:
            parsed_ids.add(run_id)
    return parsed_ids, stems


def _lock_is_provably_dead(
    lock: dict[str, object],
    *,
    now: datetime,
    heartbeat_stale_seconds: int,
) -> bool:
    """锁是否可证明已死 (TTL 已过 **且** 没有新鲜心跳)。"""
    expires_at = _parse_timestamp(lock.get("expires_at"))
    if expires_at is None or expires_at > now:
        return False
    last_heartbeat = _parse_timestamp(lock.get("last_heartbeat"))
    if last_heartbeat is None:
        return True
    return (now - last_heartbeat).total_seconds() > heartbeat_stale_seconds


def scan_orphan_locks(
    workspace: Path,
    *,
    heartbeat_stale_seconds: int = DEFAULT_HEARTBEAT_STALE_SECONDS,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    locks_dir = workspace / ".omo/_delivery/agent-workflows/locks"
    runs_dir = workspace / ".omo/_delivery/agent-workflows/runs"
    parsed_run_ids, run_file_stems = _load_run_visibility(runs_dir)
    moment = now or datetime.now(UTC)
    orphans: list[dict[str, object]] = []
    if not locks_dir.is_dir():
        return orphans
    for lock_file in sorted(locks_dir.glob("*.yaml")):
        if lock_file.name.startswith("."):
            continue
        try:
            lock = yaml.safe_load(lock_file.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(lock, dict):
            continue
        lock_run_id = str(lock.get("run_id") or "")
        if lock_run_id and (lock_run_id in parsed_run_ids or lock_run_id in run_file_stems):
            continue
        if lock_run_id:
            reason = "run_record_absent"
            if not _lock_is_provably_dead(
                lock,
                now=moment,
                heartbeat_stale_seconds=heartbeat_stale_seconds,
            ):
                continue
        else:
            reason = "unattributable"
        orphans.append(
            {
                "path": str(lock_file),
                "run_id": lock_run_id or None,
                "actor": lock.get("actor"),
                "reason": reason,
            }
        )
    return orphans


def move_to_archive(lock_path: Path, archive_dir: Path) -> Path:
    archive_dir.mkdir(parents=True, exist_ok=True)
    target = archive_dir / lock_path.name
    shutil.move(str(lock_path), str(target))
    return target


def _load_active_run_ids(runs_dir: Path) -> set[str]:
    """返回 ``status == active`` 的 run_id 集合 (只认解析成功的记录)。"""
    active: set[str] = set()
    if not runs_dir.is_dir():
        return active
    for run_file in sorted(runs_dir.glob("*.yaml")):
        try:
            payload = yaml.safe_load(run_file.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        if payload.get("status") != "active":
            continue
        run_id = payload.get("run_id")
        if isinstance(run_id, str) and run_id:
            active.add(run_id)
    return active


def scan_misarchived_locks(
    workspace: Path,
    *,
    now: datetime | None = None,
) -> list[dict[str, object]]:
    """检测归档面里「持有者 run 仍 active」的锁 —— 误归档的自愈入口 (BET-Y2Q4-T10-388)。

    归档是**撤走别人的锁** = 接管 scope, 所以自愈必须比归档更保守:
    只在能证明「持有者还活着」(run 记录存在且 ``status == active``) 时才认它是误归档;
    证明不了就不认 (fail-closed)。

    ``restorable`` 是更严的一层: 锁的 TTL 已过 ⇒ 它本来就挡不住任何人 (锁引擎会把它当
    僵尸接管), 放回去没有意义, 只会在归档面里堆陈货。
    """
    archive_dir = workspace / ".omo/_delivery/agent-workflows/locks/.archive"
    runs_dir = workspace / ".omo/_delivery/agent-workflows/runs"
    if not archive_dir.is_dir():
        return []
    active_runs = _load_active_run_ids(runs_dir)
    moment = now or datetime.now(UTC)
    misarchived: list[dict[str, object]] = []
    for lock_file in sorted(archive_dir.glob("*.yaml")):
        if lock_file.name.startswith("."):
            continue
        try:
            lock = yaml.safe_load(lock_file.read_text(encoding="utf-8")) or {}
        except Exception:
            continue
        if not isinstance(lock, dict):
            continue
        lock_run_id = str(lock.get("run_id") or "")
        if not lock_run_id or lock_run_id not in active_runs:
            continue
        expires_at = _parse_timestamp(lock.get("expires_at"))
        misarchived.append(
            {
                "path": str(lock_file),
                "run_id": lock_run_id,
                "actor": lock.get("actor"),
                "scope": lock.get("scope"),
                "expires_at": lock.get("expires_at"),
                "restorable": bool(expires_at is not None and expires_at > moment),
                "reason": "holder_run_active",
            }
        )
    return misarchived


def restore_misarchived_locks(
    workspace: Path,
    items: list[dict[str, object]],
) -> tuple[list[str], list[dict[str, object]]]:
    """把误归档的活锁放回活锁面。

    两道护栏:
      * 只恢复 ``restorable`` 的锁 (TTL 仍有效) —— 过期锁放回去也挡不住任何人;
      * **不覆盖**已被他人占用的 scope 路径 —— 目标路径已存在就跳过并如实报告,
        恢复动作不得制造第二次误伤。
    """
    locks_dir = workspace / ".omo/_delivery/agent-workflows/locks"
    locks_dir.mkdir(parents=True, exist_ok=True)
    restored: list[str] = []
    skipped: list[dict[str, object]] = []
    for item in items:
        source = Path(str(item.get("path") or ""))
        if not item.get("restorable"):
            skipped.append({"path": str(source), "reason": "lock_expired"})
            continue
        target = locks_dir / source.name
        if target.exists():
            skipped.append({"path": str(source), "reason": "scope_path_occupied"})
            continue
        if not source.is_file():
            skipped.append({"path": str(source), "reason": "source_missing"})
            continue
        shutil.move(str(source), str(target))
        restored.append(str(target))
    return restored, skipped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fix orphan lock files")
    parser.add_argument("--registry", type=Path, default=WORKSPACE / ".omo")
    parser.add_argument(
        "--heartbeat-stale-seconds",
        type=int,
        default=DEFAULT_HEARTBEAT_STALE_SECONDS,
        help="锁的心跳超过该秒数视为陈旧 (与 omo 侧 _HEARTBEAT_STALE_SECONDS 同口径)",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument(
        "--restore-misarchived",
        action="store_true",
        help="把归档面里「持有者 run 仍 active」的活锁放回活锁面 (需配合 --apply)",
    )
    args = parser.parse_args(argv)

    orphans = scan_orphan_locks(
        WORKSPACE,
        heartbeat_stale_seconds=args.heartbeat_stale_seconds,
    )
    misarchived = scan_misarchived_locks(WORKSPACE)
    report: dict[str, object] = {
        "orphan_count": len(orphans),
        "orphans": orphans,
        "applied": [],
        "misarchived_count": len(misarchived),
        "misarchived": misarchived,
        "restored": [],
        "restore_skipped": [],
    }
    if args.apply and orphans:
        archive_dir = WORKSPACE / ".omo/_delivery/agent-workflows/locks/.archive"
        for item in orphans:
            target = move_to_archive(Path(str(item["path"])), archive_dir)
            report["applied"].append(str(target))

    if args.restore_misarchived:
        if not args.apply:
            report["restore_candidates"] = [
                str(item["path"]) for item in misarchived if item.get("restorable")
            ]
        else:
            restored, skipped = restore_misarchived_locks(WORKSPACE, misarchived)
            report["restored"] = restored
            report["restore_skipped"] = skipped

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
