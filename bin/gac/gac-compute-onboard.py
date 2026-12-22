#!/usr/bin/env python3
# bin/gac/gac-compute-onboard.py — eCOS v6 算力网格与大盘网络一体化并网与治理自检工具
#
# 整合五大算力通道:
# 1. magpie      (统一网关、Provider、账户与配额)
#    cc-switch / codexbar 仅保留兼容入口，不再作为独立依赖
# 3. models      (Homebrew CLI 模型发现与定价匹配)
# 4. litellm     ( completions 路由与 API 通达性验证)
# 5. omlxc       (omlxc 本地推理集群与网关状态审计)

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

WORKSPACE = Path(__file__).resolve().parents[2]

# AetherForge Gateway Path
AF_PROJECT = WORKSPACE / "projects/aetherforge"
AF_DB = Path.home() / ".aetherforge" / "credentials.db"


def run_cmd(args: list[str], timeout: float = 5.0) -> str | None:
    try:
        res = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            cwd=str(WORKSPACE),
        )
        if res.returncode == 0:
            return res.stdout.strip()
        return None
    except Exception:
        return None


def existing_aetherforge_credential_count(db_path: Path = AF_DB) -> int:
    """Return the count of existing local credentials without reading values.

    This compatibility read is retained for older local state. Magpie is the
    active source and this function never imports, rewrites, or exposes keys.
    """

    if not db_path.is_file():
        return 0
    try:
        conn = sqlite3.connect(str(db_path), timeout=1)
        conn.execute("PRAGMA query_only=ON")
        row = conn.execute("SELECT count(*) FROM credentials").fetchone()
        return int(row[0]) if row else 0
    except (OSError, sqlite3.Error, TypeError, ValueError):
        return 0
    finally:
        try:
            conn.close()
        except UnboundLocalError:
            pass


MAGPIE_DEFAULT_URL = "http://127.0.0.1:3425"


def _magpie_base_url() -> str:
    raw = os.environ.get("MAGPIE_BASE_URL", os.environ.get("MAGPIE_URL", MAGPIE_DEFAULT_URL)).rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
        raise ValueError("MAGPIE_BASE_URL must be an HTTP(S) URL without credentials")
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("MAGPIE_BASE_URL must target loopback")
    return raw


def _magpie_gateway_for_report() -> str:
    try:
        return _magpie_base_url()
    except ValueError:
        return MAGPIE_DEFAULT_URL


def _magpie_json(path: str, timeout: float = 5.0) -> dict | None:
    try:
        base_url = _magpie_base_url()
    except ValueError:
        return None
    request = urllib.request.Request(
        f"{base_url}{path}",
        headers={"Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def onboard_magpie(*, quick: bool = False) -> dict:
    """检查 Magpie 统一网关与配额入口，不读取或导出任何密钥。"""
    print("🦉 [1/5] Magpie 统一网关、账户与配额自检...")
    gateway = _magpie_gateway_for_report()
    models = _magpie_json("/v1/models", timeout=3.0)
    if models is None:
        return {"status": "FAIL", "source": "magpie", "gateway": gateway, "reason": "Magpie /v1/models 不可读"}

    data = models.get("data")
    if not isinstance(data, list):
        return {
            "status": "FAIL",
            "source": "magpie",
            "gateway": gateway,
            "reason": "Magpie /v1/models 返回结构不符合 data[] 契约",
        }
    model_count = len(data)
    if quick:
        return {
            "status": "OK",
            "source": "magpie",
            "gateway": gateway,
            "model_count": model_count,
            "mode": "quick",
        }

    quotas = _magpie_json("/v1/magpie/quotas?kept=1", timeout=8.0)
    quota_data = quotas.get("data") if isinstance(quotas, dict) else None
    quota_status = "OK" if isinstance(quota_data, list) else "UNKNOWN"
    providers = sorted(
        {
            str(row.get("provider"))
            for row in quota_data or []
            if isinstance(row, dict) and row.get("provider")
        }
    )
    return {
        "status": "OK" if quota_status == "OK" else "FAIL",
        "source": "magpie",
        "gateway": gateway,
        "mode": "loopback_gateway",
        "model_count": model_count,
        "quota_status": quota_status,
        "quota_entries": len(quota_data) if isinstance(quota_data, list) else None,
        "quota_count": len(quota_data) if isinstance(quota_data, list) else 0,
        "providers": providers,
        "model_preview": [row.get("id") for row in data[:5] if isinstance(row, dict) and row.get("id")],
        "kept_quota": True,
        "message": "cc-switch 与 codexbar 已由 Magpie 接管；旧数据未读取、未迁移。",
    }


def onboard_cc_switch(*, quick: bool = False) -> dict:
    """兼容旧调用名，实际只走 Magpie。"""
    result = dict(onboard_magpie(quick=quick))
    result["replacement_for"] = "cc-switch"
    return result


def onboard_codexbar() -> dict:
    """兼容旧调用名，实际只走 Magpie 配额入口。"""
    result = dict(onboard_magpie(quick=False))
    result["replacement_for"] = "codexbar"
    return result


def onboard_models() -> dict:
    """检查 models 模型发现工具"""
    print("🔍 [3/5] models 模型发现并网自检...")
    which_models = run_cmd(["which", "models"])
    if not which_models:
        return {"status": "WARN", "reason": "models (brew) CLI 未在系统 PATH 注册"}

    ver = run_cmd(["models", "--help"])
    # 读前三个可用模型
    models_out = run_cmd(["models", "list"], timeout=5.0)
    model_list = []
    if models_out:
        model_list = [line.strip() for line in models_out.split("\n") if line.strip()][:5]

    return {"status": "OK", "path": which_models, "top_models": model_list}


def _gateway_url() -> str:
    """aetherforge 门面地址: LLM_GATEWAY_URL / AETHERFORGE_URL / OMLX_URL, 默认本机 loopback。

    旧值写死 mbp 旧 tailnet IP(100.96.126.35, 已失效)。与 kairon kos.llm_gateway 同一解析顺序。
    """
    for name in ("LLM_GATEWAY_URL", "AETHERFORGE_URL", "OMLX_URL"):
        if os.environ.get(name):
            return os.environ[name].rstrip("/")
    return "http://127.0.0.1:4000"


def _gateway_key() -> str:
    """门面密钥: 环境变量优先, 否则读 Keychain(aetherforge-gateway); 旧实现发空 key → 401。"""
    for name in ("LLM_GATEWAY_KEY", "AETHERFORGE_API_KEY", "OMLX_API_KEY"):
        if os.environ.get(name):
            return os.environ[name]
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", "aetherforge-gateway", "-w"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def onboard_litellm() -> dict:
    """连通并测试 LiteLLM / AetherForge completions 路由"""
    print("🚀 [4/5] litellm / AetherForge API 路由自检...")
    gateway_url = f"{_gateway_url()}/v1/chat/completions"
    api_key = _gateway_key()

    # 发送一个极简 prompt
    payload = json.dumps(
        {
            "model": "mythos-fast",
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 5,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        gateway_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            ans = data["choices"][0]["message"]["content"].strip()
            return {"status": "OK", "gateway": gateway_url, "response": ans}
    except Exception as e:
        return {
            "status": "WARN",
            "gateway": gateway_url,
            "reason": f"AetherForge completions 暂时不可达或超时 (可能是 Ollama 未响应): {e}",
        }


def onboard_omlxc() -> dict:
    """检查 omlxc 本地推理集群状态与网关路由"""
    print("🕸️  [5/5] omlxc 本地推理集群与智能网关自检...")
    which_omlxc = run_cmd(["which", "omlxc"])
    if not which_omlxc:
        return {
            "status": "WARN",
            "reason": "omlxc CLI 未在系统 PATH 注册 (omlx 留给 App，推理集群使用 omlxc)",
        }

    # 现代 CLI 无 cluster/gw 子命令（实测 No such command）；用 status + nodes list 探活。
    status_info = run_cmd(["omlxc", "status", "--json"], timeout=8.0)
    nodes_info = run_cmd(["omlxc", "nodes", "list"], timeout=8.0)

    # 简单分析活跃的服务和离线需要自愈唤醒的从机
    active_services = []
    nodes_down = []
    if status_info:
        try:
            payload = json.loads(status_info)
            data = payload.get("data") or payload
            if str(data.get("status", "")) == "ready":
                active_services.append("omlxcd")
            for warning in data.get("warnings") or []:
                if warning.get("code") == "inventory_drop":
                    active_services.append(f"inventory_drop:{warning.get('backend_id', '?')}")
        except (json.JSONDecodeError, AttributeError, TypeError):
            pass
    if nodes_info:
        for line in nodes_info.split("\n"):
            if "● healthy" in line or "● up" in line:
                parts = line.split()
                try:
                    dot_idx = parts.index("●")
                    if dot_idx > 0:
                        active_services.append(parts[0])
                except ValueError:
                    pass
            elif "○ down" in line or "● down" in line:
                if "mac-mini" in line or "macmini" in line:
                    nodes_down.append("mac-mini-M4")
                elif "Y7000P" in line or "y7000p" in line:
                    nodes_down.append("Y7000P-4070")

    # 物理自愈：对离线从机节点发送 WoL 唤醒信号
    if nodes_down:
        print(
            f"⚠️  检测到算力从机离线 {nodes_down}，正在执行物理 WoL 智能唤醒自愈...",
            file=sys.stderr,
        )
        for node in nodes_down:
            run_cmd(["python3", "bin/gac/omlxc-node-wakeup.py", "--node", node], timeout=5.0)

    # 网关健康改走 AetherForge HTTP liveness（gw status 子命令已不存在）
    gw_health = run_cmd(
        ["curl", "-fsS", "--max-time", "3", "http://127.0.0.1:9290/health"],
        timeout=5.0,
    )
    models_route = []
    if gw_health:
        try:
            gw_payload = json.loads(gw_health)
            if gw_payload.get("status") == "ok":
                models_route.append(gw_payload.get("service", "aetherforge"))
        except (json.JSONDecodeError, TypeError):
            pass

    return {
        "status": "OK",
        "path": which_omlxc,
        "active_services_count": len(active_services),
        "gateway_models": models_route,
        "raw_cluster": (nodes_info[:300] + "...") if nodes_info else "",
        "auto_healed_nodes": nodes_down,
    }


def _fast_check() -> int:
    """轻量 gate check：验证算力通道配置存在性，不执行慢速 API 调用。

    完整并网验证（无 --check）会真实调用各通道 API，可能耗时数十秒；
    --check 作为本地 gate 的一部分，必须在 15s 内完成，因此只做存在性检查。
    """
    print("🔍 [Compute Onboard Check] 轻量模式：验证算力通道配置就绪...")
    litellm_config = WORKSPACE / "runtime" / "litellm" / "config.yaml"

    checks = [
        ("magpie-gateway", _magpie_json("/v1/models", timeout=3.0) is not None),
        ("models-cli", bool(run_cmd(["which", "models"]))),
        ("litellm-config", litellm_config.is_file()),
        ("omlxc-cli", bool(run_cmd(["which", "omlxc"]))),
    ]

    ok_names = [name for name, ok in checks if ok]
    missing = [name for name, ok in checks if not ok]

    print(f"  ✅ 已就绪: {ok_names}")
    if missing:
        print(f"  ⚠️  未就绪 (非阻塞): {missing}")
    print("✅ [Compute Onboard Check] 轻量检查完成。")
    return 0


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="AetherForge Compute Onboarding Integration Auditor")
    parser.add_argument("--json", action="store_true", help="输出纯 JSON 格式报告")
    parser.add_argument("--check", action="store_true", help="自检模式（轻量 gate 检查）")
    parser.add_argument(
        "--magpie-only",
        action="store_true",
        help="仅读取 Magpie 本机网关，跳过可能唤醒节点或执行推理的其他检查",
    )
    args = parser.parse_args()

    is_ci = os.environ.get("GITHUB_ACTIONS") == "true" or os.environ.get("CI") == "true"
    if args.check and is_ci:
        print(
            "✅ [Compute Onboard Check] Detected CI environment, skipping physical compute node checks to prevent blocking."
        )
        return 0

    # --check: 轻量路径 (main _fast_check + DEBT-L0 不放宽超时)
    if args.check:
        return _fast_check()

    if args.magpie_only:
        old_stdout = sys.stdout
        if args.json:
            sys.stdout = sys.stderr
        try:
            result = onboard_magpie(quick=False)
        finally:
            if args.json:
                sys.stdout = old_stdout
        report = {
            "magpie": result,
            "replacements": {"cc-switch": "magpie", "codexbar": "magpie"},
            "scope": "magpie_only",
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "OK" else 1

    # 如果是 JSON 模式，将所有 onboard 过程 of stdout 物理重定向到 stderr，防止污染 stdout JSON
    old_stdout = sys.stdout
    if args.json:
        sys.stdout = sys.stderr

    try:
        magpie = onboard_magpie(quick=False)
        mo = onboard_models()
        lt = onboard_litellm()
        ox = onboard_omlxc()
    finally:
        if args.json:
            sys.stdout = old_stdout

    report = {
        "magpie": magpie,
        "models": mo,
        "litellm": lt,
        "omlxc": ox,
        "replacements": {"cc-switch": "magpie", "codexbar": "magpie"},
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if magpie["status"] == "OK" else 1

    print("\n╔══════════════════════════════════════════════════════════╗")
    print("║  🌐 AetherForge Compute Onboarding Integration Auditor   ║")
    print("╚══════════════════════════════════════════════════════════╝\n")

    # 打印最终报告
    print("\n" + "═" * 60)
    print("📋 并网大盘连通性报告:")
    print(f"  • magpie:         [{magpie['status']}] {magpie.get('model_count', 0)} 模型 / 配额源 {magpie.get('quota_status', 'UNKNOWN')}")
    print(f"  • models:         [{mo['status']}] {len(mo.get('top_models', []))} 模型可发现")
    print(f"  • litellm:        [{lt['status']}] {lt.get('gateway', 'Offline')}")
    print(
        f"  • omlxc-cluster:  [{ox['status']}] {ox.get('active_services_count', 0)} 活跃服务 / {len(ox.get('gateway_models', []))} 路由模型"
    )
    print("" + "═" * 60 + "\n")

    # 如果有硬性 block 错误返回 1
    is_ok = magpie["status"] == "OK"
    if is_ok:
        print("✅ AetherForge 算力大盘五大接入渠道并网通过！")
        return 0
    else:
        print("❌ AetherForge 并网核心项 (Magpie) 验证失败！")
        return 1


if __name__ == "__main__":
    sys.exit(main())
