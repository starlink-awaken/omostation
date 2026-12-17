"""tests/unit 的 host 字面量只准留在声明过的合法位置 (BET-Y2Q4-T10-245 / ADR-0456 B4b 前置).

尺：全量递归扫 `tests/unit/**/*.py` 找本机主目录绝对路径 (HOST_LITERAL)，不挑文件。
针从运行时 `Path.home()` 派生，不写字面量 —— 本文件因此不含真实用户名，
同时仍能点名「谁把本机主目录写回 tests/unit」。
本用例钉住终态，挡三类漂移：新增 host 字面量、把脱敏用例的输入前提「顺手清理」掉、
以及镜像用例退回写字面量而不是从 registry / home 派生。
"""
from pathlib import Path

TESTS_UNIT = Path(__file__).resolve().parent
# 运行时派生而非字面量：写成拼接/派生后本文件仍留在被扫集合内 ——
# 谁在这里加字面量，当场自曝。
HOME = Path.home()
HOST_LITERAL = str(HOME)

# 脱敏后 tests/unit 不该出现任何本机主目录绝对路径。旧终态里那 8 处「合法位点」
# 已随脱敏改成 `~` 派生，不再是命中项；反向钉住见
# test_desensitized_canaries_still_present_and_in_the_right_shape。
LEGITIMATE_HITS = frozenset()

MIRROR_TESTS = (
    "test_agent_cell_semantic_scheduler.py",
    "test_reference_cell_direct_local_schedule.py",
)


def _hits(root: Path) -> frozenset:
    found = set()
    for path in sorted(root.rglob("*.py")):
        if not path.is_file():
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if HOST_LITERAL in line:
                found.add((path.name, number))
    return frozenset(found)


def test_detector_is_not_a_no_op(tmp_path):
    """合成违规样本自证：检测器必须点名它，否则「0 命中」可能只是压根没命中。"""
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "bad.py").write_text(
        f'X = Path("{HOST_LITERAL}/Workspace")\n', encoding="utf-8"
    )
    assert _hits(tmp_path) == frozenset({("bad.py", 1)})


def test_host_literals_are_confined_to_declared_legitimate_sites():
    assert _hits(TESTS_UNIT) == LEGITIMATE_HITS


def test_legitimate_sites_still_present_and_in_the_right_shape():
    """反向钉住：删掉这些 canary ⇒ 当场红，挡住「顺手清理」把用例前提一起扫掉。

    这些位点统一用外来主目录 `/Users/someone/...`，不写本机用户名；
    「把 canary 换回本机主目录」会被 test_mirror_tests_... 与
    `HOST_LITERAL not in source` 一侧挡下。
    """
    spine = (TESTS_UNIT / "test_spine_diff_adaptation.py").read_text(encoding="utf-8")
    assert "/Users/someone/confidential.md" in spine
    assert 'assert "/Users/someone" not in cleaned' in spine
    assert "/Users/<REDACTED_USER>/" in spine
    stability = (TESTS_UNIT / "test_service_interpreter_stability.py").read_text(encoding="utf-8")
    assert "~/.cache/uv/builds-v0/" in stability
    # BET-Y2Q4-T10-275 的「改前基线」：47/56/68 是三份 wrapper 的逐字节内容
    # (PRE_FIX_WRAPPERS)，21 是把自推根变量归一回字面量的期望值。这四处不是被检对象的锚点，
    # 而是**基线夹具**；删掉它们会让 C-3「命令语义逐行等值」无从对拍。
    # 脱敏后基线统一用外来主目录 `/Users/someone/...`，不写本机用户名。
    wrapper = (TESTS_UNIT / "test_lib_wrapper_root_self_resolution.py").read_text(encoding="utf-8")
    assert 'CHECKOUT_LITERAL = "/Users/someone/Workspace"' in wrapper
    assert "cd /Users/someone/Workspace/projects/agora" in wrapper
    assert "--project /Users/someone/Workspace/projects/agora" in wrapper
    assert "python /Users/someone/Workspace/bin/plan/bet-ledger.py claim-gc" in wrapper
    registry_root = (TESTS_UNIT / "test_scheduler_collector_registry_root.py").read_text(
        encoding="utf-8"
    )
    assert "硬编码成 `~/Workspace`" in registry_root


def test_mirror_tests_derive_expectations_instead_of_writing_them():
    for name in MIRROR_TESTS:
        source = (TESTS_UNIT / name).read_text(encoding="utf-8")
        assert HOST_LITERAL not in source, f"{name} 退回 host 字面量"
        assert ".omo/_truth/registry/services.yaml" in source, f"{name} 不再读 registry"


def test_home_composition_is_confined_to_declared_sites():
    """`$HOME` 组合点数逐文件钉死：reference-cell 3 处、agent-cell 0 处。

    registry 不声明 PATH / EnvironmentVariables（实测 .omo/cron/registry.yaml 无该键），
    所以 reference-cell 那 3 处只能由 `Path.home()` 组合 —— 它们是本轮唯一面向 host 的面。
    在 HOME=<空目录> 下这 3 处转红是**正确读数**（基线字面量在那里是假绿），
    点数钉死可挡住两件事：往 agent-cell 塞 home 组合，或用撤销这 3 处来「修好」敌意 HOME 读数。
    """
    counts = {
        name: (TESTS_UNIT / name).read_text(encoding="utf-8").count("str(HOME")
        for name in MIRROR_TESTS
    }
    assert counts == {
        "test_agent_cell_semantic_scheduler.py": 0,
        "test_reference_cell_direct_local_schedule.py": 3,
    }, counts
    reference = (TESTS_UNIT / "test_reference_cell_direct_local_schedule.py").read_text(
        encoding="utf-8"
    )
    assert "HOME = Path.home()" in reference
