# Plan: option A — render one system prompt into the three kits

## Context

`templates/system-prompt.md` (Jinja2 body + `presets` frontmatter) is meant to be
the single source of the agent instructions, but the kits still carry three
hand-written copies: Pi's `kits/md2okf-pi/files/home/.pi/agent/AGENTS.md` and
the `agent-context@2` `content: |` blocks in `kits/md2okf-claude/md2okf-claude.yaml`
and `kits/md2okf-codex/md2okf-codex.yaml`. `agent-context@2` is inline-only and a
kit's build context is its own directory, so the kits cannot read the template
themselves (see `design-claude.md`). Option A: a small script renders the
template once per preset and writes the result into those three places, the
output is committed, and `make lint` fails when it is stale.

Decisions taken with the user:

- **Accept the template's trims.** The first render removes the
  generic-notes/precedence paragraph (Claude Code, Codex) and Pi's GitHub MCP /
  `tool_search` paragraph and `context7-docs` entry. No `{% if %}` flags.
- **Drift check in `make lint`**, plus one offline, stdlib-only pytest that
  the script's splice and the tests' `_context_body` reader agree. No
  jinja2/pyyaml in the root project's test group.
- `systems-prompts/` is temporary: not touched, not referenced anywhere.
- Skills stay hand-kept per kit (out of scope).

## The new setup

```mermaid
flowchart LR
  subgraph SRC["source of truth"]
    TPL["templates/system-prompt.md<br/>Jinja2 body + presets<br/>claude, codex, pi"]
  end

  subgraph TOOL["generator"]
    R["scripts/render-prompts.py<br/>render, splice"]
  end

  subgraph KITS["committed kit output"]
    CY["md2okf-claude.yaml<br/>agent-context@2 content block"]
    XY["md2okf-codex.yaml<br/>agent-context@2 content block"]
    PA["md2okf-pi/files/home/.pi/agent/AGENTS.md<br/>whole file"]
  end

  subgraph CHECKS["checks"]
    LINT["make lint<br/>render-prompts.py --check"]
    TEST["tests/test_kits.py<br/>contract tests + splice/reader test"]
    VAL["make validate<br/>buildx + kit-tck"]
  end

  subgraph SBX["sandboxes"]
    CP["~/.claude/CLAUDE.md<br/>written by sbx"]
    XP["~/.codex/AGENTS.md<br/>written by sbx"]
    PP["~/.pi/agent/AGENTS.md<br/>built into the image"]
  end

  TPL --> R
  R -->|"make prompts"| CY
  R -->|"make prompts"| XY
  R -->|"make prompts"| PA
  LINT -.->|"stale? fail"| KITS
  TEST -.->|"reads"| KITS
  VAL -.->|"builds"| KITS
  CY -->|"sbx run --kit"| CP
  XY -->|"sbx run --kit"| XP
  PA -->|"sbx run --kit"| PP

  classDef src fill:antiquewhite,stroke:darkgoldenrod,color:#4A2E05
  classDef gen fill:#E3F2F1,stroke:#0E7C86,color:#0B3D40
  classDef out fill:aliceblue,stroke:steelblue,color:#10314F
  classDef chk fill:whitesmoke,stroke:lightslategray,color:#3A4250
  classDef box fill:mistyrose,stroke:firebrick,color:#5A1710
  class TPL src
  class R gen
  class CY,XY,PA out
  class LINT,TEST,VAL chk
  class CP,XP,PP box
```

The template is the only file a person edits (amber). `make prompts` writes
only the three blue outputs: two descriptor blocks and one whole file. Every
other descriptor line stays hand-written. The grey checks read the committed
output and never generate it. The sandboxes (red) are built from the kits as
they are today, so the driver, fingerprint and wheel are unchanged.

## 1. The renderer: `scripts/render-prompts.py` (new)

The script from `design-claude.md` ("The script"), with one change: import
`jinja2` and `yaml` inside `render()`, not at module top, so tests can import
`splice` with the standard library only (comment says why).

- PEP 723 header, `uv run --script`, pins `jinja2==3.1.6`, `pyyaml==6.0.3`.
- `render()` → `{producer: prompt}` with `StrictUndefined`,
  `keep_trailing_newline=True`.
- `splice(descriptor, prompt)` replaces only the lines under `content: |` of
  the `- type: com.docker.sandbox/agent-context@2` entry, by the same rule as
  `_context_body` in `tests/test_kits.py`. Blank lines stay empty.
- `targets()` hard-codes: `pi` → whole `AGENTS.md`; others → splice into
  `kits/md2okf-<agent>/md2okf-<agent>.yaml`.
- `main()`: no args = write stale files; `--check` = name them on stderr, exit
  1; anything else exit 2.
- Executable bit set (`chmod +x`), like the other `scripts/`.

## 2. Generated output (run the script once)

- `kits/md2okf-pi/files/home/.pi/agent/AGENTS.md`: whole file replaced, no
  marker line (every line is prompt text).
- The two descriptors: body replaced. In both, rewrite the comment above the
  `- type: com.docker.sandbox/agent-context@2` entry: drop "Ported from
  kits/md2okf-pi's AGENTS.md; tests/test_kits.py holds the two to the same
  contract" and say "Generated from templates/system-prompt.md by
  scripts/render-prompts.py; edit the template and run `make prompts`." The
  marker must stay **above** `content: |` (a comment below it would become
  prompt text). The block is the last thing in both files, so nothing follows it.
- Template frontmatter comment: "Rendered into the three kits by
  scripts/render-prompts.py (`make prompts`); `make lint` fails when a kit is
  stale."

## 3. Makefile

- `lint`: after `./scripts/sync-versions.sh --check`, add
  `uv run --script scripts/render-prompts.py --check`.
- `lint`: add `$(RUFF) check scripts/render-prompts.py`. The root
  `[tool.ruff]` excludes `scripts/`, so the per-project ruff line never reaches
  it; an explicit path is still linted (confirm in verification).
- New target `prompts` (in `.PHONY`): `uv run --script scripts/render-prompts.py`.
- Update the `lint` comment block to mention the prompt check.

## 4. Tests: `tests/test_kits.py`

- Module docstring: instructions are now rendered from
  `templates/system-prompt.md` and committed (`make lint` checks they are
  current); skills and procedure files stay hand-kept per agent. These checks
  still hold every kit to the contract, including a kit being authored.
- `_SHARED_INVARIANTS` comment: "Each is a phrase the template states", not
  "the Pi kit".
- New helper `_render_prompts()` loads `scripts/render-prompts.py` with
  `importlib.util.spec_from_file_location` (hyphenated name).
- New test `test_the_prompt_writer_and_reader_agree`, parametrised over
  `sorted(_RUNTIME_PROFILES)`:
  - `splice(descriptor, _context_body(agent) + "\n") == descriptor` (writing
    the current body back is a no-op);
  - for a sample prompt with blank lines and an indented code line,
    `_context_body` of the spliced descriptor returns the sample (minus its
    final newline), and every line above `content: |` is unchanged.
- No existing test changes behaviour; `test_no_descriptor_references_an_arg`
  stays (the template contains no `${{`).

## 5. Knowledge base: `lat.md/`

- `lat.md/kits.md`:
  - New section **Instructions source** (before "Shared contract"), with a
    leading paragraph of at most 250 characters. It covers:
    - one template with per-agent presets, rendered by
      `[[scripts/render-prompts.py#render]]` into Pi's `AGENTS.md` and the two
      `agent-context@2` bodies;
    - why the output is rendered and committed: `@2` takes only inline bodies,
      and a kit sees only its own directory. Committing also keeps every kit
      complete for `sbx run --kit`, `make validate` and the wheel, and a
      re-render changes the fingerprint;
    - `[[scripts/render-prompts.py#splice]]` uses the reader's rule, and
      `[[tests/test_kits.py#test_the_prompt_writer_and_reader_agree]]` checks
      that the two agree;
    - the marker comment sits above `content: |`;
    - `make lint` fails on a stale kit;
    - the skills are still hand-kept.
  - "Shared contract": replace "Three hand-written copies of the OKF authoring
    contract must not drift apart" with wording that fits now. The
    instructions come from one template and the skills are hand-kept per kit,
    so the tests still hold every kit, registered or not, to the same rules.
  - "Authoring rules": "The rules live in [[templates/system-prompt.md]],
    rendered into each kit's instructions (see Instructions source)…", keeping
    the `curate-okf` link.
- `lat.md/development.md` "Workflow": `make lint` also checks that the
  rendered prompts are current.
- `lat.md/lat.md` "Repository map": add a `templates/` bullet linking
  `[[lat.md/kits#Instructions source]]`.

## 6. Other docs

- `AGENTS.md`:
  - The Scope note says Pi's file is "authored from" its kit path. Change it
    to "generated from `templates/system-prompt.md`".
  - Repository map: Pi's config paragraph and the mixins' "instructions inline
    in the descriptor" sentence should say the instructions are rendered from
    the template and say where it lives.
  - Commands block: add `make prompts`.
- `CONTRIBUTING.md` "How the agent knows what to do": the instructions come
  from one template. To change them, edit `templates/system-prompt.md` and run
  `make prompts`.
- `kits/md2okf-claude/README.md` and `kits/md2okf-codex/README.md`, "Where
  the instructions live": the body is generated from the template, so don't
  edit it in place. `kits/md2okf-pi/README.md` line 11–12: the same about
  `AGENTS.md`.
- `CHANGELOG.md` `[Unreleased]` → Changed: one entry saying all three agents
  now get the same instructions, rendered from one template. Name the
  removals the user will notice: the generic-notes/precedence paragraph for
  Claude Code and Codex, and the GitHub MCP and `context7-docs` notes for Pi.

## Verification

1. `uv run --script scripts/render-prompts.py --check`: exits 1 before the
   render and names all three files. Then a plain run writes them, `--check`
   exits 0, and a second plain run writes nothing.
2. `git diff kits/`: the descriptors change only below `content: |`, plus the
   marker comment. A PyYAML load shows the same document apart from `content`.
3. Drift is caught: in a scratch copy of the repository, edit the template
   and confirm that `--check` exits 1.
4. `make test-md2okf`: all of `tests/test_kits.py` passes, including the new
   test.
5. `make lint`: ruff names `scripts/render-prompts.py`, and the prompt check,
   `lat check`, markdownlint and cspell all pass.
6. `make validate KIT_PLATFORMS=linux/arm64`. This is required because
   `kits/` changes.
7. Host-only, for the user: `make test-sandbox` (or a pilot with its own
   `MD2OKF_SANDBOX_NAME` and a temporary `XDG_STATE_HOME`). It confirms that
   each profile still starts with `# OKF Wiki Maintainer` and that Claude's
   still holds "Claude Code is installed at".
8. Stage the changes, without `systems-prompts/` or the `design*`/`a-vs-c`
   files, and hand over a draft commit message. Do not commit.
