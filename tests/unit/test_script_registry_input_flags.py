"""登记条目 `inputs[].name` 声明的 flag，必须真实存在于目标脚本里。

契约来源：债 `LANE-DEBT-LEDGER-VERIFY-HISTORY-UNIMPLEMENTED` ——
`lane-debt-ledger` 的 `--verify-history` 被登记条目与 `gac-local-gate` 注释
当作既有能力引用，而脚本的 argparse 里查无此 flag（`argparse` 直接报错）。
同族反向形态是 `CR-X1-AGENT-AUDIT-STUB-CLAIMED-AS-IMPL`（把恒 rc=0 的占位桩
声称为实现）。两轮人工各抓到一个，说明这一类该做成判据而不是抽查。

检测口径是「剔除注释/文档串后，flag 字面量是否出现在脚本里」：
首版只认 argparse 的 `add_argument`，把 `sys.argv` 手工解析的脚本
（harness 一族 5 个）误报 15 条 —— 检测器自身的盲区比它要抓的缺陷更显眼。

本文件钉四层：token 抽取、两种脚本形态的字面量面、合成违规自证、真实登记面为零。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin" / "ssot" / "script-registry.py"


def _load():
    spec = importlib.util.spec_from_file_location("script_registry_flags_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["script_registry_flags_under_test"] = module
    spec.loader.exec_module(module)
    return module


def test_declared_input_flags_extracts_tokens_from_prose() -> None:
    module = _load()
    payload = {
        "inputs": [
            {"name": "--dry-run (只打印不修改)"},
            {"name": "--json / --force (两个 flag)"},
            "裸字符串 --strict",
            {"name": "无 flag 的输入项"},
            {"description": "真正的旗标在 name 里，不在这里"},
        ]
    }
    assert module.declared_input_flags(payload) == {"--dry-run", "--json", "--force", "--strict"}


def test_py_literals_exclude_docstring_but_include_manual_sys_argv(tmp_path: Path) -> None:
    """文档串里的 `--ghost` 不算实现；`sys.argv` 手工解析的 `--real` 算。"""
    module = _load()
    script = tmp_path / "manual.py"
    script.write_text(
        '"""用法:\n    python manual.py --ghost\n"""\n'
        "import sys\n\n"
        'args = sys.argv[1:]\n'
        'real_mode = "--real" in args\n',
        encoding="utf-8",
    )
    assert module.script_flag_literals(script) == {"--real"}


def test_sh_literals_exclude_comments(tmp_path: Path) -> None:
    module = _load()
    script = tmp_path / "tool.sh"
    script.write_text(
        "# 用法: bash tool.sh --ghost\n"
        'while [[ $# -gt 0 ]]; do\n'
        '  case "$1" in\n'
        "    --real) REAL=1; shift ;;\n"
        "  esac\n"
        "done\n",
        encoding="utf-8",
    )
    assert module.script_flag_literals(script) == {"--real"}


def test_unknown_input_flags_fires_on_synthetic_violation(tmp_path: Path, monkeypatch) -> None:
    """自证：合成一条「声明了 --ghost、脚本里没有」的登记，判据必须点名它。"""
    module = _load()
    reg = tmp_path / "bin" / "_registry" / "scripts"
    reg.mkdir(parents=True)
    (reg / "ghost.yaml").write_text(
        "schema: script-registry/v1\n"
        "id: bin/ghost.py\n"
        "name: Ghost\n"
        "inputs:\n"
        "  - name: --ghost\n",
        encoding="utf-8",
    )
    script = tmp_path / "bin" / "ghost.py"
    script.write_text('import sys\nprint("--real" in sys.argv[1:])\n', encoding="utf-8")
    monkeypatch.setattr(module, "REPO_ROOT", tmp_path)

    unknown = module.unknown_input_flags(reg)
    assert len(unknown) == 1, unknown
    assert "bin/ghost.py" in unknown[0] and "--ghost" in unknown[0]


def test_real_registry_has_no_unknown_input_flags() -> None:
    """真实登记面当前无「声明了但脚本里查无」的 flag —— 再出现就当场变红。

    这条是承重墙：2026-12-15 它抓着 `bin/ops/architecture-health-weekly.sh`
    声明 `--no-snapshot` 而脚本从未实现（该 flag 在全仓只出现在登记条目里）。
    """
    module = _load()
    unknown = module.unknown_input_flags(ROOT / "bin" / "_registry" / "scripts")
    assert unknown == [], f"登记面出现未实现的 flag: {unknown}"
