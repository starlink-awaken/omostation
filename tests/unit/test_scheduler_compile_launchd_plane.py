"""scheduler-compile 的 launchd 平面 shadow 段 (T16-01) 与 label 解析契约."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

WORKSPACE = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "scheduler_compile", WORKSPACE / "bin" / "scheduler-compile.py"
)
assert _spec and _spec.loader
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)


def _reg():
    import yaml

    m = {}
    for doc in yaml.safe_load_all((WORKSPACE / ".omo" / "cron" / "registry.yaml").read_text(encoding="utf-8")):
        if isinstance(doc, dict):
            m.update(doc)
    return m


def test_every_active_launchd_entry_resolves_to_an_installed_label() -> None:
    """全部 active launchd 登记必须能解析到一个真实已安装的 label。

    这是 T16-01 升 warning 的前置条件: 命中率不到 100% 时判据不成立, 会立刻产生
    假阳性。2026-09-29 前仅 7/17 —— 9 条 resident-launchd-* 的真实前缀是 com.l4. 而非
    com.omostation., 另 1 条 zhixing-host-drift-hourly-active 的 label 丢了后缀。
    """
    import plistlib

    la = Path.home() / "Library" / "LaunchAgents"
    controlled = WORKSPACE / "runtime" / "cron"
    installed = set()
    corrupt: dict[str, str] = {}

    def _scan(directory: Path) -> None:
        for p in directory.glob("com.*.plist"):
            try:
                installed.add(plistlib.loads(p.read_bytes()).get("Label", p.stem))
            except Exception as exc:  # noqa: BLE001
                # 2026-09-30: 原实现是 `continue` —— 于是**损坏的 plist 被当成「不存在」**,
                # 与「确实没装」混为一谈。本机 57 个 plist 里有 47 个被覆写成裸 JSON
                # ProgramArguments, launchd 根本无法加载, 而这个测试当时只把它们算作
                # "missing"。损坏是另一种状态, 必须显式报出, 否则一次批量覆写事故
                # 在断言里长得跟「还没部署」一模一样。
                corrupt[p.stem] = f"{type(exc).__name__}: {exc}"

    # launchd 平面的登记由两种形态满足:
    #   1. 已安装 agent  ~/Library/LaunchAgents/<label>.plist
    #   2. 受控观测产物  runtime/cron/<label>.plist (仓内跟踪, 不安装)
    # 原实现只看 (1), 于是 5 个「受控观测」被误判为缺失。
    _scan(la)
    _scan(controlled)

    # 期望存在的 label 对应的文件若是损坏的, 直接判失败 —— 不允许降级成 "missing"
    expected = {
        (j.get("label") or f"com.omostation.{j['name']}")
        for j in _reg()["jobs"]
        if "launchd" in (j.get("planes") or []) and j.get("status", "active") == "active"
    }
    broken_expected = sorted(expected & set(corrupt))
    assert not broken_expected, "以下 label 的 plist 文件存在但无法解析(损坏, 非缺失):\n" + "\n".join(
        f"  {label}: {corrupt[label]}" for label in broken_expected
    )

    jobs = _reg()["jobs"]
    entries = [j for j in jobs if "launchd" in (j.get("planes") or []) and j.get("status", "active") == "active"]
    if not entries:
        # T393 下线潮 (2026-12-05) 把整个 launchd 面退役: 22 条全数
        # proposed + declared_only。本用例是**部署复核**, 没有对象时 skip
        # 而不是 fail —— 但先把「退役编码统一」钉住, 免得 skip 变成纯放弃。
        # 将来若重新启用, entries 非空即自动恢复上面那套原判据。
        launchd = [j for j in jobs if "launchd" in (j.get("planes") or [])]
        # 2026-12-06 retired 枚举转正 (#5816 后续): 退役正规编码为
        # retired+declared_only (proposed 回归「待装机」本义), 同日
        # 分层复活批 (cron-6h/nightly 等) 亦 retired 化原独立行条目。
        off_encoding = [
            f"{j['name']}={j.get('status')}/{j.get('reality')}"
            for j in launchd
            if (j.get("status"), j.get("reality")) not in (
                ("proposed", "declared_only"),
                ("retired", "declared_only"),
            )
        ]
        assert not off_encoding, (
            "launchd 面无 active 条目, 但退役编码不统一 (应全为 proposed/retired+declared_only): "
            + ", ".join(off_encoding)
        )
        pytest.skip("launchd 面已整体退役 (T393, 2026-12-05) —— 无 active 条目, 部署复核无对象")

    missing = []
    for j in entries:
        label = j.get("label") or f"com.omostation.{j['name']}"
        if label not in installed:
            missing.append(f"{j['name']} -> {label}")
    assert not missing, "以下 launchd 登记既无已安装 agent 也无 runtime/cron 受控产物:\n" + "\n".join(
        missing
    )


def _controlled_plists() -> set[str]:
    return {p.stem for p in (WORKSPACE / "runtime" / "cron").glob("com.*.plist")}


def _authorization_criterion():
    """授权口径的判据本体在 `tests/unit/gac/`（BET-Y2Q4-T10-369）。

    本文件整体含 host 态用例（读 `~/Library/LaunchAgents`），进不了 CI；判据本体
    放在 gac 面才有 CI 可见性。这里按文件路径加载同一份实现，避免两处规则各写一遍。
    """
    import importlib.util

    path = WORKSPACE / "tests" / "unit" / "gac" / "test_scheduler_launchd_registry_authorization.py"
    spec = importlib.util.spec_from_file_location("t369_launchd_authorization", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_active_launchd_entries_are_authorized_by_services_registry() -> None:
    """active 的 launchd 登记必须在声明面收录；未授权但在跑的必须归在册债条名下。

    2026-11-29 口径更正（BET-Y2Q4-T10-369）：原实现要求「未授权 ⇒ 应降级为 proposed」，
    但登记面的 `reality/status` 归 `scheduler-compile --sync-reality` 归口（installed ⇒ active，
    与 i2 不变式同口径），且 T10-359 已用该通道把这三条对齐实测。机器实装事实与声明授权
    事实是两个面，判据不判谁对，只要求「未授权但在跑」落到某条在册债条名下 —— 否则静默。
    """
    mod = _authorization_criterion()
    mod.test_active_launchd_entries_are_declared_in_services_registry()
    mod.test_unauthorized_active_launchd_entries_are_owned_by_a_registered_debt()


def test_explicit_label_field_overrides_synthesis() -> None:
    """显式 label 字段优先于合成 —— 合成只是缺省值, 不是判据。"""
    d = _reg()
    explicit = {j["name"]: j["label"] for j in d["jobs"] if j.get("label")}
    assert explicit, "登记源中应存在显式 label 字段"
    for name, label in explicit.items():
        assert label != f"com.omostation.{name}", f"{name} 的显式 label 与合成值相同, 该字段无必要"


def test_shadow_segment_never_blocks_the_gate() -> None:
    """shadow 阶段 launchd 段不得影响 crontab 的 ok 判定 (ADR-0457 三段式)。

    安装态由 `compile_crontab(_load_jobs())` 注入 —— 原实现直接跑 `crontab -l`,
    于是本用例的 `ok` 取决于**本机 crontab 是否与登记同步** (2026-11-02 实测
    `drift_count=17`), 那是 host 状态而不是被测逻辑 (AGENTS.md §7「hermetic 测试
    泄漏 host 状态」)。注入后 `ok` 只由「登记 ↔ 编译产物」决定, launchd 段是否
    block 成为唯一变量; 展开用生产侧的 `_expand_workspace`, 不在测试里另写一份。
    """
    installed = [sc._expand_workspace(line) for line in sc.compile_crontab(sc._load_jobs())]
    assert installed, "编译产物为空 —— 尺没命中，不得当作通过"
    res = sc.check_drift(installed_lines=installed)
    assert res["ok"] is True, f"crontab 口径应保持通过: {res}"
    ld = res["launchd"]
    assert ld["mode"] == "shadow"
    assert ld["blocks_gate"] is False


def test_launchd_bidirectional_drift_structure() -> None:
    """T16-01: 校验 launchd 平面双向差集完整性 (missing_installed 与 undeclared_installed)."""
    res = sc.check_drift()
    ld = res["launchd"]
    assert "missing_installed_count" in ld
    assert "missing_installed" in ld
    assert "undeclared_installed_count" in ld
    assert "undeclared_installed_sample" in ld
    assert ld["missing_installed_count"] == 0, f"所有 active 登记均应已安装: {ld['missing_installed']}"


def _installed_from_registry() -> list[str]:
    """登记源的编译产物 (= 一台与登记完全同步的机器的 crontab)。"""
    return [sc._expand_workspace(line) for line in sc.compile_crontab(sc._load_jobs())]


def _known_orphan_patterns() -> list[str]:
    return [str(k) for k in _reg().get("known_orphans", []) if k]


def test_full_line_comparison_sees_a_drift_hidden_past_the_old_truncation() -> None:
    """BET-Y2Q4-T10-291 反例: 差异落在第 120 字符之后的漂移必须被判定出来。

    旧实现把两侧比对键都截到 120 字符, 于是「原行 vs 只在 120 之后不同的行」在
    尺上逐字相同 —— `ok=True / drift=0 / orphan=0`, 一条真漂移完全隐形。这里把
    前提**自己断言出来** (`base[:120] == mutated[:120]` 且两者不等), 所以本用例
    测的是判定本身, 不是截断的副作用。
    """
    installed = _installed_from_registry()
    assert installed, "编译产物为空 —— 尺没命中，不得当作通过"
    baseline = sc.check_drift(installed_lines=installed)
    assert baseline["ok"] is True, f"前提不成立: 编译产物自身应零漂移 {baseline}"

    patterns = _known_orphan_patterns()
    candidates = [
        line
        for line in installed
        if len(sc._normalize_interpreter(line)) > 120
        and not any(p in sc._normalize_interpreter(line) for p in patterns)
    ]
    assert candidates, "登记源需至少一条 >120 字符且不被 known_orphans 覆盖的行，否则反例无从构造"
    base = candidates[0]
    mutated = sc._normalize_interpreter(base)[:120] + "MUTATED" + sc._normalize_interpreter(base)[120:]
    assert mutated[:120] == sc._normalize_interpreter(base)[:120]
    assert mutated != sc._normalize_interpreter(base), "构造不满足「仅在 120 之后不同」的前提"

    res = sc.check_drift(installed_lines=[mutated if line == base else line for line in installed])
    assert res["ok"] is False, f"截断塌缩复发: 120 字符之后的漂移被判成通过 {res}"
    assert res["drift_count"] >= 1, f"登记的原始行在安装态中缺席，应计入 drift: {res}"
    assert res["orphan_count"] >= 1, f"未登记的变异行应计入 orphan: {res}"


def test_full_line_comparison_keeps_a_synced_machine_green() -> None:
    """BET-Y2Q4-T10-291 正例: 整行比对不得把归一化等价 (解释器写法、$HOME/Workspace) 判成漂移。

    取消截断同时保留了 `_normalize_interpreter` / `_expand_workspace` /
    harness-cron 改写三段归一化 —— 语义相同的两种写法仍须可比。
    """
    installed = _installed_from_registry()
    res = sc.check_drift(installed_lines=installed)
    assert res["ok"] is True, f"登记 ↔ 编译产物整行应逐条相等: {res}"
    assert res["drift_count"] == 0 and res["orphan_count"] == 0


def test_known_orphan_count_counts_lines_not_truncated_keys() -> None:
    """BET-Y2Q4-T10-291 欠计反例: 5 条仅 120 字符之后不同的安装行必须计成 5 而不是 1。

    `known_orphan_count` 是给 principal 看的债务条数; 按截断键计数会把同族多条
    折叠成一条, 于是「债务只减不增」的 shrink_only 判断建立在欠计数字上。
    """
    patterns = _known_orphan_patterns()
    assert patterns, "登记源应有 known_orphans，否则本用例测不到计数口径"
    p = min(patterns, key=len)
    stem = f"5 3 * * * bash scripts/{p}/x"
    norm_stem = sc._normalize_interpreter(stem)
    assert len(norm_stem) <= 120, f"known_orphans 模式过长，无法把差异推到 120 之后: {p!r}"
    filler = "x" * (120 - len(norm_stem))
    injected = [stem + filler + f"/role-{i:02d}.log" for i in range(5)]
    assert len({sc._normalize_interpreter(line)[:120] for line in injected}) == 1, (
        "构造不满足「差异全部落在 120 之后」的前提"
    )
    assert len(set(injected)) == 5

    res = sc.check_drift(installed_lines=_installed_from_registry() + injected)
    assert res["drift_count"] == 0, f"注入行不影响登记侧缺失判定: {res}"
    assert res["orphan_count"] == 0, f"5 条注入行都应命中 known_orphans: {res}"
    assert res.get("known_orphan_count") == 5, f"已知债按整行计数: {res}"


# --- BET-Y2Q4-T10-368: C5 声明排程 vs 安装排程 (shadow) -------------------


def _launchd_registry_entry(**overrides) -> dict:
    entry = {
        "name": "demo",
        "label": "com.omostation.demo",
        "schedule": "23 * * * *",
        "planes": ["launchd"],
        "status": "active",
        "reality": "installed",
        "command": "/bin/demo",
    }
    entry.update(overrides)
    return entry


def _install_launchd_plist(home: Path, label: str, payload: dict) -> None:
    import plistlib

    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    (agents / f"{label}.plist").write_bytes(plistlib.dumps(payload))


def test_c5_reports_declared_schedule_without_repeat_trigger(tmp_path, monkeypatch) -> None:
    """声明了排程而安装侧只有 RunAtLoad ⇒ 必须被 C5 报出来。

    前四项判据 (C1 label 差集 / C2 可解析性 / C3 目标存在 / C4 env 差集)
    都不比对排程, 于是「声明了排程但从此不再被触发」能长期静默 ——
    本机实测 com.omostation.zhixing-host-drift 正是这一形状。
    """
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    _install_launchd_plist(tmp_path, "com.omostation.demo", {
        "Label": "com.omostation.demo",
        "RunAtLoad": True,
        "ProgramArguments": ["/bin/demo"],
    })

    res = sc.check_launchd_plane([_launchd_registry_entry()])
    assert res["schedule_not_installed_count"] == 1, f"C5 未报出排程差: {res}"
    entry = res["schedule_not_installed"][0]
    assert entry["label"] == "com.omostation.demo"
    assert entry["declared"] == "23 * * * *"
    assert entry["installed_kind"] == "run_at_load"
    # C5 留在 shadow 面: 只报告, 不参与 ok 判定 (ADR-0457 三段式)
    assert res["blocks_gate"] is False
    assert res["mode"] == "shadow"


def test_c5_ignores_jobs_with_installed_repeat_trigger(tmp_path, monkeypatch) -> None:
    """安装侧有重复触发形态的作业不得被 C5 误报。"""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    _install_launchd_plist(tmp_path, "com.omostation.demo", {
        "Label": "com.omostation.demo",
        "StartInterval": 3600,
        "ProgramArguments": ["/bin/demo"],
    })

    res = sc.check_launchd_plane([_launchd_registry_entry()])
    assert res["schedule_not_installed_count"] == 0, f"误报排程差: {res}"


def test_c5_ignores_entries_without_declared_schedule(tmp_path, monkeypatch) -> None:
    """登记没声明排程的作业不参与排程判定。"""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    _install_launchd_plist(tmp_path, "com.omostation.demo", {
        "Label": "com.omostation.demo",
        "RunAtLoad": True,
        "ProgramArguments": ["/bin/demo"],
    })

    res = sc.check_launchd_plane([_launchd_registry_entry(schedule="")])
    assert res["schedule_not_installed_count"] == 0, f"无声明排程却进了差集: {res}"


def test_c5_does_not_invent_drift_for_unreadable_plist(tmp_path, monkeypatch) -> None:
    """plist 读不到 ⇒ 未知, 不臆断成「没有排程」。"""
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    # 不安装任何 plist

    res = sc.check_launchd_plane([_launchd_registry_entry()])
    assert res["schedule_not_installed_count"] == 0, f"读不到被当成没有排程: {res}"


def test_c5_criterion_is_absent_before_the_change() -> None:
    """判据自证: C5 判据必须真的在跑, 而不是「查不到就绿」。

    旧实现没有 C5, `schedule_not_installed_count` 这个键根本不存在 ——
    若某天有人把 C5 的循环删空, 键仍会存在但恒为 0, 那才是静默失效。
    """
    res = sc.check_launchd_plane([_launchd_registry_entry()])
    assert "schedule_not_installed" in res, "C5 判据键缺失"
    assert isinstance(res["schedule_not_installed"], list)
    assert res["schedule_not_installed_count"] == len(res["schedule_not_installed"])


