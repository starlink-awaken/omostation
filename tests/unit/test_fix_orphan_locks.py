"""孤儿锁判据回归 —— 清扫器不得归档活锁 (BET-Y2Q4-T10-386).

背景：``bin/gac/fix-orphan-locks.py`` 的旧判据只看「run 记录是否可见」。而
``lifecycle.py`` 的 ``start`` 是**先加锁、后写 run 记录**（run 记录写入还是非原子的），
于是存在两个窗口：

  1. run 记录**还没落盘** ⇒ 锁的持有者对读侧不可见；
  2. run 记录**半写 / 损坏** ⇒ 解析失败 ⇒ run_id 也不在可见集合里。

两种窗口里锁都是活的，旧判据却把它们判成孤儿并归档 ⇒ 同 scope 的第二个 run 得以进入 ⇒
两条 run 在同一路径上并行（隔离失效）。而清扫器是被 ``diagnostics.compliance_report()``
以 ``--apply`` 自动调用的 —— 任何一次 compliance 都会踩。

本文件的用例按判据的三条支路各钉一个：

  * **A3 半写保护** —— run 记录存在但损坏 ⇒ 靠文件名主干（``<run_id>.yaml``）护住；
  * **A4 活锁保护** —— run 记录不存在但锁未过期 ⇒ 不归档；
  * **A4b TTL 过期 ≠ 持有者已死** —— 锁过期但心跳新鲜 ⇒ 不归档；
  * **A5 清扫能力** —— 锁过期且心跳陈旧 ⇒ 仍判孤儿并归档；不可归属（无 ``run_id``）的锁照旧归档。

``test_mutation_*`` 是变异对照：把生产源码里对应的判据抽掉，用例必须能看出差别 ——
否则这些用例只是「按构造就绿」。
"""

from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "gac" / "fix-orphan-locks.py"

# 用例里的时间基准取「现在」而不是某个固定时刻 —— `main()` 走的是真实时钟, 固定时刻一旦
# 落在将来, 「已过期」的样本就变不成过期, 用例会假红。
NOW = datetime.now(UTC).replace(microsecond=0)


def _load(path: Path = SCRIPT, name: str = "fix_orphan_locks_probe"):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MODULE = _load()


def _workspace(tmp_path: Path) -> tuple[Path, Path]:
    locks = tmp_path / ".omo/_delivery/agent-workflows/locks"
    runs = tmp_path / ".omo/_delivery/agent-workflows/runs"
    locks.mkdir(parents=True)
    runs.mkdir(parents=True)
    return locks, runs


def _write_lock(
    locks: Path,
    name: str,
    *,
    run_id: str | None = "run-a",
    expires_at: datetime | None = None,
    last_heartbeat: datetime | None = None,
) -> Path:
    payload: dict[str, Any] = {
        "actor": "agent-a",
        "scope": f"path:{name}",
        "created_at": (NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
    }
    if run_id is not None:
        payload["run_id"] = run_id
    payload["last_heartbeat"] = (last_heartbeat or (NOW - timedelta(minutes=1))).isoformat().replace("+00:00", "Z")
    payload["expires_at"] = (expires_at or (NOW + timedelta(hours=1))).isoformat().replace("+00:00", "Z")
    path = locks / f"{name}.lock.yaml"
    # 带引号 —— 与 yaml.safe_dump 写出的真实锁文件同形 (不加引号时 YAML 会把 ISO
    # 时间戳解析成 datetime 对象, 那是另一种形态, 由生产代码的另一条分支接)。
    path.write_text(
        "\n".join(f"{key}: '{value}'" for key, value in payload.items()) + "\n",
        encoding="utf-8",
    )
    return path


def _write_run(runs: Path, run_id: str, *, corrupt: bool = False, status: str = "active") -> Path:
    path = runs / f"{run_id}.yaml"
    if corrupt:
        path.write_text("run_id: [unclosed\n  bad: : :\n", encoding="utf-8")
    else:
        path.write_text(f"run_id: {run_id}\nstatus: {status}\n", encoding="utf-8")
    return path


def _orphans(workspace: Path) -> list[dict[str, Any]]:
    return MODULE.scan_orphan_locks(workspace, now=NOW)


def test_half_written_run_record_protects_its_lock(tmp_path: Path) -> None:
    """A3: run 记录存在但内容损坏 ⇒ 靠文件名主干护住这把锁。

    样本刻意用「已过期 + 心跳陈旧」的锁 —— 此时唯一能护住它的就是文件名主干这条回退。
    """
    locks, runs = _workspace(tmp_path)
    _write_lock(
        locks,
        "half_written",
        run_id="half_written",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(hours=5),
    )
    _write_run(runs, "half_written", corrupt=True)

    assert _orphans(tmp_path) == []


def test_live_lock_without_run_record_is_not_orphan(tmp_path: Path) -> None:
    """A4: run 记录不存在，但锁未过期 ⇒ 不归档（start 的写序窗口）。"""
    locks, _runs = _workspace(tmp_path)
    _write_lock(locks, "live_lock", expires_at=NOW + timedelta(hours=2))

    assert _orphans(tmp_path) == []


def test_expired_lock_with_fresh_heartbeat_is_not_orphan(tmp_path: Path) -> None:
    """A4b: TTL 过期 ≠ 持有者已死 —— 心跳新鲜的长跑 run 的锁不能被撤。"""
    locks, _runs = _workspace(tmp_path)
    _write_lock(
        locks,
        "long_runner",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(minutes=1),
    )

    assert _orphans(tmp_path) == []


def test_expired_lock_with_stale_heartbeat_is_orphan(tmp_path: Path) -> None:
    """A5: 锁已过期且心跳陈旧 ⇒ 仍是孤儿（清扫能力不得失效）。"""
    locks, _runs = _workspace(tmp_path)
    _write_lock(
        locks,
        "dead_lock",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(hours=5),
    )

    orphans = _orphans(tmp_path)
    assert [item["path"].endswith("dead_lock.lock.yaml") for item in orphans] == [True]
    assert orphans[0]["reason"] == "run_record_absent"


def test_unattributable_lock_is_orphan(tmp_path: Path) -> None:
    """A5: 没有 run_id 的锁不可归属 ⇒ 照旧归档（活的持有者必带 run_id）。"""
    locks, _runs = _workspace(tmp_path)
    _write_lock(locks, "garbage", run_id=None, expires_at=NOW + timedelta(hours=2))

    orphans = _orphans(tmp_path)
    assert [item["path"].endswith("garbage.lock.yaml") for item in orphans] == [True]
    assert orphans[0]["reason"] == "unattributable"


def test_visible_run_keeps_its_lock(tmp_path: Path) -> None:
    """既有行为：run 记录可见 ⇒ 锁不是孤儿（哪怕锁已过期）。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(locks, "owned", expires_at=NOW - timedelta(hours=5))
    _write_run(runs, "owned")

    assert _orphans(tmp_path) == []


def test_apply_archives_orphans_and_dry_run_json_is_additive(tmp_path: Path, monkeypatch, capsys) -> None:
    """A6: --apply 把孤儿移入 locks/.archive/；--dry-run 的 JSON 结构只增量不破坏。"""
    locks, _runs = _workspace(tmp_path)
    orphan_lock = _write_lock(
        locks,
        "dead_lock",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(hours=5),
    )
    _write_lock(locks, "live_lock", expires_at=NOW + timedelta(hours=2))
    monkeypatch.setattr(MODULE, "WORKSPACE", tmp_path)

    assert MODULE.main(["--dry-run"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert set(dry) >= {"orphan_count", "orphans", "applied"}
    assert dry["orphan_count"] == 1
    assert dry["applied"] == []
    assert orphan_lock.exists()

    assert MODULE.main(["--apply"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert len(applied["applied"]) == 1
    assert not orphan_lock.exists()
    archived = tmp_path / ".omo/_delivery/agent-workflows/locks/.archive/dead_lock.lock.yaml"
    assert archived.exists()


def _mutated_module(tmp_path: Path, old: str, new: str, name: str):
    source = SCRIPT.read_text(encoding="utf-8")
    assert old in source, "变异锚点不存在 —— 生产源码已变，变异对照要跟着改"
    mutated_path = tmp_path / f"{name}.py"
    mutated_path.write_text(source.replace(old, new), encoding="utf-8")
    return _load(mutated_path, name)


def test_mutation_removing_liveness_guard_is_detected(tmp_path: Path) -> None:
    """A7 变异对照: 抽掉活性判据 ⇒ 活锁被判成孤儿（用例有牙）。"""
    mutant = _mutated_module(
        tmp_path,
        """            if not _lock_is_provably_dead(
                lock,
                now=moment,
                heartbeat_stale_seconds=heartbeat_stale_seconds,
            ):
                continue
""",
        """            if False:
                continue
""",
        "sweeper_without_liveness_guard",
    )
    locks, _runs = _workspace(tmp_path)
    _write_lock(locks, "live_lock", expires_at=NOW + timedelta(hours=2))

    assert _orphans(tmp_path) == []  # 生产实现: 活锁不是孤儿
    assert mutant.scan_orphan_locks(tmp_path, now=NOW) != []  # 变异体: 活锁变孤儿


def test_mutation_removing_filename_stem_fallback_is_detected(tmp_path: Path) -> None:
    """A7 变异对照: 抽掉文件名主干回退 ⇒ 半写 run 记录的锁被判成孤儿（用例有牙）。"""
    mutant = _mutated_module(
        tmp_path,
        "        if lock_run_id and (lock_run_id in parsed_run_ids or lock_run_id in run_file_stems):\n",
        "        if lock_run_id and lock_run_id in parsed_run_ids:\n",
        "sweeper_without_stem_fallback",
    )
    locks, runs = _workspace(tmp_path)
    _write_lock(
        locks,
        "half_written",
        run_id="half_written",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(hours=5),
    )
    _write_run(runs, "half_written", corrupt=True)

    assert _orphans(tmp_path) == []  # 生产实现: 半写 run 记录护住自己的锁
    assert mutant.scan_orphan_locks(tmp_path, now=NOW) != []  # 变异体: 锁变孤儿


# ── 误归档检测与显式恢复 (BET-Y2Q4-T10-388) ────────────────────────────────
#
# 归档 = 撤走别人的锁 = 接管 scope。清扫器一旦把活锁归档, 隔离就失效了。
# 本段钉住三件事: ① 归档面里「持有者 run 仍 active」的锁要能被**读出来**;
# ② 显式开关能把它放回活锁面; ③ 恢复不得覆盖已被他人占用的 scope 路径。


def _archive_dir(locks: Path) -> Path:
    archive = locks / ".archive"
    archive.mkdir(parents=True, exist_ok=True)
    return archive


def test_misarchived_lock_with_active_holder_is_detected(tmp_path: Path) -> None:
    """A6①: 归档面里「持有者 run 仍 active」的锁 ⇒ 只读报告列出来。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(_archive_dir(locks), "held", run_id="held-run", expires_at=NOW + timedelta(hours=2))
    _write_run(runs, "held-run")

    misarchived = MODULE.scan_misarchived_locks(tmp_path, now=NOW)
    assert len(misarchived) == 1
    assert misarchived[0]["run_id"] == "held-run"
    assert misarchived[0]["reason"] == "holder_run_active"
    assert misarchived[0]["restorable"] is True


def test_archived_lock_without_live_holder_is_not_misarchived(tmp_path: Path) -> None:
    """A6① 的反向: 持有者已结束 / 记录不存在 ⇒ 不是误归档 (证明不了就不认)。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(_archive_dir(locks), "closed_holder", run_id="closed-run", expires_at=NOW + timedelta(hours=2))
    _write_run(runs, "closed-run", status="closed")
    _write_lock(_archive_dir(locks), "no_holder", run_id="gone-run", expires_at=NOW + timedelta(hours=2))

    assert MODULE.scan_misarchived_locks(tmp_path, now=NOW) == []


def test_restore_returns_live_lock_to_the_active_face(tmp_path: Path) -> None:
    """A6②: 显式恢复把活锁放回活锁面。"""
    locks, runs = _workspace(tmp_path)
    archived = _write_lock(
        _archive_dir(locks), "held", run_id="held-run", expires_at=NOW + timedelta(hours=2)
    )
    _write_run(runs, "held-run")

    misarchived = MODULE.scan_misarchived_locks(tmp_path, now=NOW)
    restored, skipped = MODULE.restore_misarchived_locks(tmp_path, misarchived)

    assert restored == [str(locks / "held.lock.yaml")]
    assert skipped == []
    assert not archived.exists()
    assert (locks / "held.lock.yaml").exists()


def test_restore_never_overwrites_an_occupied_scope_path(tmp_path: Path) -> None:
    """A6③: 目标路径已被他人占用 ⇒ 跳过并如实报告, 不制造第二次误伤。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(_archive_dir(locks), "held", run_id="held-run", expires_at=NOW + timedelta(hours=2))
    _write_run(runs, "held-run")
    occupied = _write_lock(locks, "held", run_id="other-run", expires_at=NOW + timedelta(hours=2))
    occupied_before = occupied.read_bytes()

    misarchived = MODULE.scan_misarchived_locks(tmp_path, now=NOW)
    restored, skipped = MODULE.restore_misarchived_locks(tmp_path, misarchived)

    assert restored == []
    assert [item["reason"] for item in skipped] == ["scope_path_occupied"]
    assert occupied.read_bytes() == occupied_before


def test_restore_skips_expired_lock(tmp_path: Path) -> None:
    """A6② 的护栏: TTL 已过的锁放回去也挡不住任何人 ⇒ 不恢复。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(
        _archive_dir(locks),
        "held",
        run_id="held-run",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(minutes=1),
    )
    _write_run(runs, "held-run")

    misarchived = MODULE.scan_misarchived_locks(tmp_path, now=NOW)
    assert misarchived[0]["restorable"] is False

    restored, skipped = MODULE.restore_misarchived_locks(tmp_path, misarchived)
    assert restored == []
    assert [item["reason"] for item in skipped] == ["lock_expired"]
    assert (locks / ".archive" / "held.lock.yaml").exists()


def test_main_reports_misarchived_without_moving_anything(tmp_path: Path, monkeypatch, capsys) -> None:
    """A6① + A7: JSON 只增量; 只读报告不搬任何文件。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(_archive_dir(locks), "held", run_id="held-run", expires_at=NOW + timedelta(hours=2))
    _write_run(runs, "held-run")
    monkeypatch.setattr(MODULE, "WORKSPACE", tmp_path)

    assert MODULE.main(["--dry-run"]) == 0
    report = json.loads(capsys.readouterr().out)

    assert set(report) >= {
        "orphan_count",
        "orphans",
        "applied",
        "misarchived_count",
        "misarchived",
        "restored",
        "restore_skipped",
    }
    assert report["misarchived_count"] == 1
    assert report["restored"] == []
    assert (locks / ".archive" / "held.lock.yaml").exists()


def test_main_restore_requires_apply(tmp_path: Path, monkeypatch, capsys) -> None:
    """A6②: 恢复是显式动作 —— 没有 --apply 就只报候选, 不搬文件。"""
    locks, runs = _workspace(tmp_path)
    _write_lock(_archive_dir(locks), "held", run_id="held-run", expires_at=NOW + timedelta(hours=2))
    _write_run(runs, "held-run")
    monkeypatch.setattr(MODULE, "WORKSPACE", tmp_path)

    assert MODULE.main(["--restore-misarchived"]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["restore_candidates"] == [str(locks / ".archive" / "held.lock.yaml")]
    assert (locks / ".archive" / "held.lock.yaml").exists()

    assert MODULE.main(["--restore-misarchived", "--apply"]) == 0
    applied = json.loads(capsys.readouterr().out)
    assert applied["restored"] == [str(locks / "held.lock.yaml")]
    assert (locks / "held.lock.yaml").exists()


def test_mutation_removing_restore_guards_is_detected(tmp_path: Path) -> None:
    """A8 变异对照: 抽掉两道护栏 ⇒ 用例必须看出差别。

    变异体: ① 不看 TTL 是否仍有效 (过期锁也放回去); ② 不看目标路径是否已被占用
    (直接覆盖别人的锁) —— 两处都是「恢复动作制造第二次误伤」的形状。
    """
    mutant = _mutated_module(
        tmp_path,
        """        if not item.get("restorable"):
            skipped.append({"path": str(source), "reason": "lock_expired"})
            continue
        target = locks_dir / source.name
        if target.exists():
            skipped.append({"path": str(source), "reason": "scope_path_occupied"})
            continue
""",
        """        target = locks_dir / source.name
""",
        "restorer_without_guards",
    )
    locks, runs = _workspace(tmp_path)
    _write_lock(
        _archive_dir(locks),
        "held",
        run_id="held-run",
        expires_at=NOW - timedelta(hours=1),
        last_heartbeat=NOW - timedelta(minutes=1),
    )
    _write_run(runs, "held-run")
    occupied = _write_lock(locks, "held", run_id="other-run", expires_at=NOW + timedelta(hours=2))

    misarchived = MODULE.scan_misarchived_locks(tmp_path, now=NOW)
    restored, skipped = MODULE.restore_misarchived_locks(tmp_path, misarchived)
    assert restored == []  # 生产实现: 过期 + 路径被占 ⇒ 不恢复
    assert [item["reason"] for item in skipped] == ["lock_expired"]

    mutant_restored, _mutant_skipped = mutant.restore_misarchived_locks(tmp_path, misarchived)
    assert mutant_restored != []  # 变异体: 照样恢复 ⇒ 覆盖了别人的锁
    assert occupied.exists()


if __name__ == "__main__":  # pragma: no cover
    pytest.main([__file__])