"""`--check/--write` 的 canonical 自报家门防呆 — T390 复盘行动项。

被测对象: bin/mof/gen-service-configs.py main() 的非规范检出警告
(T265 判据①复发防线, 2026-12-03 T390 假绿事故后加)。

契约:
- 本检出 ≠ canonical_root() 时, --check/--write 先向 stderr 打一行
  「比对的是 <canonical 注册表>, 不是本目录」(警告不改变行为, 只自报家门);
- --json 模式 stdout 仍是纯 JSON (警告只走 stderr);
- 规范检出自身运行不警告。

全部用例 hermetic: OMOSTATION_ROOT 指向 tmp 诱饵根 (带 MARKER),
不读真机 ~/Library/LaunchAgents 以外的任何用户状态。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[2]
TOOL = REPO_ROOT / "bin" / "mof" / "gen-service-configs.py"
MARKER = Path("docs") / "project-registry.yaml"

sys.path.insert(0, str(REPO_ROOT / "bin" / "lib"))
from repo_root import canonical_root  # noqa: E402


def _make_decoy_canonical(tmp_path: Path) -> Path:
    """tmp 诱饵规范检出: MARKER + 最小注册表, 让 canonical_root() 认它且 --check 走得完。"""
    decoy = tmp_path / "decoy-canonical"
    (decoy / MARKER).parent.mkdir(parents=True, exist_ok=True)
    (decoy / MARKER).write_text("projects: []\n", encoding="utf-8")
    registry = decoy / ".omo" / "_truth" / "registry" / "services.yaml"
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text("---\nschema: decoy/v1\n---\nservices: []\n", encoding="utf-8")
    return decoy


def _run_tool(env_extra: dict[str, str], *flags: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **env_extra}
    return subprocess.run(
        [sys.executable, str(TOOL), *flags],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        cwd=str(REPO_ROOT),
    )


def test_check_outside_canonical_warns_on_stderr(tmp_path):
    """诱饵 canonical ≠ 本检出 ⇒ --check stderr 出自报家门警告。"""
    decoy = _make_decoy_canonical(tmp_path)
    result = _run_tool({"OMOSTATION_ROOT": str(decoy)}, "--check", "--json")
    assert "非规范检出" in result.stderr
    assert str(decoy) in result.stderr


def test_json_stdout_protocol_untouched(tmp_path):
    """--json 的 stdout 仍是纯 JSON: 警告只在 stderr, stdout 可直接 json.loads。"""
    decoy = _make_decoy_canonical(tmp_path)
    result = _run_tool({"OMOSTATION_ROOT": str(decoy)}, "--check", "--json")
    # 契约是「stdout 仍是纯 JSON」, 不是「payload 必含某个键」——
    # 本机 plist 目录缺席时工具自报 measured:false, 报告里没有 drift_count。
    payload = json.loads(result.stdout)
    assert isinstance(payload, dict) and "ok" in payload


def test_canonical_self_no_warning():
    """规范检出自身运行 (无 OMOSTATION_ROOT 诱饵) 不出警告。

    只在**本检出就是 canonical_root()** 时成立。worktree 里 canonical 是
    `~/Workspace`, 工具出于设计会警告 (见 `repo_root.canonical_root` 的报错
    文案: 不许 `__file__` 反推, 那会把 worktree 路径写死进机器配置) —— 那时
    本用例的前提不成立, 跳过而不是谎报通过。本仓要求 worktree 开发, 这条
    区分是必需的。
    """
    try:
        canonical = canonical_root().resolve()
    except RuntimeError as exc:
        # runner 上既无 ~/Workspace 也无 OMOSTATION_ROOT ⇒ 定位不到规范检出,
        # 本用例前提不成立, 跳过而不是让异常冒泡成红。
        pytest.skip(f"本机定位不到规范检出 ({exc}) —— 本用例前提不成立")
    if REPO_ROOT.resolve() != canonical:
        pytest.skip(f"本检出 {REPO_ROOT} 不是 canonical_root() ({canonical}) —— 工具按设计会警告")
    env = {k: v for k, v in os.environ.items() if k != "OMOSTATION_ROOT"}
    result = subprocess.run(
        [sys.executable, str(TOOL), "--check", "--json"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
        cwd=str(REPO_ROOT),
    )
    assert "非规范检出" not in result.stderr


def test_reality_check_not_warned_even_outside_canonical(tmp_path):
    """--reality-check 走 local_root, 本就是「测本检出」, 不出 canonical 警告。"""
    decoy = _make_decoy_canonical(tmp_path)
    result = _run_tool({"OMOSTATION_ROOT": str(decoy)}, "--reality-check")
    assert "非规范检出" not in result.stderr
