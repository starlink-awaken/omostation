#!/usr/bin/env python3
"""调度批心跳新鲜度检查 — 把「mtime 冻结 ≠ 没跑」的教训变成日常判据.

背景 (2026-12-06, PITFALLS 两条沉淀之一):
  调度批改为 WARN-only 后, run_step 只在 rc≠0 时输出 —— 全绿 = 零字节 append =
  日志 mtime 冻结 ≠ 没跑。本会话曾用三个代理证据 (日志 mtime / tick / ps 抓拍)
  判 mini 批活性, 全部误判; 最终靠心跳桩 (脚本头无条件 `date >> xx.heartbeat`)
  一锤定音 (mini-cron-5m 于 18:35:00 整点落地实锤)。

  本工具把那次手动 SSH 验证变成日常自动判据: 读两机心跳文件的时间戳,
  距今超过 排程间隔 × STALE_FACTOR 视为 stale (连续多轮无心跳才是死,
  偶发一次失败不报)。

判据三分态 (与既有哲学一致: 读不到 ≠ 没跑, 但也绝不静默):
  fresh        — 心跳新鲜
  stale        — 文件在, 心跳超过 3× 间隔没跳 (批死了或卡死)
  missing      — 文件不在: 桩部署后**从未跑过** (与 stale 不同态, 单列)
  undetermined — 读不到 (SSH 失败/解析失败), 不计入 stale, 但显式报出

心跳映射表是刻意的硬编码 (4 个桩, YAGNI): 加桩时同步维护本表;
等桩数增长到值得抽象时再从 registry 推导。

用法:
    python3 bin/gac/check-scheduler-heartbeats.py [--json] [--strict]
退出码: 0 = 无 stale; 1 = --strict 且存在 stale。
    `missing` **不阻塞**: 「这台机器没部署该桩」是合法态 —— CI 与任何新检出天然
    missing, 把它算失败会让本判据永远接不进共享门禁 (gac-gate 在 CI 与主机同一条
    命令)。`stale` 才是「桩部署过而批死了」, 阻塞。
"""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# 心跳桩映射: (主机别名, 心跳文件, 排程间隔分钟, 批名)。
# None 主机 = 本机直读; 字符串主机 = SSH 别名。
@dataclass(frozen=True)
class Heartbeat:
    host: str | None          # None=local, else ssh alias
    path: str
    interval_min: int
    name: str

HEARTBEATS = [
    Heartbeat(None, "~/.local/state/schedulers/cron-fast.heartbeat", 10, "cron-fast"),
    Heartbeat(None, "~/.local/state/schedulers/cron-hourly.heartbeat", 60, "cron-hourly"),
    Heartbeat("mini-home-01", "~/.local/state/schedulers/mini-cron-5m.heartbeat", 5, "mini-cron-5m"),
    Heartbeat("mini-home-01", "~/.local/state/schedulers/mini-cron-hourly.heartbeat", 60, "mini-cron-hourly"),
]

STALE_FACTOR = 3          # 连续 3 轮排程无心跳才判 stale
SSH_TIMEOUT_S = 15


def _read_local(path: str) -> str | None:
    """本机心跳尾行 (内容是批自己时钟写的 '%F %T'); 文件不在返回 None."""
    p = Path(path).expanduser()
    if not p.is_file():
        return None
    try:
        lines = [ln for ln in p.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()]
        return lines[-1] if lines else ""
    except OSError:
        return ""       # 读得到路径但读不动 → undetermined


def _read_remote(host: str, path: str) -> str | None:
    """SSH 读远端心跳尾行; 连不上返回 "" (undetermined), 文件不存在返回 None."""
    cmd = ["ssh", "-o", f"ConnectTimeout={SSH_TIMEOUT_S}", "-o", "BatchMode=yes",
           host, f"tail -1 {path} 2>/dev/null; test -f {path} || echo __NOFILE__"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=SSH_TIMEOUT_S + 5)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    if r.returncode != 0:
        return ""
    out = r.stdout.strip()
    if out.endswith("__NOFILE__"):
        return None
    return out.removesuffix("__NOFILE__").strip()


def _parse(ts_line: str | None, *, missing: bool) -> tuple[datetime | None, str]:
    """尾行 → (心跳时刻, 状态); 解析不出 → undetermined."""
    if missing:
        return None, "missing"
    if ts_line is None:
        return None, "undetermined"
    tail = ts_line.strip()
    if not tail:
        return None, "undetermined"
    try:
        return datetime.strptime(tail, "%Y-%m-%d %H:%M:%S"), "ok"
    except ValueError:
        return None, "undetermined"


def evaluate(now: datetime | None = None,
             reader_local=_read_local, reader_remote=_read_remote) -> dict:
    now = now or datetime.now()
    items = []
    for hb in HEARTBEATS:
        raw = reader_local(hb.path) if hb.host is None else reader_remote(hb.host, hb.path)
        missing = raw is None
        ts, parse_state = _parse(raw, missing=missing)
        if parse_state == "missing":
            state = "missing"
            age_min = None
        elif ts is None:
            state = "undetermined"
            age_min = None
        else:
            age_min = (now - ts).total_seconds() / 60
            state = "fresh" if age_min <= hb.interval_min * STALE_FACTOR else "stale"
        items.append({
            "name": hb.name, "host": hb.host or "local",
            "interval_min": hb.interval_min, "age_min":
                round(age_min, 1) if age_min is not None else None,
            "last": ts.isoformat() if ts else None, "state": state,
        })
    stale = [i for i in items if i["state"] == "stale"]
    missing_ = [i for i in items if i["state"] == "missing"]
    undet = [i for i in items if i["state"] == "undetermined"]
    return {
        "check": Path(__file__).name,
        "now": now.isoformat(),
        "stale_factor": STALE_FACTOR,
        "total": len(items),
        "fresh": len(items) - len(stale) - len(missing_) - len(undet),
        "stale_count": len(stale), "missing_count": len(missing_),
        "undetermined_count": len(undet),
        "items": items,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="存在 stale → exit 1 (missing 只报告: 该机器未部署此桩是合法态)",
    )
    args = ap.parse_args(argv)

    r = evaluate()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(f"[scheduler-heartbeats] fresh={r['fresh']}/{r['total']} "
              f"stale={r['stale_count']} missing={r['missing_count']} "
              f"undetermined={r['undetermined_count']} (判据: >{STALE_FACTOR}× 间隔无心跳 = stale)")
        for i in r["items"]:
            mark = {"fresh": "✓", "stale": "❌", "missing": "∅", "undetermined": "?"}[i["state"]]
            age = f"age={i['age_min']}min" if i["age_min"] is not None else "age=?"
            print(f"  {mark} {i['name']:<18} {i['host']:<12} {age:<14} last={i['last']} [{i['state']}]")
        if r["undetermined_count"]:
            print("  含义: undetermined = 读不到 (SSH 断/解析失败), 不臆断批死, 但需人工看一眼")
    # stale = 桩部署过而批死了 ⇒ 阻塞; missing = 这台机器没部署该桩 ⇒ 只报告。
    return 1 if (args.strict and r["stale_count"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
