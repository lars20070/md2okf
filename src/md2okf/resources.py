"""Locate the sandbox kits, the OKF spec, the sbx version pin, and the helper CLIs this package ships.

Prefers the installed package's own bundled copies (importlib.resources);
falls back to the checkout's layout so `uv run md2okf` works with no build
step. The checkout fallback is a second code path and is tested on its own.
"""

from __future__ import annotations

import functools
import re
from importlib.resources import files
from pathlib import Path

# src/md2okf/resources.py -> parents[0]=src/md2okf, [1]=src, [2]=repo root.
_CHECKOUT_ROOT = Path(__file__).resolve().parents[2]


class ResourcesError(Exception):
    """md2okf cannot locate its own kits, spec, or helper CLI sources."""


# @lat: [[development#Packaging#Lookup order]]
def _installed_root() -> Path | None:
    """The installed package's own directory, if it carries the bundled kits.

    A checkout (this package imported via `pythonpath`, with no wheel build)
    has no ``kits/`` sibling next to ``resources.py``, so this returns None and
    every lookup below falls back to the checkout's own layout.
    """
    try:
        candidate = Path(str(files("md2okf")))
    except (ModuleNotFoundError, TypeError):
        return None
    if (candidate / "kits").is_dir():
        return candidate
    return None


def _checkout_path(relative: str, what: str) -> Path:
    """The checkout fallback location for `relative`, verified to exist.

    A released wheel carries the kits, spec, sbx version and CLI sources, so
    _installed_root finds them and this path is never taken. It is reached
    from a checkout (`uv run md2okf`), and by an install built without those
    assets -- where __file__ resolves under site-packages and a silent
    parents[2] would compute a path that cannot ever exist, leaving every
    caller downstream to report a generic "not a file" with no clue why.
    Fail here instead, with the actual cause.
    """
    candidate = _CHECKOUT_ROOT / relative
    if not candidate.exists():
        raise ResourcesError(
            f"cannot locate {what} ({candidate}). This looks like an installed "
            "md2okf built without its bundled kits, and not a development "
            "checkout either. Run from a checkout with `uv run md2okf`, or "
            "install a release whose wheel carries the kits."
        )
    return candidate


def kit_dir(agent: str) -> Path:
    """One agent's sandbox kit: the installed ``md2okf/kits/md2okf-<agent>``, else ``kits/md2okf-<agent>``.

    The directory carries the same ``md2okf-`` stem as the kit's descriptor and
    sandbox, never the bare agent name, which the Claude Code and Codex kits
    share with the workloads ``sbx run --kit`` composes them onto.
    """
    kit = f"md2okf-{agent}"
    root = _installed_root()
    if root is not None:
        return root / "kits" / kit
    return _checkout_path(f"kits/{kit}", f"the {agent} sandbox kit")


# Workaround for docker/sbx-releases#878: read so the driver can hand the body
# to the agent itself. Remove with the workaround (see the Rollback section in
# lat.md/upstream/sbx-releases-878.md).
# @lat: [[sbx-releases-878#Workaround]]
_CONTEXT_TYPE = "- type: com.docker.sandbox/agent-context@2"


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def context_body(descriptor: str) -> str | None:
    """The `agent-context@2` entry's `content: |` body, as YAML's clip chomping yields it.

    Read as text, because the driver is stdlib-only. The `content: |` key is
    looked for only inside that capability: the search stops at the next line
    indented no deeper than the entry's own `- type:` line, so a later
    capability's body is never taken. The block ends at its first
    less-indented line. None when the entry, the key or a non-blank body is
    missing.
    """
    lines = descriptor.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == _CONTEXT_TYPE]
    if not starts:
        return None
    entry_indent = _indent(lines[starts[0]])
    content = None
    for i in range(starts[0] + 1, len(lines)):
        line = lines[i]
        if line.strip() and _indent(line) <= entry_indent:
            break
        if line.strip() == "content: |":
            content = i
            break
    if content is None:
        return None
    block = lines[content + 1 :]
    first = next((line for line in block if line.strip()), None)
    if first is None or _indent(first) <= _indent(lines[content]):
        return None
    body_indent = _indent(first)
    kept: list[str] = []
    for line in block:
        if line.strip() and _indent(line) < body_indent:
            break
        kept.append(line[body_indent:])
    while kept and not kept[-1].strip():
        kept.pop()
    return "\n".join(kept) + "\n"


@functools.cache
def kit_instructions(agent: str) -> str:
    """The authoring contract one agent's kit declares as its `agent-context@2` body.

    Workaround for docker/sbx-releases#878: sbx 0.54.0 puts a mixin's body in
    a per-kit file instead of the agent's profile, so the driver passes this
    text to the agent directly. Raises ResourcesError, naming the agent and
    the descriptor, when the body cannot be read.
    """
    descriptor = kit_dir(agent) / f"md2okf-{agent}.yaml"
    try:
        text = descriptor.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ResourcesError(f"cannot read the {agent} kit descriptor ({descriptor}): {exc}") from exc
    body = context_body(text)
    if body is None:
        raise ResourcesError(
            f"the {agent} kit descriptor ({descriptor}) has no agent-context@2 entry with a non-empty `content: |` body"
        )
    return body


def spec_md() -> Path:
    """The bundled OKF spec: the installed ``md2okf/SPEC.md``, else the checkout's."""
    root = _installed_root()
    return root / "SPEC.md" if root is not None else _checkout_path("SPEC.md", "the OKF spec")


# The spec states its own revision as, e.g., "**Version 0.3**". The kit's
# frontmatter guard reads it with the same pattern (tests/test_resources.py).
_SPEC_VERSION = re.compile(r"^\*\*Version\s+(\d+\.\d+)\*\*\s*$", re.MULTILINE)


def spec_version() -> str:
    """The OKF version the bundled spec declares, the only one md2okf writes."""
    spec = spec_md()
    try:
        match = _SPEC_VERSION.search(spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise ResourcesError(f"cannot read the OKF spec ({spec}): {exc}") from exc
    if not match:
        raise ResourcesError(f"the OKF spec ({spec}) has no '**Version X.Y**' line")
    return match.group(1)


def clis_dir() -> Path:
    """The four helper CLI projects: the installed ``md2okf/clis``, else ``scripts/``."""
    root = _installed_root()
    return root / "clis" if root is not None else _checkout_path("scripts", "the helper CLI projects")


def sbx_version_file() -> Path:
    """The sbx version pin: the installed ``md2okf/SBX_VERSION``, else the checkout's."""
    root = _installed_root()
    return root / "SBX_VERSION" if root is not None else _checkout_path("SBX_VERSION", "the sbx version pin")
