"""Tests for the gate's frontmatter guard: it checks against md2okf's own SPEC.md.

The guard ships in every kit; tests/test_kits.py holds the copies
byte-identical, so these exercise Pi's copy only, as a subprocess, the way
check-okf.sh runs it. What they pin: the expected okf_version comes from
md2okf's own spec -- the repository's on the host, the mount beside the
workspace in the sandbox -- and never from a spec placed beside the checked
wiki, nor from the SPEC_MD variable an older release honoured. Then the
wiki's own rules: a string `type` on every page, the bundle-root marker read
by the rule the driver shares (tests/okf_marker_cases.py), the actor and
timestamp forms, and the bundle boundary (dot-paths, symlinks out of it).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from okf_marker_cases import marker_cases

from md2okf import resources

_REPO = Path(__file__).resolve().parents[1]
_GUARD = _REPO / "kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py"
_CANONICAL = re.search(r"^\*\*Version\s+(\d+\.\d+)\*\*", (_REPO / "SPEC.md").read_text(encoding="utf-8"), re.M)
CANONICAL_VERSION = _CANONICAL.group(1) if _CANONICAL else ""
PLANTED_VERSION = "9.9"


# beans.md's frontmatter lines, one per key, which tests replace or drop by key.
_PAGE = {
    "type": "type: Chapter",
    "title": 'title: "Beans"',
    "description": 'description: "Why to grind whole beans just before brewing."',
    "tags": "tags: [coffee]",
    "generated": 'generated: { by: pi/test-model, at: "2026-09-28T00:00:00Z" }',
}


def _page(**lines: str | None) -> str:
    """A page whose frontmatter is _PAGE with each given key's line replaced, or dropped when None."""
    merged = {**_PAGE, **lines}
    frontmatter = "".join(f"{line}\n" for line in merged.values() if line is not None)
    return f"---\n{frontmatter}---\n\n# Beans\n\nGrind them just before brewing.\n"


def _bundle(path: Path, version: str, *, index: str | None = None, page: str | None = None) -> Path:
    """A wiki the guard finds nothing wrong with, apart from its declared okf_version.

    `index` replaces the root index.md's frontmatter block, delimiters
    included, and `page` replaces the whole of beans.md.
    """
    path.mkdir(parents=True)
    (path / "beans.md").write_text(_page() if page is None else page, encoding="utf-8")
    frontmatter = f'---\nokf_version: "{version}"\n---\n' if index is None else index
    (path / "index.md").write_text(f"{frontmatter}# Index\n\n* [Beans](beans.md)\n", encoding="utf-8")
    (path / "log.md").write_text(
        "# Update Log\n\n## 2026-09-28\n* **Creation**: Added [Beans](/beans.md).\n", encoding="utf-8"
    )
    return path


def _spec(path: Path, version: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# Open Knowledge Format (OKF)\n\n**Version {version}**\n", encoding="utf-8")
    return path


def _run(guard: Path, bundle: Path, **env: str) -> subprocess.CompletedProcess[str]:
    # Stripped, so a test run inside a sandbox, where sbx sets WORKSPACE_DIR, sees only what each test passes.
    inherited = {"SPEC_MD", "WORKDIR", "WORKSPACE_DIR"}
    environment = {key: value for key, value in os.environ.items() if key not in inherited}
    environment.update(env)
    return subprocess.run(
        [sys.executable, str(guard), str(bundle)],
        capture_output=True,
        text=True,
        env=environment,
        check=False,
    )


def _guard_at(path: Path) -> Path:
    path.parent.mkdir(parents=True)
    shutil.copy2(_GUARD, path)
    return path


def _sandbox_guard(tmp_path: Path) -> Path:
    """The guard where Pi's kit puts it in the sandbox: under the home directory, outside any kit tree."""
    return _guard_at(tmp_path / "home/agent/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py")


def _package_guard(package: Path) -> Path:
    """The guard where a checkout or an installed md2okf keeps it: inside kits/md2okf-<agent>/files/."""
    return _guard_at(package / "kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py")


def _workspace(root: Path, version: str) -> Path:
    """A sandbox workspace with the driver-staged spec mounted beside it."""
    workspace = root / "work" / "okf"
    workspace.mkdir(parents=True)
    _spec(workspace.parent / "SPEC.md", version)
    return workspace


def test_the_repository_spec_has_a_version():
    assert CANONICAL_VERSION, "SPEC.md has no '**Version X.Y**' line"


def test_the_canonical_spec_wins_over_a_planted_sibling_and_spec_md(tmp_path):
    planted = _spec(tmp_path / "SPEC.md", PLANTED_VERSION)
    wiki = _bundle(tmp_path / "wiki", CANONICAL_VERSION)

    result = _run(_GUARD, wiki, SPEC_MD=str(planted))

    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK:" in result.stdout


def test_a_wiki_matching_only_a_planted_spec_fails(tmp_path):
    """The review's reproduction: a sibling 9.9 spec used to make a 9.9 wiki pass."""
    planted = _spec(tmp_path / "SPEC.md", PLANTED_VERSION)
    wiki = _bundle(tmp_path / "wiki", PLANTED_VERSION)

    result = _run(_GUARD, wiki, SPEC_MD=str(planted))

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"okf_version: index.md declares '{PLANTED_VERSION}'" in result.stdout


def test_no_canonical_spec_is_exit_2_even_with_spec_md_set(tmp_path):
    guard = _sandbox_guard(tmp_path)
    valid = _spec(tmp_path / "data" / "SPEC.md", CANONICAL_VERSION)
    wiki = _bundle(tmp_path / "data" / "wiki", CANONICAL_VERSION)

    result = _run(guard, wiki, SPEC_MD=str(valid))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "cannot find md2okf's SPEC.md" in result.stderr


@pytest.mark.parametrize(("declared", "expected"), [(CANONICAL_VERSION, 0), (PLANTED_VERSION, 1)])
def test_in_the_sandbox_the_spec_beside_the_workspace_decides(tmp_path, declared, expected):
    guard = _sandbox_guard(tmp_path)
    workspace = _workspace(tmp_path, CANONICAL_VERSION)
    _spec(tmp_path / "elsewhere" / "SPEC.md", PLANTED_VERSION)
    wiki = _bundle(tmp_path / "elsewhere" / "wiki", declared)

    result = _run(guard, wiki, WORKSPACE_DIR=str(workspace))

    assert result.returncode == expected, result.stdout + result.stderr


@pytest.mark.parametrize(("declared", "expected"), [(CANONICAL_VERSION, 0), (PLANTED_VERSION, 1)])
def test_a_spec_in_the_sandbox_home_does_not_override_the_workspace_mount(tmp_path, declared, expected):
    """Regression: the guard used to take the first SPEC.md above itself, so ~/SPEC.md won."""
    guard = _sandbox_guard(tmp_path)
    _spec(tmp_path / "home" / "agent" / "SPEC.md", PLANTED_VERSION)
    workspace = _workspace(tmp_path, CANONICAL_VERSION)
    wiki = _bundle(tmp_path / "elsewhere" / "wiki", declared)

    result = _run(guard, wiki, WORKSPACE_DIR=str(workspace))

    assert result.returncode == expected, result.stdout + result.stderr


@pytest.mark.parametrize(("declared", "expected"), [(CANONICAL_VERSION, 0), (PLANTED_VERSION, 1)])
def test_a_mixin_guard_under_usr_share_reads_the_workspace_spec(tmp_path, declared, expected):
    """The Claude Code and Codex kits install their skills under /usr/share, outside any kit tree."""
    guard = _guard_at(tmp_path / "usr/share/md2okf-claude/skills/compile-okf/scripts/frontmatter-guard.py")
    workspace = _workspace(tmp_path, CANONICAL_VERSION)
    wiki = _bundle(tmp_path / "elsewhere" / "wiki", declared)

    result = _run(guard, wiki, WORKSPACE_DIR=str(workspace))

    assert result.returncode == expected, result.stdout + result.stderr


def test_the_retired_workdir_variable_is_not_read(tmp_path):
    """Regression: sbx v2 set WORKDIR; v3 sets WORKSPACE_DIR, and the gate found no spec at all."""
    guard = _sandbox_guard(tmp_path)
    workspace = _workspace(tmp_path, CANONICAL_VERSION)
    wiki = _bundle(tmp_path / "elsewhere" / "wiki", CANONICAL_VERSION)

    result = _run(guard, wiki, WORKDIR=str(workspace))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "$WORKSPACE_DIR" in result.stderr


def test_the_package_spec_decides_on_the_host(tmp_path):
    """Inside the kit tree, neither an ancestor spec nor WORKSPACE_DIR is consulted."""
    package = tmp_path / "outer" / "md2okf"
    guard = _package_guard(package)
    _spec(package / "SPEC.md", CANONICAL_VERSION)
    _spec(tmp_path / "outer" / "SPEC.md", PLANTED_VERSION)
    workspace = _workspace(tmp_path, PLANTED_VERSION)
    wiki = _bundle(tmp_path / "data" / "wiki", CANONICAL_VERSION)

    result = _run(guard, wiki, WORKSPACE_DIR=str(workspace))

    assert result.returncode == 0, result.stdout + result.stderr


def test_a_missing_package_spec_is_exit_2_not_a_search_further_up(tmp_path):
    """Regression: with the package's own spec gone, an unrelated ancestor spec used to be accepted."""
    package = tmp_path / "outer" / "md2okf"
    guard = _package_guard(package)
    _spec(tmp_path / "outer" / "SPEC.md", CANONICAL_VERSION)
    workspace = _workspace(tmp_path, CANONICAL_VERSION)
    wiki = _bundle(tmp_path / "data" / "wiki", CANONICAL_VERSION)

    result = _run(guard, wiki, WORKSPACE_DIR=str(workspace))

    assert result.returncode == 2, result.stdout + result.stderr
    assert f"cannot find md2okf's SPEC.md at {package.resolve() / 'SPEC.md'}" in result.stderr


# --- the wiki's own rules, beyond where the spec is found ----------------------


def _check(tmp_path: Path, **bundle: str) -> subprocess.CompletedProcess[str]:
    """Run the repository's guard on a wiki built by _bundle with the canonical version."""
    return _run(_GUARD, _bundle(tmp_path / "wiki", CANONICAL_VERSION, **bundle))


def test_the_guard_requires_the_version_the_driver_writes(tmp_path):
    """resources.spec_version() and the guard's own reading of SPEC.md agree."""
    assert resources.spec_version() == CANONICAL_VERSION
    result = _run(_GUARD, _bundle(tmp_path / "wiki", resources.spec_version()))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "line",
    ["type: null", "type: ~", "type: false", "type: 123", "type: 1.5", "type: # to do", "type:", 'type: ""', None],
    ids=["null", "tilde", "false", "integer", "float", "comment-only", "empty", "empty-quoted", "absent"],
)
def test_a_page_without_a_string_type_is_a_finding(tmp_path, line):
    """A finding here, where okfctl validate only warns: such a page is no concept (§3.2) and drops out."""
    result = _check(tmp_path, page=_page(type=line))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "type: beans.md has" in result.stdout


@pytest.mark.parametrize(
    "line",
    ["type: &kind null", "type: !!null null", "type: !!int 3", "type: !custom Chapter", "type: *kind"],
    ids=["anchored-null", "tagged-null", "tagged-int", "custom-tag", "alias"],
)
def test_a_type_behind_an_anchor_or_a_tag_is_judged_as_yaml_reads_it(tmp_path, line):
    """Regression: `&kind null` read as a string, while okfctl dropped the page from the index."""
    result = _check(tmp_path, page=_page(type=line))
    assert result.returncode == 1, result.stdout + result.stderr
    assert "type: beans.md has" in result.stdout


@pytest.mark.parametrize(
    "line",
    [
        'type: "Null"',
        "type: Glossary Term",
        "type: 'false'",
        "type: Chapter # ours",
        "type: !!str null",
        "type: &kind Chapter",
    ],
)
def test_any_string_type_passes(tmp_path, line):
    """The wiki's own Chapter|GlossaryTerm|Section set is a convention, not a check: consumers accept unknown types."""
    result = _check(tmp_path, page=_page(type=line))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("case", marker_cases(CANONICAL_VERSION), ids=lambda case: case.id)
def test_the_shared_marker_rule(tmp_path, case):
    """The same table the driver's adoption check is held to (tests/okf_marker_cases.py)."""
    result = _check(tmp_path, index=case.frontmatter)
    assert result.returncode == (0 if case.accepted else 1), result.stdout + result.stderr


@pytest.mark.parametrize("actor", ["team:docs", "human:ahormati", "process:nightly", "bot:indexer", "pi/test-model"])
def test_any_section_7_actor_passes(tmp_path, actor):
    result = _check(tmp_path, page=_page(generated=f'generated: {{ by: "{actor}", at: "2026-09-28T00:00:00Z" }}'))
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_bare_name_is_not_an_actor(tmp_path):
    result = _check(tmp_path, page=_page(generated='generated: { by: someone, at: "2026-09-28T00:00:00Z" }'))
    assert result.returncode == 1
    assert "generated.by: beans.md has 'someone'" in result.stdout


def test_a_date_only_generated_at_is_still_a_finding(tmp_path):
    """v0.3 §5 allows a date only, but §5.3 compares generated.at, so the wiki keeps the time of day."""
    result = _check(tmp_path, page=_page(generated='generated: { by: pi/test-model, at: "2026-09-28" }'))
    assert result.returncode == 1
    assert "generated.at: beans.md has '2026-09-28'" in result.stdout


def test_a_legacy_timestamp_is_no_provenance(tmp_path):
    result = _check(tmp_path, page=_page(generated='timestamp: "2026-09-28T00:00:00Z"'))
    assert result.returncode == 1
    assert "generated: beans.md records no provenance" in result.stdout


def test_a_folded_page_description_passes(tmp_path):
    result = _check(tmp_path, page=_page(description="description: >\n  Why to grind whole beans\n  before brewing."))
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_duplicate_page_key_is_a_finding(tmp_path):
    result = _check(tmp_path, page=_page(tags='tags: [coffee]\ntitle: "Beans again"'))
    assert result.returncode == 1
    assert "beans.md writes the top-level key 'title' more than once" in result.stdout


def test_markdown_without_frontmatter_is_a_finding(tmp_path):
    """Every page in the wiki is meant to be a concept; a README.md in it may be a page that lost its frontmatter."""
    wiki = _bundle(tmp_path / "wiki", CANONICAL_VERSION)
    (wiki / "README.md").write_text("# About this wiki\n", encoding="utf-8")
    result = _run(_GUARD, wiki)
    assert result.returncode == 1
    assert "frontmatter: README.md has no parseable YAML frontmatter block" in result.stdout


def test_dot_paths_are_not_part_of_the_wiki(tmp_path):
    wiki = _bundle(tmp_path / "wiki", CANONICAL_VERSION)
    (wiki / ".hidden").mkdir()
    (wiki / ".hidden" / "x.md").write_text("no frontmatter\n", encoding="utf-8")
    (wiki / ".draft.md").write_text("no frontmatter\n", encoding="utf-8")
    result = _run(_GUARD, wiki)
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_wiki_under_a_dot_directory_is_still_checked(tmp_path):
    """Dot-paths count from the bundle root: the workbench wiki lives under ~/.local/state."""
    wiki = _bundle(tmp_path / ".state" / "wiki", CANONICAL_VERSION)
    assert _run(_GUARD, wiki).returncode == 0
    (wiki / "README.md").write_text("# About\n", encoding="utf-8")
    result = _run(_GUARD, wiki)
    assert result.returncode == 1
    assert "frontmatter: README.md" in result.stdout


@pytest.mark.parametrize("name", ["linked.md", "index.md", "log.md"])
def test_a_symlink_out_of_the_bundle_is_reported_and_not_read(tmp_path, name):
    """§3.2: a consumer does not follow a link out of the bundle root, for a page, the root index or the log."""
    wiki = _bundle(tmp_path / "wiki", CANONICAL_VERSION)
    outside = tmp_path / "outside" / name
    outside.parent.mkdir()
    outside.write_bytes((wiki / name).read_bytes() if (wiki / name).exists() else b"no frontmatter, private\n")
    (wiki / name).unlink(missing_ok=True)
    (wiki / name).symlink_to(outside)

    result = _run(_GUARD, wiki)

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"symlink: {name} resolves outside the bundle root, so it was not read" in result.stdout
    assert f"frontmatter: {name}" not in result.stdout


def test_a_line_that_is_no_key_makes_the_page_unreadable(tmp_path):
    """The rule the driver's marker reader shares: such a block is not a YAML mapping (§4)."""
    result = _check(tmp_path, page=_page(tags="tags: [coffee]\nthis line is no key"))
    assert result.returncode == 1
    assert "frontmatter: beans.md has the line 'this line is no key'" in result.stdout
    assert "title: beans.md" not in result.stdout  # no value of an unreadable block is trusted


@pytest.mark.parametrize(
    "lines",
    [
        {"tags": "tags: [coffee, # the main one\n  brewing]"},
        {"tags": "tags: [\n  coffee, # the main one\n  # brewing comes later\n  brewing,\n  ]"},
        {"x_owner": "x-owner: {\n  team: docs, # owner\n  ticket: ABC-123\n  }"},
        {"x_owner": "x-owner: &owner [docs, # the team\n  data]"},
    ],
    ids=["tags", "comment-only-line", "extension-mapping", "anchored-extension"],
)
def test_a_comment_between_flow_entries_passes(tmp_path, lines):
    """Regression: YAML allows a comment between a flow collection's entries, which made the page unreadable."""
    result = _check(tmp_path, page=_page(**lines))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "line",
    ["tags: [coffee] # closed\n  brewing", "title: Beans # done\n  and more"],
    ids=["after-a-closed-collection", "plain-scalar"],
)
def test_a_value_continued_past_a_comment_is_unreadable(tmp_path, line):
    """Outside a flow collection a comment ends the value, so YAML rejects the line after it, and so does the guard."""
    key = line.partition(":")[0]
    first_line = line.split("\n", 1)[0]
    result = _check(tmp_path, page=_page(**{key: line}))
    assert result.returncode == 1
    assert f"frontmatter: beans.md has the line {first_line!r}" in result.stdout


def test_an_empty_marker_is_reported_as_written(tmp_path):
    result = _check(tmp_path, index="---\nokf_version:\n---\n")
    assert result.returncode == 1
    assert f"okf_version: index.md declares nothing but SPEC.md is version '{CANONICAL_VERSION}'" in result.stdout


def test_a_symlinked_directory_out_of_the_bundle_is_reported_and_not_entered(tmp_path):
    wiki = _bundle(tmp_path / "wiki", CANONICAL_VERSION)
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside" / "private.md").write_text("no frontmatter\n", encoding="utf-8")
    (wiki / "away").symlink_to(tmp_path / "outside")
    result = _run(_GUARD, wiki)
    assert result.returncode == 1
    assert "symlink: away/ resolves outside the bundle root, so it was not read" in result.stdout
    assert "private.md" not in result.stdout


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a directory whatever its mode")
def test_a_directory_that_cannot_be_listed_is_a_finding(tmp_path):
    """A walk error must not pass as a directory with nothing wrong in it."""
    wiki = _bundle(tmp_path / "wiki", CANONICAL_VERSION)
    locked = wiki / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        result = _run(_GUARD, wiki)
    finally:
        locked.chmod(0o755)
    assert result.returncode == 1
    assert "read: locked could not be listed" in result.stdout


def test_an_unreadable_spec_is_exit_2(tmp_path):
    """Could not run, never findings: check-okf.sh stops on 2 and counts 1 as findings."""
    package = tmp_path / "md2okf"
    guard = _package_guard(package)
    (package / "SPEC.md").write_bytes(b"\xff\xfe not UTF-8\n")
    result = _run(guard, _bundle(tmp_path / "wiki", CANONICAL_VERSION))
    assert result.returncode == 2, result.stdout + result.stderr
    assert "cannot read md2okf's SPEC.md" in result.stderr


def test_a_sequence_at_its_keys_indentation_is_a_list(tmp_path):
    """Regression: `tags:` then `- coffee` at column one is valid YAML, which okfctl reads and indexes."""
    result = _check(tmp_path, page=_page(tags="tags:\n- coffee\n- brewing"))
    assert result.returncode == 0, result.stdout + result.stderr


def test_an_extension_nested_in_generated_leaves_its_provenance_alone(tmp_path):
    """Regression: a list under an owner key inside `generated` replaced the whole mapping (§4.1 keeps it)."""
    generated = (
        'generated:\n  by: pi/test-model\n  at: "2026-09-28T00:00:00Z"\n  x-owners:\n    - docs-team\n  x-note: keep'
    )
    result = _check(tmp_path, page=_page(generated=generated))
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_title_continued_on_the_next_line_passes(tmp_path):
    result = _check(tmp_path, page=_page(title='title: "Beans, ground\n  just before brewing"'))
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_continued_marker_is_reported_with_its_whole_value(tmp_path):
    result = _check(tmp_path, index=f"---\nokf_version: {CANONICAL_VERSION}\n  beta\n---\n")
    assert result.returncode == 1
    assert f"okf_version: index.md declares '{CANONICAL_VERSION} beta'" in result.stdout
