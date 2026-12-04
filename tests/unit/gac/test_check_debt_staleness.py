"""Tests for check-debt-staleness git-failure honesty and default self-test."""

from __future__ import annotations

import datetime
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "bin" / "gac" / "check-debt-staleness.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("check_debt_staleness", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_commits_since_returns_sentinel_when_not_a_git_repo(tmp_path: Path) -> None:
    mod = _load_module()
    ts = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
    assert mod._commits_since(tmp_path, "any.py", ts) == -1


def test_collect_and_render_do_not_fake_green_without_git(tmp_path: Path) -> None:
    mod = _load_module()
    items = tmp_path / "items"
    items.mkdir()
    (items / "one.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "ITEM-1",
                "lifecycle_state": "identified",
                "affected_roots": ["bin/foo.py"],
                "last_reviewed_at": "2026-01-01",
            }
        ),
        encoding="utf-8",
    )

    report = mod.collect(items, root=tmp_path)
    rendered = mod._render(report)

    assert report["git_ok"] is False
    assert report["identified"] == 1
    assert report["candidates"] == 1
    assert report["stale_count"] is None
    assert "无法取证 (git 不可读)" in rendered
    assert "✅ 无" not in rendered


def test_collect_handles_real_git_repo_commits_accurately(tmp_path: Path) -> None:
    mod = _load_module()
    subprocess.run(["git", "init", "-q", "-b", "main", "."], cwd=tmp_path, check=True)
    (tmp_path / "a.txt").write_text("v1\n", encoding="utf-8")
    (tmp_path / "b.txt").write_text("v1\n", encoding="utf-8")
    old_date = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=10)).isoformat()
    env = {**__import__("os").environ, "GIT_AUTHOR_DATE": old_date, "GIT_COMMITTER_DATE": old_date}
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "-m", "base"],
        cwd=tmp_path,
        check=True,
        env=env,
    )
    reviewed = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=5)).isoformat()
    items = tmp_path / "items"
    items.mkdir()
    (items / "stale.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "STALE-1",
                "lifecycle_state": "identified",
                "affected_roots": ["a.txt"],
                "last_reviewed_at": reviewed,
            }
        ),
        encoding="utf-8",
    )
    (items / "fresh.yaml").write_text(
        yaml.safe_dump(
            {
                "id": "FRESH-1",
                "lifecycle_state": "identified",
                "affected_roots": ["b.txt"],
                "last_reviewed_at": reviewed,
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "a.txt").write_text("v2\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.txt"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "-m", "update"],
        cwd=tmp_path,
        check=True,
    )

    report = mod.collect(items, root=tmp_path)
    assert report["git_ok"] is True
    assert report["stale_count"] == 1
    assert [row["id"] for row in report["stale"]] == ["STALE-1"]
    rendered = mod._render(report)
    assert "疑似陈旧=1" in rendered


def test_main_runs_self_test_by_default_and_emits_clean_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    mod = _load_module()
    calls: list[bool] = []
    real_self_test = mod.self_test
    real_collect = mod.collect

    def wrapped_self_test(*, quiet: bool = False) -> int:
        calls.append(quiet)
        return real_self_test(quiet=quiet)

    def fake_collect(items_dir=mod.ITEMS_DIR, *, root=mod.ROOT):
        if root != mod.ROOT:
            return real_collect(items_dir, root=root)
        return {
            "git_ok": True,
            "identified": 1,
            "candidates": 0,
            "stale_count": 0,
            "stale": [],
        }

    monkeypatch.setattr(mod, "self_test", wrapped_self_test)
    monkeypatch.setattr(mod, "collect", fake_collect)

    rc = mod.main(["--json"])
    assert rc == 0
    assert calls == [True]
    payload = json.loads(capsys.readouterr().out)
    assert payload["self_test_ok"] is True
    assert payload["git_ok"] is True


def test_main_fails_when_inline_self_test_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    mod = _load_module()
    monkeypatch.setattr(mod, "self_test", lambda *, quiet=False: 1)
    monkeypatch.setattr(
        mod,
        "collect",
        lambda *a, **k: {
            "git_ok": True,
            "identified": 0,
            "candidates": 0,
            "stale_count": 0,
            "stale": [],
        },
    )

    assert mod.main([]) == 1


# --- 锚点回放 (anchor replay) ---


def test_atoms_ignore_quotes_and_punctuation() -> None:
    mod = _load_module()
    assert mod._atoms('data.get("debt_proposals", [])') == [
        "data",
        "get",
        "debt_proposals",
    ]


def test_subsequence_tolerates_wrappers_but_not_distant_matches() -> None:
    mod = _load_module()
    # 调用实参不同 —— 仍是同一份代码
    assert mod._is_subsequence(["append_metrics"], mod._atoms("append_metrics(report)"))
    # 包裹层只允许跳过有限个原子
    assert mod._is_subsequence(
        ["item", "evidence_refs"], mod._atoms('item.get("evidence_refs")')
    )
    # 隔着半行的同名词不算命中
    assert not mod._is_subsequence(
        ["if", "not", "item", "evidence_refs"],
        mod._atoms('if not item: value = other.deep.evidence_refs'),
    )


def test_distinctive_tokens_exclude_debt_ids() -> None:
    mod = _load_module()
    tokens = mod._distinctive_tokens("OMO-DEBT-EVIDENCE-REF-ACCEPTANCE-TWO-JUDGES in stale = True")
    assert "OMO-DEBT-EVIDENCE-REF-ACCEPTANCE-TWO-JUDGES" not in tokens


def test_snippet_rejection_codes_are_specific() -> None:
    mod = _load_module()
    assert mod._snippet_rejection('lifecycle_state="proposed"') == "data_literal"
    assert mod._snippet_rejection("tracking_ref_basis=upstream_main") == "data_literal"
    assert mod._snippet_rejection("OMO-DEBT-EVIDENCE-REF-ACCEPTANCE-TWO-JUDGES in stale = True") == (
        "no_distinctive_token"
    )
    assert mod._snippet_rejection("grep -rn foo .") == "shell_command"
    assert mod._snippet_rejection("behind_origin_main=25") == "numeric_reading"


def _write_item(items: Path, item_id: str, **fields) -> None:
    items.mkdir(exist_ok=True)
    payload = {
        "id": item_id,
        "lifecycle_state": "identified",
        "last_reviewed_at": "2026-01-01",
    }
    payload.update(fields)
    (items / f"{item_id}.yaml").write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")


def test_collect_anchor_names_dead_anchors_and_leaves_live_ones_alone(tmp_path: Path) -> None:
    mod = _load_module()
    subprocess.run(["git", "init", "-q", "-b", "main", "."], cwd=tmp_path, check=True)
    src = tmp_path / "src"
    src.mkdir()
    (src / "demo.py").write_text(
        "\n".join(
            [
                "def compute_anchor_metric(value: int) -> int:",
                "    return value * 2",
                "",
                "",
                "def collect_anchor_metric_rows(source_dir):",
                "    return list(source_dir.glob('*.txt'))",
                "",
            ]
        ),
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "-m", "base"],
        cwd=tmp_path,
        check=True,
    )

    items = tmp_path / "items"
    _write_item(items, "LIVE", description="仍在: `compute_anchor_metric(value)`")
    _write_item(items, "REWRITTEN", description="同一份代码的改写: `compute_anchor_metric ( value )`")
    _write_item(items, "DEAD-FILE", evidence_refs=["src/gone.py"])
    _write_item(items, "DEAD-LINE", evidence_refs=["src/demo.py:999"])
    _write_item(items, "DEAD-SNIPPET", description="被删的符号: `gone_anchor_symbol_helper(payload)`")
    _write_item(items, "DRIFT-SNIPPET", description="签名已变: `compute_anchor_metric(value, factor)`")
    _write_item(items, "CLEAN", description="无锚点的条目")

    report = mod.collect_anchor(items, root=tmp_path)
    flagged = {row["id"] for row in report["dead_items"]}
    kinds = {
        row["id"]: {sig["kind"] for sig in row["signals"]}
        for row in report["dead_items"]
    }

    assert flagged == {"DEAD-FILE", "DEAD-LINE", "DEAD-SNIPPET", "DRIFT-SNIPPET"}
    assert kinds["DEAD-FILE"] == {"dead_file"}
    assert kinds["DEAD-LINE"] == {"dead_line"}
    assert kinds["DEAD-SNIPPET"] == {"dead_snippet_symbol_gone"}
    assert kinds["DRIFT-SNIPPET"] == {"dead_snippet_form_drift"}
    # 无锚点的条目不进分子
    assert report["items_total"] == 7
    assert report["items_clean"] == 3


def test_anchor_path_regex_keeps_assetized_files_intact() -> None:
    mod = _load_module()
    # 仓内有 <name>.py.asset 资产化文件 —— 扩展名表缺 asset 时正则会截成 .py,
    # 把存在的文件报成 dead_file
    match = mod.ANCHOR_PATH_RE.search("见 `bin/panorama/assets/host/panorama-collect-main.py.asset`")
    assert match is not None
    assert match.group(1) == "bin/panorama/assets/host/panorama-collect-main.py.asset"


def test_collect_anchor_does_not_fake_green_without_git(tmp_path: Path) -> None:
    mod = _load_module()
    items = tmp_path / "items"
    _write_item(items, "DEAD-FILE", evidence_refs=["src/gone.py"])

    report = mod.collect_anchor(items, root=tmp_path)
    assert report["measured"] is False
    assert report["items_flagged"] is None
    assert "git 不可读" in report["reason"]


def test_self_test_passes_on_a_healthy_detector() -> None:
    mod = _load_module()
    assert mod.self_test(quiet=True) == 0
