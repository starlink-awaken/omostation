from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[2]


def _load_script(relative_path: str, module_name: str):
    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


registry = _load_script("bin/ssot/scene-card-registry.py", "scene_card_registry_under_test")
connector = _load_script(
    "bin/gac/scene-journey-connector.py",
    "scene_journey_connector_under_test",
)


def _write_scene_card(root: Path, scene_id: str, *, schema: str = "scene-card/v2") -> Path:
    path = root / "docs" / "scene-cards" / f"{scene_id}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                f"schema: {schema}",
                "bet: BET-Y1Q4-T7-08",
                'falsifier: "no useful output"',
                f"scene_id: {scene_id}",
                "lifecycle: assisted",
                f"journey_id: {scene_id}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    return path


def test_registry_accepts_current_v2_card_without_legacy_fields(tmp_path: Path) -> None:
    card_path = _write_scene_card(tmp_path, "current-v2")

    assert registry.validate_scene(card_path) == []


def test_registry_reports_legacy_schema_as_warning(tmp_path: Path) -> None:
    card_path = _write_scene_card(tmp_path, "legacy-v1", schema="scene-card/v1")

    assert registry.validate_scene(card_path) == []
    assert any("legacy" in warning for warning in registry.scene_warnings(card_path))


def test_connector_reads_and_writes_only_selected_root(tmp_path: Path, monkeypatch) -> None:
    card_path = _write_scene_card(tmp_path, "isolated-scene")
    journey_path = tmp_path / "docs" / "journey-specs" / "isolated-scene.yaml"
    journey_path.parent.mkdir(parents=True, exist_ok=True)
    journey_path.write_text("states: []\ntransitions: []\n", encoding="utf-8")

    # 状态面落 state 根（ADR-0456），与 `--root`（检出根，读场景卡用）分离:
    # 不声明它, 写面就会落回检出 —— 那正是本用例要钉的回归。
    monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path))

    assert connector.list_eligible_cards(tmp_path)[0]["path"] == str(card_path)
    state_path = tmp_path / ".omo" / "state" / "scene-journey-map.json"
    assert not state_path.exists()

    checkout_state = ROOT / ".omo" / "state" / "scene-journey-map.json"
    before = checkout_state.read_bytes() if checkout_state.exists() else None

    result = connector.create_journey("isolated-scene", tmp_path)

    assert result["ok"] is True
    assert state_path.exists()
    after = checkout_state.read_bytes() if checkout_state.exists() else None
    assert after == before, "状态面写到了检出根而不是 state 根"
