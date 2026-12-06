from __future__ import annotations

import importlib.util
import json
import plistlib
import sys
from pathlib import Path

import pytest

import repo_root

MODULE_PATH = Path(__file__).parents[1] / "bin" / "mof" / "gen-service-configs.py"

# `enumerate_launchd_plists` 走 `/usr/bin/plutil` (macOS 专属)。runner 是 Ubuntu,
# 这两条在非 darwin 上必红 —— 与 canonical_root 那条理由无关, 是本文件当年被
# 一并剔除的另一半原因。
_plutil_only = pytest.mark.skipif(
    sys.platform != "darwin",
    reason="enumerate_launchd_plists 依赖 /usr/bin/plutil (macOS 专属二进制)",
)


def _module():
    spec = importlib.util.spec_from_file_location("service_configs_under_test", MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def _hermetic_canonical_root(tmp_path: Path, monkeypatch):
    """把 `workspace()` 钉在 tmp_path, 让整份文件与 CI 同构。

    本文件此前被 `governance-check.yml` **显式剔除**, 理由只有一条:
    `canonical_root()` 在 runner 上必抛 RuntimeError (定位不到 ~/Workspace)
    —— 7 条调 `main()` 的用例因此常年只在本地跑, CI 永远看不见。
    在 `exec_module` 之前 patch 掉 `repo_root.canonical_root`, 被测模块
    `from repo_root import canonical_root` 拿到的就是替身。
    """
    monkeypatch.setattr(repo_root, "canonical_root", lambda: tmp_path)
    registry = tmp_path / ".omo" / "_truth" / "registry" / "services.yaml"
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text("services: []\n", encoding="utf-8")
    return tmp_path


def test_lifecycle_only_launchd_record_does_not_require_generated_plist_fields() -> None:
    module = _module()

    violations = module.validate_service_declaration(
        {
            "id": "omo.governor",
            "enabled": True,
            "scheduler": "launchd",
            "generate": False,
        }
    )

    assert violations == []


def test_generated_launchd_record_requires_label_and_program() -> None:
    module = _module()

    violations = module.validate_service_declaration(
        {
            "id": "broken.generated",
            "enabled": True,
            "scheduler": "launchd",
        }
    )

    assert "broken.generated: launchd generator requires label" in violations
    assert "broken.generated: launchd generator requires program.interpreter" in violations
    assert "broken.generated: launchd generator requires program.entrypoint" in violations


def test_stable_python_prefers_fixed_homebrew_path_over_uv_like_path(monkeypatch) -> None:
    module = _module()
    monkeypatch.setenv("PATH", "/usr/bin:/opt/homebrew/bin")
    monkeypatch.setattr(
        module.Path,
        "is_file",
        lambda path: str(path) == "/opt/homebrew/bin/python3",
    )

    assert module._stable_python3() == "/opt/homebrew/bin/python3"


def test_check_skips_byte_comparison_when_host_observer_is_unavailable(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    module = _module()
    monkeypatch.setattr(module, "_launchd_dir", lambda: tmp_path / "missing-launchagents")
    monkeypatch.setattr(
        module,
        "load_services",
        lambda path=None: [
            {
                "id": "generated.valid",
                "enabled": True,
                "scheduler": "launchd",
                "label": "com.example.valid",
                "program": {
                    "interpreter": "stable-python3",
                    "entrypoint": "bin/example.py",
                },
            }
        ],
    )
    monkeypatch.setattr(module.sys, "argv", ["gen-service-configs.py", "--check", "--json"])

    assert module.main() == 0
    assert json.loads(capsys.readouterr().out) == {
        "ok": True,
        "measured": False,
        "skipped": True,
        "reason": "launchd_observer_unavailable",
        "compared": 0,
        "validation_errors": [],
    }


def test_observer_unavailable_does_not_mask_malformed_declarations(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    """spec Verification 3: observer 缺失只 skip 字节比对, 缺 label 的
    generate 声明仍必须 fail validation (skip 不是逃生门)."""
    module = _module()
    monkeypatch.setattr(module, "_launchd_dir", lambda: tmp_path / "missing-launchagents")
    monkeypatch.setattr(
        module,
        "load_services",
        lambda path=None: [
            {
                "id": "broken.missing_label",
                "enabled": True,
                "scheduler": "launchd",
            }
        ],
    )
    monkeypatch.setattr(module.sys, "argv", ["gen-service-configs.py", "--check", "--json"])

    assert module.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["skipped"] is True
    assert report["measured"] is False
    assert report["ok"] is False
    assert report["reason"] == "launchd_observer_unavailable"
    assert any("requires label" in e for e in report["validation_errors"])


# ── BET-Y1Q4-T16: cron 准入 ──


def test_cron_enabled_placeholder_entrypoint_rejected() -> None:
    """批次 18 回归: `projects/omo` 占位 entrypoint 且无 crontab_token 必须被拒。"""
    module = _module()

    violations = module.validate_service_declaration(
        {
            "id": "cron.new_thing",
            "enabled": True,
            "scheduler": "cron",
            "program": {"interpreter": "uv", "entrypoint": "projects/omo"},
        }
    )

    assert len(violations) == 1
    assert "cron 准入失败" in violations[0]


def test_cron_enabled_omostation_word_boundary_not_matched_by_omo() -> None:
    """批次 18 回归: entrypoint basename `omostation-xxx` 不得被 id 尾段 `omo` 子串误命中。"""
    module = _module()

    violations = module.validate_service_declaration(
        {
            "id": "cron.omo",
            "enabled": True,
            "scheduler": "cron",
            "program": {"interpreter": "bash", "entrypoint": "bin/omostation-helper.sh"},
        }
    )

    assert len(violations) == 1
    assert "cron 准入失败" in violations[0]


def test_cron_enabled_explicit_crontab_token_passes() -> None:
    """显式 crontab_token 即放行 (现实性由 ops check-signals 对本机 crontab 核验)。"""
    module = _module()

    violations = module.validate_service_declaration(
        {
            "id": "cron.ssot_guardian",
            "enabled": True,
            "scheduler": "cron",
            "program": {"interpreter": "uv", "entrypoint": "projects/omo"},
            "crontab_token": "ssot-guardian",
        }
    )

    assert violations == []


def test_cron_enabled_entrypoint_basename_tail_match_passes() -> None:
    """entrypoint basename 词边界命中 id 尾段 (含下划线->连字符变体) 即放行。"""
    module = _module()

    assert (
        module.validate_service_declaration(
            {
                "id": "cron.log_rotate",
                "enabled": True,
                "scheduler": "cron",
                "program": {"interpreter": "python3", "entrypoint": "bin/ssot/log-rotate.py"},
            }
        )
        == []
    )


def test_cron_disabled_placeholder_grandfathered() -> None:
    """存量 disabled 占位条目不报错 (只拦新增/再激活)。"""
    module = _module()

    violations = module.validate_service_declaration(
        {
            "id": "cron.debt_refresh",
            "enabled": False,
            "scheduler": "cron",
            "program": {"interpreter": "uv", "entrypoint": "projects/omo"},
        }
    )

    assert violations == []


def test_cron_enabled_missing_entrypoint_rejected() -> None:
    module = _module()

    violations = module.validate_service_declaration(
        {"id": "cron.bare", "enabled": True, "scheduler": "cron"}
    )

    assert len(violations) == 1
    assert "requires program.entrypoint" in violations[0]


@_plutil_only
def test_json_array_pseudo_plist_is_enumerated_not_crashed(tmp_path: Path) -> None:
    """非 dict payload 不得让枚举器崩溃, 必须照样落进 E4 unparseable。

    背景 (2026-10-06): 某个外部 Go 程序把「启动命令数组」用 json.Marshal
    (会转义斜杠) 写进了 47 个 ~/Library/LaunchAgents/*.plist。plutil 对 JSON 数组
    返回 rc=0 (它是合法 JSON), 于是旧代码走进 `payload.get(...)` 分支抛
    AttributeError —— reality-check 崩溃退出且 rc=0, 门禁在真正需要报警的那一刻
    反而失效。修复: 非 dict 一律归一为 {}, 让 plutil_ok=False 把它交给 E4。
    """
    module = _module()

    launchd = tmp_path / "LaunchAgents"
    launchd.mkdir()
    # Go json.Marshal 形态: 转义斜杠的 JSON 数组, 而非 plist 字典。
    (launchd / "com.example.rogue.plist").write_text(
        '["\\/bin\\/bash","\\/tmp\\/guard"]', encoding="utf-8"
    )

    rows = module.enumerate_launchd_plists(launchd)

    assert len(rows) == 1
    row = rows[0]
    # 不崩溃, 且被标成不可解析 —— E4 据此报警。
    assert row["plutil_ok"] is False
    # Label 取不到时退回文件名, 便于在 findings 里定位到具体文件。
    assert row["label"] == "com.example.rogue"
    assert row["program_arguments"] == []


@_plutil_only
def test_well_formed_plist_still_enumerates(tmp_path: Path) -> None:
    """反向护栏: 修复不能把合法 plist 误判为损坏。"""
    module = _module()

    launchd = tmp_path / "LaunchAgents"
    launchd.mkdir()
    (launchd / "com.example.good.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0"><dict>'
        "<key>Label</key><string>com.example.good</string>"
        "<key>ProgramArguments</key><array><string>/bin/bash</string>"
        "<string>/tmp/run.sh</string></array>"
        "</dict></plist>",
        encoding="utf-8",
    )

    rows = module.enumerate_launchd_plists(launchd)

    assert len(rows) == 1
    assert rows[0]["plutil_ok"] is True
    assert rows[0]["label"] == "com.example.good"
    assert rows[0]["program_arguments"] == ["/bin/bash", "/tmp/run.sh"]


def test_flag_entrypoint_is_not_path_joined() -> None:
    """`-c` / `-B` 这类解释器 flag 必须原样落进 ProgramArguments。

    原实现无条件 `_resolve_path(entrypoint, root)`, 于是 `-c` 被拼成
    "<service_root>/-c" —— launchd 拿它当脚本执行, 当场 exit 127
    (`<cwd>/-c: No such file or directory`), 而 plist 看着生成成功。

    2026-11-09 实证: omostation.omo-debt-refresh (services.yaml 里 7 个
    `entrypoint: -c` 之一, 也是其中唯一 generate=true 的) 因此每次运行都失败,
    日志只有 `omo-debt refresh: error: argument --now: expected one argument`。
    """
    module = _module()
    svc = {
        "id": "omo.flag-entry",
        "enabled": True,
        "scheduler": "launchd",
        "generate": True,
        "label": "com.omostation.flag-entry",
        "program": {
            "interpreter": "/bin/bash",
            "entrypoint": "-c",
            "args": ["echo hi"],
        },
    }

    argv = module._plist_program_args(module.gen_launchd_plist(svc))

    assert argv[0] == "/bin/bash"
    assert argv[1] == "-c"
    assert not argv[1].startswith("/"), "flag 被拼成了路径 —— 回归"
    assert argv[2] == "echo hi"


def test_script_entrypoint_is_still_resolved() -> None:
    """反面: 真正的脚本路径仍要按 service_root 解析, 别把修复做过头。"""
    module = _module()
    svc = {
        "id": "omo.script-entry",
        "enabled": True,
        "scheduler": "launchd",
        "generate": True,
        "label": "com.omostation.script-entry",
        "program": {
            "interpreter": "/bin/bash",
            "entrypoint": "scripts/run.sh",
            "args": [],
        },
    }

    argv = module._plist_program_args(module.gen_launchd_plist(svc))

    assert argv[0] == "/bin/bash"
    assert argv[1].endswith("/scripts/run.sh")
    assert argv[1].startswith("/")


def test_generated_plist_escapes_xml_special_chars() -> None:
    """args 里的 & < > 必须转义, 否则 plist 非良构。

    2026-11-10 实证: omo-debt-refresh 的注册表 args 含 `&&` 与 `$NOW`, 生成器逐字写入
    <string> ⇒ plist 里是裸 `&&` ⇒ expat 报 "unknown ampersand-escape sequence",
    `scheduler-compile.py --check` 把它列进 unparseable_plists (而 launchctl 容忍, 所以
    作业照跑 —— 静默坏档)。
    """
    import xml.parsers.expat as expat

    module = _module()
    svc = {
        "id": "omo.amp",
        "enabled": True,
        "scheduler": "launchd",
        "generate": True,
        "label": "com.omostation.amp",
        "program": {
            "interpreter": "/bin/bash",
            "entrypoint": "-c",
            "args": ["echo a && b | c < d"],
        },
    }

    xml = module.gen_launchd_plist(svc)

    assert "&amp;&amp;" in xml
    assert "&&" not in xml.replace("&amp;&amp;", "")
    parser = expat.ParserCreate()
    parser.Parse(xml.encode(), True)


def test_check_ignores_xml_comment_only_drift() -> None:
    """BET-Y2Q4-T10-349: 仅注释差异不算 drift —— 注释是文档不是配置语义.

    场景: 2026-11-10 模板手工补 NOTE 后整份覆盖本机, 生成器无注释。
    """
    module = _module()

    generated = "<plist><string>same</string></plist>"
    installed = (
        "<!--\nNOTE (2026-11-10): 解释器从 python3 改为 .venv/bin/python,\n"
        "多行文档注释。\n-->\n<plist><string>same</string></plist>"
    )

    assert module._plist_equivalent(installed, generated)


def test_check_ignores_whitespace_layout_drift() -> None:
    """BET-Y2Q4-T10-349: 紧凑排版 vs 多行缩进不算 drift —— 语义等价即可."""
    module = _module()

    generated = "<plist><dict><key>Minute</key><integer>5</integer></dict></plist>"
    installed = "<plist>\n  <dict>\n    <key>Minute</key>\n    <integer>5</integer>\n  </dict>\n</plist>"

    assert module._plist_equivalent(installed, generated)


def test_check_reports_substantive_drift_after_semantic_compare() -> None:
    """BET-Y2Q4-T10-349: 实质字段差异 (解释器路径) 语义对比后仍报 drift —— 不引入假阴性."""
    module = _module()

    generated = "<plist><string>/x/.venv/bin/python</string></plist>"
    installed = "<!-- NOTE -->\n<plist><string>/usr/bin/python3</string></plist>"

    assert not module._plist_equivalent(installed, generated)


def test_working_directory_and_calendar_list_rendered() -> None:
    """BET-Y2Q4-T10-349: working_directory 渲染 + calendar 多时刻 (每小时 :05/:35) 渲染."""
    module = _module()
    svc = {
        "id": "omo.test-calendar",
        "enabled": True,
        "scheduler": "launchd",
        "generate": True,
        "trigger": "calendar",
        "label": "com.omostation.test-calendar",
        "working_directory": "/tmp",
        "environment": {"PATH": "/usr/bin:/bin"},
        "calendar": [{"Minute": 5}, {"Minute": 35}],
        "program": {
            "interpreter": "/bin/bash",
            "entrypoint": "-c",
            "args": ["echo hi"],
        },
    }

    xml = module.gen_launchd_plist(svc)
    data = plistlib.loads(xml.encode())

    assert data["WorkingDirectory"] == "/tmp"
    assert data["EnvironmentVariables"] == {"PATH": "/usr/bin:/bin"}
    assert data["StartCalendarInterval"] == [{"Minute": 5}, {"Minute": 35}]


# ── 读数可行动: drift 报字段级差异 + 被比文件出处 ──
# 债条目 OMO-DEBT-GATE-SERVICE-CONFIG-DRIFT-HOST-STATE-INPUT-NO-PROVENANCE
# 原先只报 label, 排障要另造 plistlib 装置才能知道「到底哪个字段不一样」。


def test_plist_field_diffs_names_only_changed_keys() -> None:
    module = _module()
    generated = plistlib.dumps({"Label": "a", "Minute": 5, "Path": "/x"}).decode()
    installed = plistlib.dumps({"Label": "a", "Minute": 9, "Path": "/x"}).decode()

    assert module._plist_field_diffs(installed, generated) == ["Minute"]


def test_plist_field_diffs_identical_is_empty() -> None:
    module = _module()
    blob = plistlib.dumps({"Label": "a"}).decode()

    assert module._plist_field_diffs(blob, blob) == []


def test_plist_field_diffs_marks_unparseable() -> None:
    """任一侧解析失败 (含 plist 缺失时的空串) 不给假字段名。"""
    module = _module()

    assert module._plist_field_diffs("", "<plist></plist>") == ["<unparseable>"]
    assert module._plist_field_diffs("<plist>", plistlib.dumps({"A": 1}).decode()) == ["<unparseable>"]


def test_check_reports_field_level_provenance_for_drift(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    module = _module()
    launchd = tmp_path / "LaunchAgents"
    launchd.mkdir()
    generated = plistlib.dumps(
        {"Label": "com.example.valid", "ProgramArguments": [sys.executable], "Minute": 5}
    ).decode()
    installed = plistlib.dumps(
        {"Label": "com.example.valid", "ProgramArguments": [sys.executable], "Minute": 9}
    ).decode()
    (launchd / "com.example.valid.plist").write_text(installed, encoding="utf-8")

    monkeypatch.setattr(module, "_launchd_dir", lambda: launchd)
    monkeypatch.setattr(module, "gen_launchd_plist", lambda svc: generated)
    monkeypatch.setattr(
        module,
        "load_services",
        lambda path=None: [
            {
                "id": "generated.valid",
                "enabled": True,
                "scheduler": "launchd",
                "label": "com.example.valid",
                "program": {"interpreter": "stable-python3", "entrypoint": "bin/example.py"},
            }
        ],
    )
    monkeypatch.setattr(module.sys, "argv", ["gen-service-configs.py", "--check", "--json"])

    assert module.main() == 1
    report = json.loads(capsys.readouterr().out)

    assert report["drift_count"] == 1
    detail = report["drift_details"][0]
    assert detail["label"] == "com.example.valid"
    assert detail["fields"] == ["Minute"]
    assert detail["plist_path"].endswith("com.example.valid.plist")
    assert detail["plist_mtime"]


# ── 零比对自报（T393 下线潮后 8 条启用 launchd 记录全部 generate:false）──────────


def _lifecycle_only_service(label: str) -> dict:
    """注册表里「只记录生命周期、plist 源头在别处」的 launchd 记录。"""
    return {
        "id": label,
        "enabled": True,
        "scheduler": "launchd",
        "generate": False,
        "label": label,
        "program": {"interpreter": "stable-python3", "entrypoint": "bin/example.py"},
    }


def test_check_self_reports_zero_comparison_when_nothing_generator_owned(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    """生成器自有集为空 ⇒ 零比对必须自报「没测成」, 不得报成通过。

    实测（2026-12-07）: origin/main 与 canonical 两份注册表都是
    enabled_launchd=8 / generator_owned=0 —— 在此之前 --check 报的是
    `ok:true, drift_count:0`, 人读还打「✅ 0 drift (82 launchd services)」,
    读起来像「查过了 82 个」。
    """
    module = _module()
    launchd = tmp_path / "LaunchAgents"
    launchd.mkdir()
    monkeypatch.setattr(module, "_launchd_dir", lambda: launchd)
    monkeypatch.setattr(
        module,
        "load_services",
        lambda path=None: [_lifecycle_only_service(f"com.example.{i}") for i in range(8)],
    )
    monkeypatch.setattr(module.sys, "argv", ["gen-service-configs.py", "--check", "--json"])

    assert module.main() == 0
    report = json.loads(capsys.readouterr().out)

    assert report["ok"] is True
    assert report["compared"] == 0
    assert report["measured"] is False
    assert report["skipped"] is True
    assert report["reason"] == "no_generator_owned_launchd_services"


def test_check_json_ok_includes_declaration_errors(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    """`--check --json` 的 ok 必须与⼈读出口同口径: 声明错误也是失败。

    此前 JSON 分支只算 `not drifts`, 于是缺 program 的 generate 声明在
    人读路径 rc=1、在 JSON 里 ok:true/rc=0 —— 门禁读 JSON, 会放过。
    """
    module = _module()
    launchd = tmp_path / "LaunchAgents"
    launchd.mkdir()
    monkeypatch.setattr(module, "_launchd_dir", lambda: launchd)
    broken = {
        "id": "broken.no_program",
        "enabled": True,
        "scheduler": "launchd",
        "label": "com.example.broken",
    }
    monkeypatch.setattr(module, "load_services", lambda path=None: [broken])
    monkeypatch.setattr(module.sys, "argv", ["gen-service-configs.py", "--check", "--json"])

    assert module.main() == 1
    report = json.loads(capsys.readouterr().out)

    assert report["ok"] is False
    assert report["compared"] == 0
    assert report["validation_errors"]
    # 有真失败时不得自称「没测成」—— 那是失败, 不是没测。
    assert "measured" not in report


def test_check_json_counts_compared_services(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    """有比对对象时 compared 必须是真实个数, 且不出现 measured:false。"""
    module = _module()
    launchd = tmp_path / "LaunchAgents"
    launchd.mkdir()
    monkeypatch.setattr(module, "_launchd_dir", lambda: launchd)
    monkeypatch.setattr(
        module,
        "gen_launchd_plist",
        lambda svc: plistlib.dumps({"Label": svc["label"], "ProgramArguments": [sys.executable]}).decode(),
    )
    monkeypatch.setattr(
        module,
        "load_services",
        lambda path=None: [
            {
                "id": "generated.one",
                "enabled": True,
                "scheduler": "launchd",
                "label": "com.example.one",
                "program": {"interpreter": "stable-python3", "entrypoint": "bin/example.py"},
            },
            _lifecycle_only_service("com.example.lifecycle"),
        ],
    )
    monkeypatch.setattr(module.sys, "argv", ["gen-service-configs.py", "--check", "--json"])

    assert module.main() == 1  # 已装 plist 不存在 ⇒ drift
    report = json.loads(capsys.readouterr().out)

    assert report["compared"] == 1, "只有 1 个生成器自有服务被比对"
    assert "measured" not in report
    assert report["drift_count"] == 1
