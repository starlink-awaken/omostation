"""架构健康度周报：检查器失败/文件缺席不得折叠成「0」。

缺陷（2026-11-10 实测）：
1. `dim_anticorrosion` 调的是 `meta-doctor.py --workspace . --json`，而 meta-doctor
   **没有 `--json`**（只有 --workspace/--reference-root/--refs-only）⇒ 每次都 argparse
   报错 ⇒ `_run_check` 折叠成 default ⇒ `drift=0`。实测周报长期印 `drift=0`。
   而且它读的字段 `drift_count` 在 meta-doctor 的输出里**根本不存在**（真值在
   `summary` 里），就算命令跑通也仍是 0 —— 双重坏。
2. `dim_operations` 在 system.yaml 缺席时返回 `{online:0,total:0,error:...}`，而
   `to_markdown` 只读 online/total/ratio ⇒ 印成 `0/0 在线 (0%)`，读起来像
   「所有 daemon 都挂了」，实际是「文件没物化」。system.yaml 是 gitignored 的，
   任何干净检出都拿不到它。

判据自证：把 `dim_anticorrosion` 的默认值改回 `{}`、或把 `--json` 加回去，
对应用例当场红。
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin/arch-health-meter.py"


def _load(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "arch_health_meter_under_test",
        SCRIPT,
        loader=importlib.machinery.SourceFileLoader("arch_health_meter_under_test", str(SCRIPT)),
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_meta_doctor_invocation_has_no_json_flag(monkeypatch):
    """meta-doctor.py 没有 --json；多传会让它 argparse 报错、整维恒 0。"""
    module = _load(monkeypatch)
    seen = []

    def fake(cmd, default=None):
        seen.append(cmd)
        return {"summary": {}}

    module._run_check = fake
    module.dim_anticorrosion()

    assert seen, "dim_anticorrosion 未调用任何子检查"
    assert "--json" not in seen[0], f"meta-doctor 不接受 --json: {seen[0]}"


def test_anticorrosion_failure_is_unavailable_not_zero(monkeypatch):
    module = _load(monkeypatch)
    module._run_check = lambda cmd, default=None: default  # 子检查全失败

    data = module.dim_anticorrosion()

    assert data["meta_doctor_available"] is False
    assert data["meta_doctor_drift_count"] is None, "检查器失败被折叠成 0 —— 假绿"
    assert data["meta_doctor_error"]


def test_anticorrosion_reads_summary_fields(monkeypatch):
    module = _load(monkeypatch)

    def fake(cmd, default=None):
        if "meta-doctor" in cmd:
            return {"summary": {"stale_beats": 2, "absent_beats": 4, "dead_refs": 1}}
        return "PASS"

    module._run_check = fake
    data = module.dim_anticorrosion()
    assert data["meta_doctor_available"] is True
    assert data["meta_doctor_drift_count"]


def test_markdown_surfaces_absent_operations_instead_of_zero(monkeypatch):
    module = _load(monkeypatch)
    report = {
        "scene": {"total": 0, "by_lifecycle": {}},
        "architecture": {"sfop_ok": False, "chain_ok": True},
        "evolution": {"done": 1, "total": 2, "ratio": 0.5, "done_30d": 0},
        "operations": {"online": 0, "total": 0, "ratio": 0.0,
                       "error": "system.yaml missing"},
        "anti_corrosion": {"meta_doctor_drift_count": 0,
                           "meta_doctor_available": True,
                           "ssot_guardian_clean": True},
        "perception": {"skill_count": 0, "workflow_count": 0, "silent_workflows": 0},
    }

    md = module.to_markdown(report)

    assert "system.yaml missing" in md, "缺席被渲染成 0/0 在线 —— 读起来像全部宕机"
    assert "0/0 在线" not in md


def test_markdown_surfaces_unavailable_anticorrosion(monkeypatch):
    module = _load(monkeypatch)
    report = {
        "scene": {"total": 0, "by_lifecycle": {}},
        "architecture": {"sfop_ok": True, "chain_ok": True},
        "evolution": {"done": 1, "total": 2, "ratio": 0.5, "done_30d": 0},
        "operations": {"online": 0, "total": 0, "ratio": 0.0, "error": "system.yaml missing"},
        "anti_corrosion": {"meta_doctor_drift_count": None,
                           "meta_doctor_available": False,
                           "meta_doctor_error": "meta-doctor 未产出 JSON（命令失败或超时）",
                           "ssot_guardian_clean": False},
        "perception": {"skill_count": 0, "workflow_count": 0, "silent_workflows": 0},
    }

    md = module.to_markdown(report)

    assert "不可用" in md
    assert "drift=None" not in md


def _report(**overrides):
    base = {
        "scene": {"total": 0, "by_lifecycle": {}},
        "architecture": {"sfop_ok": True, "chain_ok": True},
        "evolution": {"done": 1, "total": 2, "ratio": 0.5, "done_30d": 0},
        "operations": {"online": 0, "total": 0, "ratio": 0.0, "error": None},
        "anti_corrosion": {"meta_doctor_drift_count": 0,
                           "meta_doctor_available": True,
                           "ssot_guardian_clean": True},
        "perception": {"skill_count": 0, "workflow_count": 0, "silent_workflows": 0},
    }
    base.update(overrides)
    return base


def test_markdown_surfaces_absent_scene_cards(monkeypatch):
    module = _load(monkeypatch)
    report = _report(scene={"total": 0, "by_lifecycle": {},
                            "error": "docs/scene-cards/ missing"})

    md = module.to_markdown(report)

    assert "docs/scene-cards/ missing" in md, "缺席被渲染成 0 cards —— 读起来像一张都没有"
    assert "0 cards" not in md


def test_markdown_surfaces_missing_ledger(monkeypatch):
    module = _load(monkeypatch)
    report = _report(evolution={"total": 0, "done": 0, "ratio": 0.0,
                                "done_30d": 0, "error": "ledger missing"})

    md = module.to_markdown(report)

    assert "ledger missing" in md, "台账缺席被渲染成 0/0 —— 读起来像没有 BET"
    assert "0/0 bet done" not in md


def test_perception_silent_workflows_uses_real_checker(monkeypatch):
    """感知维度的 silent_workflows 必须来自真检测, 不是写死的 0。

    缺陷（2026-12-07 实测）：`dim_perception` 一直 `return {"silent_workflows": 0}`,
    而 `bin/gac/check-silent-workflows.py --json` 能算出真值 —— 周报长期印 `silent=0`,
    与真检测同形的假读数（本文件主题的另一实例）。
    """
    module = _load(monkeypatch)
    seen = []

    class _Result:
        returncode = 0
        stdout = '{"warn_count": 3}'
        stderr = ""

    def fake_run(cmd, **kwargs):
        seen.append(cmd)
        return _Result()

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    data = module.dim_perception()

    assert seen, "dim_perception 未调用 silent-workflow 检测器"
    assert any("check-silent-workflows.py" in str(part) for part in seen[0]), seen[0]
    assert data["silent_workflows"] == 3, "检测器读数未进指标 —— 写死 0 的假绿"


def test_perception_silent_workflows_fails_soft(monkeypatch):
    """检测器失败/输出不可解析 ⇒ 退回 0, 不抛异常 (fail-soft 与改写死同值, 但不再撒谎)。"""
    module = _load(monkeypatch)

    class _Result:
        returncode = 2
        stdout = ""
        stderr = "boom"

    monkeypatch.setattr(module.subprocess, "run", lambda cmd, **kw: _Result())
    assert module.dim_perception()["silent_workflows"] == 0

    class _Bad:
        returncode = 0
        stdout = "not json"
        stderr = ""

    monkeypatch.setattr(module.subprocess, "run", lambda cmd, **kw: _Bad())
    assert module.dim_perception()["silent_workflows"] == 0


def test_week_mode_does_not_fabricate_trend(monkeypatch):
    """周报的「趋势」节不得写死断言 —— 本工具从不采集上周快照。

    原实现写死三句（「多数维度持平, 自动化采集稳定」/「关注防腐 drift 增长」/
    「建议: 下周关注 进化 done 速率」），读起来像读数, 实际凭空编造。
    """
    module = _load(monkeypatch)
    md = module.to_markdown(_report(), week=True)

    assert "无上周快照" in md, "没明说没有数据 ⇒ 读者会把它当读数"
    assert "多数维度持平" not in md and "自动化采集稳定" not in md, (
        "写死的趋势断言又回来了"
    )


def test_scene_dimension_uses_canonical_parser(monkeypatch):
    """场景维必须走规范解析器 —— 手写 `^---` frontmatter 正则读出 0/70。

    场景卡是没有行首 `---` 的 YAML 文档（`---` 在尾部当分隔符），规范解析器
    `lib/scene_card_document.load_scene_card_document` 用 `yaml.safe_load_all`
    能读 70/70；手写正则一张都读不到，周报长期印 `0 cards`。
    """
    module = _load(monkeypatch)
    data = module.dim_scene()

    assert "error" not in data, data
    assert data["total"] > 0, "场景维读出 0 —— 手写 frontmatter 正则又回来了"
    assert "supervised" in data["by_lifecycle"], data


def test_perception_skill_count_is_file_count_not_prose_regex(monkeypatch, tmp_path):
    """感知维的 skill 数必须来自文件计数, 不是 INDEX.md 的散文正则。

    原实现 `re.search(r"共\\s*(\\d+)\\s*个\\s*skills", INDEX.md)`：INDEX.md 由本仓
    之外的 generator 产出, 措辞一漂移正则就静默不匹配 ⇒ 读数退回 `0 skills`
    （与「一个 skill 都没有」同形的假零）。

    判据自证：装置里 INDEX 散文写 999、磁盘上只有 1 个 SKILL.md —— 散文实现会印
    999, 文件计数实现印 1。改回散文正则 ⇒ 本用例当场红。
    """
    module = _load(monkeypatch)
    skills = tmp_path / ".agents" / "skills"
    (skills / "demo").mkdir(parents=True)
    (skills / "demo" / "SKILL.md").write_text("# demo\n", encoding="utf-8")
    (skills / "INDEX.md").write_text(
        "# Skills Index\n\n> 自动生成，共 999 个 skills\n", encoding="utf-8"
    )
    monkeypatch.setattr(module, "WS", tmp_path)

    data = module.dim_perception()

    assert data["skill_count"] == 1, data


def test_perception_reports_unavailable_when_skills_plane_absent(monkeypatch, tmp_path):
    """.agents/skills 缺席必须报不可用, 不得折叠成 `0 skills`。"""
    module = _load(monkeypatch)
    monkeypatch.setattr(module, "WS", tmp_path)

    data = module.dim_perception()

    assert data["error"], data
    assert "skills" in data["error"], data
