"""gate-disparity-triage 的钉住面 —— 全部走真实 CLI 子进程。

为什么不在测试里 import 函数体直接调: 本工具的缺陷风险在**接线层**
（门禁 id → 判据源 → 读数 → 分类）。本仓已有教训同形 ——
`tests/unit/test_gac_guard_submodules.py` 曾从生产脚本抽函数体直接调,
派发层 CLI 入口被替换掉时用例全程绿。测试绕过接线就钉不住接线。

用构造的假 code root（tmp 目录 + 会输出罐头 JSON 的假探针脚本）喂给
`--code-root`: 既走真实 CLI 与真实 subprocess 接线, 又不依赖宿主态读数。
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "bin/gac/gate-disparity-triage.py"

GATE_IDS = ("A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "RF0", "RC-DL")

REVERIFY_TABLE = {
    "A6": "bin/gac/orca-r0-verify.py",
    "A7": "bin/gac/multica-as0-verify.py",
    "RF0": "bin/gac/ruflo-rf0-verify.py",
}


def _write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def _json_script(payload: object) -> str:
    return (
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"sys.stdout.write(json.dumps({payload!r}))\n"
    )


def _raising_script(message: str) -> str:
    return (
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "sys.stderr.write('Traceback (most recent call last):\\n')\n"
        f"sys.stderr.write('RuntimeError: {message}\\n')\n"
        "sys.exit(1)\n"
    )


def _garbage_script() -> str:
    return "#!/usr/bin/env python3\nimport sys\nsys.stdout.write('not json at all')\n"


def _no_ok_script() -> str:
    return _json_script({"result": "whatever"})


def _panorama_script(gates: list[dict], reverify: dict[str, str] | None = None) -> str:
    table = REVERIFY_TABLE if reverify is None else reverify
    return (
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        f"GATE_REVERIFY_SCRIPTS = {table!r}\n"
        f"sys.stdout.write(json.dumps({gates!r}))\n"
    )


def _git_init_clean_repo(root: Path) -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(root), "add", "-A"], check=True, capture_output=True
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.email=triage@example.invalid",
            "-c",
            "user.name=triage",
            "commit",
            "-q",
            "-m",
            "fake code root",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(root), "update-ref", "refs/remotes/origin/main", "HEAD"],
        check=True,
        capture_output=True,
    )


def _make_fake_root(
    tmp_path: Path,
    *,
    gate_health: dict | None = None,
    verifiers: dict[str, str] | None = None,
    panorama: list[dict] | None = None,
    reverify: dict[str, str] | None = None,
    git: bool = True,
) -> Path:
    """构造一个假 code root: 罐头探针脚本 + (可选) 一个干净的在 origin/main 上的 git 检出。"""
    root = tmp_path / "code"
    if gate_health is None:
        gate_health = {
            "gates": [
                {"gate": f"{gid} Probe", "ok": True, "output": "ok"}
                for gid in ("A1", "A2", "A3", "A4", "A5")
            ]
        }
    _write(root / "bin/gac/gate-health-check.py", _json_script(gate_health))
    defaults = {
        "bin/gac/orca-r0-verify.py": _json_script({"ok": True}),
        "bin/gac/multica-as0-verify.py": _json_script({"ok": False}),
        "bin/gac/ruflo-rf0-verify.py": _json_script({"ok": True}),
        "bin/gac/reference-cell-dl-verify.py": _json_script({"ok": True, "verdict": "PASS"}),
    }
    defaults.update(verifiers or {})
    for rel, body in defaults.items():
        _write(root / rel, body)
    if panorama is None:
        panorama = [
            {"id": "A8", "title": "A8", "verdict": "PASS", "detail": "ok", "live": True},
            {"id": "A9", "title": "A9", "verdict": "FAIL", "detail": "boom", "live": True},
        ]
    _write(root / "bin/panorama/panorama-collect.py", _panorama_script(panorama, reverify))
    if git:
        _git_init_clean_repo(root)
    return root


def _run_tool(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


def _triage(tmp_path: Path, root: Path, brief: dict | None = None, extra: list[str] | None = None):
    brief_path = tmp_path / "brief.json"
    if brief is not None:
        brief_path.write_text(json.dumps(brief), encoding="utf-8")
    argv = [
        "--code-root",
        str(root),
        "--root",
        str(root),
        "--brief",
        str(brief_path),
        "--json",
        *(extra or []),
    ]
    proc = _run_tool(argv)
    payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    return proc, payload


def _gate(payload: dict, gid: str) -> dict:
    return next(g for g in payload["gates"] if g["id"] == gid)


@pytest.fixture()
def fake_root(tmp_path: Path) -> Path:
    return _make_fake_root(tmp_path)


# --- 四类分类 -------------------------------------------------------------


def test_probe_ok_true_is_pass_and_self_healed(tmp_path, fake_root):
    brief = {"health": {"snapshot": {"gates_failing": ["A6"], "snapshot_at": "2026-11-29T00:00:00Z"}}}
    proc, payload = _triage(tmp_path, fake_root, brief, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a6 = _gate(payload, "A6")
    assert a6["measured_verdict"] == "PASS"
    assert a6["class"] == "self_healed"
    assert a6["in_snapshot_failing"] is True


def test_probe_ok_false_is_real_failing(tmp_path, fake_root):
    proc, payload = _triage(tmp_path, fake_root, {"health": {}}, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a7 = _gate(payload, "A7")
    assert a7["measured_verdict"] == "FAIL"
    assert a7["class"] == "real_failing"


def test_missing_probe_is_not_green(tmp_path):
    root = _make_fake_root(tmp_path)
    (root / "bin/gac/orca-r0-verify.py").unlink()
    proc, payload = _triage(tmp_path, root, {"health": {}}, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a6 = _gate(payload, "A6")
    assert a6["measured_verdict"] == "UNMEASURED"
    assert a6["class"] == "probe_unavailable"
    assert a6["measured_verdict"] != "PASS"


def test_unparsable_probe_is_not_green(tmp_path):
    root = _make_fake_root(
        tmp_path, verifiers={"bin/gac/orca-r0-verify.py": _garbage_script()}
    )
    proc, payload = _triage(tmp_path, root, {"health": {}}, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a6 = _gate(payload, "A6")
    assert a6["measured_verdict"] == "UNMEASURED"
    assert a6["class"] == "probe_unavailable"


def test_probe_without_ok_field_is_not_green(tmp_path):
    root = _make_fake_root(
        tmp_path, verifiers={"bin/gac/orca-r0-verify.py": _no_ok_script()}
    )
    proc, payload = _triage(tmp_path, root, {"health": {}}, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a6 = _gate(payload, "A6")
    assert a6["measured_verdict"] == "UNMEASURED"
    assert a6["class"] == "probe_unavailable"


def test_named_precondition_is_precondition_blocked(tmp_path):
    root = _make_fake_root(
        tmp_path,
        panorama=[],
    )
    _write(
        root / "bin/panorama/panorama-collect.py",
        _raising_script("projection_code_root_not_current_main"),
    )
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True, capture_output=True)
    subprocess.run(
        [
            "git", "-C", str(root), "-c", "user.email=t@example.invalid", "-c", "user.name=t",
            "commit", "-q", "-m", "raise",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(root), "update-ref", "refs/remotes/origin/main", "HEAD"],
        check=True,
        capture_output=True,
    )
    proc, payload = _triage(tmp_path, root, {"health": {}}, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a8 = _gate(payload, "A8")
    assert a8["measured_verdict"] == "UNMEASURED"
    assert a8["class"] == "precondition_blocked"
    assert a8["blocker"] == "projection_code_root_not_current_main"


def test_deferred_verdict_is_probe_unavailable(tmp_path):
    root = _make_fake_root(
        tmp_path,
        panorama=[
            {"id": "A8", "verdict": "DEFERRED", "detail": "host load above budget"},
            {"id": "A9", "verdict": "DEFERRED", "detail": "host load above budget"},
        ],
    )
    proc, payload = _triage(tmp_path, root, {"health": {}}, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    a8 = _gate(payload, "A8")
    assert a8["measured_verdict"] == "UNMEASURED"
    assert a8["class"] == "probe_unavailable"


def test_panorama_probe_requires_publish_consent(tmp_path, fake_root):
    proc, payload = _triage(tmp_path, fake_root, {"health": {}})
    assert proc.returncode == 0, proc.stderr
    a8 = _gate(payload, "A8")
    assert a8["class"] == "precondition_blocked"
    assert a8["blocker"] == "projection_publish_not_authorized"
    assert a8["measured_verdict"] != "PASS"


# --- 快照面 ---------------------------------------------------------------


def test_missing_brief_is_explicit_error_but_second_track_still_runs(tmp_path, fake_root):
    proc, payload = _triage(tmp_path, fake_root, None, ["--allow-projection-publish"])
    assert proc.returncode == 2, proc.stdout
    assert "快照不可用" in proc.stderr
    assert payload["snapshot"]["available"] is False
    # 第二轨没被短路: 11 个门禁都有实测结论
    assert [g["id"] for g in payload["gates"]] == list(GATE_IDS)
    assert all(g["measured_verdict"] != "PASS" or g["class"] == "self_healed" for g in payload["gates"])


def test_brief_failing_set_marks_in_snapshot_failing(tmp_path, fake_root):
    brief = {
        "health": {
            "snapshot": {
                "gates_failing": ["A4", "A6", "A9"],
                "gates_total": 11,
                "gates_pass": 8,
                "snapshot_at": "2026-11-29T05:25:00Z",
            }
        }
    }
    proc, payload = _triage(tmp_path, fake_root, brief, ["--allow-projection-publish"])
    assert proc.returncode == 0, proc.stderr
    flagged = {g["id"] for g in payload["gates"] if g["in_snapshot_failing"]}
    assert flagged == {"A4", "A6", "A9"}
    # 快照判红的 A4 物理实测已绿 ⇒ self_healed
    assert _gate(payload, "A4")["class"] == "self_healed"
    # 快照判红的 A9 物理实测仍红 ⇒ real_failing
    assert _gate(payload, "A9")["class"] == "real_failing"
    # A7 物理实测也红（快照没标记它 —— 快照滞后于实测的另一侧），同样要进待办
    assert _gate(payload, "A7")["class"] == "real_failing"
    assert payload["actionable"] == ["A7", "A9"]


# --- 映射与镜像 -----------------------------------------------------------


def _repo_reverify_scripts() -> dict[str, str]:
    source = (REPO / "bin/panorama/panorama-collect.py").read_text(encoding="utf-8")
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "GATE_REVERIFY_SCRIPTS" for t in node.targets
        ):
            return {str(k): str(v) for k, v in ast.literal_eval(node.value).items()}
    raise AssertionError("GATE_REVERIFY_SCRIPTS not found in panorama-collect.py")


def test_plan_mirrors_panorama_reverify_table(tmp_path):
    proc = _run_tool(["--plan", "--json"])
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    mine = {
        g["id"]: g["script"]
        for g in plan["gates"]
        if g["id"] in ("A6", "A7", "RF0")
    }
    assert mine == _repo_reverify_scripts()


def test_every_judge_script_exists_in_repo(tmp_path):
    proc = _run_tool(["--plan", "--json"])
    assert proc.returncode == 0, proc.stderr
    plan = json.loads(proc.stdout)
    missing = [g["script"] for g in plan["gates"] if not g["exists"]]
    assert missing == []


def test_mapping_drift_is_tool_failure(tmp_path):
    drifted = dict(REVERIFY_TABLE)
    drifted["A6"] = "bin/gac/some-other-verifier.py"
    root = _make_fake_root(tmp_path, reverify=drifted)
    proc = _run_tool(["--code-root", str(root), "--root", str(root), "--plan", "--json"])
    assert proc.returncode == 3, proc.stdout
    assert "漂移" in proc.stderr


def test_unknown_gate_is_tool_failure(tmp_path, fake_root):
    proc = _run_tool(["--code-root", str(fake_root), "--gate", "A99", "--json"])
    assert proc.returncode == 3, proc.stdout
