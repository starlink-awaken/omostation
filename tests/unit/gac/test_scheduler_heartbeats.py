"""check-scheduler-heartbeats 的判据合同测试 (hermetic: reader 全注入, 不真 SSH).

背景: 本工具源自 2026-12-06 mini 批活性误判案 (日志 mtime/tick/ps 三个代理证据
全部失灵, 心跳桩一锤定音)。测试锁住三分态语义:
  fresh / stale (>3× 间隔) / missing (桩在但从未跑) / undetermined (读不到 ≠ 没跑)。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timedelta
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "check_scheduler_heartbeats", WORKSPACE / "bin" / "gac" / "check-scheduler-heartbeats.py"
)
assert _spec and _spec.loader
hb = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = hb
_spec.loader.exec_module(hb)

_NOW = datetime(2026, 12, 6, 19, 30, 0)


def _reader_by_name(mapping: dict[str, str | None]):
    """按心跳名注入返回值: None=文件缺失, str=尾行内容, 未列出的=空串(读不到)."""
    def local(path: str) -> str | None:
        name = Path(path).stem
        return mapping.get(name, "")
    def remote(host: str, path: str) -> str | None:
        return mapping.get(Path(path).stem, "")
    return local, remote


def test_fresh_when_within_factor() -> None:
    """间隔内 (甚至几倍内) 的心跳必须判 fresh — 不误报偶发慢轮."""
    local, remote = _reader_by_name({
        "cron-fast": "2026-12-06 19:29:00",        # 1min 前, 间隔 10min (*/10)
        "cron-hourly": "2026-12-06 18:35:00",      # 55min 前, 间隔 60min
        "mini-cron-5m": "2026-12-06 19:27:00",     # 3min 前, 间隔 5min
        "mini-cron-hourly": "2026-12-06 18:17:00", # 73min 前, 60×3=180 内
    })
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    assert r["fresh"] == 4 and not r["stale_count"], r


def test_stale_beyond_factor() -> None:
    """超过 3× 间隔无心跳必须判 stale — 这是「批死了」的判据本体."""
    local, remote = _reader_by_name({
        "cron-fast": "2026-12-06 18:45:00",        # 45min 前 > 10×3=30
        "mini-cron-5m": "2026-12-06 19:05:00",     # 25min 前 > 5×3
    })
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    stale_names = {i["name"] for i in r["items"] if i["state"] == "stale"}
    assert stale_names == {"cron-fast", "mini-cron-5m"}, r


def test_missing_file_is_not_stale() -> None:
    """桩在但文件从未出现 = missing, 与 stale 分态 — 一次批量覆写事故不能长得跟「慢」一样."""
    local, remote = _reader_by_name({"cron-fast": None})
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    fast = next(i for i in r["items"] if i["name"] == "cron-fast")
    assert fast["state"] == "missing"
    assert r["missing_count"] == 1


def test_ssh_unreachable_is_undetermined_not_stale() -> None:
    """SSH 连不上 = undetermined, 绝不臆断远端批死 — 读不到 ≠ 没跑."""
    local, remote = _reader_by_name({})            # 全部返回 "" (读不到)
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    assert r["stale_count"] == 0
    assert r["undetermined_count"] == 4, r


def test_garbage_tail_is_undetermined() -> None:
    """尾行解析失败 (非 '%F %T') = undetermined, 不是 fresh — 沉默的绿是本工具要终结的."""
    local, remote = _reader_by_name({"cron-fast": "not-a-timestamp"})
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    fast = next(i for i in r["items"] if i["name"] == "cron-fast")
    assert fast["state"] == "undetermined"


def test_criterion_keys_always_present() -> None:
    """判据自证: 状态键必须存在且可数 — 某天循环被删空, 键还在但恒 0 才是静默失效."""
    local, remote = _reader_by_name({})
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    for key in ("fresh", "stale_count", "missing_count", "undetermined_count", "items"):
        assert key in r, f"键缺失: {key}"
    assert len(r["items"]) == r["total"] == len(hb.HEARTBEATS)
    # 映射表健康: 两机各有桩, 且 interval 为正
    for h in hb.HEARTBEATS:
        assert h.interval_min > 0, h


def test_boundary_exactly_3x_is_stale() -> None:
    """边界语义: age == 3× 间隔判 fresh (<=), 刚过一分才 stale — 边界写进测试不靠猜."""
    local, remote = _reader_by_name({
        "cron-fast": (_NOW - timedelta(minutes=6)).strftime("%Y-%m-%d %H:%M:%S"),      # == 3×2
        "cron-hourly": (_NOW - timedelta(minutes=181)).strftime("%Y-%m-%d %H:%M:%S"),  # > 3×60
    })
    r = hb.evaluate(now=_NOW, reader_local=local, reader_remote=remote)
    states = {i["name"]: i["state"] for i in r["items"]}
    assert states["cron-fast"] == "fresh"
    assert states["cron-hourly"] == "stale"


# --- 退出码语义: stale 阻塞, missing 只报告 (2026-12-12 接线时定) ---

def _fake_report(*, fresh=0, stale=0, missing=0, undet=0):
    total = fresh + stale + missing + undet
    return {
        "check": "check-scheduler-heartbeats.py", "now": _NOW.isoformat(),
        "stale_factor": hb.STALE_FACTOR, "total": total, "fresh": fresh,
        "stale_count": stale, "missing_count": missing, "undetermined_count": undet,
        "items": [],
    }


def test_strict_blocks_on_stale(monkeypatch, capsys):
    """stale = 桩部署过而批死了 ⇒ --strict 必须 exit 1。"""
    monkeypatch.setattr(hb, "evaluate", lambda: _fake_report(stale=1, fresh=3))
    assert hb.main(["--strict"]) == 1


def test_strict_passes_when_only_missing(monkeypatch, capsys):
    """missing 不阻塞: CI / 新检出天然 missing, 让它阻塞本判据就永远接不进共享门禁。"""
    monkeypatch.setattr(hb, "evaluate", lambda: _fake_report(missing=4))
    assert hb.main(["--strict"]) == 0


def test_non_strict_reports_without_failing(monkeypatch, capsys):
    """非 strict 只报告不判失败 (advisory 用法)。"""
    monkeypatch.setattr(hb, "evaluate", lambda: _fake_report(stale=2, fresh=2))
    assert hb.main([]) == 0
    assert "stale=2" in capsys.readouterr().out
