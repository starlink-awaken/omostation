import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "bin" / "gac" / "debt-predictor.py"


def run_predictor(args: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPT)]
    if args:
        cmd.extend(args)
    return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)


class TestDebtPredictor:
    def test_predict_insufficient_history(self, tmp_path: Path):
        metrics_file = tmp_path / "metrics-store.jsonl"
        debt_dir = tmp_path / "empty-debt"
        debt_dir.mkdir(parents=True)
        result = run_predictor(
            [
                "--threshold",
                "10",
                "--metrics-file",
                str(metrics_file),
                "--debt-dir",
                str(debt_dir),
            ]
        )
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "error" in data["prediction"]

    def test_predict_with_history(self, tmp_path: Path):
        metrics_file = tmp_path / "metrics-store.jsonl"
        for i in range(10):
            with metrics_file.open("a", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {
                            "timestamp": f"2026-08-0{i + 1}T00:00:00Z",
                            "check": "check-a",
                            "ok": True,
                            "duration_ms": 10,
                        }
                    )
                    + "\n"
                )
        result = run_predictor(["--threshold", "100", "--metrics-file", str(metrics_file)])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "prediction" in data

    def test_snapshot_counts_debt_items(self, tmp_path: Path):
        debt_dir = tmp_path / "debt" / "items"
        debt_dir.mkdir(parents=True)
        (debt_dir / "DEBT-1.yaml").write_text("id: DEBT-1\nstatus: open\nseverity: high\n", encoding="utf-8")
        (debt_dir / "DEBT-2.yaml").write_text("id: DEBT-2\nstatus: closed\nseverity: low\n", encoding="utf-8")
        result = run_predictor(["--threshold", "10", "--debt-dir", str(debt_dir)])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["snapshot"]["total"] == 2
        assert data["snapshot"]["by_status"]["open"] == 1
        assert data["snapshot"]["by_severity"]["high"] == 1


class TestDefaultMetricsPlane:
    """默认 metrics 读面经 projection_read 解析 (canonical 优先, legacy 兜底)。

    2026-12-02: 旧实现把 `.omo/state/metrics-store.jsonl` 写死在模块常量里, 于是
    在没跑过写者的检出/机器上直接报 "metrics-store.jsonl not found"（实测）。
    """

    def test_default_resolves_canonical_in_declared_state_root(
        self, tmp_path: Path, monkeypatch
    ):
        canonical = tmp_path / ".omo/state/runtime/metrics-store.jsonl"
        canonical.parent.mkdir(parents=True, exist_ok=True)
        canonical.write_text(
            '{"timestamp":"2026-12-01T00:00:00Z","ok":true}\n'
            '{"timestamp":"2026-12-02T00:00:00Z","ok":true}\n',
            encoding="utf-8",
        )
        monkeypatch.setenv("OMOSTATION_STATE_ROOT", str(tmp_path))

        import importlib.util

        spec = importlib.util.spec_from_file_location("debt_predictor_plane", SCRIPT)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules["debt_predictor_plane"] = mod
        spec.loader.exec_module(mod)

        assert mod.default_metrics_file() == canonical

    def test_default_falls_back_to_legacy_when_canonical_absent(
        self, tmp_path: Path, monkeypatch
    ):
        monkeypatch.delenv("OMOSTATION_STATE_ROOT", raising=False)
        import importlib.util

        spec = importlib.util.spec_from_file_location("debt_predictor_legacy", SCRIPT)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        sys.modules["debt_predictor_legacy"] = mod
        spec.loader.exec_module(mod)

        # 未声明 profile 时 state_root()==code_root() ⇒ 回落检出根下的 legacy 路径
        assert mod.default_metrics_file() == REPO_ROOT / ".omo/state/metrics-store.jsonl"
