#!/usr/bin/env python3
"""Check the wiki conventions that the OKF spec floor deliberately leaves open.

`okfctl validate` enforces the floor (OKF v0.3 §11.1): every frontmatter block
parses, and the reserved index.md and log.md follow §8 and §9. It only warns
about a `.md` file without a `type`, because §3.2 says such a file is simply
not a concept. In this wiki every page is meant to be one, so a page that lost
its `type` would quietly drop out of the bundle; here it is a finding. Beyond
that, everything is a producer's choice, so the conventions this wiki settled
on -- a title, a description, tags, provenance, and a well-formed update log
-- need their own check. This is that check.

Usage: frontmatter-guard.py [bundle]
  bundle  wiki root to check (default: ., the workspace, which IS the wiki root)

Exit codes:
  0  clean
  1  findings (one per line on stdout)
  2  usage or runtime error (bad path, or SPEC.md could not be found)

SPEC.md is read to learn which okf_version the root index must declare, so the
check moves with the spec instead of hard-coding a number. It is always md2okf's
own SPEC.md, never one found beside the wiki being checked, and there is no
override. On the host, this script sits in md2okf's kit tree,
kits/md2okf-<agent>/files/, and the spec is the SPEC.md beside that kits/ directory:
the repository root in a checkout, the packaged copy in an installed md2okf. In
the sandbox, where the kit's files are built in outside that tree, it is the
read-only mount beside the workspace, `$WORKSPACE_DIR/../SPEC.md`, which md2okf
stages from that same file. sbx sets WORKSPACE_DIR in the container's own
environment, so every process sees it, a plain `sbx exec` included. Nothing else is searched: a missing spec is an
error, not a reason to look further up.

Deliberately dependency-free: the sandbox installs a bare python3, so PyYAML is
not available and the frontmatter is parsed directly. The parser understands the
small YAML subset this wiki uses and reports anything it cannot read, rather than
passing it silently. It reads the bundle-root marker by the same rule as the
driver's adoption check (md2okf.workbench): the block ends at a line that is
exactly `---`; only unindented keys count, and the lines below a key belong to
it, a continued scalar folded into one value and a sequence allowed at the
key's own indentation; a comment is not part of a value, whether inline or
between a flow collection's entries, and matching quotes are removed; a
marker it cannot determine never matches; a repeated top-level key is a
finding; and a line that belongs nowhere makes the block unreadable.
tests/okf_marker_cases.py pins both readers to one table.
"""

from __future__ import annotations

import itertools
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

RESERVED = {"index.md", "log.md"}

# §5 allows two timestamp forms: an RFC 3339 date-time with an offset, and a
# date only. For generated.at this wiki keeps the first, which §5 says producers
# SHOULD use: §5.3 compares generated.at with verified[].at to decide whether a
# verification is current, and a date alone has lost the time of day that
# comparison needs.
ISO_UTC = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$"
)

# §7 actor convention: <producer>/<version> for agents and tools, or
# <scheme>:<id> for everything else (human:, team:, process:, or any other
# scheme; consumers MUST accept unknown ones).
ACTOR = re.compile(r"^([^\s:/]+/[^\s:/]+|[^\s:/]+:\S+)$")

# The spec states its own revision as, e.g., "**Version 0.3**".
SPEC_VERSION = re.compile(r"^\*\*Version\s+(\d+\.\d+)\*\*\s*$", re.MULTILINE)

DATE_HEADING = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})\s*$", re.MULTILINE)

# A block scalar indicator (`|`, `>`, with optional chomping and indentation).
BLOCK_SCALAR = re.compile(r"^[|>][-+0-9]*$")

# The plain scalars YAML 1.2's core schema (§4, "core schema") resolves to
# something other than a string. Quoted scalars are always strings.
CORE_NULL = re.compile(r"^(null|Null|NULL|~|)$")
CORE_BOOL = re.compile(r"^(true|True|TRUE|false|False|FALSE)$")
CORE_INT = re.compile(r"^([-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$")
CORE_FLOAT = re.compile(
    r"^([-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?|[-+]?\.(inf|Inf|INF)|\.(nan|NaN|NAN))$"
)


@dataclass
class Frontmatter:
    """One frontmatter block, read as far as this guard needs it.

    `data` holds each top-level key's value with quotes removed. `raw` holds
    the scalar text as written -- comment stripped, continuation lines folded
    in -- which is what decides how YAML types it; it is the indicator for a
    block scalar and empty for a collection. `duplicates` names every
    top-level key written more than once. `unreadable` holds each line this
    guard cannot place: with one, the block is not a mapping it can read, so
    none of its values can be trusted.
    """

    data: dict[str, object]
    raw: dict[str, str]
    duplicates: list[str]
    unreadable: list[str]


def scan_comment(value: str) -> tuple[int, int]:
    """Where a YAML comment starts in `value` -- a `#` after whitespace, outside any quoted scalar -- or its length.

    A quote opens a quoted scalar only where a scalar can start -- at the start
    of the value, or after a flow indicator or a `:` -- so the apostrophe in
    `don't` opens nothing. A quoted scalar may span lines. The second number
    is how many flow brackets open, net, before that point: it means
    something only inside a flow collection, where an unquoted `[`, `{`, `]`
    or `}` is always an indicator.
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


def comment_start(value: str) -> int:
    """Where a YAML comment starts in `value`, or its length (see scan_comment)."""
    return scan_comment(value)[0]


def strip_comment(value: str) -> str:
    """`value` without its trailing YAML comment."""
    return value[: comment_start(value)].rstrip()


# A flow collection's opening bracket, past any anchor (`&a`) or tag (`!!seq`) before it.
FLOW_START = re.compile(r"^(?:[&!]\S*\s+)*[\[{]")


def fold_scalar(lines: list[str]) -> str | None:
    """Fold a scalar written over several lines into one, as YAML does: each line break becomes a space.

    A comment runs to the end of its line. Between the entries of a flow
    collection that is all it does, so it is dropped and the collection reads
    on, as YAML allows. Anywhere else it ends the value, so anything but
    further comments after one makes the value undeterminable: None.
    """
    rest = "\n".join(line.strip() for line in lines if line.strip())
    flow = FLOW_START.match(rest) is not None
    kept, depth = "", 0
    while rest:
        cut, opened = scan_comment(rest)
        kept, depth = kept + rest[:cut], depth + opened
        rest = rest[cut:].partition("\n")[2]
        if not (flow and depth > 0):
            break
    if any(line and not line.startswith("#") for line in rest.split("\n")):
        return None
    return kept.strip().replace("\n", " ")


def is_item(line: str) -> bool:
    """Whether a stripped line is a block sequence item (`- x`, or a bare `-`)."""
    return line.startswith("- ") or line == "-"


def strip_quotes(value: str) -> str:
    """Unwrap a quoted scalar, honouring the \\" escape the wiki's titles use."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        return inner.replace('\\"', '"') if value[0] == '"' else inner.replace("''", "'")
    return value


def split_key(line: str) -> tuple[str, str] | None:
    """Split a `key: value` line into its key and the text after the colon.

    A plain key ends at the first colon followed by a space, a tab or the end
    of the line, so a URL or a timestamp in the value keeps its colons. A
    quoted key ends at its closing quote. None when the line is not a key.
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


def split_flow(body: str) -> list[str]:
    """Split a flow collection's body on commas that are not inside quotes."""
    items, current, quote = [], [], ""
    for char in body:
        if quote:
            if char == quote:
                quote = ""
            current.append(char)
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char == ",":
            items.append("".join(current))
            current = []
        else:
            current.append(char)
    items.append("".join(current))
    return [item for item in (i.strip() for i in items) if item]


def parse_scalar(value: str) -> object:
    """Parse one YAML value: a flow sequence, a flow mapping, or a scalar."""
    value = value.strip()
    if value.startswith("[") and value.endswith("]"):
        return [strip_quotes(item) for item in split_flow(value[1:-1])]
    if value.startswith("{") and value.endswith("}"):
        mapping = {}
        for item in split_flow(value[1:-1]):
            key, sep, val = item.partition(":")
            if sep:
                mapping[key.strip()] = strip_quotes(val)
        return mapping
    return strip_quotes(value)


def parse_frontmatter(text: str) -> Frontmatter | None:
    """Return the frontmatter block, or None when there is no block.

    The block opens with a first line that is exactly `---` and ends at the
    next line that is exactly `---` (§4), so an indented `---` inside a block
    scalar does not end it. Only unindented lines start a key. The lines below
    a key belong to it: a block scalar's text, the continuation of a scalar,
    folded into it as YAML folds it, or a nested collection, which may start
    at the key's own indentation (`tags:` then `- coffee`). A nested
    collection is read one level deep; what lies deeper is an extension's
    business and left opaque.
    """
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    if lines[0] != "---" or "---" not in lines[1:]:
        return None
    end = lines.index("---", 1)

    entries: list[tuple[str, str, list[str]]] = []
    unreadable: list[str] = []
    for line in lines[1:end]:
        if not line.strip() or line[0] in " \t":
            if entries:
                entries[-1][2].append(line)
            elif line.strip():
                unreadable.append(line)
            continue
        if line.startswith("#"):
            continue
        if is_item(line):
            # An item at the key's own indentation is that key's sequence, if
            # its own line holds no value; otherwise the block is no mapping.
            if entries and not strip_comment(entries[-1][1]).strip():
                entries[-1][2].append(line)
            else:
                unreadable.append(line)
            continue
        split = split_key(line)
        if split is None:
            unreadable.append(line)
            continue
        entries.append((split[0], split[1], []))

    data: dict[str, object] = {}
    raw: dict[str, str] = {}
    duplicates: list[str] = []
    for key, inline, more in entries:
        name = strip_quotes(key)
        if name in raw and name not in duplicates:
            duplicates.append(name)
        value = read_value(inline, more)
        if value is None:
            unreadable.append(f"{key}:{inline}")
            raw[name], data[name] = "", ""
        else:
            raw[name], data[name] = value
    return Frontmatter(data, raw, duplicates, unreadable)


def read_value(inline: str, more: list[str]) -> tuple[str, object] | None:
    """A top-level value as (raw text, value), from its key's line and the lines below; None when undeterminable."""
    head = strip_comment(inline).strip()
    if BLOCK_SCALAR.match(head):
        joiner = " " if head.startswith(">") else "\n"
        return head, joiner.join(line.strip() for line in more if line.strip())
    if head:
        folded = fold_scalar([inline, *more])
        return None if folded is None else (folded, parse_scalar(folded))
    content = [line for line in more if line.strip() and not line.strip().startswith("#")]
    if not content:
        return "", {}
    first = content[0].strip()
    if is_item(first) or split_key(first) is not None:
        return "", read_collection(content)
    folded = fold_scalar(more[more.index(content[0]) :])
    return None if folded is None else (folded, parse_scalar(folded))


def read_collection(content: list[str]) -> object:
    """A nested block sequence or mapping, one level deep; deeper lines are left opaque.

    The first line's indentation is the collection's own. A line indented
    further belongs to one of its entries -- an extension's nested list, say --
    so it never replaces what has been read, and neither does an item at the
    collection's indentation inside a mapping, which is an entry's own
    sequence.
    """
    indent = len(content[0]) - len(content[0].lstrip())
    at_level = [line.strip() for line in content if len(line) - len(line.lstrip()) == indent]
    if is_item(at_level[0]):
        return [strip_quotes(strip_comment(item[2:])) for item in at_level if is_item(item)]
    mapping: dict[str, str] = {}
    for line in at_level:
        split = None if is_item(line) else split_key(line)
        if split is not None:
            mapping[strip_quotes(split[0])] = strip_quotes(strip_comment(split[1]))
    return mapping


# What a YAML 1.2 standard tag makes of a value, for the `type` check.
TAG_KINDS = {
    "!!null": "null",
    "!!bool": "a boolean",
    "!!int": "an integer",
    "!!float": "a float",
    "!!seq": "a collection",
    "!!map": "a collection",
}


def core_kind(raw: str, value: object) -> str:
    """What a top-level value is under YAML 1.2's core schema, for the `type` check.

    "string" for any non-empty string, quoted `"Null"` included; otherwise
    what it resolved to instead: "null", "an empty string", "a boolean", "an
    integer", "a float", "a collection", an alias or a non-standard tag. An
    anchor (`&name`) is looked through, and a standard tag (`!!null`, `!!str`
    and the rest) decides the kind, as it does for any YAML reader.
    """
    tag = ""
    text = raw
    while text[:1] in ("&", "!"):
        prop, _, text = text.partition(" ")
        text = text.strip()
        if prop.startswith("!"):
            tag = prop
    if text[:1] == "*":
        return "an alias, which this guard does not resolve"
    if tag:
        if tag != "!!str":
            return TAG_KINDS.get(tag, f"a value tagged {tag}")
        return "string" if strip_quotes(text).strip() else "an empty string"
    if text[:1] in ("'", '"'):
        return "string" if strip_quotes(text).strip() else "an empty string"
    if text[:1] in ("[", "{") or (not text and value):
        return "a collection"
    if BLOCK_SCALAR.match(text):
        return "string" if isinstance(value, str) and value.strip() else "an empty string"
    resolved = (
        ("null", CORE_NULL),
        ("a boolean", CORE_BOOL),
        ("an integer", CORE_INT),
        ("a float", CORE_FLOAT),
    )
    for kind, pattern in resolved:
        if pattern.match(text):
            return kind
    return "string"


def find_spec() -> Path:
    """md2okf's own SPEC.md, at the one place each supported layout keeps it.

    Inside the kit tree (the host) the spec is beside kits/, and WORKSPACE_DIR
    is never consulted. Outside it (the sandbox) the spec is beside the
    workspace, and no ancestor of this script is: neither the home directory
    nor /usr/share holds anything md2okf staged. The innermost
    kits/md2okf-<agent>/files/ match wins, so a checkout that itself lives under some
    other kits/ tree still resolves to its own spec.
    """
    parts = Path(__file__).resolve().parts
    for index in range(len(parts) - 3, -1, -1):
        if parts[index] == "kits" and parts[index + 2] == "files":
            spec = Path(*parts[:index]) / "SPEC.md"
            break
    else:
        workspace = os.environ.get("WORKSPACE_DIR")
        if not workspace:
            sys.exit(
                "Error: cannot find md2okf's SPEC.md: this guard is not in md2okf's "
                "kit tree, and no sandbox workspace ($WORKSPACE_DIR) is set."
            )
        spec = Path(workspace).parent / "SPEC.md"
    if not spec.is_file():
        sys.exit(f"Error: cannot find md2okf's SPEC.md at {spec}.")
    return spec


def spec_version() -> str:
    """The okf_version the root index must declare, read from md2okf's SPEC.md."""
    spec = find_spec()
    try:
        text = spec.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        sys.exit(f"Error: cannot read md2okf's SPEC.md at {spec}: {exc}")
    match = SPEC_VERSION.search(text)
    if not match:
        sys.exit(f"Error: no '**Version X.Y**' line in {spec}.")
    return match.group(1)


def read_inside(root: Path, path: Path, rel: str, findings: list[str]) -> str | None:
    """A bundle file's text, or None, with a finding, when it must not or cannot be read.

    A symlink that resolves outside the bundle root is not part of the bundle
    (§3.2), so it is reported and never followed.
    """
    try:
        if path.is_symlink() and not path.resolve().is_relative_to(root):
            findings.append(f"symlink: {rel} resolves outside the bundle root, so it was not read (§3.2)")
            return None
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        findings.append(f"encoding: {rel} is not UTF-8 (§4)")
    except (OSError, RuntimeError) as exc:
        findings.append(f"read: {rel} could not be read: {exc}")
    return None


def report_structure(rel: str, frontmatter: Frontmatter, findings: list[str]) -> bool:
    """Report lines that break the block, and repeated keys; False when no value can be trusted.

    §4: the block MUST parse as a YAML mapping, and producers MUST NOT write
    duplicate keys, since which value counts is then ambiguous.
    """
    for line in frontmatter.unreadable:
        findings.append(
            f"frontmatter: {rel} has the line {line!r}, which this guard cannot place as a `key: value` "
            "entry, a comment or part of the value above, so the block is not a YAML mapping it can read (§4)"
        )
    for key in frontmatter.duplicates:
        findings.append(
            f"frontmatter: {rel} writes the top-level key {key!r} more than once; "
            "producers MUST NOT write duplicate keys (§4)"
        )
    return not frontmatter.unreadable


def check_node(text: str, rel: str, findings: list[str]) -> None:
    """Check one page's frontmatter. Every non-reserved page must be a concept."""
    frontmatter = parse_frontmatter(text)
    if frontmatter is None:
        findings.append(
            f"frontmatter: {rel} has no parseable YAML frontmatter block, so it is not a "
            "concept (§3.2); keep Markdown that is not a wiki page outside the wiki"
        )
        return
    if not report_structure(rel, frontmatter, findings):
        return
    data = frontmatter.data

    if "type" not in frontmatter.raw:
        findings.append(f"type: {rel} has no type, so it is not a concept (§3.2)")
    else:
        kind = core_kind(frontmatter.raw["type"], data.get("type"))
        if kind != "string":
            shown = frontmatter.raw["type"] or "(nothing)"
            findings.append(
                f"type: {rel} has type {shown}, which YAML reads as {kind}, not a type name, "
                "so it is not a concept (§3.2, §4.1)"
            )

    for field in ("title", "description"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            findings.append(f"{field}: {rel} has no non-empty {field}")

    tags = data.get("tags")
    if not isinstance(tags, list) or not tags:
        findings.append(f"tags: {rel} has no tags list (a non-empty YAML list)")
    elif not all(isinstance(tag, str) and tag.strip() for tag in tags):
        findings.append(f"tags: {rel} has a tags list with a non-string entry")

    check_provenance(rel, data, findings)


def check_provenance(rel: str, data: dict, findings: list[str]) -> None:
    """Check §5.2 `generated: { by, at }`."""
    generated = data.get("generated")
    if not isinstance(generated, dict) or not generated:
        findings.append(f"generated: {rel} records no provenance (§5.2 `generated: {{ by, at }}`)")
        return
    by = str(generated.get("by", "")).strip()
    at = str(generated.get("at", "")).strip()
    if not ACTOR.match(by):
        findings.append(
            f"generated.by: {rel} has {by!r}, not a §7 actor (<producer>/<version> or <scheme>:<id>)"
        )
    if not ISO_UTC.match(at):
        findings.append(
            f"generated.at: {rel} has {at!r}, not an ISO 8601 date-time with "
            "an explicit UTC offset (§5, §5.3)"
        )


def check_root_index(bundle: Path, root: Path, want: str, findings: list[str]) -> None:
    """§8.1: the bundle-root index declares the spec's okf_version.

    Only the version is checked. The other root keys -- title, description,
    license, extension keys -- belong to the bundle's owner, and §8.1 requires a
    producer that regenerates index.md to keep them.
    """
    index = bundle / "index.md"
    if not index.is_file() and not index.is_symlink():
        findings.append("index: the bundle root has no index.md")
        return
    text = read_inside(root, index, "index.md", findings)
    if text is None:
        return
    frontmatter = parse_frontmatter(text)
    if frontmatter is None:
        findings.append(
            "okf_version: index.md carries no frontmatter block; the bundle-root "
            "index declares the spec version (§8.1)"
        )
        return
    if not report_structure("index.md", frontmatter, findings) or "okf_version" in frontmatter.duplicates:
        return
    if "okf_version" not in frontmatter.raw:
        findings.append(
            f"okf_version: index.md declares no top-level okf_version, but SPEC.md is version {want!r} (§8.1)"
        )
        return
    # The scalar as written, continuation lines folded in, so `0.3` continued
    # by `beta` reads as "0.3 beta". A block scalar or a collection never
    # matches: neither is the quoted string §8.1 asks for.
    raw = frontmatter.raw["okf_version"]
    got = strip_quotes(raw) if raw and not BLOCK_SCALAR.match(raw) else None
    if got != want:
        if got is not None:
            shown = repr(got)
        else:
            shown = "a block scalar" if raw else ("a collection" if frontmatter.data["okf_version"] else "nothing")
        findings.append(f"okf_version: index.md declares {shown} but SPEC.md is version {want!r} (§8.1)")


def check_log(bundle: Path, root: Path, findings: list[str]) -> None:
    """§9: log.md exists, and its date headings are ISO 8601, newest first."""
    log = bundle / "log.md"
    if not log.is_file() and not log.is_symlink():
        findings.append("log: the bundle root has no log.md (§9)")
        return
    text = read_inside(root, log, "log.md", findings)
    if text is None:
        return
    dates = DATE_HEADING.findall(text)
    if not dates:
        findings.append("log: log.md has no '## YYYY-MM-DD' date headings (§9)")
        return
    for earlier, later in itertools.pairwise(dates):
        if earlier < later:
            findings.append(
                f"log: log.md heading {later} follows {earlier}; dates run "
                "newest first (§9)"
            )


def pages(bundle: Path, root: Path, findings: list[str]) -> list[Path]:
    """Every non-reserved `.md` file in the bundle, sorted.

    Dot-paths are not part of the bundle (§3.2), and they are judged relative
    to its root: the bundle itself may well sit under a dot-directory, such as
    the workbench under ~/.local/state. Symlinked directories are never
    entered: one inside the bundle is walked at its real path, and one that
    resolves outside it is reported. A directory that cannot be listed is a
    finding, never silently skipped.
    """

    def unlistable(error: OSError) -> None:
        where = Path(error.filename).relative_to(bundle).as_posix() if error.filename else "."
        findings.append(f"read: {where} could not be listed: {error.strerror}")

    found = []
    for current, dirs, files in os.walk(bundle, onerror=unlistable):
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        for name in dirs:
            path = Path(current) / name
            try:
                outside = path.is_symlink() and not path.resolve().is_relative_to(root)
            except (OSError, RuntimeError):
                outside = True
            if outside:
                rel = path.relative_to(bundle).as_posix()
                findings.append(f"symlink: {rel}/ resolves outside the bundle root, so it was not read (§3.2)")
        found += [
            Path(current) / name
            for name in files
            if name.endswith(".md") and not name.startswith(".") and name not in RESERVED
        ]
    return sorted(found)


def main(argv: list[str]) -> int:
    bundle = Path(argv[1] if len(argv) > 1 else ".")
    if not bundle.is_dir():
        sys.exit(f"Error: wiki bundle not found: {bundle}")
    # First, so a missing spec is "could not run" even on a wiki with no index.
    want = spec_version()
    root = bundle.resolve()

    findings: list[str] = []
    for path in pages(bundle, root, findings):
        rel = path.relative_to(bundle).as_posix()
        text = read_inside(root, path, rel, findings)
        if text is not None:
            check_node(text, rel, findings)
    check_root_index(bundle, root, want, findings)
    check_log(bundle, root, findings)

    if not findings:
        print("OK: frontmatter, provenance and log conventions hold")
        return 0
    for finding in findings:
        print(finding)
    print(f"{len(findings)} guard finding(s)")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except SystemExit as exc:
        # sys.exit(str) prints the message and exits 1; this guard's contract
        # reserves 1 for findings and 2 for "could not run", so remap.
        if isinstance(exc.code, str):
            print(exc.code, file=sys.stderr)
            sys.exit(2)
        raise
