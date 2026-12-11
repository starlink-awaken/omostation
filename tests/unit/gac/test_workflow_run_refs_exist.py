"""`.github/workflows/*.yml` 的 `run:` 里引用的仓内脚本必须存在。

与 `test_registry_path_refs_exist`（注册表）同源，补上**最高影响面**的那一块：
CI 机制本身。2026-12-11 手工对拍 52 个 workflow 的全部非注释行时为 0 命中，
本判据把它钉住 —— 否则「workflow 引用了一个不存在的脚本」要等 runner 上炸。

判据只认**仓内相对**路径：
* `~/…`（家目录服务）与 `projects/<sub>/…`（子模块）不判 —— 前者不在仓里，
  后者由子模块自己的 CI 管（左边界 `(?<![\\w.~/-])` 把 `projects/x/bin/…` 的尾巴挡掉）；
* 注释行不判（`on.paths` 里就写着一批已主动退役的脚本，见 `.pre-commit-config.yaml`
  的注释）—— 这正是第一版手工扫描把 5 条退役脚本误报成死引用的原因。

命中的时候先看 `ALLOWED_DEAD`：加一条要写理由（同 `BASELINE_*` 的纪律）。
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
WF_DIR = ROOT / ".github" / "workflows"

# 仓内相对路径；不限扩展名（`scripts/omo` 这类无后缀入口也是入口）。
REF_RE = re.compile(r"(?<![\w.~/-])((?:bin|scripts|tools|lib)/[A-Za-z0-9_./?*-]+)")
ALLOWED_DEAD: dict[str, str] = {}


def _dead(wf_dir: Path = WF_DIR) -> list[str]:
    import glob as _glob

    dead: list[str] = []
    for f in sorted(wf_dir.glob("*.yml")):
        for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for ref in REF_RE.findall(line):
                # `on.paths` 的 `bin/gac/harness*.py` 是 glob 不是路径 —— 按 glob 解析，
                # 匹配到任一文件即算存在（比「跳过」更强：glob 打空了照样点名）。
                ok = bool(_glob.glob(str(ROOT / ref))) if ("*" in ref or "?" in ref) else (ROOT / ref).exists()
                if ok or ref in ALLOWED_DEAD:
                    continue
                dead.append(f"{f.name}:{i} -> {ref}")
    return sorted(set(dead))


def test_workflow_run_refs_exist() -> None:
    assert WF_DIR.is_dir(), f"缺 {WF_DIR}"
    dead = _dead()
    assert dead == [], "workflow 的非注释行引用了不存在的仓内路径:\n  " + "\n  ".join(dead)


def test_detector_is_not_a_no_op(tmp_path: Path) -> None:
    """合成违规自证：注入一条死引用，检测器必须点名它。"""
    d = tmp_path / "workflows"
    d.mkdir()
    (d / "x.yml").write_text("run: python3 bin/gac/definitely-missing-xyz.py\n", encoding="utf-8")
    assert _dead(d) == ["x.yml:1 -> bin/gac/definitely-missing-xyz.py"]
    assert ALLOWED_DEAD == {}, "兜底清单应为空 —— 有条目请改成修引用，而不是加名单"
