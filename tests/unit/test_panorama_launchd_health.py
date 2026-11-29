import importlib.util
import plistlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin/panorama/panorama-collect.py"


def _module():
    spec = importlib.util.spec_from_file_location("panorama_launchd_health", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_parse_launchctl_print_extracts_bounded_health_facts() -> None:
    module = _module()
    output = """gui/501/com.omostation.demo = {
\tpath = /Library/LaunchAgents/demo.plist
\tstate = not running
\tprogram = /opt/homebrew/bin/python3
\truns = 7
\tlast exit code = 0
\trun interval = 240 seconds
}
"""
    parsed = module._parse_launchctl_print(output)
    assert parsed == {
        "loaded": True,
        "state": "not running",
        "pid": None,
        "last_exit_code": "0",
        "runs": "7",
        "run_interval": "240 seconds",
        "program": "/opt/homebrew/bin/python3",
        "plist_path": "/Library/LaunchAgents/demo.plist",
    }


def test_launchd_health_marks_nonzero_exit_as_failed(tmp_path, monkeypatch) -> None:
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / ".omo/cron").mkdir(parents=True)
    (tmp_path / ".omo/cron/registry.yaml").write_text(
        """
jobs:
  - name: demo
    schedule: "*/4 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""",
        encoding="utf-8",
    )

    calls = []
    def fake_run(command, timeout=120):
        calls.append(command)
        return 0, """state = running
last exit code = 3
run interval = 240 seconds
runs = 9
program = /bin/demo
"""

    monkeypatch.setattr(module, "run", fake_run)
    report = module.collect_launchd_health()
    assert report["available"] is True
    assert report["verdict"] == "FAILED"
    assert report["failed"] == 1
    assert report["jobs"][0]["loaded"] is True
    assert report["jobs"][0]["last_exit_code"] == "3"
    assert report["jobs"][0]["last_exit_ok"] is False
    assert calls and calls[0][:2] == ["/bin/launchctl", "print"]


# --- BET-Y2Q4-T10-368: label 寻址按登记 + 排程现实可比对 -------------------


def _write_registry(tmp_path: Path, body: str) -> None:
    (tmp_path / ".omo/cron").mkdir(parents=True, exist_ok=True)
    (tmp_path / ".omo/cron/registry.yaml").write_text(body, encoding="utf-8")


def _install_plist(home: Path, label: str, payload: dict) -> Path:
    agents = home / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    path = agents / f"{label}.plist"
    path.write_bytes(plistlib.dumps(payload))
    return path


def _fake_launchctl():
    """返回 (fake_run, calls): 只有被查到的那个 label 有读数, 其余按「未装载」处理。"""

    calls: list[list[str]] = []

    def fake_run(command, timeout=120):
        calls.append(list(command))
        label = command[2].split("/")[-1]
        if label == "com.omostation.real-demo":
            return 0, (
                "state = not running\n"
                f"path = /Library/LaunchAgents/{label}.plist\n"
                "last exit code = 0\n"
                "runs = 4\n"
                "program = /bin/demo\n"
            )
        return 1, ""

    return fake_run, calls


def test_registry_label_drives_lookup_instead_of_composed_name(tmp_path, monkeypatch) -> None:
    """显式 label 优先: 采集器必须按登记的 label 去查 launchd。

    旧实现固定合成 `com.omostation.{name}` —— 本机 19 条登记里 12 条因此查的是
    机器上不存在的 label, 读数被压成 12 条假告警。
    """
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    _write_registry(tmp_path, """
jobs:
  - name: demo
    label: com.omostation.real-demo
    schedule: "*/4 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    fake_run, calls = _fake_launchctl()
    monkeypatch.setattr(module, "run", fake_run)

    report = module.collect_launchd_health()
    job = report["jobs"][0]
    assert job["label"] == "com.omostation.real-demo", f"未按登记 label 寻址: {job}"
    assert job["label_source"] == "registry"
    assert calls[0][2].endswith("/com.omostation.real-demo"), f"查的是合成名: {calls[0]}"
    assert job["loaded"] is True
    assert job["verdict"] == "PASS"


def test_composed_label_is_used_when_registry_has_no_label(tmp_path, monkeypatch) -> None:
    """缺省才合成 —— 且读数要自带寻址出处。"""
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    _write_registry(tmp_path, """
jobs:
  - name: demo
    schedule: "*/4 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    fake_run, calls = _fake_launchctl()
    monkeypatch.setattr(module, "run", fake_run)

    job = module.collect_launchd_health()["jobs"][0]
    assert job["label"] == "com.omostation.demo"
    assert job["label_source"] == "composed"
    assert calls[0][2].endswith("/com.omostation.demo")


def test_declared_schedule_without_repeat_trigger_is_not_healthy(tmp_path, monkeypatch) -> None:
    """声明了排程、安装侧只有 RunAtLoad ⇒ 从此不再被触发, 不得判 PASS。"""
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    _write_registry(tmp_path, """
jobs:
  - name: demo
    label: com.omostation.real-demo
    schedule: "23 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    _install_plist(home, "com.omostation.real-demo", {
        "Label": "com.omostation.real-demo",
        "RunAtLoad": True,
        "ProgramArguments": ["/bin/demo"],
    })
    fake_run, _ = _fake_launchctl()
    monkeypatch.setattr(module, "run", fake_run)

    report = module.collect_launchd_health()
    job = report["jobs"][0]
    assert job["schedule_declared"] == "23 * * * *"
    assert job["schedule_installed_kind"] == "run_at_load"
    assert job["failure_reason"] == "schedule_not_installed"
    assert job["verdict"] == "FAILED"
    assert report["unscheduled_count"] == 1
    assert report["unscheduled"] == ["demo"]


def test_installed_repeat_trigger_keeps_the_job_healthy(tmp_path, monkeypatch) -> None:
    """日历排程的作业仍判 PASS (排程判据不得误伤)。"""
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    _write_registry(tmp_path, """
jobs:
  - name: demo
    label: com.omostation.real-demo
    schedule: "23 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    _install_plist(home, "com.omostation.real-demo", {
        "Label": "com.omostation.real-demo",
        "StartCalendarInterval": {"Hour": 23, "Minute": 0},
        "ProgramArguments": ["/bin/demo"],
    })
    fake_run, _ = _fake_launchctl()
    monkeypatch.setattr(module, "run", fake_run)

    job = module.collect_launchd_health()["jobs"][0]
    assert job["schedule_installed_kind"] == "calendar"
    assert job["failure_reason"] is None
    assert job["verdict"] == "PASS"


def test_unreadable_plist_is_unknown_and_does_not_fail_the_job(tmp_path, monkeypatch) -> None:
    """plist 读不到 ⇒ unknown, 不因排程判失败 —— 读不到不等于「没有排程」。"""
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    _write_registry(tmp_path, """
jobs:
  - name: demo
    label: com.omostation.real-demo
    schedule: "23 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    fake_run, _ = _fake_launchctl()
    monkeypatch.setattr(module, "run", fake_run)

    report = module.collect_launchd_health()
    job = report["jobs"][0]
    assert job["schedule_installed_kind"] == "unknown"
    assert job["failure_reason"] is None
    assert job["verdict"] == "PASS"
    assert report["unscheduled_count"] == 0


def test_unscheduled_count_is_independent_of_failure_reason_precedence(tmp_path, monkeypatch) -> None:
    """同时「上次退出码非 0」与「装排程缺失」时, 两个事实都要可见。

    failure_reason 按 not_loaded → nonzero_exit → schedule_not_installed 排优先级,
    只有一个值; 若 facet 的 unscheduled 也从 failure_reason 派生, 排程缺失就会被
    退出码盖掉 —— 而这正是本机那条漂移作业的形状。
    """
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    _write_registry(tmp_path, """
jobs:
  - name: demo
    label: com.omostation.real-demo
    schedule: "23 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    _install_plist(home, "com.omostation.real-demo", {
        "Label": "com.omostation.real-demo",
        "RunAtLoad": True,
        "ProgramArguments": ["/bin/demo"],
    })

    def fake_run(command, timeout=120):
        return 0, "state = not running\nlast exit code = 3\nruns = 1\nprogram = /bin/demo\n"

    monkeypatch.setattr(module, "run", fake_run)

    report = module.collect_launchd_health()
    job = report["jobs"][0]
    assert job["failure_reason"] == "nonzero_exit", f"失败原因应取优先级最高者: {job}"
    assert job["schedule_not_installed"] is True
    assert report["unscheduled_count"] == 1, f"排程缺失被失败原因盖掉了: {report}"
    assert report["unscheduled"] == ["demo"]


def test_unloaded_job_reports_not_loaded_reason(tmp_path, monkeypatch) -> None:
    """查不到该 label ⇒ not_loaded, 与排程无关。"""
    module = _module()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    _write_registry(tmp_path, """
jobs:
  - name: ghost
    label: com.omostation.ghost
    schedule: "23 * * * *"
    planes: [launchd]
    status: active
    reality: installed
""")
    fake_run, _ = _fake_launchctl()
    monkeypatch.setattr(module, "run", fake_run)

    job = module.collect_launchd_health()["jobs"][0]
    assert job["loaded"] is False
    assert job["failure_reason"] == "not_loaded"
    assert job["verdict"] == "FAILED"
