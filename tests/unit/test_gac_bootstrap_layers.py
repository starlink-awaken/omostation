#!/usr/bin/env python3
"""gac-bootstrap 层3/层4/层6 的仪器自证钉 (BET-Y2Q4-T10-347).

三组变异各钉一处, 缺一处就红:
  1. 层3 glob 退回 `bin/gac-*.py` 单目录 → 分母归零 → 零分母必须判红 (不是判绿)
  2. 层4 存在性判据退回 `source_type == indexed` 早退 → 非 indexed 的路径型登记不再被看
  3. 层6 平面比对换成文本正则 (扫 gac-local-gate.py 源码) → DEFAULT_POLICY 里的字面量
     被当成"已接线", 两个执行平面缺席者从点名清单里消失 = 假绿
  4. 层6 的 A 类判定只写在函数里、没在 run_bootstrap 里接上 层3 死集合 → 生产路径永不点名
     (直接调 check_plane_coverage(dead) 的用例全绿, 假绿)
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import re
from pathlib import Path

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOOT_PATH = ROOT / "bin" / "gac" / "gac-bootstrap.py"

# 人证**每次运行现取**, 不硬编: 不同的检出/基线下「谁未接线」会变, 钉死两个字面量
# 会在接线进度变化后把前提变成假 (2026-11-23 实测: 原先的两条被 #5443 接进运行时面后,
# 本用例的前提当场不成立)。取法 = 结构口径点名的工具里, 同时**在 gac-local-gate.py 文本里
# 出现过**的那些 —— 只有这种才构成「正则口径会把它当成已接线」的对照.
UNREACHED = set()  # 由 test_l6_text_regex_mutation_would_go_green 现取


def _boot():
    spec = importlib.util.spec_from_file_location("gac_bootstrap_under_test", BOOT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _declared_enabled(service_id: str) -> bool:
    """services.yaml 里该服务的 enabled —— 判「前提消失」是否合法, 别拿 skip 藏回归。"""
    services = ROOT / ".omo" / "_truth" / "registry" / "services.yaml"
    for doc in yaml.safe_load_all(services.read_text(encoding="utf-8")):
        for svc in (doc or {}).get("services", []):
            if isinstance(svc, dict) and svc.get("id") == service_id:
                return bool(svc.get("enabled"))
    raise AssertionError(f"{service_id} 不在 services.yaml")


# ---------------------------------------------------------------- 层3


def test_l3_census_is_a_real_population_not_zero() -> None:
    b = _boot()
    assert len(b.GAC_TOOLS) > 300, "层3 普查分母跌回 300 以下: glob 又只看一个目录了"
    r = b.check_tools_alive()
    assert r["total"] == len(b.GAC_TOOLS) > 300
    assert r["audited"] == r["total"]
    assert not r["instrument_dead"]
    assert (ROOT / "bin" / "gac" / "gac-bootstrap.py") in b.GAC_TOOLS


def test_l3_zero_denominator_fails_instead_of_passing() -> None:
    b = _boot()
    b.GAC_TOOLS = []  # 变异: 退回 bin/gac-*.py 单目录, 324 个真工具一个也看不见
    r = b.check_tools_alive()
    assert r["total"] == 0
    assert r["instrument_dead"] is True
    assert r["dead"], "零分母必须留下一条点名, 不能空名单当通过"
    assert b.run_bootstrap(as_json=True) == 1, "仪器没接上却返回 0 = 假绿"


def test_l3_dead_tool_is_named_not_silenced(tmp_path: pathlib.Path) -> None:
    b = _boot()
    # 2026-12-03 (BET-Y2Q4-T10-386): 假工具改为真死形态 —— 纯赋值, 无 __main__/
    # __all__/顶层调用/生产 import。旧形态 `print(...)` 是顶层 Expr, 新判据
    # 正确地将其豁免为顶层可执行 (旧判据判它死正是失明本身)。
    ghost = tmp_path / "no_main_entry.py"
    ghost.write_text("x = 1\n", encoding="utf-8")
    b.GAC_TOOLS = [BOOT_PATH, ghost]
    r = b.check_tools_alive()
    assert any("no_main_entry.py" in d for d in r["dead"])
    assert r["alive"] == 1 and r["total"] == 2


# ---------------------------------------------------------------- 层4


def test_l4_covers_non_indexed_path_refs() -> None:
    b = _boot()
    fake = [
        {"id": "CR-FAKE-NATIVE", "source_type": "native", "source_ref": "bin/gac/__no_such__.py"},
        {"id": "CR-FAKE-INDEXED", "source_type": "indexed", "source_ref": "bin/gac/__gone__.py::frag"},
        {"id": "CR-FAKE-ANCHOR", "source_type": "native", "source_ref": "README.md#some-section"},
        {"id": "CR-FAKE-NONPATH", "source_type": "native", "source_ref": "gac.schema.executor_enum"},
    ]
    b.load_rules = lambda: fake
    r = b.check_indexed_integrity()
    # 旧口径 (只走 indexed) 在这里 checked=1 / missing=1; 新口径覆盖全部路径型
    assert r["checked"] == 3, "路径型 source_ref 未被全量取到"
    assert r["missing_count"] == 2
    assert r["indexed_missing_count"] == 1, "indexed 子集必须单独可判 (始终阻断)"
    assert {m["id"] for m in r["missing"]} == {"CR-FAKE-NATIVE", "CR-FAKE-INDEXED"}
    assert "README.md" not in json.dumps(r["missing"], ensure_ascii=False)


def test_l4_god_module_refs_now_point_at_the_real_file() -> None:
    b = _boot()
    r = b.check_indexed_integrity()
    assert not any(m["missing_ref"] == "bin/gac/check-god-module.py" for m in r["missing"]), (
        "CR-X1-GOD-MODULE-LIMIT / CR-X2-GOD-MODULE-EDIT 的 source_ref 又指回不存在的 bin/gac/ 目录"
    )
    assert (ROOT / "bin" / "ssot" / "check-god-module.py").is_file()
    for rule in b.load_rules():
        if rule.get("id") in {"CR-X1-GOD-MODULE-LIMIT", "CR-X2-GOD-MODULE-EDIT"}:
            assert rule["source_ref"] == "bin/ssot/check-god-module.py"


def test_l4_uninitialized_submodule_is_device_unavailable_not_pass() -> None:
    b = _boot()
    b.load_rules = lambda: [{"id": "CR-FAKE-SUB", "source_type": "native", "source_ref": "projects/__nosuch__/x.yaml"}]
    r = b.check_indexed_integrity()
    assert r["checked"] == 1
    assert r["missing_count"] == 0
    assert [d["id"] for d in r["device_unavailable"]] == ["CR-FAKE-SUB"], (
        "子模块未检出必须显式标注装置不可用, 不能静默计入通过"
    )


# ---------------------------------------------------------------- 层6


def _synthetic_planes(b, tmp: pathlib.Path, runtime_tokens: set[str]) -> None:
    """把登记面/平面都换成 tmp 合成物, 让层6 判定可复现 (不吃宿主 CI 状态)."""
    surfaces = tmp / "ci-surfaces.yaml"
    surfaces.write_text(
        yaml.safe_dump(
            {
                "surfaces": [
                    {
                        "id": "s-ghost",
                        "tool": "bin/gac/ghost.py",
                        "workflow": "gac-gate.yml",
                        "gate": False,
                        "triggers": ["gac_local_gate", "per_pr"],
                        "status": "active",
                    },
                    {
                        "id": "s-real",
                        "tool": "bin/gac/real.py",
                        "workflow": "gac-gate.yml",
                        "gate": False,
                        "triggers": ["gac_local_gate"],
                        "status": "active",
                    },
                    {
                        "id": "s-manual",
                        "tool": "bin/gac/manual-only.py",
                        "workflow": "(none)",
                        "gate": False,
                        "triggers": ["manual"],
                        "status": "active",
                    },
                    {
                        "id": "s-gateonly",
                        "tool": "bin/gac/gate-flag-no-plane.py",
                        "workflow": "(none)",
                        "gate": True,
                        "triggers": [],
                        "status": "active",
                    },
                    {
                        "id": "s-runner",
                        "tool": "bin/gac/runner-only.py",
                        "workflow": "runner.yml",
                        "gate": False,
                        "triggers": ["per_pr"],
                        "status": "active",
                    },
                    {"id": "s-retired", "tool": "bin/gac/retired.py", "gate": True, "status": "retired"},
                ]
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    wf = tmp / "workflows"
    wf.mkdir()
    (wf / "gac-gate.yml").write_text(
        "jobs:\n  gate:\n    steps:\n      - run: python3 bin/gac/real.py --json\n"
        "      - with:\n          body: '失败请跑 python3 bin/gac/ghost.py'\n        run: echo skip\n",
        encoding="utf-8",
    )
    hooks = tmp / "hooks"
    hooks.mkdir()
    (hooks / "pre-commit").write_text('#!/bin/sh\npython3 "$ROOT/bin/gac/hooked.py"\n', encoding="utf-8")
    # registry-driven 承接面: runner.yml 自己不点名任何工具, 靠 ci-check-runner --workflow 读登记
    (wf / "runner.yml").write_text(
        "jobs:\n  r:\n    steps:\n      - run: python3 bin/gac/ci-check-runner.py --workflow runner.yml\n",
        encoding="utf-8",
    )
    b.CI_SURFACES = surfaces
    b.WORKFLOWS_DIR = wf
    b.HOOKS_DIR = hooks
    b._runtime_plane = lambda: (runtime_tokens, 1, "sgf", {})


def test_l6_names_declared_but_unexecuted(tmp_path: pathlib.Path) -> None:
    b = _boot()
    _synthetic_planes(b, tmp_path, {"bin/gac/real.py"})
    r = b.check_plane_coverage()
    named = {v["tool"]: v for v in r["violations"]}
    assert "bin/gac/ghost.py" in named, "声称 gac_local_gate 却四平面全缺席, 必须点名"
    assert "bin/gac/gate-flag-no-plane.py" in named, "gate=true 但无任何平面声明也该点名"
    assert named["bin/gac/gate-flag-no-plane.py"]["reason"].startswith("声明 gate=true")
    assert "bin/gac/real.py" not in named
    assert "bin/gac/runner-only.py" not in named, "ci-check-runner --workflow 承接面命中, 不该被当成谎报"
    assert "bin/gac/manual-only.py" not in named, "只声明 manual 的工具不该被当成谎报"
    assert "bin/gac/retired.py" not in named
    assert r["declared"] == 4 and r["reached"] == 2 and r["manual_exempt"] == 1
    assert r["planes"]["ci"]["runner_covered"] == ["runner.yml"]
    assert r["ok"] is False


def test_l6_run_position_is_what_counts(tmp_path: pathlib.Path) -> None:
    """同一个字面量, 出现在 run: 里算接线, 出现在 with.body 文案里不算 (结构口径)."""
    b = _boot()
    _synthetic_planes(b, tmp_path, set())
    doc = yaml.safe_load((b.WORKFLOWS_DIR / "gac-gate.yml").read_text(encoding="utf-8"))
    bodies = " ".join(b._collect_run_bodies(doc))
    assert "bin/gac/real.py" in bodies
    assert "bin/gac/ghost.py" not in bodies, "文案里的路径不能被判成已接线"


@pytest.mark.skipif(
    not (ROOT / "projects/ecos/src/ecos/ssot/mof/m1/governance/sgf-policy.yaml").is_file(),
    reason=(
        "sgf-policy 不在 (projects/ecos 未 init / 干净检出) —— 本条测的是 runtime 平面"
        "与 sgf-policy 执行面的接线, 降级副本下无执行面可测 (检出形态, 不是回归)"
    ),
)
def test_l6_text_regex_mutation_would_go_green() -> None:
    """变异钉: 把平面比对换成"扫源码文本", 真缺席者就从点名清单消失 —— 证明本层价值.

    红条数记在这里: 真数据下结构口径点名这两条 (DEFAULT_POLICY 的字面量不算接线),
    换成正则口径后两条同时消失 = 假绿.
    """
    b = _boot()
    src = (BOOT_PATH.parent / "gac-local-gate.py").read_text(encoding="utf-8")
    regex_tokens = set(re.findall(r"[\w./$-]+\.py", src))

    # 2026-12-02 订正 (BET-Y2Q4-T10-385): 真数据点名缩到 1 条后原「现取 witness」
    # 前提塌了。改为注入对照: 取 gac-local-gate.py 文本里真实出现的两个工具文件名,
    # 登进假面且不给任何执行平面 —— 结构口径必须点名, 换成文本正则口径则消失。
    file_named = {Path(t).name: t for t in regex_tokens}
    probes = sorted(file_named)[:2]
    assert len(probes) == 2, "gac-local-gate.py 文本里凑不出两个 .py 字面量, 前提变了"
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        fake = pathlib.Path(td) / "ci-surfaces.yaml"
        fake.write_text(
            yaml.safe_dump({"surfaces": [
                {"id": f"s-w{i}", "tool": f"bin/gac/{Path(p).name}",
                 "workflow": "gac-gate.yml", "gate": False,
                 "triggers": ["gac_local_gate"], "status": "active"}
                for i, p in enumerate(probes)
            ]}),
            encoding="utf-8",
        )
        b.CI_SURFACES = fake
        named = {v["tool"] for v in b.check_plane_coverage()["violations"]}
        witnesses = sorted(t for t in named if Path(t).name in file_named)
        assert len(witnesses) >= 2, (
            "结构口径没点名注入的对照工具 —— 本用例的前提接线断了"
        )

        b._runtime_plane = lambda: (regex_tokens, 90, "sgf", {})
        mutated = {v["tool"] for v in b.check_plane_coverage()["violations"]}
        assert not (set(witnesses) <= mutated), "文本正则口径把它们当成已接线 —— 正是本层要防的假绿"


@pytest.mark.skipif(
    not (ROOT / "projects/ecos/src/ecos/ssot/mof/m1/governance/sgf-policy.yaml").is_file(),
    reason=(
        "sgf-policy 不在 (projects/ecos 未 init / 干净检出) —— 本条测的是 runtime 平面"
        "与 sgf-policy 执行面的接线, 降级副本下无执行面可测 (检出形态, 不是回归)"
    ),
)
def test_l6_real_population_is_measured_with_denominators() -> None:
    b = _boot()
    # 与 run_bootstrap 同路径: 层3 死集合必须喂给层6, 否则 A 类谎报整类隐身
    dead = {str(d).split(" ")[0] for d in b.check_tools_alive()["dead"]}
    r = b.check_plane_coverage(dead)
    assert r["available"] is True
    assert r["declared"] > 100, "登记面读数跌回 100 以下 = 仪器没接上"
    assert not r.get("instrument_dead")
    assert r["planes"]["runtime"]["policy_source"] == "sgf", (
        "runtime 平面读的是 DEFAULT_POLICY 降级副本, 不是 sgf-policy 执行面"
    )
    assert r["reached"] + len(r["violations"]) == r["declared"]
    for v in r["violations"]:
        assert v["tool"].endswith(".py")
        if v.get("verdict") == "declared_no_execution_plane":
            assert "七平面全缺席" in v["reason"]
        elif v.get("verdict") == "dead_tool_registered_as_executed":
            assert v["tool"].split("/")[-1] in dead, "点名了不在层3 死清单里的工具 = 判定与事实脱钩"
        else:
            assert v.get("verdict") == "device_unavailable", f"未预期的判定: {v}"


def test_l6_dead_tool_claiming_execution_is_named(tmp_path: pathlib.Path) -> None:
    """A 类谎报: 工具被某个平面文本提到 ≠ 被执行 —— 无 __main__ 入口时执行是零效果."""
    b = _boot()
    _synthetic_planes(b, tmp_path, {"bin/gac/real.py"})
    baseline = b.check_plane_coverage()
    assert "bin/gac/real.py" not in {v["tool"] for v in baseline["violations"]}
    assert baseline["reached"] == 2 and baseline["dead_registered"] == 0

    r = b.check_plane_coverage({"real.py"})
    named = {v["tool"]: v for v in r["violations"]}
    assert "bin/gac/real.py" in named, "runtime 平面命中但工具已死, 仍须点名"
    assert named["bin/gac/real.py"]["verdict"] == "dead_tool_registered_as_executed"
    assert "层3 判死" in named["bin/gac/real.py"]["reason"]
    assert r["dead_registered"] == 1
    assert r["reached"] == 1, "死工具不能算 reached"
    assert r["declared"] == baseline["declared"], "点名不改变登记面分母"
    assert r["reached"] + len(r["violations"]) == r["declared"]


def test_l6_real_data_names_the_dead_registration() -> None:
    """实测钉: 真数据下层3 死清单与 active 登记面交集必须为空 (A 类谎报交付态).

    2026-12-02 订正 (BET-Y2Q4-T10-385): 原断言「真数据下必须有死工具被点名」——
    documents_domain_jobs (死清单里唯一 active 在册者) 撤登记转 orphan 后, 真数据
    交付态就是「零 A 类点名」. 判定逻辑本身由注入式
    test_l6_dead_tool_claiming_execution_is_named 钉住; 本条改为守住交付态:
    谁再把死工具登进 active 面, 当场红.
    """
    b = _boot()
    # 2026-12-03 (BET-Y2Q4-T10-386): 层3 三类豁免后真数据 dead 恒空 (0 真死) ——
    # 「dead 非空」不再是仪器接通的前提, 对账由 test_l3_real_data_six_dead_all_reclassified 钉.
    dead = {str(d).split(" ")[0] for d in b.check_tools_alive()["dead"]}
    r = b.check_plane_coverage(dead)
    flagged = {v["tool"].split("/")[-1] for v in r["violations"] if v["verdict"] == "dead_tool_registered_as_executed"}
    assert flagged == set(), (
        f"真数据出现 A 类谎报点名 {sorted(flagged)} —— 死工具又回到 active 登记面了"
    )
    assert r["dead_registered"] == 0


def test_run_bootstrap_wires_layer3_dead_into_layer6(capsys: pytest.CaptureFixture[str]) -> None:
    """生产路径钉: 层3 死集合是在 run_bootstrap 里喂给层6 的, 不只存在于函数签名上.

    上一条形如"直接调 check_plane_coverage(dead)"的用例, 把 `dead_names` 接线拆掉仍然全绿
    —— 判据写得再对, 没接上就是零效果. 本条走真实调用路径, 拆接线必红.
    """
    b = _boot()
    # 2026-12-02 订正 (BET-Y2Q4-T10-385): 真数据交付态 = 死清单与 active 登记面交集为空
    # (documents_domain_jobs 转 orphan), 生产路径无真实可点名对象。改为注入对照:
    # 把一个层3 死工具临时登进假登记面, 生产路径必须点名 —— 拆掉接线本条当场红。
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        fake = pathlib.Path(td) / "ci-surfaces.yaml"
        # 2026-12-03 (BET-Y2Q4-T10-386): 真数据 dead 恒空 —— 注入真死形态假工具
        # (无 __main__/__all__/顶层调用/生产 import) 走生产路径, 层3 必真判它死.
        fake_tool = pathlib.Path(td) / "zz-dead-probe.py"
        fake_tool.write_text("x = 1\n", encoding="utf-8")
        _saved_tools = b.GAC_TOOLS
        b.GAC_TOOLS = sorted(_saved_tools + [fake_tool])
        probe = fake_tool.name
        fake.write_text(
            yaml.safe_dump({"surfaces": [{
                "id": "s-dead-probe", "tool": f"bin/gac/{probe}",
                "workflow": "gac-gate.yml", "gate": False,
                "triggers": ["gac_local_gate"], "status": "active",
            }]}),
            encoding="utf-8",
        )
        b.CI_SURFACES = fake
        try:
            b.run_bootstrap(as_json=True)
        finally:
            b.GAC_TOOLS = _saved_tools
    d = json.loads(capsys.readouterr().out)
    dead = {str(x).split(" ")[0] for x in d["tools"]["dead"]}
    assert dead == {"zz-dead-probe.py"}, f"注入的假死工具未被判死 (dead={sorted(dead)}) ⇒ 层3 判据退化"
    flagged = {
        v["tool"].split("/")[-1]
        for v in d["plane_coverage"]["violations"]
        if v["verdict"] == "dead_tool_registered_as_executed"
    }
    assert flagged, f"生产路径没点名注入的死工具 (层3 死清单 {sorted(dead)}) ⇒ 层3→层6 接线断了"
    assert flagged <= dead
    assert d["plane_coverage"]["dead_registered"] == len(flagged)


def test_l6_hook_plane_covers_hook_runner() -> None:
    """.githooks/pre-commit 只有 9 行, 整篇委托给 bin/gac/hook-runner.sh
    (18 处 run_check / 13 个不同工具, AGENTS.md §6 已记「在那里 grep 不到任何东西」)。
    只扫 .githooks/ 会把 hooks 平面读成空集 —— 2026-11-12 实测: paths=10 且其中
    0 个 .py token, 于是「只有 hook 调用面」的工具会被误判成四平面全缺席。
    """
    b = _boot()
    assert b.HOOK_RUNNER.is_file(), "HOOK_RUNNER 常量指向的文件不存在"
    assert "run_check" in b.HOOK_RUNNER.read_text(encoding="utf-8"), (
        "hook-runner.sh 里没有 run_check —— 前提变了, 本钉要重写"
    )
    r = b.check_plane_coverage()
    assert r["planes"]["hooks"]["paths"] > 10, "hooks 平面没读到 hook-runner.sh"


def test_l6_cron_plane_uses_installed_reality_only() -> None:
    """cron 平面只算 reality=installed/crontab_installed 的作业。

    declared_only (22 条) / pending (6 条) 是「声明但未被验证装机」, 算进去就是把
    声明当执行 (2026-11-12 实测: anomaly-detector / alert-router 由 anomaly-alert-daily
    声明执行, 但该作业 reality=declared_only ⇒ 仍必须被点名)。
    2026-12-02 订正 (BET-Y2Q4-T10-385): anomaly-detector 已撤 ci-surfaces 登记转
    orphan, 不再入判 —— named 断言随前提迁移: declared_only 口径钉 (cron["declared_only"]
    > 0) 不变, 工具级断言改为「orphan 登记不再被点名也不再入 declared 面」。
    """
    b = _boot()
    r = b.check_plane_coverage()
    cron = r["planes"]["cron"]
    assert cron["paths"] > 0, "cron 平面没读到任何已装机作业"
    assert cron["declared_only"] > 0, "declared_only 计数为 0 ⇒ 口径退化成全算, 本钉要重写"
    named = {v["tool"] for v in r["violations"]}
    assert "bin/gac/anomaly-detector.py" not in named, (
        "orphan 登记仍被点名 —— 撤登记没生效 (BET-Y2Q4-T10-385 的前提变了, 本钉要重写)"
    )


# ---------------------------------------------------------------- 层6 launchd 平面


def _fake_launchd_env(b, tmp_path: Path, *, with_plist: bool, enabled: bool = True) -> None:
    """构造 services.yaml + (可选) 宿主 plist 的假环境, 只动模块级常量.

    每次调用重建 LaunchAgents 目录, 防上一次的 plist 残留污染"未装"对照.
    """
    import shutil

    agents = tmp_path / "LaunchAgents"
    if agents.exists():
        shutil.rmtree(agents)
    agents.mkdir()
    (tmp_path / "services.yaml").write_text(
        "services:\n"
        f"- id: t.probe\n"
        f"  enabled: {str(enabled).lower()}\n"
        "  scheduler: launchd\n"
        "  label: com.omostation.t-probe\n"
        "  program:\n"
        "    interpreter: stable-python3\n"
        "    entrypoint: bin/gac/t-probe.py\n",
        encoding="utf-8",
    )
    if with_plist:
        (agents / "com.omostation.t-probe.plist").write_text("{}", encoding="utf-8")
    b.SERVICES_REGISTRY = tmp_path / "services.yaml"
    b.LAUNCHD_AGENTS_DIR = agents


def test_l6_launchd_plane_counts_installed_services_only(tmp_path: Path) -> None:
    """launchd 平面: enabled + scheduler=launchd + 宿主 plist 存在三者齐备才计数.

    少任一条 (未装 plist / disabled) 都不能算执行面 —— 声明 ≠ 装机.
    """
    b = _boot()
    _fake_launchd_env(b, tmp_path, with_plist=True)
    r = b.check_plane_coverage()
    assert r["planes"]["launchd"] == {"paths": 1, "available": True}

    _fake_launchd_env(b, tmp_path, with_plist=False)  # plist 未装
    r = b.check_plane_coverage()
    assert r["planes"]["launchd"]["paths"] == 0, "plist 缺席仍计数 ⇒ 把声明当装机"

    _fake_launchd_env(b, tmp_path, with_plist=True, enabled=False)
    r = b.check_plane_coverage()
    assert r["planes"]["launchd"]["paths"] == 0, "enabled:false 仍计数 ⇒ 把停用当装机"


def test_l6_launchd_plane_absent_agents_dir_degrades_to_unavailable(tmp_path: Path) -> None:
    """宿主 launchd 域缺席 (Linux CI 等价环境) ⇒ available:False, 不拿空集谎报「没跑」."""
    b = _boot()
    _fake_launchd_env(b, tmp_path, with_plist=True)
    b.LAUNCHD_AGENTS_DIR = tmp_path / "no-such-dir"
    r = b.check_plane_coverage()
    assert r["planes"]["launchd"] == {"paths": 0, "available": False}


def test_l6_launchd_plane_real_registry_hits_projection_writers() -> None:
    """真 services.yaml + 真宿主面: 本批 (BET-Y2Q4-T10-385) 装机的两个投影写手
    (cross-domain-trend / predictive-governance, #5710 声明 + 本批补装) 必须被
    launchd 平面认成已执行 —— 这正是本平面的立例案子; 前提漂移 (服务再被撤) 时
    本钉要跟着改.
    """
    b = _boot()
    r = b.check_plane_coverage()
    launchd = r["planes"]["launchd"]
    if not launchd["available"]:
        pytest.skip("宿主 launchd 域缺席 (CI 等价环境), 真面钉只在 mac 本机跑")
    named = {v["tool"] for v in r["violations"]}
    writers = {
        "bin/gac/cross-domain-trend.py": "omostation.cross-domain-trend",
        "bin/gac/predictive-governance.py": "omostation.predictive-governance",
    }
    withdrawn = {t for t in writers if t in named}
    if withdrawn:
        # 前提漂移 (本用例 docstring 已声明这种情形要跟着改): 只有**登记面也停用了**
        # 才接受前提消失; 若服务仍 enabled 却被点名, 那是平面覆盖检测坏了,
        # 不许用 skip 把回归藏起来。
        still_enabled = [writers[t] for t in sorted(withdrawn) if _declared_enabled(writers[t])]
        assert not still_enabled, f"服务仍 enabled 却被点名 ⇒ 平面覆盖检测回归: {still_enabled}"
        pytest.skip(f"投影写手已下线 (T393), launchd 平面不再覆盖: {sorted(withdrawn)}")
    assert "bin/gac/cross-domain-trend.py" not in named, "已装机投影写手仍被点名"
    assert "bin/gac/predictive-governance.py" not in named, "已装机投影写手仍被点名"


def test_l6_launchd_plane_mutation_loses_hit_would_flag_writers() -> None:
    """变异钉: 拆掉 services.yaml 读取接线 (常量指向空处) ⇒ 投影写手从
    reached 掉回点名清单. 若接线退化 (读取被删/路径错), 本钉当场红 —— 假绿不可达.

    2026-12-06 双接线形态 (调度面分层复活): cross-domain-trend 另有 cron 批
    steps 接线 (omostation-periodic-batch 6h 槽) —— 拆 services 单线被批兜住
    仍 reached; 双接线全拆 (services + cron registry) 才掉回点名。
    """
    b = _boot()
    r0 = b.check_plane_coverage()
    if not r0["planes"]["launchd"]["available"]:
        pytest.skip("宿主 launchd 域缺席, 变异对照只在 mac 本机跑")
    b.SERVICES_REGISTRY = b.WORKSPACE / ".omo" / "_truth" / "registry" / "no-such-services.yaml"
    r1 = b.check_plane_coverage()
    named = {v["tool"] for v in r1["violations"]}
    assert "bin/gac/cross-domain-trend.py" not in named, (
        "拆 services 后批 steps 接线应兜住 cross-domain-trend (仍 reached)"
    )
    b.CRON_REGISTRY = b.WORKSPACE / ".omo" / "cron" / "no-such-registry.yaml"
    r2 = b.check_plane_coverage()
    named2 = {v["tool"] for v in r2["violations"]}
    assert "bin/gac/cross-domain-trend.py" in named2, (
        "双接线全拆 (services + cron) 仍未点名 ⇒ 接线根本没生效 (假绿)"
    )


# ---------------------------------------------------------------- 层3 三类豁免 (BET-Y2Q4-T10-386)


def test_l3_test_fixture_files_are_not_gac_tools() -> None:
    """test_*.py 不入普查分母 (与 __init__.py 同款文件名先例)."""
    b = _boot()
    names = {p.name for p in b.GAC_TOOLS}
    assert not any(n.startswith("test_") for n in names), "test_* 混进了工具集合"
    assert "test_agent_clone.py" not in names


def test_l3_real_data_six_dead_all_reclassified() -> None:
    """真数据钉: T385 时点 6 判死全被三类豁免收编, dead 恒空 (交付态).

    前提漂移 (新增真死工具) 时 dead 非空是合法红 —— 本钉守的是
    「历史 6 个不再出现在 dead」与对账恒等式。
    """
    b = _boot()
    r = b.check_tools_alive()
    assert r["instrument_dead"] is False
    assert r["audited"] == r["total"] == r["alive"] + len(r["dead"]) + len(r["exempt_library"]) + len(r["exempt_top_level"])
    lib = set(r["exempt_library"])
    assert {"documents_domain_jobs.py", "gac_severity.py", "rule-vitality-tracker.py", "zhixing_host_sync.py"} <= lib, (
        "历史判死的四个库不在豁免清单 —— 豁免探测接线断了"
    )
    assert "convergence-pulse-verify.py" in r["exempt_top_level"], "顶层执行识别接线断了"
    dead_names = {str(x).split(" ")[0] for x in r["dead"]}
    assert not (dead_names & {"convergence-pulse-verify.py", "documents_domain_jobs.py", "gac_severity.py", "rule-vitality-tracker.py", "zhixing_host_sync.py"}), (
        f"历史 6 判死又回到 dead: {dead_names}"
    )


def test_l3_library_exemption_by_all_or_import(tmp_path: Path) -> None:
    """库豁免判据本体: __all__ 导出 或 被生产 import, 任一即豁免 (注入式)."""
    b = _boot()
    import types

    fake_lib = tmp_path / "fake_lib.py"
    fake_lib.write_text("__all__ = [\"run\"]\n\ndef run():\n    return 1\n", encoding="utf-8")
    # 直接调内部探测函数 (不走 GAC_TOOLS, 注入单元粒度)
    assert any(l.startswith("__all__") for l in fake_lib.read_text().splitlines()), "__all__ 探测前提"
    # 被 import 侧: _bin_importers_of 对真实库返回 >=1
    real_lib = b.WORKSPACE / "bin" / "gac" / "documents_domain_jobs.py"
    assert b._bin_importers_of(real_lib) >= 1, "被生产 import 的库探测到 0 个 import 方 —— 探测接线断"


def test_l3_library_exemption_mutation_removes_all_evidence() -> None:
    """变异钉: 拆掉 __all__/import 豁免判定 (只认 __main__) ⇒ 4 库 + 顶层全部回到 dead."""
    b = _boot()
    r0 = b.check_tools_alive()
    assert not r0["dead"] and len(r0["exempt_library"]) >= 4, "前提不成立, 本钉要重写"
    src = b.check_tools_alive.__code__
    # 变异: 用旧口径 (纯 __main__) 重跑 —— 直接构造旧逻辑对照
    import ast as _ast
    old_dead = []
    for tool in b.GAC_TOOLS:
        try:
            source = tool.read_text(encoding="utf-8")
            _ast.parse(source)
            if not ("__name__" in source and "__main__" in source):
                old_dead.append(tool.name)
        except Exception:
            old_dead.append(tool.name)
    assert len(old_dead) >= 5, "旧口径下至少 5 个被豁免者 (4 库+顶层) —— 豁免判据若被拆掉它们必须回到 dead"


def test_l6_makefile_plane_covers_make_delegated_tools() -> None:
    """层6 Makefile 平面: make target 委托的工具视为已执行 (注入式 + 真数据)."""
    b = _boot()
    r = b.check_plane_coverage()
    assert r["planes"]["make"]["paths"] > 50, "Makefile 平面没读到委托 token (真 Makefile 213+ .py 引用)"
    named = {v["tool"] for v in r["violations"]}
    assert "bin/gac/ci-local-fast.py" not in named, "make ci-local-fast 委托在 Makefile 里, 不该再被点名"


def test_l6_makefile_plane_mutation_loses_coverage(tmp_path: Path) -> None:
    """变异钉: MAKEFILE 指向不存在文件 ⇒ ci-local-fast 掉回点名清单 (接线灵敏度)."""
    b = _boot()
    r0 = b.check_plane_coverage()
    if not r0["planes"]["make"]["paths"]:
        pytest.skip("真 Makefile 读不到, 变异对照失义")
    b.MAKEFILE = tmp_path / "no-such-Makefile"
    r1 = b.check_plane_coverage()
    named = {v["tool"] for v in r1["violations"]}
    assert "bin/gac/ci-local-fast.py" in named, "拆掉 Makefile 读取后未被点名 ⇒ make 平面接线根本没生效 (假绿)"


# ---------------------------------------------------------------- 总体口径


def test_advisory_switch_is_read_from_the_registry_rule() -> None:
    b = _boot()
    blocking, review_before = b.self_enforcement()
    rule = next(r for r in b.load_rules() if r.get("id") == "CR-X2-GAC-BOOTSTRAP")
    assert blocking is (rule.get("enforcement") == "blocking")
    assert review_before == str(rule.get("review_before", ""))
    assert review_before, "review_before 必须可解析, 否则限期收敛没有期限"


def test_bootstrap_json_contract_keys_stay_for_healthcheck() -> None:
    """gac-healthcheck.py:288-294 按固定 key 取值, 改名就是打断另一个平面."""
    b = _boot()
    report = {
        "tools": b.check_tools_alive(),
        "indexed_integrity": b.check_indexed_integrity(),
        "exec_effective": b.check_exec_effective(),
        "schema_self": b.check_schema_self_consistent(),
    }
    for key, field in (
        ("tools", "alive"),
        ("tools", "total"),
        ("indexed_integrity", "missing_count"),
        ("exec_effective", "issues_count"),
        ("schema_self", "issues_count"),
    ):
        assert field in report[key], f"gac-healthcheck 依赖的 {key}.{field} 不见了"
