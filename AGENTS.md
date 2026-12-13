# Agent Instructions

> **Scope:** these are instructions for **development agents** working *on* this
> repository (e.g. Claude Code) — how to build, lint, and validate it. They are
> not Pi's task instructions. Pi runs inside the sandbox with `okf/` as its
> workspace and cannot read this repository-level file; if you are Pi, your
> role and rules live in your own agent config (`~/.pi/agent/AGENTS.md`, shipped
> as `kits/md2okf-pi/files/home/.pi/agent/AGENTS.md` and generated from
> `templates/system-prompt.md`) — nothing here changes that.
> Host MCP (Context7 / GitHub in `.mcp.json`) is for Cursor/Claude on the host
> only. Sandbox Pi gets Context7 through the native `@upstash/context7-pi`
> package installed by the kit, not via MCP.

## Git

The repository's default branch is `master`. Use `master` for base branches,
comparisons, and repository links in docs and agent instructions; do not assume
a `main` branch. Links to other repositories must use their own branch names.

Never run `git commit` or `git push` (including pushing tags) in this repo.
Stage changes, draft the commit message, and hand it to the user — they run
the commit and push themselves.

## Python environments

A virtual environment is not portable across platforms: it pins an absolute
interpreter path, a platform-specific `home` in `pyvenv.cfg`, and wheels
compiled for one OS and architecture. The host is macOS while development
sandboxes are Linux, and a direct-mode sandbox bind-mounts the same tree, so one
`.venv/` cannot serve both — whichever side synced last wins and the other
breaks. `uv.lock` is the portable artifact: share the lock, never the venv.

On Linux, set `UV_PROJECT_ENVIRONMENT` before any `uv` command, so the default
`.venv/` stays macOS-only. In a Docker Sandbox that means the persistent
environment file:

```bash
echo 'export UV_PROJECT_ENVIRONMENT=.venv-linux' >> /etc/sandbox-persistent.sh
```

Keep the value **relative**. The repo holds seven independent uv projects, and a
relative path gives each its own `.venv-linux/`, where an absolute one would
collapse all seven into a single shared environment and break the zero-overlap
rule. `make` exports this itself on Linux, so those targets are correct either
way — bare `uv run` and `uv sync` are not. A venv left behind by the other
platform needs no cleanup: uv detects the dangling interpreter and rebuilds it.

## Repository map

md2okf compiles Markdown into an OKF wiki with a coding agent -- Pi by
default, or Claude Code or Codex, picked by `MD2OKF_AGENT`: one agent run
per source document, folded into the wiki. The `md2okf` command is the host
driver, at the repository root (`pyproject.toml`, `src/md2okf/`); it takes any
files or folders and writes to any `-o` directory, staging both through a fixed
workbench per agent under `$XDG_STATE_HOME/md2okf/<agent>`, so one sandbox per
agent serves every run with that agent. In
this repository the defaults are `md/` in and `okf/` out: `md/` is tracked;
`okf/` is gitignored in full — the wiki is generated output.

`SPEC.md` at the repo root is the OKF revision the wiki is built against — the
agent reads it at the start of every run, and it outranks any instruction file,
including the runtime agent configs. `extras/pdf2md/` is the optional upstream step
that turns a PDF into Markdown with `marker`; it is manual and not wired into
the `make` pipeline.

`docs/` holds the user reference pages split out of the README
(`architecture.md`, `configuration.md`, `usage.md`). The README is
also the PyPI long description, so its links into `docs/` are absolute GitHub
URLs; links between the docs pages stay relative.

`lat.md/` is the design knowledge graph for working on this repository: why
each part is built the way it is, cross-linked into the code and the tests
that pin each guarantee, with `# @lat:` back-references from `src/md2okf/`.
It records decisions and invariants; option lists, credential setup and
release steps stay in `docs/` and CONTRIBUTING.md, and the graph links to
them. `make lint` validates it with `lat check` (via `npx`). The Claude Code
and Codex hooks and the `lat` MCP server call a bare `lat`, so they need
`npm install -g lat.md@0.13.14`. Keep it a current-state snapshot, updated in
the same change as the behaviour it describes.

`extras/web2md/` is one upstream step: a deterministic scraper that fetches a
website into a single file under `md/`, driven by `make scrape`. Which site and
which output filename live in two constants at the top of `extras/web2md/src/web2md.py`
(`SOURCE_URL`, `OUTPUT_FILE`). Module in `extras/web2md/src/`, pytest suite in
`extras/web2md/tests/`, gitignored HTML cache in `extras/web2md/cache/`. There is no
`[build-system]`: the module is run by path and pytest imports it via
`pythonpath` in `extras/web2md/pyproject.toml`. Run `make test-web2md` after touching
either directory; the suite is offline and needs no network.

`scripts/inspectmd/` is a third independent uv project: an installable CLI that prints a
Markdown heading map (line ranges, word counts, kebab-case slugs). The sandbox
exposes the same `inspectmd` command via a shim its kit writes at create. Own
`pyproject.toml`, `uv.lock`, ruff and pytest — nothing shared with `extras/web2md/` or
`extras/pdf2md/`.

`scripts/inspectokf/` is a fourth independent uv project: an installable CLI that prints
a wiki directory tree by wrapping `tree` (default path `okf/`, unlimited depth
unless `-L`/`--level` caps it). The sandbox exposes `inspectokf` the same way.
Own `pyproject.toml`, `uv.lock`, ruff and pytest. Both inspect CLIs spell the
depth cap `-L`/`--level`.

`scripts/sizeokf/` is a fifth independent uv project: an installable CLI that reports
Markdown content **word counts** per file and per folder (recursive), **excluding
YAML frontmatter**. Same `-L`/`--level` depth cap as the inspect CLIs. It carries
its own `strip_frontmatter` rather than importing `inspectmd`'s, under the
zero-overlap rule; the two are pinned by tests on both sides. The sandbox
exposes `sizeokf` through the same kind of shim. Own `pyproject.toml`,
`uv.lock`, ruff and pytest.

`scripts/merkleokf/` is a sixth independent uv project: an installable CLI that prints a
Merkle hash tree — a hash per `*.md` file and per directory — so a change to any
page moves its parents' hashes and nothing else. Same `-L`/`--level` cap as the
other CLIs; also accepts a single file. It hashes **raw bytes**, deliberately the
opposite of `scripts/sizeokf/`, which strips frontmatter: `merkleokf` answers "did this
change", `sizeokf` answers "how much prose is here", and they share no code.
Digests display as 12 hex characters; full digests are computed internally. The
sandbox exposes `merkleokf` through the same kind of shim. Own
`pyproject.toml`, `uv.lock`, ruff and pytest.

Host install for these four CLIs is `make install-clis`; run `make test-clis`
after touching any of them.

The agent framework is selected by `MD2OKF_AGENT` (`src/md2okf/agents.py`);
`pi` (the default), `claude` and `codex` are registered. Where each agent
reads its instructions differs, and was measured, not assumed: Pi from
`~/.pi/agent/AGENTS.md`, which its kit ships; Claude Code from
`~/.claude/CLAUDE.md` and Codex from `~/.codex/AGENTS.md` (it ignores files
outside a git project), both written by sbx from the kit's `agent-context@2`
body. Each kit's `README.md` says why. Each agent has its own kit
(`kits/md2okf-<agent>/`), sandbox (`md2okf-<agent>`) and workbench
(`$XDG_STATE_HOME/md2okf/<agent>/`); everything agent-specific — command lines,
first-turn prompt, credential check, event-stream parser
(`src/md2okf/protocols/<agent>.py`) — lives on its `Agent`, never in the
generic modules. An agent is registered only once its kit ships.

Every kit is a Sandbox Kit schema v3 source kit: a descriptor
`kits/md2okf-<agent>/md2okf-<agent>.yaml` (capabilities: network policy per phase,
credentials, install hooks, skills, instructions) and a recipe
`md2okf-<agent>.dockerfile` beside it, which builds the kit's content from
`files/`. The directory and the stem are never the bare agent name, which
would collide with the workload of that name. Pi's kit is a **workload**, the
whole sandbox, built on Docker's Pi image pinned by digest. Claude Code's and
Codex's are **mixins** composed onto Docker's published `claude` and `codex`
workloads, which `agents.py` pins by index digest (`workload_ref`).

Pi's config (`AGENTS.md`, `settings.json`, `models.json`, `mcp.json`,
`skills/`) lives in `kits/md2okf-pi/files/home/.pi/agent/`. The two mixins carry
their skills in `files/skills/`, installed under `/usr/share` and exposed in
the agent's skills directory through `agent-skill@1`, and their instructions
inline in the descriptor. All three agents' instructions are rendered from one
template, `templates/system-prompt.md`, by `scripts/render-prompts.py`: into
Pi's `AGENTS.md` and into each mixin's `agent-context@2` body. Edit the
template and run `make prompts`, never the rendered copies; `make lint` fails
while a kit is stale. The agent has `bash`, so it lints its own output and
dates its log entries, and every credential stays outside the VM
(proxy-managed by sbx). Kit content is built in, so edits only land in a fresh
sandbox — which `md2okf` builds when the kit's hash stops matching the running
sandbox's, or at once on `--fresh`. Every agent uses the repository-wide sbx
minimum in `SBX_VERSION`; local runs accept newer versions.

Within the config, the split is: `AGENTS.md` holds what every task must respect
(OKF conventions, the writable directories, `SPEC.md` outranking both), while
each task's procedure lives in its own skill directory under `skills/`. Task
skill today: `compile-okf`. Tool skills: `inspect-md`, `inspect-okf`, `size-okf`,
`merkle-okf`, `curate-okf` — **a tool gets a skill, not an `AGENTS.md`
section.** Helper skill:
`context7-docs`, installed by the kit via `@upstash/context7-pi`. A new task gets
a new skill, not more rules in `AGENTS.md`.

`tests/` holds the driver's pytest suite (offline: `conftest.py` fakes the one
`sbx` seam; `test_kits.py` holds every `kits/md2okf-*/` to the shared authoring
contract, its own provenance and the shared shim hook) and one shell suite
that pytest cannot replace — the paired live-sandbox check (`test-sandbox.sh`,
which asks the driver for a sandbox, runs `test-sandbox-guest-<agent>.sh` inside
the VM, then checks from the host what only the host can see).

Every agent process the driver starts — each compile turn and `md2okf --agent`
— is a plain `sbx exec` of the agent itself. `sbx exec` bypasses the kit
entrypoint, so nothing per-process may live there. The agent's traces need no
setup either: the driver mounts the workbench's `sessions/` at the agent's
native trace directory (`Agent.trace_target`) as an additional workspace. The
agent's flags stay in `agents.py`.

## Commands

```bash
make lint                # markdownlint, jq, yamllint, shellcheck, cspell, ruff,
                         # lat check; also VERSION ↔ CHANGELOG.md and VERSION ↔
                         # every subproject (scripts/sync-versions.sh --check);
                         # also every kit's instructions ↔ the template
make prompts             # render templates/system-prompt.md into the three kits
make validate            # build every sandbox kit and check it with kit-tck
                         # (scripts/validate-spec.sh; needs Docker + kit-tck)
make test-web2md         # pytest, the web2md scraper suite (offline)
make test-clis           # pytest, the four host CLI suites (offline)
make test-md2okf         # pytest, the md2okf driver suite (offline, fake sbx)
make test                # all of the above plus test-sandbox
make install             # uv tool install md2okf onto PATH
make install-clis        # uv tool install the four host CLIs onto PATH
make dist                # build wheel + sdist and smoke-test the artifact
make test-sandbox        # check each agent's sandbox delivers what its kit promises
                         # (AGENT=pi for one; tests/test-sandbox.sh needs the agent)
make scrape              # fetch the website into md/ as one file (web2md)
make check-okf           # check the generated okf/ wiki (okfctl + frontmatter guard)
```

Compiling is the tool, not a make target:

```bash
uv run md2okf md/                            # compile from a clone, no install
uv run md2okf -o wikis/other docs/other/     # any input folder, any output folder
uv run md2okf --dry-run md/                  # resolve and print; no sandbox, nothing paid
uv run md2okf -n 20 md/                      # raise the per-document iteration cap
uv run md2okf -o "$(mktemp -d)" tests/fixtures/smoke.md  # cheap live smoke run
MD2OKF_AGENT=pi uv run md2okf md/            # pick the agent framework (pi is the default)
uv run python -m md2okf.sandbox              # ensure the sandbox exists, compile nothing
uv run md2okf --shell                        # ensure the sandbox, then shell into it
uv run md2okf --agent                        # ensure the sandbox, then open the agent
sbx exec -it md2okf-pi -- bash               # the same, minus the ensure step
sbx rm --force md2okf-pi                     # discard it; the next run rebuilds
./scripts/sync-versions.sh                   # write VERSION into every subproject
./scripts/release-notes.sh X.Y.Z             # print CHANGELOG.md notes for a release
./scripts/check-release-tag.sh vX.Y.Z        # assert a tag matches VERSION
```

`VERSION` is the one version for the whole repository. The root project reads it
directly (`[tool.hatch.version]`), and every other project — the four host CLIs,
`web2md`, `pdf2md` — carries a literal that `./scripts/sync-versions.sh` writes
and refreshes each `uv.lock` for. A literal rather than a dynamic read of
`../../VERSION`, because the CLIs are also built from a staged copy that holds
only `pyproject.toml` and `src/` (`stage_clis`), where a path above the project
root does not exist. Bump `VERSION`, then run the script; `make lint` fails on
any project left behind.

`SBX_VERSION` is separate: one plain `X.Y.Z`, the sbx floor the driver and
`make validate` enforce and the exact release CI installs. Raising it touches
more than that file; follow the checklist in
[CONTRIBUTING.md](CONTRIBUTING.md#the-sbx-minimum).

`--shell` and `--agent` are for inspecting the sandbox, not for authoring. They
do not restage a compile run: the helper CLIs and the bundled `work/SPEC.md` are
restaged, and prior workbench content otherwise remains in place.
The next compile replaces `work/okf`; the agent's transcripts persist under `sessions/`.
The command holds the workbench lock until the session exits, so a concurrent
compile or `--fresh` invocation is refused. Only `--fresh` combines with them —
every other compile option is refused rather than ignored, unless its value
happens to equal the default. Both need a terminal on stdin, and refuse before
touching the sandbox without one.

The agent's credential check (`Agent.check_credentials`) runs after every
create *and* every reuse. A compile, `--agent` and `python -m md2okf.sandbox`
refuse with exit 2 and the agent's remedy when it fails; `--shell` prints the
remedy as a warning and opens anyway, because a diagnostic shell is most useful
exactly then.

`make check-okf` is host-only and needs a generated `okf/` plus `okfctl` 0.14.0,
the kits' pin, on PATH (`brew install cwest/tap/okfctl`); it sits outside `make lint` and outside
CI because `okf/` is gitignored output, and the driver does not call it.
`make test-sandbox` is host-only for the other reason — it needs an sbx runtime
— and asks the driver for a sandbox, reusing the existing one when it is still
ours and still matches. `md2okf` takes `OPENROUTER_API_KEY` from `sbx secret`,
not from your shell (see the README for the setup). Anything that
touches a sandbox — `md2okf`, `make test-sandbox`, `sbx exec` — needs an active
`sbx login` session. `make validate` (offline), `make dist` and the pytest
suites are static and do not.

Pushing a `vX.Y.Z` tag triggers `.github/workflows/release.yml`: it verifies the
tag against `VERSION`, builds the wheel and sdist once, publishes them to PyPI
by trusted publishing, and then creates a GitHub Release whose notes are the
matching `CHANGELOG.md` section and whose assets are those same artifacts. See
[CONTRIBUTING.md](CONTRIBUTING.md#releasing).

## Always validate the sandbox kits before finishing

Whenever you change anything under `kits/` or `scripts/*.sh`, you MUST validate the
Sandbox Kits before considering the task complete:

```bash
./scripts/validate-spec.sh   # or: make validate
```

This builds every `kits/md2okf-*/md2okf-*.yaml` with `docker buildx` and checks the
built artifact with `kit-tck` (3.0.0-m.13, the spec sbx 0.56.0 bundles).
`sbx kit validate` cannot read a schema v3 source kit, so the build is the
check: the kit frontend validates the descriptor first, then kit-tck judges
annotations, layers, image config and overlay ownership. It needs Docker with
Buildx and `kit-tck`, but no `sbx` daemon and no login, so it works inside a
sandbox, on the host and in CI, where the `validate-kit` job
(`.github/workflows/ci.yml`) runs it for both architectures. A cold build pulls
the frontend and base images. `KIT_PLATFORMS=linux/arm64` (or `linux/amd64`)
builds only your own platform when QEMU is absent. Do not finish a task until
it passes.

`make validate` checks each kit alone; it cannot see how a mixin composes onto
its workload. If you changed what a sandbox installs or carries, also run
`make test-sandbox AGENT=<agent>`. It gets the sandbox from the driver, which
rebuilds an owned sandbox whose kit fingerprint changed and reuses one that
still matches, so no `sbx rm` is needed first. A reused sandbox never re-runs
`sbx run --kit`: to prove fresh composition without touching the working
sandbox, run it as a pilot with its own `MD2OKF_SANDBOX_NAME` and a temporary
`XDG_STATE_HOME` (CONTRIBUTING.md, "Piloting a kit change").

## Skills

- `context7-docs` — fetch current library/framework docs before writing code
  against one.
- `debug-third-party` — check for a known upstream bug before working around
  an error that looks like it's from a dependency.
- `lat-md` — syntax and structure rules for writing `lat.md/` pages; written
  by `lat init`, so never edit it to record project guidance.
- `lat-md-upstream` — add, review and retire the `lat.md/upstream/` pages for
  open upstream issues md2okf works around or switches tests off for.

<!-- markdownlint-disable MD022 MD025 -->

%% lat:begin %%
# Before starting work

Use Lat's knowledge graph to ground each task before changing code.

- Run `lat search` to find sections relevant to your task. Read them to understand the design intent before writing code.

# Post-task checklist (REQUIRED — do not skip)

After EVERY task, before responding to the user:

- [ ] Update `lat.md/` if you added or changed meaningful implemented functionality, architecture, tests, or behavior. Keep it a focused snapshot of the current implemented state, not a journal/changelog. Plans may be drafted in `lat.md/` alongside implementation, with the intent that by commit time they describe what was implemented. Otherwise, keep proposals, hypothetical designs, and future work outside `lat.md/` unless the user explicitly requests them there.
- [ ] Run `lat check` — all validations must pass
- [ ] Do not skip these steps. Do not consider your task done until both are complete.

---

# What is lat.md?

Lat.md is the project's structured knowledge graph for architecture, design decisions, behavior, and tests.

The graph lives in `lat.md/` as cross-linked Markdown describing **what** the project does and **why**. Use it to ground work in actual architecture, and keep it a focused snapshot of the current implemented state rather than a journal or changelog.

Project-specific lat documentation belongs in `lat.md/`. Do not modify this generated instruction file or a generated `lat-md` `SKILL.md` to record project guidance: both are owned by lat tooling and may be replaced by a later `lat init`.

# Commands

Use these commands to navigate and validate the project knowledge graph.

```bash
lat locate "Section Name"      # find a section by name (exact, fuzzy)
lat refs "file#Section"        # find what references a section
lat search "natural language"  # semantic search across all sections
lat external show <handle>      # inspect a pinned external source before cloning it
lat check                      # run full graph and documentation validation
```

Run `lat --help` when in doubt about available commands or options.

If `lat search` fails because no API key is configured, explain to the user that semantic search requires a key provided via `LAT_LLM_KEY` (direct value), `LAT_LLM_KEY_FILE` (path to key file), or `LAT_LLM_KEY_HELPER` (command that prints the key). Supported key prefixes: `sk-...` (OpenAI) or `vck_...` (Vercel). If the user doesn't want to set it up, use `lat locate` for direct lookups instead.

# Syntax primer

Lat uses stable section ids, wiki links, source links, and code references to connect documentation with implementation.

- **Section ids**: `lat.md/path/to/file#Heading#SubHeading` — full form uses project-root-relative path (e.g. `lat.md/tests/search#RAG Replay Tests`). Short form uses bare file name when unique (e.g. `search#RAG Replay Tests`, `cli#search#Indexing`).
- **Wiki links**: `[[target]]` or `[[target|alias]]` — cross-references between sections. Can also reference repository paths or source code: `[[schema.sql]]`, `[[src/components]]`, `[[src/foo.ts#myFunction]]`.
- **Link specificity**: When documenting implemented behavior, prefer the narrowest relevant source-symbol link over a whole-file link. Use whole-file or directory links when discussing the module or resource as a whole, or when no supported symbol represents the target. If prose names a symbol, link that symbol directly.
- **Repository path links**: Wiki links without a `#` fragment may target any existing file or directory inside the project. Unsupported formats validate but cannot be opened by Lat; fragments require a `lat.md/` section or supported source file.
- **Source code links**: Wiki links in `lat.md/` files can reference functions, classes, constants, and methods in supported source files. Use the full path: `[[src/config.ts#getConfigDir]]`, `[[src/server.ts#App#listen]]` (class method), `[[lib/utils.py#parse_args]]`, `[[src/lib.rs#Greeter#greet]]` (Rust impl method), `[[src/app.go#Greeter#Greet]]` (Go method), `[[src/app.h#Greeter]]` (C struct). When prose names an implementation symbol or a behavior governed by one, link the symbol instead of using a bare code span or copying its literal value. Prefer `[[src/config.ts#DEFAULT_TIMEOUT]]` (or an aliased form) over a bare identifier or copied value. `lat check` validates these exist.
- **Code refs**: `// @lat: [[section-id]]` (JS/TS/Rust/Go/C/PHP) or `# @lat: [[section-id]]` (Python/PHP) — ties source code to concepts

# Diagrams

Default to prose. Reserve Mermaid diagrams for concepts involving more than seven interacting subjects (such as components, states, or stages) with complex sequencing, branching, or dependencies that prose alone makes hard to follow.

The subject count alone does not justify a diagram; omit diagrams for simple sequences or relationships that a short paragraph or list explains clearly. A diagram should give users and later agents an overview of the interactions.

Keep each diagram focused on one process, use readable labels, and explain the important decisions in surrounding prose with precise source-symbol links. Prefer a small overview or several focused diagrams over one dense diagram. Use fenced `mermaid` blocks and run `lat check` to validate syntax and readability.

# Test specs

Key tests can be described as sections in `lat.md/` files (e.g. `tests.md`). Add frontmatter to require that every leaf section is referenced by a `// @lat:` or `# @lat:` comment in test code:

```markdown
---
lat:
  require-code-mention: true
---
# Tests

Authentication and authorization test specifications.

## User login

Verify credential validation and error handling for the login endpoint.

### Rejects expired tokens
Tokens past their expiry timestamp are rejected with 401, even if otherwise valid.

### Handles missing password
Login request without a password field returns 400 with a descriptive error.
```

Every section MUST have a description — at least one sentence explaining what the test verifies and why. Empty sections with just a heading are not acceptable. (This is a specific case of the general leading paragraph rule below.)

Each test in code should reference its spec with exactly one comment placed next to the relevant test — not at the top of the file:

```python
# @lat: [[tests#User login#Rejects expired tokens]]
def test_rejects_expired_tokens():
    ...

# @lat: [[tests#User login#Handles missing password]]
def test_handles_missing_password():
    ...
```

Do not duplicate refs. One `@lat:` comment per spec section, placed at the test that covers it. `lat check` will flag any spec section not covered by a code reference, and any code reference pointing to a nonexistent section.

# Section structure

Concise opening paragraphs give every section a stable overview for validation and discovery.

Every section in `lat.md/` **must** have a leading paragraph — at least one sentence immediately after the heading, before any child headings or other block content. The first paragraph must be ≤250 characters (excluding `[[wiki link]]` content). This paragraph serves as the section's overview and is used in search results, command output, and RAG context — keeping it concise guarantees the section's essence is always captured.

```markdown
# Good Section

Brief overview of what this section documents and why it matters.

More detail can go in subsequent paragraphs, code blocks, or lists.

## Child heading

Details about this child topic.
```

```markdown
# Bad Section

## Child heading

Details about this child topic.
```

The second example is invalid because `Bad Section` has no leading paragraph. `lat check` validates this rule and reports errors for missing or overly long leading paragraphs.
%% lat:end %%

<!-- markdownlint-enable MD022 MD025 -->
