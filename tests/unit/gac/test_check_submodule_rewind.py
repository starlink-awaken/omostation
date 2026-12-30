import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "bin" / "gac" / "check-submodule-rewind.py"


def run_check(args: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCRIPT)]
    if args:
        cmd.extend(args)
    return subprocess.run(cmd, capture_output=True, text=True, cwd=REPO_ROOT)


class TestBasicFunctionality:
    def test_current_main_passes(self):
        result = run_check()
        assert result.returncode == 0
        assert "OK" in result.stdout

    def test_json_output(self):
        result = run_check(["--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert data["ok"] is True
        assert data["violations"] == []

    def test_verbose_output(self):
        result = run_check(["--verbose"])
        assert result.returncode == 0
        assert "OK" in result.stdout

    def test_json_schema(self):
        result = run_check(["--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "ok" in data
        assert "violations" in data
        assert "details" in data
        assert isinstance(data["violations"], list)
        assert isinstance(data["details"], list)

    def test_json_has_warns_and_counts(self):
        result = run_check(["--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        assert "warns" in data
        assert "tolerance_counts" in data
        assert isinstance(data["warns"], list)
        assert isinstance(data["tolerance_counts"], dict)

    def test_warn_threshold_flag(self):
        result = run_check(["--warn-threshold", "999"])
        assert result.returncode == 0
        assert "OK" in result.stdout

    def test_tolerance_layer_regression(self):
        import importlib.util
        import inspect

        spec = importlib.util.spec_from_file_location(
            "check_submodule_rewind",
            REPO_ROOT / "bin" / "gac" / "check-submodule-rewind.py",
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        params = list(inspect.signature(mod.is_descendant_or_equal).parameters.keys())
        assert params[0] == "descendant_candidate"
        assert params[1] == "ancestor_candidate"


class TestGetPreviousPointer:
    """get_previous_pointer must return the submodule gitlink pointer value at the
    last commit that touched the path — NOT the main-repo commit SHA.

    Regression: the old implementation returned `git log -1 --format=%H -- <path>`
    (the main-repo commit SHA), which never exists in the submodule's object store.
    That forced is_descendant_or_equal into the sha-missing tolerance layer and
    masked every real rewind.
    """

    def _load_module(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "check_submodule_rewind",
            REPO_ROOT / "bin" / "gac" / "check-submodule-rewind.py",
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return mod

    def _remove_real_gitlink(self, tmp_path, monkeypatch):
        mod = self._load_module()
        parent = TestRangeGateBehindVsRewind._fixture(tmp_path)
        g = TestRangeGateBehindVsRewind._g
        path = "sub"
        parent_pin_commit = g(parent, "rev-parse", "HEAD").stdout.strip()
        child_pin = g(parent / path, "rev-parse", "HEAD").stdout.strip()
        tree = g(parent, "ls-tree", parent_pin_commit, "--", path).stdout.strip()
        assert tree.split()[:3] == ["160000", "commit", child_pin]
        # Remove only the actual index Gitlink, retaining the declaration and
        # child object history. This is the current detached-root topology.
        g(parent, "update-index", "--force-remove", path)
        g(parent, "commit", "-m", "remove actual gitlink")
        removal_commit = g(parent, "rev-parse", "HEAD").stdout.strip()
        assert g(parent, "ls-tree", removal_commit, "--", path).stdout == ""
        assert g(parent, "log", "--first-parent", "-1", "--format=%H", "--", path).stdout.strip() == removal_commit
        monkeypatch.setattr(mod, "REPO_ROOT", parent)
        assert path not in mod.get_current_gitlinks()
        return mod, path, child_pin, parent_pin_commit, removal_commit

    def test_returns_gitlink_pointer_not_commit_sha(self, tmp_path, monkeypatch):
        mod, path, child_pin, parent_pin_commit, removal_commit = self._remove_real_gitlink(tmp_path, monkeypatch)
        result = mod.get_previous_pointer(path)
        assert result == child_pin
        assert result != parent_pin_commit and result != removal_commit

    def test_returns_40_hex_sha(self, tmp_path, monkeypatch):
        import re

        mod, path, child_pin, _, _ = self._remove_real_gitlink(tmp_path, monkeypatch)
        result = mod.get_previous_pointer(path)
        assert result == child_pin
        assert re.fullmatch(r"[0-9a-f]{40}", result), f"not a 40-hex SHA: {result!r}"

    def test_no_previous_gitlink_is_not_measured_as_pointer(self, tmp_path, monkeypatch):
        mod, _, _, _, _ = self._remove_real_gitlink(tmp_path, monkeypatch)
        assert mod.get_previous_pointer("never-a-gitlink") is None


class TestToleranceLayerDetection:
    """Verify tolerance layer reasons are populated in JSON output."""

    def test_details_have_reason_field(self):
        result = run_check(["--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        for detail in data["details"]:
            assert "reason" in detail
            assert detail["reason"] != ""

    def test_valid_reasons_are_known(self):
        KNOWN_REASONS = {
            "same-commit",
            "sha-missing",
            "default-branch",
            "any-ref",
            "force-pushed-away",
            "feature-branch",
            "detached-head-tip",
            "rewind-or-unrelated",
        }
        result = run_check(["--json"])
        assert result.returncode == 0
        data = json.loads(result.stdout)
        for detail in data["details"]:
            reason_prefix = detail["reason"].split(":")[0]
            assert reason_prefix in KNOWN_REASONS, f"Unknown reason: {detail['reason']}"


class TestRangeGateBehindVsRewind:
    """"--range must judge what head DID, not how new it is.

    base is origin/main in the pre-push hook, so a branch cut before someone else's
    submodule bump used to be reported as rewinding a pointer it never touched — and
    the offered remedies were to commit that foreign gitlink or to register a
    gitlink-regress debt fingerprint for a rewind that did not happen.
    Repos here are synthetic so both verdicts are deterministic and offline.
    """

    @staticmethod
    def _load():
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "check_submodule_rewind",
            REPO_ROOT / "bin" / "gac" / "check-submodule-rewind.py",
        )
        mod = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(mod)
        return mod

    @staticmethod
    def _g(cwd, *args):
        cmd = ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.invalid"]
        cmd += list(args)
        return subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            check=True,
        )

    @classmethod
    def _fixture(cls, tmp_path):
        sub_src = tmp_path / "sub-src"
        sub_src.mkdir()
        cls._g(sub_src, "init", "-b", "main")
        (sub_src / "file.txt").write_text("s1\n", encoding="utf-8")
        cls._g(sub_src, "add", "file.txt")
        cls._g(sub_src, "commit", "-m", "s1")

        parent = tmp_path / "parent"
        parent.mkdir()
        cls._g(parent, "init", "-b", "main")
        (parent / "README.md").write_text("parent\n", encoding="utf-8")
        cls._g(parent, "add", "README.md")
        cls._g(parent, "commit", "-m", "init")
        cls._g(
            parent,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(sub_src),
            "sub",
        )
        cls._g(parent, "commit", "-m", "add submodule at s1")
        return parent

    @staticmethod
    def _sub_commit(parent, message):
        sub = parent / "sub"
        (sub / "file.txt").write_text(message + "\n", encoding="utf-8")
        TestRangeGateBehindVsRewind._g(sub, "add", "file.txt")
        TestRangeGateBehindVsRewind._g(sub, "commit", "-m", message)
        return TestRangeGateBehindVsRewind._g(sub, "rev-parse", "HEAD").stdout.strip()

    def test_branch_behind_base_is_not_a_rewind(self, tmp_path, capsys):
        parent = self._fixture(tmp_path)
        self._g(parent, "branch", "feature")
        self._g(parent, "checkout", "feature")
        (parent / "work.txt").write_text("unrelated delivery\n", encoding="utf-8")
        self._g(parent, "add", "work.txt")
        self._g(parent, "commit", "-m", "unrelated change")
        self._g(parent, "checkout", "main")
        self._sub_commit(parent, "s2")
        self._g(parent, "add", "sub")
        self._g(parent, "commit", "-m", "main bumps submodule pointer")

        rc = self._load().run_ancestry_gate(
            "main", "feature", parent, write_debt=False, json_out=False
        )

        out = capsys.readouterr().out
        assert rc == 0, "a branch that never touched the gitlink must not read as rewind"
        assert "[INFO] sub:" in out
        assert "FAIL" not in out

    def test_real_pointer_rewind_still_fails(self, tmp_path, capsys):
        parent = self._fixture(tmp_path)
        self._g(parent, "branch", "feature")
        self._g(parent, "checkout", "feature")
        self._sub_commit(parent, "s2-feature")
        self._g(parent, "add", "sub")
        self._g(parent, "commit", "-m", "feature moves pointer")
        self._g(parent, "checkout", "main")
        self._g(parent / "sub", "checkout", "-b", "side-line", "HEAD~1")
        self._sub_commit(parent, "s2-main")
        self._g(parent, "add", "sub")
        self._g(parent, "commit", "-m", "main moves pointer elsewhere")

        rc = self._load().run_ancestry_gate(
            "main", "feature", parent, write_debt=False, json_out=True
        )

        payload = json.loads(capsys.readouterr().out)
        assert rc == 1, "head moving the pointer to a non-descendant is still a rewind"
        assert [v["path"] for v in payload["violations"]] == ["sub"]
        assert payload["behind"] == []
