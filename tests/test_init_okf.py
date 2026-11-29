"""Tests for the gate's init-okf.sh: the one way md2okf creates a wiki's root files.

`okfctl bundle init` overwrites an existing index.md and log.md, so the script
must call it only on a directory with nothing in it but dot-entries. These run
Pi's copy (tests/test_kits.py holds the copies byte-identical) as a subprocess,
with a stub okfctl first on PATH that records its arguments and writes nothing,
so they need no okfctl and no network.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

_SCRIPT = (
    Path(__file__).resolve().parents[1] / "kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/init-okf.sh"
)
_BASH = shutil.which("bash") or "/bin/bash"


@pytest.fixture
def okfctl(tmp_path: Path) -> Path:
    """A stub okfctl on PATH; returns the file its calls are recorded in, one line per call."""
    calls = tmp_path / "okfctl-calls"
    stub_dir = tmp_path / "stub-bin"
    stub_dir.mkdir()
    stub = stub_dir / "okfctl"
    stub.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$*\" >> '{calls}'\n", encoding="utf-8")
    stub.chmod(0o755)
    return calls


def _run(directory: Path, path: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_BASH, str(_SCRIPT), str(directory)],
        capture_output=True,
        text=True,
        env={**os.environ, "PATH": path},
        check=False,
    )


def _with_stub(okfctl_calls: Path) -> str:
    return f"{okfctl_calls.parent / 'stub-bin'}{os.pathsep}{os.environ.get('PATH', '')}"


def _calls(okfctl_calls: Path) -> list[str]:
    return okfctl_calls.read_text(encoding="utf-8").splitlines() if okfctl_calls.exists() else []


def test_an_empty_directory_is_initialised_once(tmp_path, okfctl):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    result = _run(wiki, _with_stub(okfctl))
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(okfctl) == [f"bundle init {wiki}"]


def test_a_directory_with_only_dot_entries_counts_as_empty(tmp_path, okfctl):
    """Dot-entries are not part of the bundle (§3.2)."""
    wiki = tmp_path / "wiki"
    (wiki / ".cache").mkdir(parents=True)
    (wiki / ".hidden").write_text("x\n", encoding="utf-8")
    result = _run(wiki, _with_stub(okfctl))
    assert result.returncode == 0, result.stdout + result.stderr
    assert _calls(okfctl) == [f"bundle init {wiki}"]


def test_an_existing_bundle_is_left_alone(tmp_path, okfctl):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    index = wiki / "index.md"
    index.write_text('---\nokf_version: "0.3"\ntitle: Ours\n---\n# Ours\n', encoding="utf-8")
    before = index.read_bytes()
    result = _run(wiki, _with_stub(okfctl))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "existing bundle" in result.stdout
    assert _calls(okfctl) == []
    assert index.read_bytes() == before


def test_a_log_without_an_index_is_refused_and_kept(tmp_path, okfctl):
    """Refused, because bundle init would replace the change history with its placeholder line."""
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    log = wiki / "log.md"
    log.write_text("# Update Log\n\n## 2026-11-29\n* **Creation**: Added a page.\n", encoding="utf-8")
    before = log.read_bytes()
    result = _run(wiki, _with_stub(okfctl))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "not empty and has no index.md; refusing to initialise" in result.stderr
    assert _calls(okfctl) == []
    assert log.read_bytes() == before
    assert sorted(path.name for path in wiki.iterdir()) == ["log.md"]


def test_a_missing_directory_is_exit_2(tmp_path, okfctl):
    result = _run(tmp_path / "nowhere", _with_stub(okfctl))
    assert result.returncode == 2
    assert _calls(okfctl) == []


def test_a_symlinked_directory_is_judged_by_what_it_holds(tmp_path, okfctl):
    """Regression: find did not follow a symlinked bundle path, saw nothing, and init ran over a log."""
    real = tmp_path / "real"
    real.mkdir()
    log = real / "log.md"
    log.write_text("# Update Log\n\n## 2026-11-29\n* history\n", encoding="utf-8")
    link = tmp_path / "wiki"
    link.symlink_to(real)
    result = _run(link, _with_stub(okfctl))
    assert result.returncode == 1, result.stdout + result.stderr
    assert _calls(okfctl) == []
    assert log.read_text(encoding="utf-8") == "# Update Log\n\n## 2026-11-29\n* history\n"


def test_no_okfctl_is_exit_2(tmp_path):
    wiki = tmp_path / "wiki"
    wiki.mkdir()
    find = shutil.which("find")
    assert find, "the script needs find(1)"
    # A PATH holding find and nothing else, so an okfctl installed anywhere cannot leak in.
    only_find = tmp_path / "only-find"
    only_find.mkdir()
    (only_find / "find").symlink_to(find)
    result = _run(wiki, str(only_find))
    assert result.returncode == 2
    assert "'okfctl' not found" in result.stderr
    assert list(wiki.iterdir()) == []
