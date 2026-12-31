"""The version tested for the paper is kept, and a later change is numbered.

Both rules are the owner's (31 Dec 2026) and are written in ``mcp_servers/CLAUDE.md``.
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from OGA_website.public_snapshot import REASON, withheld

REPO = Path(__file__).resolve().parents[2]
FROZEN = REPO / "benchmarks" / "2026-12-30-evidence-trial-v1"
RECORD = REPO / "mcp_servers" / "served_version.json"
#: What 1.0.0 serves, as recorded from commit 428e1f5. Never edit: a later version is
#: added after it.
TESTED = "991b69135b49d4a3c6e901e1c0ad8bb0a78da0ccb50d71934a4c3c720a3c8937"
FROZEN_FILES = {
    "README.md":
        "243ca68f0f137e9e155b5ac3a0e63aa8ee1f641f700ca7f9c8db669f6ca7126d",
    "SHA256SUMS":
        "f2ab7a28d0dcb3ad0f7a5bb4a9a5074c11a4e70aa9eb92c5a3fb03e698838b25",
    "data/antibodies.json.gz":
        "babdb87fe08eb6517af1ded3a86292498fbb6bd3d6a93fb26aaeb5bd17220f20",
    "data/genes.json.gz":
        "c0b0f5a9d2a40520b2f582da4f8453df2230cf7af250d7ae5aa0370cfacfbf83",
    "data/index.json.gz":
        "d485b8af6ac7e62a065959865bd09dd08d1fca0284a6f9298a8d72b29b44517c",
    "data/oga.sqlite3.gz":
        "9a5698157eab642a2b8febe72510dc80c1a37c0b17b792b96dadf4192d06663d",
    "data/public_files_manifest.json":
        "b4c5dc971a1d52883228b8a359e2ec68cf62fa5fe0a6f54c1467f729901dd0ca",
    "guide.md":
        "8aea00a7db2644a9b3f8b9e1b4750896feb8343c53322e0a6539d46f35d19961",
    "python-packages.txt":
        "b2cb104993294a6571eb1485e68657631d2ecf4bbee63cb15f1d96b3c9d8004c",
    "replies.json.gz":
        "e3cd7bef75718b7911ac4ff03668d3b0da7eb688e422495505a4278167b3e5e8",
    "replies.py":
        "4b1f9fc9542824c1b0fc0083e348863603e8f23af78c2da198454495c4584425",
    "tools.json":
        "ccc70799f798957e2429a46a63c80a02d27ee1d3122424da2b53eb47e76a44ef",
}


@pytest.mark.skipif(withheld(FROZEN / "data" / "oga.sqlite3.gz"), reason=REASON)
def test_what_is_served_is_the_recorded_version():
    """On failure the message names what changed and how to number a new version."""
    done = subprocess.run((sys.executable, "mcp_servers/served_version.py", "check"),
                          cwd=REPO, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2500:]


def test_the_change_log_has_every_version():
    record = json.loads(RECORD.read_text("utf-8"))
    log = (REPO / "mcp_servers" / "CHANGELOG.md").read_text("utf-8")
    versions = record["earlier"] + [record["version"]]
    assert versions[0] == "1.0.0" and len(set(versions)) == len(versions)
    for version in versions:
        assert f"## {version} " in log
    assert "428e1f5066d87d6c723bfcd8c69abc558b191b54" in log


def test_the_tested_version_is_never_re_recorded_under_its_own_number():
    record = json.loads(RECORD.read_text("utf-8"))
    parts = json.dumps(record["parts"], sort_keys=True)
    same = hashlib.sha256(parts.encode()).hexdigest() == TESTED
    assert same == (record["version"] == "1.0.0"), (
        "1.0.0 is the version tested for the paper. A change needs a new number.")


def test_the_frozen_folder_is_unchanged():
    """Every file, byte for byte. The open copy leaves two out and holds the rest."""
    here = {p.relative_to(FROZEN).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in FROZEN.rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    left_out = {name for name in FROZEN_FILES if withheld(FROZEN / name)}
    assert left_out <= {"SHA256SUMS", "data/oga.sqlite3.gz"}
    assert here == {k: v for k, v in FROZEN_FILES.items() if k not in left_out}, (
        "benchmarks/2026-12-30-evidence-trial-v1 is the version tested for the paper. "
        "It is never edited, moved or deleted: put it back.")
