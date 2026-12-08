"""`_missing_entrypoint` 的入口路径覆盖面 (2026-12-08).

`_missing_entrypoint` 判定「check 连跑都没跑起来」—— 判据是 check 命令的
**入口路径**在不在这棵树里。但它的准入判据曾是**白名单前缀**：

    token.startswith(("bin/", "projects/", "tests/", "runtime/", "protocols/", "docs/", ".omo/"))

于是 `lib/` 顶段的入口**永远不会被检查**。实测 `.omo/_truth/registry/agent-workflows/**`
里就有两条真实入口落在盲区 —— `lib/documents_consumer_audit.py` 与
`lib/bridge_shell_verify.py`（`documents-consumer-audit-weekly` 工作流的
preflight / required 阶段）。它们此刻存在，所以盲区不显形；一旦哪天被移走，
门禁不会说「入口不在」，只会看到 check 红而查不出结构原因。

本文件钉住：`lib/` 顶段的缺失入口必须被点名，且非路径 token 不得被误点名。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "gac-local-gate.py"


@pytest.fixture(scope="module")
def gl():
    spec = importlib.util.spec_from_file_location("gac_local_gate_entrypoint_coverage", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _item(ok: bool = False) -> dict:
    return {"ok": ok}


# 已知且已注解的缺席入口（#5978 收编）：脚本已归档到 bin/_archive/，
# 工作流条目保留为历史登记。格式 "文件: token"。
ANNOTATED_ABSENT = {
    ".omo/_truth/registry/agent-workflows.yaml: bin/gac/state-stale-consume.py",
    ".omo/_truth/registry/agent-workflows/_root.yaml: bin/gac/state-stale-consume.py",
}


# ── 正面：盲区顶段的缺失入口必须被点名 ───────────────────────────────────


def test_missing_lib_entry_is_reported(gl) -> None:
    """回归本体：`lib/` 顶段的缺失入口。旧白名单下这里静默返回 None。"""
    got = gl._missing_entrypoint(
        "documents-consumer-audit", ["python3", "lib/definitely-absent.py"], _item()
    )
    assert got == "lib/definitely-absent.py"


def test_missing_bin_entry_still_reported(gl) -> None:
    """既有覆盖面不回退：`bin/` 顶段的缺失入口照旧点名。"""
    got = gl._missing_entrypoint("x", ["bin/definitely-absent-script.py"], _item())
    assert got == "bin/definitely-absent-script.py"


# ── 反面：这些 token 不是路径，不得被点名 ─────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        ["python3", "-c", "print(1)"],
        ["uv", "run", "--with", "pyyaml", "python", "lib/documents_consumer_audit.py"],
        ["make", "gac-local-gate"],
        ["git", "status", "--short"],
        # 入口存在的 check 不属这一类（ok=False 但入口在）
        ["bin/mof/mof-drift"],
        ["lib/bridge_shell_verify.py"],
    ],
)
def test_non_path_or_present_entries_are_not_reported(gl, command) -> None:
    assert gl._missing_entrypoint("x", command, _item()) is None


def test_ok_item_short_circuits(gl) -> None:
    """跑成功了的 check 不做入口诊断。"""
    assert gl._missing_entrypoint("x", ["bin/definitely-absent.py"], _item(ok=True)) is None


def test_real_agent_workflow_entries_are_all_present(gl) -> None:
    """全量：`agent-workflows/**` 与 `agent-workflows.yaml` 里所有 `bin|lib` 顶段命令入口都存在。

    这条同时钉住 #340（bin/ rationalization）漏改的那批 —— `bin/mof-drift` /
    `bin/mof-version` 已订正为 `bin/mof/...`，装回旧写法即红。

    唯一豁免是 #5978 已收编的归档件（见 `ANNOTATED_ABSENT`）；豁免项若哪天被修好，
    本用例会因「豁免项其实已存在」而红，提醒把豁免删掉 —— 不让豁免清单无声增长。
    """
    import subprocess

    import yaml

    files = [".omo/_truth/registry/agent-workflows.yaml"] + subprocess.run(
        ["git", "ls-files", ".omo/_truth/registry/agent-workflows"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    missing: list[str] = []
    for f in files:
        if not f.endswith((".yaml", ".yml")):
            continue
        try:
            doc = yaml.safe_load(open(f, encoding="utf-8"))
        except Exception:
            continue

        def walk(node) -> None:
            if isinstance(node, dict):
                cmd = node.get("command")
                if isinstance(cmd, list):
                    for tok in cmd:
                        tok = str(tok)
                        if tok.startswith(("bin/", "lib/")) and not (ROOT / tok).exists():
                            missing.append(f"{f}: {tok}")
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(doc)

    unannotated = [m for m in missing if m not in ANNOTATED_ABSENT]
    assert unannotated == [], f"入口不存在的命令: {unannotated}"
    # 豁免项必须**确实还缺席**：被修好了却没删豁免 = 清单陈旧
    for entry in ANNOTATED_ABSENT:
        f, tok = entry.rsplit(": ", 1)
        assert not (ROOT / tok).exists(), f"豁免项已存在，请从 ANNOTATED_ABSENT 删除: {entry}"
