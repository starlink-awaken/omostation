import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest


def load_module():
    path = Path(__file__).parents[3] / "bin" / "gac" / "gac-compute-onboard.py"
    spec = importlib.util.spec_from_file_location("gac_compute_onboard_magpie", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class Response:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_onboard_magpie_reads_models_and_quota_without_legacy_tools():
    module = load_module()
    responses = iter(
        [
            Response({"data": [{"id": "pool-code"}, {"id": "pool-reason"}]}),
            Response({"data": [{"provider": "codex", "windows": []}]}),
        ]
    )
    with patch.object(module.urllib.request, "urlopen", side_effect=lambda *args, **kwargs: next(responses)):
        result = module.onboard_magpie()
    assert result["status"] == "OK"
    assert result["source"] == "magpie"
    assert result["model_count"] == 2
    assert result["quota_status"] == "OK"
    assert result["quota_entries"] == 1


def test_onboard_magpie_fails_closed_when_loopback_unreadable():
    module = load_module()
    with patch.object(module.urllib.request, "urlopen", side_effect=TimeoutError("slow")):
        result = module.onboard_magpie()
    assert result["status"] == "FAIL"
    assert result["source"] == "magpie"


def test_legacy_entrypoints_delegate_to_magpie():
    module = load_module()
    with patch.object(module, "onboard_magpie", return_value={"status": "OK", "source": "magpie"}) as onboard:
        assert module.onboard_cc_switch(quick=True)["source"] == "magpie"
        assert module.onboard_codexbar()["replacement_for"] == "codexbar"
    assert onboard.call_count == 2


def test_onboard_magpie_uses_kept_quota_endpoint():
    module = load_module()
    paths = []
    responses = iter(
        [
            Response({"data": [{"id": "pool-code"}]}),
            Response({"data": [{"provider": "codex", "windows": []}]}),
        ]
    )

    def fake_urlopen(request, **kwargs):
        paths.append(request.full_url)
        return next(responses)

    with patch.object(module.urllib.request, "urlopen", side_effect=fake_urlopen):
        result = module.onboard_magpie()

    assert result["status"] == "OK"
    assert paths[1].endswith("/v1/magpie/quotas?kept=1")


def test_magpie_gateway_rejects_remote_or_credentialed_urls(monkeypatch):
    module = load_module()
    monkeypatch.setenv("MAGPIE_BASE_URL", "https://example.invalid")
    assert module._magpie_json("/v1/models") is None
    monkeypatch.setenv("MAGPIE_BASE_URL", "http://user:secret@127.0.0.1:3425")
    assert module._magpie_json("/v1/models") is None


def test_magpie_only_json_keeps_progress_out_of_stdout(monkeypatch, capsys):
    module = load_module()

    def fake_onboard_magpie(*, quick=False):
        print("progress")
        return {"status": "OK", "source": "magpie", "model_count": 1, "quota_count": 1}

    monkeypatch.setattr(module, "onboard_magpie", fake_onboard_magpie)
    monkeypatch.setattr(module.sys, "argv", ["gac-compute-onboard.py", "--json", "--magpie-only"])

    assert module.main() == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["scope"] == "magpie_only"
    assert payload["replacements"] == {"cc-switch": "magpie", "codexbar": "magpie"}
    assert captured.err == "progress\n"
