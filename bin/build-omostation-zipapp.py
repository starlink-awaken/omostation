#!/usr/bin/env python3
"""Build a self-contained omostation CLI zipapp (stdlib only at build time)."""
from __future__ import annotations

import argparse
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "bin" / "lib"
MODULES = ("omostation_cli.py", "omostation_home.py", "omostation_migrate.py", "omostation_projects.py", "omostation_audit.py")


def build(output: Path) -> Path:
    output = output.expanduser().absolute()
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_suffix(output.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("__main__.py", "from omostation_cli import main\nraise SystemExit(main())\n")
        for name in MODULES:
            zf.write(LIB / name, arcname=name)
    data = tmp.read_bytes()
    output.write_bytes(b"#!/usr/bin/env python3\n" + data)
    output.chmod(0o755)
    tmp.unlink()
    return output


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", default=str(ROOT / "dist" / "omostation.pyz"))
    args = ap.parse_args(argv)
    path = build(Path(args.output))
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
