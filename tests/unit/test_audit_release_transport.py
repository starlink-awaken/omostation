"""Transport-audit regression fixtures; no extraction or network."""
from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/audit_release_transport.py'
spec = importlib.util.spec_from_file_location('audit_release_transport', SCRIPT)
assert spec and spec.loader
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
ROOT = 'a'*40


def make(tmp_path, extra=(), *, mutate=None):
    p = tmp_path / 'source.tar.gz'
    pins = {'root': ROOT, 'projects': {'projects/cockpit': 'b'*40}}
    raw = json.dumps(pins).encode()
    ready = {'schema': 'omo-source-materialization/v1', 'state': 'SOURCE_READY',
             'root_pin': ROOT, 'manifest_sha256': hashlib.sha256(raw).hexdigest(),
             'runtime_verified': False, 'worker_clone_ready': False, 'production_release': False}
    receipt = {**ready, 'scope': ['projects/cockpit']}
    if mutate is not None:
        mutate(ready, receipt)
    with tarfile.open(p, 'w:gz') as t:
        def add(name, kind, data=b'', target=''):
            x = tarfile.TarInfo(name)
            x.type = kind
            if kind == tarfile.REGTYPE:
                x.size = len(data)
                t.addfile(x, io.BytesIO(data))
            else:
                x.linkname = target
                t.addfile(x)
        for name in ('source', 'source/workspace', 'source/workspace/projects', 'source/workspace/projects/cockpit'):
            add(name, tarfile.DIRTYPE)
        add('source/READY.json', tarfile.REGTYPE, json.dumps(ready).encode())
        add('source/receipt.json', tarfile.REGTYPE, json.dumps(receipt).encode())
        add('source/review-pins.json', tarfile.REGTYPE, raw)
        for name, kind, data, target in extra:
            add(name, kind, data, target)
    return p, hashlib.sha256(p.read_bytes()).hexdigest()


def audit(tmp_path, extra=(), **kwargs):
    p, sha = make(tmp_path, extra, **kwargs)
    before = (p.read_bytes(), p.stat().st_mtime_ns, set(tmp_path.iterdir()))
    r = m.audit(p, expected_sha256=sha, expected_root=ROOT)
    assert (p.read_bytes(), p.stat().st_mtime_ns, set(tmp_path.iterdir())) == before
    return r


def test_site_links_are_counted_without_following_or_printing_targets(tmp_path):
    r = audit(tmp_path, [('source/workspace/internal', tarfile.SYMTYPE,b'', 'projects/cockpit'),
                         ('source/workspace/site', tarfile.SYMTYPE,b'', '/private/placeholder'),
                         ('source/workspace/escape', tarfile.SYMTYPE,b'', '../../another'),
                         ('source/workspace/workflow:local', tarfile.REGTYPE,b'fixture','')])
    assert r['link_counts']=={'relative_internal':1,'external_or_site_bound':2}
    assert r['link_aware_restore_required'] and not r['source_identity_reverified']
    assert r['extraction_performed'] is False and r['runtime_verified'] is False
    assert 'private' not in json.dumps(r)


@pytest.mark.parametrize('name', ['../escape', '/absolute', 'source/workspace/../escape', 'source//file', 'source/workspace\\file', 'C:/file'])
def test_bad_member_name_blocks(tmp_path, name):
    with pytest.raises(m.TransportError, match='NONCANONICAL_MEMBER_NAME'):
        audit(tmp_path, [(name,tarfile.REGTYPE,b'x','')])


def test_link_ancestor_rejected_regardless_of_order(tmp_path):
    with pytest.raises(m.TransportError, match='NON_DIRECTORY_ANCESTOR'):
        audit(tmp_path, [('source/workspace/link/file',tarfile.REGTYPE,b'x',''),
                         ('source/workspace/link',tarfile.SYMTYPE,b'', '/example')])


@pytest.mark.parametrize('kind', [tarfile.LNKTYPE, tarfile.FIFOTYPE, tarfile.CHRTYPE])
def test_special_members_blocked(tmp_path, kind):
    with pytest.raises(m.TransportError, match='UNSUPPORTED_ARCHIVE_MEMBER_TYPE'):
        audit(tmp_path,[('source/workspace/extra',kind,b'','source/READY.json')])


def test_duplicate_member_blocked(tmp_path):
    with pytest.raises(m.TransportError, match='DUPLICATE_ARCHIVE_MEMBER'):
        audit(tmp_path,[('source/READY.json',tarfile.REGTYPE,b'{}','')])


def test_wrong_digest_and_root_blocked(tmp_path):
    p,sha=make(tmp_path)
    with pytest.raises(m.TransportError,match='ARCHIVE_DIGEST_MISMATCH'):
        m.audit(p,expected_sha256='0'*64,expected_root=ROOT)
    with pytest.raises(m.TransportError,match='ARCHIVE_PIN_MAP_MISMATCH'):
        m.audit(p,expected_sha256=sha,expected_root='c'*40)


def test_operational_claim_and_scope_mismatch_rejected(tmp_path):
    with pytest.raises(m.TransportError,match='ARCHIVE_RECEIPT_BINDING_MISMATCH'):
        audit(tmp_path,mutate=lambda ready,receipt:ready.update(runtime_verified=True))
    with pytest.raises(m.TransportError,match='ARCHIVE_RECEIPT_BINDING_MISMATCH'):
        audit(tmp_path,mutate=lambda ready,receipt:receipt.update(scope=[]))


def test_limits_are_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setattr(m,'MAX_MEMBERS',4)
    with pytest.raises(m.TransportError, match='ARCHIVE_MEMBER_LIMIT'):
        audit(tmp_path)
    monkeypatch.setattr(m,'MAX_MEMBERS',100000)
    monkeypatch.setattr(m,'MAX_BYTES',1)
    with pytest.raises(m.TransportError, match='ARCHIVE_SIZE_LIMIT'):
        audit(tmp_path)


@pytest.mark.parametrize('names', [('Foo', 'foo'), ('Café', 'Cafe\u0301')])
def test_case_or_unicode_aliases_blocked(tmp_path, names):
    with pytest.raises(m.TransportError, match='CASE_OR_UNICODE_NAME_COLLISION'):
        audit(tmp_path, [(f'source/workspace/{names[0]}/one', tarfile.REGTYPE,b'x',''),
                         (f'source/workspace/{names[1]}/two', tarfile.REGTYPE,b'x','')])


def test_path_depth_has_explicit_bound(tmp_path, monkeypatch):
    monkeypatch.setattr(m, 'MAX_PATH_DEPTH', 5)
    with pytest.raises(m.TransportError, match='NONCANONICAL_MEMBER_NAME'):
        audit(tmp_path,[('source/workspace/a/b/c/d/file',tarfile.REGTYPE,b'x','')])
