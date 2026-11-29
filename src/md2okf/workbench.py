"""The workbench: a fixed staging area for one sandbox to serve any run.

It reproduces the sibling layout `kits/md2okf-pi`'s agent config assumes for
whatever -o/inputs a run is given. See .claude/plans/interface-plan.md,
"The workbench".
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import os
import re
import shutil
import stat
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from md2okf import resources, sandbox

if TYPE_CHECKING:
    from md2okf.agents import Agent

# One lock for every agent: their sandboxes and workbenches coexist, but runs
# are serialised -- two agents mirroring into one -o DIR would need output
# locking this does not attempt.
LOCK_PATH_TEMPLATE = "/tmp/md2okf-{uid}.lock"  # noqa: S108 -- deliberately outside XDG_STATE_HOME


# Maintainer-only: a different sandbox name, so a kit change can be piloted
# beside a working sandbox. Pair it with a temporary XDG_STATE_HOME -- the
# workbench, and with it the ownership marker, is keyed by agent, not by this
# name, so a new name over the usual state would meet a marker for the other
# sandbox, and the usual name over new state would be refused as unowned.
SANDBOX_NAME_ENV_VAR = "MD2OKF_SANDBOX_NAME"


# @lat: [[sandbox#Sandbox name]]
def sandbox_name(agent: str) -> str:
    """The sandbox that serves `agent`: one per agent, so all of them can coexist.

    MD2OKF_SANDBOX_NAME, when set, replaces the name for every agent.
    """
    return os.environ.get(SANDBOX_NAME_ENV_VAR) or f"md2okf-{agent}"


class WorkbenchError(Exception):
    """A checked failure preparing, staging, or mirroring the workbench."""


class UnsafeLockFile(WorkbenchError):
    """The per-user lock path is not a regular file this user owns."""


class LockHeld(WorkbenchError):
    """Another md2okf run already holds the sandbox lock."""


class UnownedSandboxError(WorkbenchError):
    """A sandbox called `name` exists but cannot be proven to be ours.

    Never auto-deleted -- the fix is the removal command in the message.
    """

    def __init__(self, name: str) -> None:
        """Build the message naming the manual removal command."""
        super().__init__(
            f"a sandbox called {name!r} exists but is not recognisably ours; "
            f"remove it yourself first: sbx rm --force {name}"
        )
        self.name = name


class CredentialNotReadyError(WorkbenchError):
    """The agent's credential inside sandbox `name` is not ready; `remedy` says how to fix it.

    The agent decides both the check and the remedy (Agent.check_credentials):
    for Pi, a proxy-managed OPENROUTER_API_KEY and the two `sbx secret` steps.
    """

    def __init__(self, name: str, remedy: str) -> None:
        """The message is the agent's remedy, verbatim."""
        super().__init__(remedy)
        self.name = name
        self.remedy = remedy


class MirrorError(WorkbenchError):
    """Mirroring the wiki out to -o DIR failed; the good copy stays here."""

    def __init__(self, message: str, workbench_path: Path) -> None:
        """Record where the still-good copy of the wiki was left."""
        super().__init__(message)
        self.workbench_path = workbench_path


def state_home() -> Path:
    """XDG_STATE_HOME with its documented precedence.

    An exported absolute value wins, a relative value counts as unset, and
    the default is ~/.local/state.
    """
    raw = os.environ.get("XDG_STATE_HOME", "")
    if raw and Path(raw).is_absolute():
        return Path(raw)
    return Path.home() / ".local" / "state"


# @lat: [[workbench#Run lock]]
@contextlib.contextmanager
def lock(*, survive_exec: bool = False):
    """Acquire the non-blocking, per-user sandbox lock.

    Raises LockHeld immediately rather than queueing behind another run.
    Deliberately not under XDG_STATE_HOME: two shells with different
    XDG_STATE_HOME values must still race on the one lock, not take two.

    When ``survive_exec`` is true, make the descriptor inheritable so an
    ``exec`` replacement keeps the lock until that process exits. The default
    remains close-on-exec for every non-interactive caller.

    That fixed, predictable path sits in a world-writable directory, so the
    file it names is not trusted until it has been checked: O_NOFOLLOW refuses
    a symlink another user planted there, and the fstat that follows refuses a
    FIFO or a file somebody else owns -- which would otherwise let them hold
    this lock for ever, or drop it and let two of our own runs share the one
    sandbox. Both are refusals, never a silent unlink: removing a file we do
    not own is the caller's decision, not ours.
    """
    path = Path(LOCK_PATH_TEMPLATE.format(uid=os.getuid()))
    try:
        fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise UnsafeLockFile(f"cannot open the lock file {path}: {exc.strerror}; remove it and retry") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise UnsafeLockFile(f"the lock path {path} is not a regular file; remove it and retry")
        if info.st_uid != os.getuid():
            raise UnsafeLockFile(f"the lock file {path} is owned by uid {info.st_uid}, not by you; remove it and retry")
    except BaseException:
        os.close(fd)
        raise
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise LockHeld(str(path)) from exc
        if survive_exec:
            os.set_inheritable(fd, True)
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


# @lat: [[workbench#Layout and mounts]]
@dataclass(frozen=True)
class Workbench:
    """The fixed staging layout for one agent on one host, at state_home()/md2okf/<agent>."""

    root: Path

    @classmethod
    def default(cls, agent: str) -> Workbench:
        """`agent`'s workbench under the current XDG_STATE_HOME.

        Nested under one md2okf/ folder, one child per agent, so the agents'
        workbenches coexist without littering XDG_STATE_HOME.
        """
        return cls(root=state_home() / "md2okf" / agent)

    @property
    def work(self) -> Path:
        """Parent of the three workspace-backed mounts; never mounted itself."""
        return self.root / "work"

    @property
    def work_okf(self) -> Path:
        """The primary, read-write mount: the wiki, mirrored to/from -o DIR."""
        return self.work / "okf"

    @property
    def work_md(self) -> Path:
        """Read-only mount: this run's staged input documents."""
        return self.work / "md"

    @property
    def work_scripts(self) -> Path:
        """Read-only mount: the four helper CLI projects."""
        return self.work / "scripts"

    @property
    def work_spec(self) -> Path:
        """Read-only mount: the OKF spec for this run."""
        return self.work / "SPEC.md"

    @property
    def sessions(self) -> Path:
        """Read-write mount: the agent's persistent transcripts. The only mounted state path.

        Named `sessions` for every agent, and mounted at the agent's own trace
        directory in the guest (Agent.trace_target), whatever that is called.
        """
        return self.root / "sessions"

    @property
    def fingerprint_path(self) -> Path:
        """Host-only: the last successful create's configuration fingerprint."""
        return self.root / "sandbox-fingerprint"

    @property
    def identity_path(self) -> Path:
        """Host-only: the last successful create's recorded sandbox identity."""
        return self.root / "sandbox-identity"

    def mounts(self, trace_target: str) -> list[sandbox.Mount]:
        """The five `sbx run` workspace arguments, in the fixed order.

        The four work/ mounts sit at their host paths, so a path the driver
        names on the host -- the staged document in the prompt, work/okf for
        merkleokf and the probe -- means the same in the guest. sessions/ is
        the exception: it is mounted at `trace_target`, the agent's native
        trace directory, so traces land on the host with no in-guest bind.
        """
        return [
            sandbox.Mount(self.work_okf),
            sandbox.Mount(self.work_md, readonly=True),
            sandbox.Mount(self.work_scripts, readonly=True),
            sandbox.Mount(self.work_spec, readonly=True),
            sandbox.Mount(self.sessions, target=trace_target),
        ]

    def ensure_roots(self) -> None:
        """Create the five mount sources if missing; never replace one that exists.

        Must run before the first `sbx run` -- sbx cannot mount a path that
        does not exist -- and never again touches these root objects, only
        their contents (see restage()).
        """
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        self.work.mkdir(mode=0o700, exist_ok=True)
        self.work_okf.mkdir(mode=0o700, exist_ok=True)
        self.work_md.mkdir(mode=0o700, exist_ok=True)
        self.work_scripts.mkdir(mode=0o700, exist_ok=True)
        if not self.work_spec.exists():
            self.work_spec.touch(mode=0o600)
        self.sessions.mkdir(mode=0o700, exist_ok=True)


def reject_if_unsafe(path: Path, *, what: str) -> None:
    """Reject a symlink or special file (device, socket, FIFO) at `path`.

    A missing path is not an error here -- callers that need existence check
    it themselves with a clearer message.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode):
        raise WorkbenchError(f"{what} may not be a symlink: {path}")
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise WorkbenchError(f"{what} may not be a device, socket, or FIFO: {path}")


def check_no_overlap(paths: Iterable[Path]) -> None:
    """Refuse when any two of `paths`, resolved, are equal or one nests the other.

    Without this, an output inside an input (or either inside the
    workbench) would become a recursive copy or a run that eats its own
    output.
    """
    originals = list(paths)
    resolved = [p.resolve() for p in originals]
    for i in range(len(resolved)):
        for j in range(len(resolved)):
            if i != j and (resolved[i] == resolved[j] or resolved[j] in resolved[i].parents):
                raise WorkbenchError(f"paths overlap: {originals[i]} and {originals[j]}")


# OKF's reserved filenames (§3.1), at every level of the bundle: never concepts.
RESERVED_NAMES = frozenset({"index.md", "log.md"})


# The plain scalars YAML 1.2's core schema reads as null.
_YAML_NULLS = frozenset({"", "null", "Null", "NULL", "~"})


# @lat: [[compile-loop#Ralph loop]]
def has_concept_page(directory: Path) -> bool:
    """Whether the wiki at `directory` holds at least one concept, at any depth.

    A concept is what OKF §3.2 says it is: a `*.md` file other than the
    reserved `index.md` and `log.md` whose frontmatter sets a `type`. So the
    scaffold `init-okf.sh` writes is no content, and neither is a `README.md`
    the agent was told to leave alone. A `type` that YAML reads as null does
    not count; the gate judges every other value. Dot-paths are not part of
    the bundle, judged relative to `directory`, which itself sits under
    ~/.local/state in the workbench. Only regular files are read (see
    _read_regular_text), since this runs on what the agent left, before
    mirror-out refuses a symlink or special file.
    """
    for current, dirs, files in os.walk(directory):
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        for name in files:
            if name.startswith(".") or not name.endswith(".md") or name in RESERVED_NAMES:
                continue
            try:
                text = _read_regular_text(Path(current) / name)
            except (OSError, UnicodeDecodeError):
                continue
            frontmatter = None if text is None else _parse_simple_frontmatter(text)
            if frontmatter is not None and any(
                value is not None and value not in _YAML_NULLS for value in frontmatter.get("type", ())
            ):
                return True
    return False


def _read_regular_text(path: Path) -> str | None:
    """`path`'s UTF-8 text if it is a regular file; None for a symlink, FIFO, socket or device.

    Opened without following a symlink and without waiting, then checked on
    the open descriptor, so a FIFO with no writer cannot block the driver and
    nothing can be swapped in between the check and the read.
    """
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with open(fd, encoding="utf-8") as handle:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        return handle.read()


def _clear_children(root: Path) -> None:
    for child in root.iterdir():
        if child.is_symlink() or child.is_file():
            child.unlink()
        else:
            shutil.rmtree(child)


def _copy_tree_children(src: Path, dst: Path) -> None:
    for child in sorted(src.iterdir()):
        reject_if_unsafe(child, what="a mirrored source entry")
        target = dst / child.name
        if child.is_dir():
            target.mkdir()
            _copy_tree_children(child, target)
        else:
            shutil.copy2(child, target)


def sync_children(src: Path | None, dst: Path) -> None:
    """Make dst's children exactly mirror src's, without replacing dst itself.

    `src=None` (or a missing path) empties dst. Never creates or follows a
    symlink; a symlink or special file met while clearing dst is removed by
    name, never through it, and one met while copying from src is rejected.
    """
    _clear_children(dst)
    if src is not None and src.exists():
        reject_if_unsafe(src, what="a mirror source")
        _copy_tree_children(src, dst)


def stage_inputs(work_md: Path, items: Iterable[tuple[str, Path | bytes]]) -> None:
    """Clear work_md and copy each (basename, source) pair into it.

    `source` is a filesystem path to copy, or raw bytes (stdin's content,
    staged as stdin.md).
    """
    _clear_children(work_md)
    for basename, source in items:
        target = work_md / basename
        if isinstance(source, bytes):
            target.write_bytes(source)
        else:
            reject_if_unsafe(source, what="an input document")
            shutil.copy2(source, target)


def stage_clis(clis_root: Path, work_scripts: Path) -> None:
    """Stage the four helper CLI projects into work_scripts.

    Only pyproject.toml and src/ per project, mirroring what the installed
    package ships (see "Packaging" in the plan) -- never a project's .venv,
    caches, tests, or lockfile, which the checkout's scripts/ carries but a
    sandboxed `uv tool run --from` never needs. This is what keeps a stray
    .venv symlink from ever reaching sync_children's symlink rejection.
    """
    _clear_children(work_scripts)
    if not clis_root.exists():
        return
    for project in sorted(clis_root.iterdir()):
        if not project.is_dir() or project.is_symlink():
            continue
        pyproject = project / "pyproject.toml"
        src = project / "src"
        if not pyproject.is_file() or not src.is_dir():
            continue
        reject_if_unsafe(pyproject, what="a helper CLI's pyproject.toml")
        target = work_scripts / project.name
        target.mkdir()
        shutil.copy2(pyproject, target / "pyproject.toml")
        target_src = target / "src"
        target_src.mkdir()
        _copy_tree_children(src, target_src)


def rewrite_spec(work_spec: Path, spec_source: Path) -> None:
    """Rewrite work_spec's content in place -- truncate and write, never rename over it."""
    work_spec.write_bytes(spec_source.read_bytes())


def mirror_in(work_okf: Path, output_dir: Path) -> None:
    """Mirror -o DIR into work_okf, so an existing wiki is continued, not restarted."""
    sync_children(output_dir if output_dir.exists() else None, work_okf)


def mirror_out(work_okf: Path, output_dir: Path) -> None:
    """Mirror work_okf back out to -o DIR. A failure here is a failed run."""
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        sync_children(work_okf, output_dir)
    except OSError as exc:
        # The workbench path is folded into the message itself, not left as
        # an attribute a caller has to know to read: str(exc) is what every
        # caller actually prints, and the whole point of naming it is that
        # the completed work is recoverable from there.
        raise MirrorError(
            f"mirroring the wiki out to {output_dir} failed: {exc}; the completed work is still at {work_okf}",
            work_okf,
        ) from exc


def restage(
    wb: Workbench,
    *,
    inputs: Iterable[tuple[str, Path | bytes]],
    output_dir: Path,
) -> None:
    """Refill the run's own documents and wiki: work/md and work/okf.

    Never replaces the five mount root objects (see Workbench.ensure_roots);
    only their contents change, which is why one sandbox can serve any number
    of runs against different inputs and outputs. Neither the helper CLIs
    nor the spec are staged here: stage_tooling() owns both, and every run
    reaches it first, through ensure_sandbox(). Any OSError along the way
    (disk full, a permission error) becomes a WorkbenchError, so a caller
    that only catches WorkbenchError still gets a clean failure rather than
    a bare traceback.
    """
    try:
        stage_inputs(wb.work_md, inputs)
        mirror_in(wb.work_okf, output_dir)
    except OSError as exc:
        raise WorkbenchError(f"staging the workbench failed: {exc}") from exc


@dataclass(frozen=True)
class Adoption:
    """Whether -o DIR may be adopted, and what its root index.md declares, for the diagnostic.

    `declared` lists every top-level `okf_version` value in the order written:
    empty when there is no root `index.md`, no frontmatter or no marker, and
    `None` for a value the reader cannot determine (a nested or block value, or
    one continued past a comment). `duplicates` names every top-level key
    written more than once, the marker included.
    """

    adoptable: bool
    declared: tuple[str | None, ...] = ()
    duplicates: tuple[str, ...] = ()


# @lat: [[workbench#Output adoption]]
def is_adoptable_output(output_dir: Path, version: str) -> Adoption:
    """Whether -o DIR may be adopted: missing, empty, or a bundle root of OKF `version`.

    Mirroring out propagates deletions, so anything else is refused outright
    -- adoption is proved, never guessed. A non-empty directory must declare
    `okf_version` exactly once, as a top-level key of its root `index.md`,
    and with exactly `version`, the bundled spec's: md2okf writes that version
    only, so a wiki of any other is refused before anything touches it. Other
    root keys (a title, a licence, an owner's extension keys) are the bundle
    owner's and may sit beside it, but no top-level key may be written twice:
    which value counts would be ambiguous (§4).

    The symlink check must come before exists()/is_dir(), which follow a
    symlink rather than report it: a *dangling* symlink named as -o would
    otherwise read as "missing" and slip through as adoptable.
    """
    if output_dir.is_symlink():
        return Adoption(adoptable=False)
    if not output_dir.exists():
        return Adoption(adoptable=True)
    if not output_dir.is_dir():
        return Adoption(adoptable=False)
    if not any(output_dir.iterdir()):
        return Adoption(adoptable=True)
    frontmatter = _root_frontmatter(output_dir)
    if frontmatter is None:
        return Adoption(adoptable=False)
    declared = tuple(frontmatter.get("okf_version", ()))
    duplicates = tuple(key for key, values in frontmatter.items() if len(values) > 1)
    return Adoption(adoptable=declared == (version,) and not duplicates, declared=declared, duplicates=duplicates)


def _root_frontmatter(output_dir: Path) -> dict[str, list[str | None]] | None:
    index = output_dir / "index.md"
    if not index.is_file() or index.is_symlink():
        return None
    try:
        return _parse_simple_frontmatter(index.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None


# A block scalar indicator (`|`, `>`, with optional chomping and indentation).
_BLOCK_SCALAR = re.compile(r"^[|>][-+0-9]*$")


def _is_item(line: str) -> bool:
    """Whether a stripped line is a block sequence item (`- x`, or a bare `-`)."""
    return line.startswith("- ") or line == "-"


# @lat: [[workbench#Output adoption#Marker rule]]
def _parse_simple_frontmatter(text: str) -> dict[str, list[str | None]] | None:
    """Every top-level key of a frontmatter block, with each value written for it.

    Just enough to read the bundle-root marker (OKF spec §8.1) without a YAML
    dependency -- md2okf is stdlib-only at runtime -- and by the same rule as
    the kit's frontmatter guard, which a shared table of cases pins in both
    test suites:

    - the block opens and ends with a line that is exactly `---`;
    - only unindented keys count. An indented line belongs to the key above:
      a nested value, a block scalar's text (an indented `---` included), or
      the continuation of a scalar, which is folded into it as YAML folds it;
    - an unindented sequence item belongs to the key above when that key's
      own line holds no value, as YAML allows;
    - a comment is not part of a value, whether inline or between a flow
      collection's entries, and matching quotes are removed;
    - a key written twice keeps both values, so the caller sees the ambiguity
      (§4: producers MUST NOT write duplicate keys).

    A value is a string, or None when this reader cannot determine it: a
    nested collection, a block scalar, or a scalar continued past a comment.
    The whole result is None when there is no block, or a line in it can be
    no part of a mapping.
    """
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    if lines[0] != "---":
        return None
    entries: list[tuple[str, str, list[str]]] = []
    for line in lines[1:]:
        if line == "---":
            break
        if not line.strip() or line[0] in " \t":
            if entries:
                entries[-1][2].append(line)
            elif line.strip():
                return None
            continue
        if line.startswith("#"):
            continue
        if _is_item(line):
            if entries and not _strip_comment(entries[-1][1]):
                entries[-1][2].append(line)
                continue
            return None
        entry = _split_key(line)
        if entry is None:
            return None
        entries.append((entry[0], entry[1], []))
    else:
        return None
    result: dict[str, list[str | None]] = {}
    for key, inline, more in entries:
        result.setdefault(_unquote(key), []).append(_scalar_value(inline, more))
    return result


def _scalar_value(inline: str, more: list[str]) -> str | None:
    """A top-level key's scalar value, from its own line and the lines below it; None when undeterminable."""
    head = _strip_comment(inline)
    if _BLOCK_SCALAR.match(head):
        return None
    if head:
        folded = _fold([inline, *more])
    else:
        content = [line.strip() for line in more if line.strip() and not line.strip().startswith("#")]
        if not content:
            return ""
        if _is_item(content[0]) or _split_key(content[0]) is not None:
            return None
        folded = _fold(more[[line.strip() for line in more].index(content[0]) :])
    return None if folded is None else _unquote(folded)


# A flow collection's opening bracket, past any anchor (`&a`) or tag (`!!seq`) before it.
_FLOW_START = re.compile(r"^(?:[&!]\S*\s+)*[\[{]")


def _fold(lines: list[str]) -> str | None:
    """Fold a scalar written over several lines into one, as YAML does: each line break becomes a space.

    A comment runs to the end of its line. Between the entries of a flow
    collection that is all it does, so it is dropped and the collection reads
    on, as YAML allows. Anywhere else it ends the value, so anything but
    further comments after one makes the value undeterminable: None.
    """
    rest = "\n".join(line.strip() for line in lines if line.strip())
    flow = _FLOW_START.match(rest) is not None
    kept, depth = "", 0
    while rest:
        cut, opened = _scan_comment(rest)
        kept, depth = kept + rest[:cut], depth + opened
        rest = rest[cut:].partition("\n")[2]
        if not (flow and depth > 0):
            break
    if any(line and not line.startswith("#") for line in rest.split("\n")):
        return None
    return kept.strip().replace("\n", " ")


def _split_key(line: str) -> tuple[str, str] | None:
    """Split a `key: value` line at the colon that ends the key; None when it is not one.

    A plain key ends at the first colon followed by a space, a tab or the end
    of the line, so a URL in the value keeps its colons. A quoted key ends at
    its closing quote.
    """
    if line[:1] in ("'", '"'):
        close = line.find(line[0], 1)
        rest = line[close + 1 :] if close != -1 else ""
        if close == -1 or not rest.startswith(":") or rest[1:2] not in ("", " ", "\t"):
            return None
        return line[: close + 1], rest[1:]
    for index, char in enumerate(line):
        if char == ":" and line[index + 1 : index + 2] in ("", " ", "\t"):
            return line[:index].rstrip(), line[index + 1 :]
    return None


def _scan_comment(value: str) -> tuple[int, int]:
    """Where a YAML comment starts in `value` -- a `#` after whitespace, outside any quoted scalar -- or its length.

    A quote opens a quoted scalar only where a scalar can start -- at the
    start of the value, or after a flow indicator or a `:` -- so the
    apostrophe in `don't` opens nothing. A quoted scalar may span lines. The
    second number is how many flow brackets open, net, before that point: it
    means something only inside a flow collection, where an unquoted `[`,
    `{`, `]` or `}` is always an indicator.
    """
    quote = ""
    can_open = True
    depth = 0
    index = 0
    while index < len(value):
        char = value[index]
        if quote:
            if quote == '"' and char == "\\":
                index += 2
                continue
            if char == quote:
                if quote == "'" and value[index + 1 : index + 2] == "'":
                    index += 2
                    continue
                quote = ""
            index += 1
            continue
        if char in "\"'" and can_open:
            quote = char
        elif char == "#" and (index == 0 or value[index - 1] in " \t\n"):
            return index, depth
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        if char not in " \t\n":
            can_open = char in "[{,:"
        index += 1
    return len(value), depth


def _comment_start(value: str) -> int:
    """Where a YAML comment starts in `value`, or its length (see _scan_comment)."""
    return _scan_comment(value)[0]


def _strip_comment(value: str) -> str:
    """`value` without its trailing YAML comment, and stripped."""
    return value[: _comment_start(value)].strip()


def _unquote(value: str) -> str:
    """Remove a scalar's matching quotes, undoing the escape each quoting style uses for its own quote."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        return inner.replace('\\"', '"') if value[0] == '"' else inner.replace("''", "'")
    return value


def _is_hash_noise(relative: Path) -> bool:
    """Whether a kit path is host clutter rather than kit content.

    Only named noise: Finder's .DS_Store, the ._name AppleDouble sidecars it
    writes on non-native disks, and __pycache__ bytecode left by running the
    kit's own frontmatter-guard.py locally. Deliberately *not* every dotted
    name: Pi's whole runtime config lives under files/home/.pi and
    files/home/.local, and skipping those once left only README.md and
    the descriptor in the hash -- so an edited skill never triggered a rebuild.
    """
    if any(part == "__pycache__" for part in relative.parts):
        return True
    return relative.name == ".DS_Store" or relative.name.startswith("._")


def _hash_tree(root: Path) -> str:
    """Hash every regular file under root, keyed by its relative path.

    Skips only host clutter (see _is_hash_noise), which must not move the
    fingerprint and force an unnecessary sandbox rebuild.
    """
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if _is_hash_noise(relative):
            continue
        if path.is_file() and not path.is_symlink():
            digest.update(str(relative).encode("utf-8"))
            digest.update(path.read_bytes())
    return digest.hexdigest()


# @lat: [[sandbox#Fingerprint]]
def fingerprint(
    kit_dir: Path,
    sbx_version: tuple[int, int, int] | None,
    mounts: Iterable[sandbox.Mount],
    workload_ref: str | None = None,
) -> str:
    """A configuration fingerprint: kit tree hash + tool version + mount set + pinned workload."""
    parts = [
        _hash_tree(kit_dir),
        ".".join(str(part) for part in (sbx_version or (0, 0, 0))),
        "\n".join(mount.as_arg() for mount in mounts),
        workload_ref or "",
    ]
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()


def _atomic_write(path: Path, content: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def write_ownership_marker(wb: Workbench, fingerprint_value: str, identity_value: str) -> None:
    """Record a successful create's fingerprint and identity. Only call this after create() succeeds."""
    _atomic_write(wb.fingerprint_path, fingerprint_value)
    _atomic_write(wb.identity_path, identity_value)


def read_ownership_marker(wb: Workbench) -> tuple[str, str] | None:
    """The last recorded (fingerprint, identity), or None if never written."""
    if not (wb.fingerprint_path.is_file() and wb.identity_path.is_file()):
        return None
    fingerprint_value = wb.fingerprint_path.read_text(encoding="utf-8").strip()
    identity_value = wb.identity_path.read_text(encoding="utf-8").strip()
    return fingerprint_value, identity_value


# @lat: [[sandbox#Create or reuse]]
def resolve_sandbox_state(wb: Workbench, name: str, fingerprint_value: str, *, fresh: bool = False) -> str:
    """Decide "create" or "reuse" for `name`, proving ownership before reuse.

    Reuse requires the name to resolve to the same identity we recorded,
    the fingerprint to match, and a cheap in-VM probe to pass; anything
    else that still exists under this name raises UnownedSandboxError
    rather than being silently reused or deleted. --fresh recreates a
    sandbox we own; it never widens deletion authority.
    """
    if not sandbox.exists(name):
        return "create"

    marker = read_ownership_marker(wb)
    if marker is None:
        raise UnownedSandboxError(name)
    marker_fingerprint, marker_identity = marker
    current_identity = sandbox.identity(name)
    if current_identity is None or current_identity != marker_identity:
        raise UnownedSandboxError(name)

    if fresh:
        return "create"
    if marker_fingerprint != fingerprint_value:
        return "create"
    if not sandbox.probe(name, wb.work_okf):
        return "create"
    return "reuse"


def _clear_ownership_marker(wb: Workbench) -> None:
    """Remove any existing marker before attempting a (re)creation.

    create()'s first step is `sbx rm --force`, so the moment we decide to
    (re)create, any marker already on disk describes a sandbox generation
    that is about to be torn down. Clearing it first means a failed
    create() leaves the state directory honestly reflecting "no proven
    sandbox" instead of a stale reference to a generation that no longer
    exists -- even though that staleness was never actually exploitable
    (resolve_sandbox_state re-checks exists() before ever reading the
    marker, and a torn-down sandbox reads as not existing).
    """
    wb.fingerprint_path.unlink(missing_ok=True)
    wb.identity_path.unlink(missing_ok=True)


def stage_tooling(wb: Workbench) -> None:
    """Stage the helper CLI projects and the bundled OKF spec.

    The only writer of work/scripts and work/SPEC.md; restage() touches
    neither. This content does not vary per run: it is the packaged CLI
    sources and spec, identical for every invocation, whereas work/md and
    work/okf are the run's own inputs and output.

    A sandbox whose work/scripts is empty still starts, and its mounts are
    still correct — but every inspectmd/inspectokf/sizeokf/merkleokf shim in
    it fails, because each one is `uv tool run --from
    <workspace parent>/scripts/<cli>` (see each kit's descriptor). That makes
    this part of "the sandbox is usable", which is why ensure_sandbox() does
    it for every caller rather than leaving each one to remember.

    work/SPEC.md is always the bundled spec, rewritten here on every call:
    it is the one file outranking every instruction the agent has. ensure_roots()
    can only create it empty, because sbx cannot mount a path that does not
    exist, and --shell/--agent stage nothing else -- an agent that reads an
    empty spec writes a wiki declaring `okf_version: ""`. Rewriting it every
    time also replaces whatever an older release staged there. It is rewritten
    in place, never renamed over, because the bind mount resolves the inode.

    Any OSError here becomes a WorkbenchError, for restage()'s reason: an
    unreadable packaged spec, or a workbench that cannot be written, is a
    diagnostic and an exit code, never a traceback. resources.spec_md() does
    not verify the installed case (nor do kit_dir/clis_dir).
    """
    try:
        stage_clis(resources.clis_dir(), wb.work_scripts)
        rewrite_spec(wb.work_spec, resources.spec_md())
    except OSError as exc:
        raise WorkbenchError(f"staging the sandbox tooling failed: {exc}") from exc


# @lat: [[sandbox#Credential check]]
def ensure_sandbox(wb: Workbench, agent: Agent, *, fresh: bool = False) -> str:
    """Reuse or (re)create `agent`'s sandbox. Returns "reuse" or "created".

    Raises UnownedSandboxError, sandbox.SandboxError, or
    CredentialNotReadyError on failure. The ownership marker is written as
    soon as create() itself succeeds -- even if the credential check that
    follows it fails -- so a sandbox we really did create is always
    recognised as ours on the next run, rather than forcing a manual
    `sbx rm --force` just because a secret was not yet configured.

    The credential check runs after a reuse too, not only after a create.
    It used to run only after a create, so a sandbox that failed it was
    reused while still broken, with nothing to say why. A caller that can
    use a sandbox without the credential (`--shell`) catches
    CredentialNotReadyError: by the time it is raised the sandbox is ready.
    """
    name = sandbox_name(agent.name)
    kit_dir = resources.kit_dir(agent.name)
    mounts = wb.mounts(agent.trace_target)
    fingerprint_value = fingerprint(kit_dir, sandbox.version(), mounts, agent.workload_ref)

    # Before the sandbox exists, so it never observes an empty scripts mount.
    # Unconditional rather than create-only: a reused sandbox whose staged
    # tooling was wiped must get it back too.
    stage_tooling(wb)

    state = resolve_sandbox_state(wb, name, fingerprint_value, fresh=fresh)
    if state == "create":
        _clear_ownership_marker(wb)
        token = sandbox.create(name, kit_dir, agent.workload_ref, mounts)
        write_ownership_marker(wb, fingerprint_value, token)
        state = "created"

    remedy = agent.check_credentials(name)
    if remedy is not None:
        raise CredentialNotReadyError(name, remedy)
    return state
