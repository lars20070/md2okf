#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["jinja2==3.1.6", "pyyaml==6.0.3"]
# ///
"""Render templates/system-prompt.md into every kit; --check reports drift and writes nothing.

Pi reads its instructions from a file its kit ships, so that whole file is
written. Claude Code and Codex read the `content: |` body of their mixin's
agent-context@2 entry, so only that block is replaced, and every other line of
the descriptor stays hand-written. The output is committed: `make prompts`
writes it, and `make lint` runs `--check`.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates" / "system-prompt.md"
CONTEXT_ENTRY = "- type: com.docker.sandbox/agent-context@2"


def render() -> dict[str, str]:
    """Preset producer -> rendered prompt."""
    # Imported here, not at the top, so tests/test_kits.py can import splice()
    # with the standard library only.
    import jinja2
    import yaml

    _, front, body = TEMPLATE.read_text(encoding="utf-8").split("---\n", 2)
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True)
    template = env.from_string(body)
    # No blank line first, whatever the template's layout, and exactly one
    # final newline, the most a YAML block scalar keeps, so all three kits get
    # the same text.
    presets = yaml.safe_load(front)["presets"]
    # One preset per kit, exactly: a missing preset would drop its kit from
    # both rendering and --check, and a duplicate would silently collapse.
    producers = [p["producer"] for p in presets]
    kits = sorted(path.name.removeprefix("md2okf-") for path in (ROOT / "kits").glob("md2okf-*") if path.is_dir())
    if sorted(producers) != kits:
        sys.exit(f"render-prompts: presets {sorted(producers)} do not match the kits {kits}")
    return {p["producer"]: template.render(**p).strip("\n") + "\n" for p in presets}


def splice(descriptor: str, prompt: str) -> str:
    """Replace the body of the agent-context@2 `content: |` block, and nothing else.

    The body is every line below `content: |` indented deeper than it, blank
    lines included: the rule `_context_body` in tests/test_kits.py reads it by.
    Blank lines are written empty, so no trailing whitespace appears.
    """
    lines = descriptor.splitlines(keepends=True)
    start = next(i for i, line in enumerate(lines) if line.strip() == CONTEXT_ENTRY)
    head = next(i for i in range(start, len(lines)) if lines[i].strip() == "content: |")
    indent = " " * (len(lines[head]) - len(lines[head].lstrip()) + 2)
    end = head + 1
    while end < len(lines) and (not lines[end].strip() or lines[end].startswith(indent)):
        end += 1
    body = "".join(indent + line if line.strip() else "\n" for line in prompt.splitlines(keepends=True))
    return "".join(lines[: head + 1]) + body + "".join(lines[end:])


def targets(prompts: dict[str, str]) -> dict[Path, str]:
    """Each kit file and what it should hold."""
    wanted = {}
    for agent, prompt in prompts.items():
        if agent == "pi":
            wanted[ROOT / "kits/md2okf-pi/files/home/.pi/agent/AGENTS.md"] = prompt
        else:
            path = ROOT / f"kits/md2okf-{agent}/md2okf-{agent}.yaml"
            wanted[path] = splice(path.read_text(encoding="utf-8"), prompt)
    return wanted


def main() -> int:
    """Write every stale target, or with --check only name them and exit 1."""
    if sys.argv[1:] not in ([], ["--check"]):
        print("usage: render-prompts.py [--check]", file=sys.stderr)
        return 2
    check = sys.argv[1:] == ["--check"]
    stale = {
        path: text
        for path, text in targets(render()).items()
        if not path.exists() or path.read_text(encoding="utf-8") != text
    }
    for path, text in stale.items():
        name = path.relative_to(ROOT)
        if check:
            print(f"render-prompts: {name} is stale; run make prompts", file=sys.stderr)
        else:
            path.write_text(text, encoding="utf-8")
            print(f"render-prompts: wrote {name}")
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main())
