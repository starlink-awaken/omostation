#!/usr/bin/env python3
"""在册文档里的仓内路径引用（`docs/...` 与 `.omo/...`）必须可解析 (hermetic)。

与 `test_registry_relative_refs.py` 互补: 那条管 `../N` 形式的相对引用
(registry + scene-cards), 本条管**根相对**引用 —— 本轮修的三处都是根相对的
`docs/...`（上一条判据结构上看不见），两处是 `.omo/...`。

覆盖四面（都是「在册面」）：

- `.omo/tasks/active/**`、`.omo/tasks/blocked/**` —— 在册任务
- `.omo/_truth/goals/**` —— 在册目标（**排除 `history/`**: 历史相位记录）
- `docs/scene-cards/**` —— 在册场景卡

**豁免运行态面**（与债 `TRUTH-REGISTRY-DEAD-REFS-NO-GATE` 的口径一致）：
`.omo/state/`、`.omo/_delivery/`、`.omo/_control/`、`.omo/_log/`、`.omo/_derived/`、
`.omo/evidence/`、`.omo/debt/{items,dashboard,reviews,review-queue,action-packet,owner-routing}/`、
`.omo/_knowledge/workflow-mesh/`（后两者是 gitignored 的运行时产物面）。

**不含 `.omo/_truth/registry/**`**：那里两条「值里带死路径」的条目是按
`TRUTH-REGISTRY-DEAD-REFS-NO-GATE` 的「补注解」惯例保留的（`harness-policy.yaml`
的 `spec.template` 指向从未存在的 TEMPLATE.md；`root-test-debt.yaml` 的 `cause:`
把归档前的路径当**证据**写），把它们改成注释会丢字段/污染证据。

背景 (2026-12-11)：`.omo/_truth/goals/current.yaml`（**phase 29 / status: active**
的当前相位记录）的顶层 `source_plan_refs` 两条全失效 —— `.omo/plans/phase27-swarm-network.md`
全仓不存在（git 历史零提交），`.omo/_knowledge/management/5+3+1-full-audit-2026-06-06.md`
归位到 `management/workflows/` 后没跟；同批 `.omo/tasks/active/kos-q-growth-rolling.yaml`
（4 处）指着已归位到 `docs/business/` 的 KOS 文档。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCANNED_DIRS = (
    ROOT / ".omo" / "tasks" / "active",
    ROOT / ".omo" / "tasks" / "blocked",
    ROOT / ".omo" / "_truth" / "goals",
    ROOT / "docs" / "scene-cards",
)

# 字符类必须含 `+` 等: 写成 `[A-Za-z0-9_./-]` 时 `5+3+1-full-audit-…md` 这种
# 常见文件名**整条匹配不上**, 于是判据对它永久失明 (2026-12-11 变异对照实测:
# 把 `.omo/_knowledge/management/workflows/5+3+1-…md` 改回失效路径, 判据仍绿)。
_PATH_CHARS = r"[A-Za-z0-9_./+@#~,-]"
REF_RES = (
    re.compile(rf"(?<![\w/.+-])(docs/{_PATH_CHARS}+\.(?:md|yaml|yml|json))"),
    re.compile(
        rf"(?<![\w/.+-])(\.omo/{_PATH_CHARS}+\.(?:md|yaml|yml|json|jsonl|py|sh|txt))"
    ),
)

# 运行态/生成态面：这些路径在干净检出里按构造不存在，不是引用失效。
RUNTIME_PREFIXES = (
    ".omo/state/",
    ".omo/_delivery/",
    ".omo/_control/",
    ".omo/_log/",
    ".omo/_derived/",
    ".omo/evidence/",
    ".omo/debt/items/",
    ".omo/debt/dashboard/",
    ".omo/debt/reviews/",
    ".omo/debt/review-queue/",
    ".omo/debt/action-packet/",
    ".omo/debt/owner-routing/",
    ".omo/_knowledge/workflow-mesh/",
)


def _is_runtime(ref: str) -> bool:
    return any(ref.startswith(p) for p in RUNTIME_PREFIXES)


def _dead_refs(f: Path, base: Path = ROOT) -> list[str]:
    """引用按仓根解析（不是按引用文件所在目录）。"""
    out: list[str] = []
    for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("#"):
            continue
        for rx in REF_RES:
            for m in rx.finditer(line):
                ref = m.group(1)
                if _is_runtime(ref):
                    continue
                if not (base / ref).exists():
                    out.append(ref)
    return out


def _scan(root: Path) -> tuple[int, list[str]]:
    checked = 0
    problems: list[str] = []
    for f in sorted(root.rglob("*.yaml")):
        # goals/history 是历史相位记录: 引用后来搬走的文档属常态, 不在管辖内
        if "history" in f.parts:
            continue
        checked += 1
        dead = _dead_refs(f)
        if dead:
            problems.append(f"{f.relative_to(ROOT)} 里失效的引用: {sorted(set(dead))}")
    return checked, problems


def test_in_force_refs_resolve() -> None:
    total = 0
    for d in SCANNED_DIRS:
        assert d.is_dir(), d
        checked, problems = _scan(d)
        total += checked
        assert problems == [], "\n".join(problems)
    # 防判据空转: 四面合计要真扫到东西（实测 active 1 + blocked 2 + goals 1 + scene-cards 70）
    assert total > 50, f"四面合计只扫到 {total} 件, 判据等于没跑"


def test_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证: 造解析不到的 docs / .omo 引用 ⇒ 判据必须点名。"""
    f = tmp_path / "goal.yaml"
    f.write_text(
        "a: docs/no/such-doc.md\nb: .omo/plans/no/such-plan.md\n",
        encoding="utf-8",
    )
    assert sorted(set(_dead_refs(f))) == [
        ".omo/plans/no/such-plan.md",
        "docs/no/such-doc.md",
    ]


def test_resolvable_ref_is_not_flagged(tmp_path: Path) -> None:
    """引用按仓根解析 —— 夹具自己当那次「仓根」。"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "real.md").write_text("# r\n", encoding="utf-8")
    (tmp_path / ".omo").mkdir()
    (tmp_path / ".omo" / "plans").mkdir()
    (tmp_path / ".omo" / "plans" / "real.md").write_text("# p\n", encoding="utf-8")
    f = tmp_path / "goal.yaml"
    f.write_text("a: docs/real.md\nb: .omo/plans/real.md\n", encoding="utf-8")
    assert _dead_refs(f, base=tmp_path) == []


def test_runtime_plane_refs_are_exempt(tmp_path: Path) -> None:
    """运行态面的引用不判（干净检出里按构造不存在）。"""
    f = tmp_path / "goal.yaml"
    f.write_text(
        "a: .omo/state/system.yaml\nb: .omo/_delivery/agent-workflows/events.jsonl\n",
        encoding="utf-8",
    )
    assert _dead_refs(f) == []
