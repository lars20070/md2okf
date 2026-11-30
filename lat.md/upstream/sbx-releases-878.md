# sbx-releases 878: mixin agent context is not inlined

[docker/sbx-releases#878](https://github.com/docker/sbx-releases/issues/878): sbx v0.54.0 writes a mixin's `agent-context@2` body to a per-kit file instead of the agent's profile. Open, assigned.

## Status

Open and assigned upstream; no sbx release fixes it yet.

- **State:** open, assigned.
- **Affects:** sbx 0.54.0, the commit md2okf's floor ships (`4bec4a5c`).
- **Fixed in:** no fixing release confirmed (see [[sbx-releases-878#Upstream]]).
- **Filed:** 2026-11-17, moved there from [docker/sandbox-kit-spec#233](https://github.com/docker/sandbox-kit-spec/issues/233).
- **Last checked:** 2026-11-29.

## Impact

The Claude kit's authoring contract does not reach `CLAUDE.md`, so a compile turn starts without it unless Claude chooses to read it.

sbx writes the body to `/home/agent/.claude/kits-agent-context/md2okf-claude.md`. `CLAUDE.md` gets only a `## Kits` entry that says to read the file "only when a kit becomes relevant". `make test-sandbox AGENT=claude` therefore fails its two instruction checks, in [[tests/test-sandbox-guest-common.sh]] and [[tests/test-sandbox-guest-claude.sh]]. That has been reproduced on the reused sandbox, a fresh pilot and a direct `sbx run`. Codex shows the same layout on a fresh pilot: `/home/agent/.codex/AGENTS.md` has only the `## Kits` entry, and the body is in `/home/agent/.codex/kits-agent-context/md2okf-codex.md`, so its two `AGENTS.md` checks in [[tests/test-sandbox-guest-codex.sh]] are expected to fail too. Pi is unaffected, because it ships its instructions as a plain file.

The [[sbx-releases-878#Workaround]] restores the contract for compile turns, but not the profile those checks read, so they are disabled for these two agents (see [[sbx-releases-878#Disabled tests]]). They were not loosened to accept the per-kit file.

## Workaround

Until a fixed sbx ships, the driver passes each mixin agent its kit's own `@2` body on every compile turn, through the agent's own instruction channel.

[[src/md2okf/resources.py#kit_instructions]] reads the body on the host from the bundled descriptor, the same text sbx would have inlined. [[src/md2okf/resources.py#context_body]] extracts it as plain text, without a YAML parser, and the search for `content: |` stays inside the `agent-context@2` entry.

[[src/md2okf/agents.py#_claude_workaround_args]] passes the body to Claude Code as `--append-system-prompt`. [[src/md2okf/agents.py#_codex_workaround_args]] passes it to Codex as `-c developer_instructions=<body>`, encoded by [[src/md2okf/agents.py#_toml_string]] as a TOML basic string. Both are spliced into the agents' compile argv just before the prompt.

[[src/md2okf/cli.py#_resolve_inputs]] builds one argv before any sandbox or workbench work, so a missing or unreadable body exits 2 early, with a dry run too. `--dry-run` prints the injected value through [[src/md2okf/agents.py#abbreviate]] as `<md2okf instructions: N characters>`; every other argument prints in full.

Why this shape:

- **No kit change.** Nothing under `kits/` changed, so adding or removing the workaround never rebuilds a sandbox.
- **No sbx internals.** It does not depend on sbx's internal `kits-agent-context/<kit>.md` path.
- **No reliance on the model.** System-prompt and developer-instruction text arrive without the agent deciding to read a file.

**Unchanged:** interactive `md2okf --agent` sessions, which are for inspection, and the profile itself: sbx still leaves the contract out of it, which is why its live checks are disabled (see [[sbx-releases-878#Disabled tests]]).

**Verified 2026-11-29** on the host, with sbx 0.54.0. A random marker passed through each agent's real compile argv came back from both Claude Code and Codex, so both channels reach the model. A Claude Code smoke compile of `tests/fixtures/smoke.md` converged in two iterations, signed every page `claude/claude-sonnet-5-5`, and its transcripts show the gate passing with no failure. A Codex smoke compile did not run then, because md2okf's Codex credential check refused the pilot (`codex login status`), although the probe's model call succeeded. That separate bug is now fixed (see [[agents#Credential checks]]); the Codex smoke compile is still to be run.

The unit tests are the blocks marked "Workaround for docker/sbx-releases#878" in [[tests/test_agents.py]] and [[tests/test_cli.py]].

## Disabled tests

While this issue is open, the four live checks that read the Claude Code and Codex profiles report `known` instead of `BROKEN`, so `make test-sandbox` can pass. Pi's are unchanged.

The checks themselves are unchanged; only how a failure is reported differs. A `known` line is printed but not counted in `FAILED: N`. Two checks per agent are affected:

| Agent | Check | File |
| --- | --- | --- |
| Claude Code, Codex | "the instructions sign pages as `<agent>/`" (`generated: { by: <agent>/` in the profile) | [[tests/test-sandbox-guest-common.sh]] |
| Claude Code | "CLAUDE.md carries the md2okf instructions" (`# OKF Wiki Maintainer` in `/home/agent/.claude/CLAUDE.md`) | [[tests/test-sandbox-guest-claude.sh]] |
| Codex | "Codex's global AGENTS.md carries the md2okf instructions" (the same heading in `/home/agent/.codex/AGENTS.md`) | [[tests/test-sandbox-guest-codex.sh]] |

How it works:

- **The switch.** Each affected agent's guest file sets `AGENT_PROFILE_ISSUE="docker/sbx-releases#878"`; Pi's does not.
- **The helpers.** In the common file, `profile_broken` prints `known … (switched off: docker/sbx-releases#878 …)` when the variable is set, and calls `broken` otherwise. `known` is a reporter that does not count.
- **The signal.** If a disabled check passes, `profile_ok` prints `ok` and then a `NOTE:` line saying the issue may be fixed and pointing here. That `NOTE` is the evidence [[sbx-releases-878#Rollback]] waits for.
- **The links.** Each disabled check carries a comment naming this section. `lat` does not scan shell files, so the comments are plain text, not `@lat:` references.

## Upstream

The fix is opt-in: kit-spec m.13 and later default a mixin's `@2` body to `delivery: progressive`, and `delivery: inline` puts it in the profile.

Docker's triage, from reading the source: "mixin guidance still follows the per-kit file path", and an explicit `directory`/`filename` on the mixin entry does not change it.

The m.12 text md2okf was written against promised inline delivery. The spec changed during this issue's discussion. As of the last check, no sbx release implements `delivery`: v0.54.0 has no `delivery` handling for `agent-context`, v0.54.1 fixes only macOS secrets, and the v0.55.0 candidates have no notes.

A second route is [docker/sbx-releases#767](https://github.com/docker/sbx-releases/issues/767), an open request for a flag or field that turns off lazy loading of kit instructions. If it ships first, it can replace `delivery: inline` in [[sbx-releases-878#Rollback]]. md2okf does not track #767 otherwise: under the workaround, the contract survives the context compaction that issue is about.

## Rollback

Do all of this in one change, never before, and only if the fresh pilot in step 1 proves the fix.

Step 1 prepares a candidate sbx release while the workaround and the disabled checks are still in place, by whichever route it supports: `delivery: inline` or the #767 switch. If the pilot does not prove the fix, keep everything. Removing the workaround in the same change means no release ships with neither.

1. **Adopt the fix.**
   - On the `delivery: inline` route, move the kit frontend digest in every descriptor, and kit-tck in [[scripts/validate-spec.sh]] and [[.github/workflows/ci.yml]], to the revision that release bundles. The m.12 frontend rejects unknown config fields, so `delivery` cannot come first.
   - On that route, add `delivery: inline` to the `@2` entries in [[kits/md2okf-claude/md2okf-claude.yaml]] and [[kits/md2okf-codex/md2okf-codex.yaml]]. On the #767 route, set its flag or field instead.
   - Check the pinned workloads ([[src/md2okf/agents.py#CLAUDE_WORKLOAD]], [[src/md2okf/agents.py#CODEX_WORKLOAD]]) with `kit-tck inspect --descriptor`: their `agent-context` entries decide the profile. Re-pin if a newer workload is needed.
   - Run a fresh pilot on that release for Claude Code and Codex. Stop here and keep everything unless both profile checks of each agent print `ok` and the `NOTE` line.
   - Raise [[SBX_VERSION]] by "The sbx minimum" checklist in [[CONTRIBUTING.md]].
2. **Revert the workaround.**
   - In [[src/md2okf/agents.py]], delete the "Workaround for docker/sbx-releases#878" block (`_toml_string`, the two `_*_workaround_args` helpers, `abbreviate`) and the two `*_..._workaround_args()` splices.
   - In [[src/md2okf/resources.py]], delete `_CONTEXT_TYPE`, `_indent`, `context_body`, `kit_instructions` and the import they alone use.
   - In [[src/md2okf/cli.py]], delete the early `agent.compile_args("")` call in `_resolve_inputs`, and the `agents.abbreviate(...)` wrapper and the docstring sentence in `_format_sbx_exec_agent`.
   - In the tests, delete both workaround blocks. Restore `test_claude_compile_args`, `test_codex_compile_args` and the Claude dry-run assertion in `test_claude_dry_run_resolves_its_own_sandbox_kit_workbench_and_argv`.
3. **Re-enable the disabled tests.**
   - Delete the `AGENT_PROFILE_ISSUE` line and its comment in [[tests/test-sandbox-guest-claude.sh]] and [[tests/test-sandbox-guest-codex.sh]].
   - In [[tests/test-sandbox-guest-common.sh]], delete `known`, `profile_ok` and `profile_broken` with their comments, and the `AGENT_PROFILE_ISSUE` entry in the header's interface list.
   - Turn the three call sites back into `ok`/`broken` (`profile_ok` → `ok`, `profile_broken` → `broken`), and delete their "Profile check: switched off" comments.
4. **Clean up.**
   - While this page exists, run `lat refs` on its sections, and `git grep -F` for `docker/sbx-releases#878` and for `sbx-releases-878`. Rewrite or remove each reference, including the sentences in [[lat.md/driver/agents.md]] and [[lat.md/driver/cli.md]].
   - Correct what still describes inline delivery as current: [[lat.md/kits#Kits#Shared contract]], [[lat.md/kits#Kits#Assembled sandbox]], both kit READMEs and the descriptor comments.
   - Delete this page and its index line.
   - Then run `shellcheck` on the three guest files, `make test-md2okf`, `make lint` (which runs `lat check`), `make validate`, and `make test-sandbox` for Claude Code and Codex. All their profile checks must print `ok`.
