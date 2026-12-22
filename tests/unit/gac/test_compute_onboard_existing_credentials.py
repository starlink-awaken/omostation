import importlib.util
import sqlite3
from pathlib import Path


def load_module():
    path = Path(__file__).parents[3] / "bin" / "gac" / "gac-compute-onboard.py"
    spec = importlib.util.spec_from_file_location("gac_compute_onboard", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_existing_aetherforge_credentials_count_is_query_only(tmp_path):
    module = load_module()
    db = tmp_path / "credentials.db"
    conn = sqlite3.connect(db)
    conn.execute("create table credentials(id integer primary key, secret text)")
    conn.executemany("insert into credentials(secret) values (?)", [("x",), ("y",)])
    conn.commit()
    conn.close()

    assert module.existing_aetherforge_credential_count(db) == 2


def test_existing_aetherforge_credentials_count_missing_is_zero(tmp_path):
    module = load_module()
    assert module.existing_aetherforge_credential_count(tmp_path / "missing.db") == 0
