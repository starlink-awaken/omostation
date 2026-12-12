"""`.github/workflows/**` 的 `run:` 块尺寸守卫（actionlint shellcheck 死锁）。

**为什么**：actionlint 的 shellcheck 集成把 `run:` 脚本写进 shellcheck 的 stdin。
脚本超过 OS pipe buffer 时写入永久阻塞 —— 进程 0% CPU 挂死，CI 里表现为 job 超时
被 cancelled（GitHub 把超时报成 `cancelled`，不是 `red`）。上游
rhysd/actionlint#712 / #702 / #717；#717 的修复 2026-08-05 才合入 main，
而 1.7.12（本仓 CI 下载的 latest stable）仍带病 —— 升级/降级都无解。

**实证**：本仓 `governance-check.yml` 的 `interface-check / Run governance checks`
单块 53,852 字节，足以让 actionlint 在 macOS 与 Linux runner 上都挂死；
`origin/main` 上每一次 `ci-lint` run 都是 `cancelled`。

**判据**：任何 `run:` 块超过 `MAX_CHARS` 就红 —— 把「静默挂死」变成「快速、可读
的红」，并给未来的块增长留出提前量。阈值取 40,000：低于实测死锁点（macOS 约
51,775；Linux pipe 65,536），两块拆分后的实测值是 30,281 / 23,730。

**不引 pyyaml**：CI 依赖面（`pytest` + `pytest-timeout` + `pyyaml`）虽然含 pyyaml，
但块标量是纯缩进语法，自己解析可让本用例在更窄的依赖面上也成立。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_DIR = ROOT / ".github" / "workflows"

# 低于实测死锁点（macOS ~51,775 / Linux 65,536）的安全阈值。
MAX_CHARS = 40_000

# `run: |` / `run: |-` / `run: >` 等块标量；`- run: |` 的列表项形式也算。
_BLOCK_RUN_RE = re.compile(r"^(?P<indent>[ \t]*)(?:-[ \t]+)?run:[ \t]*[|>][+-]?[ \t]*$")


def iter_run_blocks(text: str):
    """产出 workflow 文本里每个 `run:` 块标量的内容（不含 `run:` 行本身）。"""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = _BLOCK_RUN_RE.match(lines[i])
        if not m:
            i += 1
            continue
        indent = len(m.group("indent"))
        j = i + 1
        block: list[str] = []
        while j < len(lines):
            line = lines[j]
            if line.strip():
                cur = len(line) - len(line.lstrip())
                if cur <= indent:
                    break
            block.append(line)
            j += 1
        while block and not block[-1].strip():
            block.pop()
        # 去缩进：actionlint 传给 shellcheck 的是**块标量内容**（已剥掉键缩进），
        # 死锁阈值作用在那一层 —— 量含缩进的原文会系统性偏大。
        indents = [len(l) - len(l.lstrip()) for l in block if l.strip()]
        base = min(indents) if indents else 0
        yield "\n".join(l[base:] if len(l) >= base else l for l in block)
        i = j


def _offenders() -> list[str]:
    out = []
    for path in sorted(WORKFLOW_DIR.glob("*.yml")):
        for n, block in enumerate(iter_run_blocks(path.read_text(encoding="utf-8")), 1):
            if len(block) > MAX_CHARS:
                out.append(f"{path.relative_to(ROOT)}: 第 {n} 个 run 块 {len(block)} 字符")
    return out


def test_repo_workflows_are_under_threshold() -> None:
    offenders = _offenders()
    assert not offenders, (
        "以下 run: 块超过 "
        f"{MAX_CHARS} 字符 —— actionlint 的 shellcheck 集成会因此永久死锁\n"
        + "\n".join(offenders)
    )


def test_detector_flags_oversized_block(tmp_path) -> None:
    """合成违规自证：检测器不是空转。"""
    big = "\n".join(f"echo {i}" for i in range(MAX_CHARS // 8 + 10))
    assert len(big) > MAX_CHARS
    wf = tmp_path / "big.yml"
    wf.write_text(
        "name: t\non: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n"
        "    steps:\n      - name: big\n        run: |\n"
        + "".join(f"          {line}\n" for line in big.splitlines()),
        encoding="utf-8",
    )
    blocks = list(iter_run_blocks(wf.read_text(encoding="utf-8")))
    assert len(blocks) == 1
    assert len(blocks[0]) > MAX_CHARS


def test_detector_ignores_small_blocks_and_inline_run(tmp_path) -> None:
    """反面：小块与行内 `run:` 都不得被当成违规块。"""
    wf = tmp_path / "small.yml"
    wf.write_text(
        "name: t\non: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n"
        "    steps:\n      - run: echo hi\n"
        "      - name: small\n        run: |\n          echo a\n          echo b\n",
        encoding="utf-8",
    )
    blocks = list(iter_run_blocks(wf.read_text(encoding="utf-8")))
    assert len(blocks) == 1
    assert len(blocks[0]) < MAX_CHARS
