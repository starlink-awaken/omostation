#!/usr/bin/env python3
"""Read-only structural audit for a hash-pinned OMOStation source transport tar.

Does not extract, follow links, inspect user runtime data, install or start anything.
A portable Git checkout may contain tracked site-bound links; report rather than
claiming these are safe to materialize. Source pin verification after restoration
remains the responsibility of the existing source verifier.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tarfile
import unicodedata
from pathlib import Path, PurePosixPath

SHA256 = re.compile(r"[0-9a-f]{64}")
GIT_SHA = re.compile(r"[0-9a-f]{40}")
MAX_MEMBERS = 100_000
MAX_BYTES = 2 * 1024**3
MAX_RECEIPT = 128 * 1024
MAX_PATH_LENGTH = 4096
MAX_PATH_DEPTH = 128
RECEIPTS = {"READY.json", "receipt.json", "review-pins.json"}


class TransportError(ValueError):
    pass


def canonical_parts(name: str) -> tuple[str, ...]:
    if (not isinstance(name, str) or not name or len(name) > MAX_PATH_LENGTH or name.startswith('/') or '\\' in name
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in name)):
        raise TransportError('NONCANONICAL_MEMBER_NAME')
    parts = tuple(name.split('/'))
    if len(parts) > MAX_PATH_DEPTH or any(part in ('', '.', '..') for part in parts) or re.match(r'^[A-Za-z]:', parts[0]):
        raise TransportError('NONCANONICAL_MEMBER_NAME')
    return parts


def link_class(parts: tuple[str, ...], target: str) -> str:
    if not target or len(target) > MAX_PATH_LENGTH or any(ord(ch) < 32 or ord(ch) == 127 for ch in target):
        raise TransportError('INVALID_LINK_TARGET')
    if target.startswith(('/', '~')) or '\\' in target or ':' in target:
        return 'external_or_site_bound'
    stack = list(parts[:-1])
    for part in PurePosixPath(target).parts:
        if part in ('.', ''):
            continue
        if part == '..':
            if len(stack) <= 1:
                return 'external_or_site_bound'
            stack.pop()
        else:
            stack.append(part)
    return 'relative_internal'


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def audit(path: Path, *, expected_sha256: str, expected_root: str) -> dict:
    if not SHA256.fullmatch(expected_sha256) or not GIT_SHA.fullmatch(expected_root):
        raise TransportError('EXPECTED_DIGEST_AND_ROOT_REQUIRED')
    if path.is_symlink() or not path.is_file():
        raise TransportError('REGULAR_ARCHIVE_REQUIRED')
    names: dict[tuple[str, ...], str] = {}
    payloads: dict[str, bytes] = {}
    links = {'relative_internal': 0, 'external_or_site_bound': 0}
    total_size = 0
    root_dir = None
    with path.open('rb') as fd:
        before = os.fstat(fd.fileno())
        if before.st_size > MAX_BYTES:
            raise TransportError('ARCHIVE_SIZE_LIMIT')
        if hashlib.file_digest(fd, 'sha256').hexdigest() != expected_sha256:
            raise TransportError('ARCHIVE_DIGEST_MISMATCH')
        fd.seek(0)
        with tarfile.open(fileobj=fd, mode='r|gz') as archive:
            for member in archive:
                parts = canonical_parts(member.name)
                if root_dir is None:
                    root_dir = parts[0]
                if parts[0] != root_dir:
                    raise TransportError('MULTIPLE_ARCHIVE_ROOTS')
                if parts in names:
                    raise TransportError('DUPLICATE_ARCHIVE_MEMBER')
                if len(names) >= MAX_MEMBERS:
                    raise TransportError('ARCHIVE_MEMBER_LIMIT')
                if member.isdir():
                    kind = 'directory'
                elif member.isfile() and not member.issparse():
                    kind = 'file'
                    total_size += member.size
                    if member.size < 0 or total_size > MAX_BYTES:
                        raise TransportError('ARCHIVE_SIZE_LIMIT')
                elif member.issym():
                    kind = 'symlink'
                    links[link_class(parts, member.linkname)] += 1
                else:
                    raise TransportError('UNSUPPORTED_ARCHIVE_MEMBER_TYPE')
                names[parts] = kind
                if len(parts) == 2 and parts[1] in RECEIPTS:
                    if kind != 'file' or member.size > MAX_RECEIPT:
                        raise TransportError('INVALID_ARCHIVE_RECEIPT_FILE')
                    stream = archive.extractfile(member)
                    if stream is None:
                        raise TransportError('INVALID_ARCHIVE_RECEIPT_FILE')
                    payloads[parts[1]] = stream.read(MAX_RECEIPT + 1)
                    if len(payloads[parts[1]]) != member.size:
                        raise TransportError('INVALID_ARCHIVE_RECEIPT_FILE')
        # No member may be placed below a non-directory, even if the link appears later.
        aliases: dict[tuple[str, ...], tuple[str, ...]] = {}
        for parts in names:
            if any(names.get(parts[:i]) in ('file', 'symlink') for i in range(1, len(parts))):
                raise TransportError('NON_DIRECTORY_ANCESTOR')
            # A default case-insensitive macOS volume can alias names that Linux keeps
            # distinct. Detect aliases even at implicit directory prefixes; never write them.
            for i in range(1, len(parts) + 1):
                prefix = parts[:i]
                key = tuple(unicodedata.normalize('NFC', item).casefold() for item in prefix)
                if aliases.setdefault(key, prefix) != prefix:
                    raise TransportError('CASE_OR_UNICODE_NAME_COLLISION')
        if not root_dir or names.get((root_dir,)) != 'directory' or names.get((root_dir, 'workspace')) != 'directory':
            raise TransportError('ARCHIVE_ROOT_OR_WORKSPACE_MISSING')
        if set(payloads) != RECEIPTS:
            raise TransportError('ARCHIVE_RECEIPT_MISSING')
        pins = json.loads(payloads['review-pins.json'])
        ready = json.loads(payloads['READY.json'])
        receipt = json.loads(payloads['receipt.json'])
        if not all(isinstance(x, dict) for x in (pins, ready, receipt)):
            raise TransportError('INVALID_ARCHIVE_RECEIPT_SHAPE')
        projects = pins.get('projects')
        if (pins.get('root') != expected_root or not isinstance(projects, dict) or not projects
                or any(not isinstance(k, str) or not k.startswith('projects/')
                       or not isinstance(v, str) or not GIT_SHA.fullmatch(v) for k, v in projects.items())):
            raise TransportError('ARCHIVE_PIN_MAP_MISMATCH')
        for p in projects:
            if names.get((root_dir, 'workspace', *canonical_parts(p))) != 'directory':
                raise TransportError('ARCHIVE_DECLARED_SOURCE_MISSING')
        manifest = _sha(payloads['review-pins.json'])
        if any(x.get('schema') != 'omo-source-materialization/v1' or x.get('state') != 'SOURCE_READY'
               or x.get('root_pin') != expected_root or x.get('manifest_sha256') != manifest
               or any(x.get(flag) is not False for flag in ('runtime_verified', 'worker_clone_ready', 'production_release'))
               or 'layout' in x for x in (ready, receipt)) or receipt.get('scope') != sorted(projects):
            raise TransportError('ARCHIVE_RECEIPT_BINDING_MISMATCH')
        fd.seek(0)
        after = os.fstat(fd.fileno())
        if ((before.st_size, before.st_mtime_ns, before.st_ino) != (after.st_size, after.st_mtime_ns, after.st_ino)
                or hashlib.file_digest(fd, 'sha256').hexdigest() != expected_sha256):
            raise TransportError('ARCHIVE_CHANGED_DURING_AUDIT')
    return {'schema': 'omo-source-transport-audit/v1', 'state': 'ARCHIVE_REVIEWED',
            'root_pin': expected_root, 'archive_sha256': expected_sha256, 'archive_bytes': before.st_size,
            'members': len(names), 'regular_bytes': total_size, 'declared_sources': len(projects),
            'manifest_sha256': manifest, 'link_counts': links, 'link_aware_restore_required': bool(sum(links.values())),
            'platform_scope': 'POSIX_SOURCE_LAYOUT_ONLY', 'windows_restore_supported': False,
            'case_or_unicode_name_collisions': 0,
            'extraction_performed': False, 'source_identity_reverified': False,
            'runtime_verified': False, 'production_release': False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--expected-root', required=True)
    args = parser.parse_args()
    try:
        result = audit(args.archive, expected_sha256=args.expected_sha256, expected_root=args.expected_root)
    except (TransportError, tarfile.TarError, OSError, ValueError, EOFError) as exc:
        # Error identity only, never an archive filename, link target or raw exception path.
        error = str(exc) if isinstance(exc, TransportError) else 'ARCHIVE_UNREADABLE_OR_INVALID'
        print(json.dumps({'schema': 'omo-source-transport-audit/v1', 'state': 'BLOCKED', 'error': error,
                          'extraction_performed': False, 'source_identity_reverified': False}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
