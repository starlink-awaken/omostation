"""2027-01-01: compute 探针带候选端点链 (本机 :8000 → tailnet oMLX 池)。

本机 :8000 自 2026-12-18 起不再监听; oMLX API Pool 实际在 tailnet 的
unit-mac-01/02 :8000。探针按顺序探测, 全部失败才返回 UNAVAILABLE 并带 attempts。
端点探测必须绕过系统代理 (Clash 的 `*.ts.net` 通配例外 urllib 不认, 会被送进
代理换回 502)。
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ASSET = ROOT / "bin/panorama/assets/host/refresh.py.asset"


def _load():
    if "probe_utils" not in sys.modules:
        stub = types.ModuleType("probe_utils")
        stub.redact_secrets = lambda text: text
        sys.modules["probe_utils"] = stub
    loader = importlib.machinery.SourceFileLoader("refresh_asset_compute", str(ASSET))
    spec = importlib.util.spec_from_loader("refresh_asset_compute", loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules["refresh_asset_compute"] = module
    loader.exec_module(module)
    return module


class _Response:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode()

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Opener:
    def __init__(self, func):
        self._func = func
        self.calls: list[str] = []

    def open(self, req, timeout=0):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        self.calls.append(url)
        return self._func(req, timeout)


def _install_fake_opener(module, monkeypatch, func):
    opener = _Opener(func)
    monkeypatch.setattr(module, "build_opener", lambda *handlers: opener)
    return opener


def _payload(model="Qwen3.6-27B-MLX-4bit"):
    return {
        "status": "healthy",
        "default_model": model,
        "engine_pool": {"model_count": 13, "loaded_count": 0,
                        "current_model_memory": 0, "final_ceiling": 51539607552},
    }


def test_falls_back_to_tailnet_pool_when_local_down(monkeypatch):
    module = _load()

    def fake_open(req, timeout=0):  # noqa: ARG001
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "127.0.0.1" in url:
            raise OSError("connection refused")
        return _Response(_payload())

    opener = _install_fake_opener(module, monkeypatch, fake_open)
    monkeypatch.setenv("ZHIXING_COMPUTE_HEALTH_URLS",
                       "http://127.0.0.1:8000/health,http://unit-mac-01.starling-lungfish.ts.net:8000/health")
    out = module.probe_compute()
    assert out["status"] == "healthy"
    assert out["model_count"] == 13
    assert out["endpoint"] == "http://unit-mac-01.starling-lungfish.ts.net:8000/health"
    assert len(opener.calls) == 2


def test_probe_uses_no_proxy_opener(monkeypatch):
    module = _load()
    seen: list = []

    def spy(*handlers):
        seen.extend(handlers)
        return _Opener(lambda req, timeout=0: _Response(_payload()))

    monkeypatch.setattr(module, "build_opener", spy)
    monkeypatch.setenv("ZHIXING_COMPUTE_HEALTH_URLS",
                       "http://unit-mac-01.starling-lungfish.ts.net:8000/health")
    out = module.probe_compute()
    assert out["status"] == "healthy"
    assert len(seen) == 1 and isinstance(seen[0], module.ProxyHandler)
    assert seen[0].proxies == {}  # 必须空代理表, 不受系统代理/环境变量影响


def test_default_candidates_include_local_and_tailnet():
    module = _load()
    urls = module._compute_health_urls()
    assert urls[0] == "http://127.0.0.1:8000/health"
    assert any("unit-mac-01" in u for u in urls)
    assert any("unit-mac-02" in u for u in urls)


def test_all_candidates_fail_returns_unavailable_with_attempts(monkeypatch):
    module = _load()

    def fake_open(req, timeout=0):  # noqa: ARG001
        raise TimeoutError("timed out")

    _install_fake_opener(module, monkeypatch, fake_open)
    monkeypatch.setenv("ZHIXING_COMPUTE_HEALTH_URLS",
                       "http://a.invalid/health,http://b.invalid/health")
    out = module.probe_compute()
    assert out["status"] == "UNAVAILABLE"
    assert out["attempts"] == ["TimeoutError", "TimeoutError"]
    assert out["error"] == "TimeoutError"


def test_compute_collector_asset_is_registered_and_delegates():
    text = (ROOT / "bin/panorama/assets/host/collectors.compute.py.asset").read_text(encoding="utf-8")
    assert '@register("compute"' in text
    assert "from refresh import probe_compute" in text
    assert "ComputeCollector" in text
    assert "127.0.0.1:8000" not in text  # 薄壳, 不再内联第二份端点逻辑
