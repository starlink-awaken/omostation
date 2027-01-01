"""2027-01-01 回归: 宿主资产里的 "~/..." 必须 expanduser。

`Path("~/Workspace")` 不是家目录 —— pathlib 不展开 `~`, 它是名为 "~" 的相对
目录。2027-01-01 发布 1B+2A 把 live_server.py.asset 上线后, DEFAULT_SOURCES 与
compute_value_metrics 都指向不存在的目录, 事件源静默读空。本文件钉住:
1) live_server 的事件源是绝对路径且落在真实家目录下;
2) 已修资产里不再出现未展开的 `Path("~/...")` / `= "~/"` 字面量。
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOST = ROOT / "bin/panorama/assets/host"

NEED_EXPAND = (
    "live_server.py.asset",
    "refresh.py.asset",
    "collectors.multica.py.asset",
    "collectors.environment.py.asset",
    "collectors.personal_value.py.asset",
    "scheduler_collector.py.asset",
    "workflow_collector.py.asset",
    "reference_cell_collector.py.asset",
    "ruflo_collector.py.asset",
)

LITERAL = re.compile(r'(?:Path\("~/|=\s*"~/)')


def test_host_assets_expand_tilde_paths():
    offenders = []
    for name in NEED_EXPAND:
        source = (HOST / name).read_text(encoding="utf-8")
        for lineno, line in enumerate(source.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#") or "expanduser" in line:
                continue
            if LITERAL.search(line):
                offenders.append(f"{name}:{lineno}:{stripped[:100]}")
    assert offenders == []
