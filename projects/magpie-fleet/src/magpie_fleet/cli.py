from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from magpie_fleet.doctor import doctor, plan, verify
from magpie_fleet.manifest import ManifestError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="magpie-fleet", description="Secret-safe, read-only Magpie host preflight")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "plan", "verify"):
        item = sub.add_parser(name)
        item.add_argument("--manifest", type=Path, required=True)
        item.add_argument("--providers", type=Path)
        item.add_argument("--json", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = {
            "doctor": doctor,
            "plan": plan,
            "verify": verify,
        }[args.command](args.manifest, args.providers) if args.command != "verify" else verify(args.manifest)
    except ManifestError as exc:
        print(json.dumps({"schema": "magpie-fleet-error/v1", "error": str(exc)}, ensure_ascii=False))
        return 2
    output = json.dumps(result, ensure_ascii=False, sort_keys=True)
    print(output if args.json else output)
    return 1 if result.get("status") == "fail" else 0


if __name__ == "__main__":
    raise SystemExit(main())
