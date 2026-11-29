import importlib.util
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "bin/panorama/panorama-collect.py"


def _module():
    spec = importlib.util.spec_from_file_location("panorama_debt_source_test", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(repo: Path, *args: str) -> None:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    assert completed.returncode == 0


def _repo_with_origin(tmp_path: Path, origin_url: str, *, tracking_ref: bool = True) -> Path:
    repo = tmp_path / "checkout"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "agent@example.invalid")
    _git(repo, "config", "user.name", "agent")
    (repo / "file.txt").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "file.txt")
    _git(repo, "commit", "-q", "-m", "seed")
    _git(repo, "remote", "add", "origin", origin_url)
    if tracking_ref:
        _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return repo


def test_debt_source_observation_reports_tree_identity(tmp_path) -> None:
    module = _module()
    repo = _repo_with_origin(
        tmp_path, "https://github.com/starlink-awaken/omostation.git"
    )

    observation = module.collect_debt_source_observation(code_root=repo)

    assert observation["schema"] == "panorama-debt-source-observation/v1"
    assert observation["status"] == "OBSERVED"
    assert observation["error_class"] is None
    value = observation["value"]
    assert value["root"] == str(repo.resolve())
    assert len(value["head_oid"]) == 40
    assert value["origin_kind"] == "official_github"
    assert value["tracking_ref_authoritative"] is True
    assert value["tracking_ref_basis"] == "upstream_main"
    assert value["local_origin_main_oid"] == value["head_oid"]
    assert observation["provenance"]["kind"] == "direct-read"
    assert observation["provenance"]["source_ref"].endswith("::collect_debt_source")
    assert observation["source_digest"]


def test_debt_source_marks_local_mirror_tracking_ref_as_unproven(tmp_path) -> None:
    module = _module()
    mirror = tmp_path / "mirror"
    mirror.mkdir()
    repo = _repo_with_origin(tmp_path, str(mirror))

    observation = module.collect_debt_source_observation(code_root=repo)

    value = observation["value"]
    assert observation["status"] == "OBSERVED"
    assert value["origin_kind"] == "local_path"
    assert value["origin_url"] == str(mirror)
    assert value["tracking_ref_authoritative"] is False
    assert value["tracking_ref_basis"] == "local_mirror_only"

    phrase = module._debt_source_phrase(observation)
    assert phrase.startswith(f"read from {value['root']}@{value['head_oid'][:12]}")
    assert "currency is unproven" in phrase


def test_debt_source_stays_unknown_when_git_read_fails(tmp_path) -> None:
    module = _module()
    not_a_repo = tmp_path / "not-a-repo"
    not_a_repo.mkdir()

    observation = module.collect_debt_source_observation(code_root=not_a_repo)

    assert observation["status"] == "UNKNOWN"
    assert observation["observation_status"] == "UNKNOWN"
    assert observation["value"] is None
    assert observation["source_digest"] is None
    assert observation["error_class"] == "debt_source_git_read_failed"
    assert module._debt_source_phrase(observation) == "whose source tree is unknown"


def test_debt_alerts_carry_item_identity(tmp_path, monkeypatch) -> None:
    module = _module()
    code = tmp_path / "code"
    monkeypatch.setattr(module, "CODE_ROOT", code)
    monkeypatch.setattr(module, "ROOT", tmp_path / "runtime")
    _write(
        code / ".omo/debt/items/open-high.yaml",
        "id: OPEN-HIGH\ntitle: Open high debt\nlifecycle_state: open\nseverity: high\n",
    )
    _write(
        code / ".omo/debt/items/closed.yaml",
        "id: CLOSED-ONE\ntitle: Closed debt\nlifecycle_state: closed\nseverity: high\n",
    )

    alerts = module.collect_alerts(ci={})

    assert alerts["total"] == 1
    assert alerts["high"] == 1
    alert = alerts["alerts"][0]
    assert alert["debt_id"] == "OPEN-HIGH"
    assert alert["debt_status"] == "open"
    assert alert["debt_path"] == ".omo/debt/items/open-high.yaml"


def test_alerts_report_truncation_and_carry_source(tmp_path, monkeypatch) -> None:
    module = _module()
    code = tmp_path / "code"
    monkeypatch.setattr(module, "CODE_ROOT", code)
    monkeypatch.setattr(module, "ROOT", tmp_path / "runtime")
    for index in range(32):
        _write(
            code / f".omo/debt/items/debt-{index:02d}.yaml",
            f"id: DEBT-{index:02d}\ntitle: Debt {index}\nlifecycle_state: open\nseverity: medium\n",
        )

    alerts = module.collect_alerts(ci={})

    assert alerts["total"] == 32
    assert len(alerts["alerts"]) == 30
    assert alerts["hidden"] == 2
    assert alerts["source"]["schema"] == "panorama-debt-source-observation/v1"


def test_debt_report_flags_its_own_truncation(tmp_path, monkeypatch) -> None:
    module = _module()
    code = tmp_path / "code"
    monkeypatch.setattr(module, "CODE_ROOT", code)
    monkeypatch.setattr(module, "ROOT", tmp_path / "runtime")
    for index in range(18):
        _write(
            code / f".omo/debt/items/debt-{index:02d}.yaml",
            f"id: DEBT-{index:02d}\ntitle: Debt {index}\nlifecycle_state: open\nseverity: medium\n",
        )

    report = module.collect_debt()

    assert report["total"] == 18
    assert len(report["debts"]) == 15
    assert report["hidden"] == 3
    assert report["source"]["schema"] == "panorama-debt-source-observation/v1"


def test_agent_brief_names_the_alert_source_tree() -> None:
    module = _module()
    source = {
        "schema": "panorama-debt-source-observation/v1",
        "status": "OBSERVED",
        "value": {
            "root": "/tmp/mirror",
            "head_oid": "92183b493e010f3ec8fd30ce5e2b22b84d37f955",
            "head_committed_at": "2026-11-25T09:00:00+00:00",
            "origin_kind": "local_path",
            "tracking_ref_authoritative": False,
            "tracking_ref_basis": "local_mirror_only",
        },
    }
    payload = {
        "generated_at": "2026-11-29T00:00:00+00:00",
        "alerts": {
            "total": 11,
            "high": 11,
            "hidden": 3,
            "alerts": [{"severity": "high", "source": "debt", "msg": "开放债务: Example"}],
            "source": source,
        },
    }

    brief = module.collect_agent_visibility(payload)

    assert brief["debt_source"] == source
    assert brief["work_state"]["alerts"]["hidden"] == 3
    triage = next(a for a in brief["next_actions"] if a["id"] == "triage-high-alerts")
    assert "11 high-severity alert(s)" in triage["detail"]
    assert "read from /tmp/mirror@92183b493e01" in triage["detail"]
    assert "currency is unproven" in triage["detail"]
