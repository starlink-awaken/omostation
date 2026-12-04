"""crontab/launchd 登记条目声明的 flag, 必须真实存在于目标脚本的 argparse。

缺陷形态 (2026-12-04, 两批启用里人工各抓到一个):
  · `anomaly-alert-daily` 声明 `anomaly-detector.py --json` —— 该脚本不认 `--json`
    (它总是输出 JSON) ⇒ 装上就天天 exit 2;
  · `meta-doctor-daily` 声明 `meta-doctor.py --json` —— 该脚本参数只有
    `--workspace/--reference-root/--refs-only` ⇒ 同样天天 exit 2。

两批里靠**逐条人工验**各抓到一个, 说明这一类值得做成判据而不是抽查。

口径 (与两次人工验一致):
  * **全量**条目 (含 proposed) —— 坏声明要在它被启用**之前**就被抓, 而不是等启用后天天失败;
  * 只取**脚本之后**的 flag: `uv run --with X python script --flag` 里 `--with` 是 uv 的,
    `bash wrapper.sh <job> ... script --flag` 里的 wrapper 参数同理不计;
  * `make <target>` / 无脚本可定位的条目跳过 (无判据, 不假装覆盖);
  * 脚本的 flag 集合由 **AST** 取 (`add_argument` 的全部字面量), 含子命令的 subparser。
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / ".omo" / "cron" / "registry.yaml"

_TOKEN = re.compile(r"'[^']*'|\"[^\"]*\"|\S+")


def _tokens(command: str) -> list[str]:
    return [m.group(0).strip("'\"") for m in _TOKEN.finditer(" ".join(command.split()))]


def _script_and_tail(command: str) -> tuple[str | None, list[str]]:
    """定位命令行里的脚本, 返回 (脚本相对路径, **属于该脚本的** token)。

    tail 在命令分隔符或下一次启动处截断 —— 否则 `a.py --json && b.py --apply` 里
    `--apply` 会被错记到 `a.py` 头上 (实测报过 drift-face-weekly)。
    """
    toks = _tokens(command)
    for i, tok in enumerate(toks):
        if re.fullmatch(r"bin/[\w./-]+\.py", tok):
            tail = []
            for later in toks[i + 1 :]:
                if later in ("&&", "||", ";", "|", "&"):
                    break
                if re.fullmatch(r"(python\d*|bash|sh|uv|make)", later):
                    break
                tail.append(later)
            return tok, tail
    # 无扩展名但确实是 python 脚本 (如 bin/mof/mof-drift)
    for i, tok in enumerate(toks):
        if re.fullmatch(r"bin/[\w./-]+", tok) and (ROOT / tok).is_file():
            head = (ROOT / tok).read_text(encoding="utf-8", errors="replace")[:200]
            if "python" in head:
                return tok, toks[i + 1 :]
    return None, []


def _argparse_flags(script: str) -> set[str]:
    tree = ast.parse((ROOT / script).read_text(encoding="utf-8"))
    flags: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    flags.add(arg.value)
    return flags


def _jobs() -> list[dict]:
    docs = [d for d in yaml.safe_load_all(REGISTRY.read_text(encoding="utf-8")) if d]
    return (docs[-1] if docs else {}).get("jobs", [])


def measure() -> dict[tuple[str, str], list[str]]:
    """(条目名, 脚本) -> 声明里存在、脚本 argparse 不认的 flag。"""
    bad: dict[tuple[str, str], list[str]] = {}
    for job in _jobs():
        script, tail = _script_and_tail(str(job.get("command", "")))
        if script is None:
            continue
        source = (ROOT / script).read_text(encoding="utf-8")
        if "argparse" not in source:
            # 判据不适用, 不是「没有违规」: 手搓 argv 的脚本 (如 agent-workflow.py)
            # 没有 add_argument 可扫, 硬报就是假阳性 (实测报过它的 --json)。
            continue
        declared = set(re.findall(r"--[\w-]+", " ".join(tail)))
        if not declared:
            continue
        missing = sorted(declared - _argparse_flags(script))
        if missing:
            bad[(str(job.get("name")), script)] = missing
    return bad


def test_declared_flags_exist_in_target_scripts():
    assert measure() == {}, measure()


def test_detector_is_not_a_no_op():
    """自证: 合成一个「声明了不存在的 flag」的条目, 检测器必须点名它。"""
    src = (
        "import argparse\n"
        "p = argparse.ArgumentParser()\n"
        "p.add_argument('--real')\n"
    )
    fake = ROOT / "bin" / "_cron_flag_probe.py"
    fake.write_text(src, encoding="utf-8")
    try:
        script, tail = _script_and_tail("cd x && python3 bin/_cron_flag_probe.py --bogus --real")
        assert script == "bin/_cron_flag_probe.py"
        assert set(re.findall(r"--[\w-]+", " ".join(tail))) - _argparse_flags(script) == {"--bogus"}
    finally:
        fake.unlink()


def test_flags_before_the_script_belong_to_the_launcher():
    """反证: `uv run --with pyyaml python s.py --ok` 里 `--with` 不算脚本的。"""
    src = "import argparse\np = argparse.ArgumentParser()\np.add_argument('--ok')\n"
    fake = ROOT / "bin" / "_cron_flag_probe2.py"
    fake.write_text(src, encoding="utf-8")
    try:
        _script, tail = _script_and_tail(
            "cd x && uv run --with pyyaml python bin/_cron_flag_probe2.py --ok"
        )
        assert "--with" not in tail
        assert set(re.findall(r"--[\w-]+", " ".join(tail))) - _argparse_flags(
            "bin/_cron_flag_probe2.py"
        ) == set()
    finally:
        fake.unlink()
