"""The bundle-root marker cases the driver and the frontmatter guard must agree on.

Two readers decide what a root index.md declares as its `okf_version`: the
driver's adoption check (md2okf.workbench) and the kit's frontmatter guard,
which runs in the sandbox with nothing of md2okf's to import. Each carries its
own code, so this one table pins the shared rule in both suites,
tests/test_workbench.py and tests/test_frontmatter_guard.py:

- the block ends at a line that is exactly `---`;
- only unindented keys count, and the lines below a key belong to it: a
  scalar continued on them is folded into one value, as YAML folds it, and a
  sequence may start at the key's own indentation;
- a comment is not part of a value, whether inline or between a flow
  collection's entries, and matching quotes are removed;
- a duplicate top-level key, the marker or any other, is ambiguous, so it is
  never accepted;
- a marker the reader cannot determine (a block scalar, an anchor, a scalar
  continued past a comment) is never accepted;
- an unindented line that is neither a key nor a comment makes the block
  unreadable, so it is never accepted either.
"""

from __future__ import annotations

from typing import NamedTuple


class MarkerCase(NamedTuple):
    """One root index.md frontmatter block, delimiters included, and whether it declares `version`."""

    id: str
    frontmatter: str
    accepted: bool


def marker_cases(version: str) -> list[MarkerCase]:
    """Every case, for a bundled spec declaring `version`."""
    return [
        MarkerCase("double-quoted", f'---\nokf_version: "{version}"\n---\n', True),
        MarkerCase("single-quoted", f"---\nokf_version: '{version}'\n---\n", True),
        MarkerCase("inline-comment", f'---\nokf_version: "{version}" # curated\n---\n', True),
        MarkerCase("unquoted", f"---\nokf_version: {version}\n---\n", True),
        MarkerCase("quoted-key", f'---\n"okf_version": "{version}"\n---\n', True),
        MarkerCase("crlf-line-endings", f'---\r\nokf_version: "{version}"\r\n---\r\n', True),
        MarkerCase("value-on-the-next-line", f'---\nokf_version:\n  "{version}"\n---\n', True),
        MarkerCase(
            "indentless-sequence-beside-the-marker",
            f'---\nokf_version: "{version}"\nx-owners:\n- docs-team\n- data-team\ntitle: Acme\n---\n',
            True,
        ),
        MarkerCase(
            "curated-root-metadata",
            f'---\nokf_version: "{version}"\ntitle: Acme retail analytics\n'
            "description: >\n  Tables and metrics for Acme retail.\n  Use it for sales questions.\n"
            "license: CC-BY-4.0\nowner: docs-team\nx-acme-note: keep\n---\n",
            True,
        ),
        MarkerCase(
            "commented-flow-collection-beside-the-marker",
            f'---\nokf_version: "{version}"\nx-owner: {{\n  team: docs, # owner\n  ticket: ABC-123\n  }}\n---\n',
            True,
        ),
        MarkerCase(
            "indented-dashes-in-a-block-scalar",
            f'---\ndescription: |\n  Above the rule.\n  ---\n  Below the rule.\nokf_version: "{version}"\n---\n',
            True,
        ),
        MarkerCase("another-version", '---\nokf_version: "0.2"\n---\n', False),
        MarkerCase("no-marker", "---\ntitle: My notes\n---\n", False),
        MarkerCase("nested-marker-only", f'---\nbundle:\n  okf_version: "{version}"\n---\n', False),
        MarkerCase("conflicting-duplicates", f'---\nokf_version: "{version}"\nokf_version: "0.2"\n---\n', False),
        MarkerCase("identical-duplicates", f'---\nokf_version: "{version}"\nokf_version: "{version}"\n---\n', False),
        MarkerCase("hash-inside-the-quotes", f'---\nokf_version: "{version} # curated"\n---\n', False),
        MarkerCase("empty-value", "---\nokf_version:\n---\n", False),
        MarkerCase("plain-scalar-continued", f"---\nokf_version: {version}\n  beta\n---\n", False),
        MarkerCase("quoted-scalar-continued", f'---\nokf_version: "{version}\n  beta"\n---\n', False),
        MarkerCase("continued-past-a-comment", f"---\nokf_version: {version} # curated\n  beta\n---\n", False),
        MarkerCase("commented-flow-collection-marker", f'---\nokf_version: [ # the one\n  "{version}" ]\n---\n', False),
        MarkerCase("block-scalar", f"---\nokf_version: |-\n  {version}\n---\n", False),
        MarkerCase("anchored", f'---\nokf_version: &v "{version}"\n---\n', False),
        MarkerCase("duplicate-owner-key", f'---\nokf_version: "{version}"\nowner: a\nowner: b\n---\n', False),
        MarkerCase("a-line-that-is-no-key", f'---\nokf_version: "{version}"\nnot a key\n---\n', False),
        MarkerCase("unterminated", f'---\nokf_version: "{version}"\n', False),
        MarkerCase("no-frontmatter", "", False),
    ]
