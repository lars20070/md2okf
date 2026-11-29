# sbx-releases 878: mixin agent context is not inlined

[docker/sbx-releases#878](https://github.com/docker/sbx-releases/issues/878): sbx v0.54.0 writes a mixin's `agent-context@2` body to a per-kit file instead of the agent's profile. Open, assigned.

Filed 2026-11-17 against the commit md2okf's floor ships (`4bec4a5c`), moved there from [docker/sandbox-kit-spec#233](https://github.com/docker/sandbox-kit-spec/issues/233). Docker's triage, from reading the source: "mixin guidance still follows the per-kit file path", and an explicit `directory`/`filename` on the mixin entry does not change it.

## Effect on md2okf

The Claude kit's authoring contract does not reach `CLAUDE.md`, so a compile turn starts without it unless Claude chooses to read it.

sbx writes the body to `/home/agent/.claude/kits-agent-context/md2okf-claude.md`. `CLAUDE.md` gets only a `## Kits` entry that says to read the file "only when a kit becomes relevant". `make test-sandbox AGENT=claude` therefore fails its two instruction checks, in [[tests/test-sandbox-guest-common.sh]] and [[tests/test-sandbox-guest-claude.sh]]. That has been reproduced on the reused sandbox, a fresh pilot and a direct `sbx run`. Codex uses the same body-only `@2` entry and is unverified live. Pi is unaffected, because it ships its instructions as a plain file.

Until the fix, keep the two checks failing rather than loosening them to accept the per-kit file.

## Upstream direction

The fix is opt-in: kit-spec m.13 and later default a mixin's `@2` body to `delivery: progressive`, and `delivery: inline` puts it in the profile.

The m.12 text md2okf was written against promised inline delivery. The spec changed during this issue's discussion. As of the last review, no sbx release implements `delivery`: v0.54.0 has no `delivery` handling for `agent-context`, v0.54.1 fixes only macOS secrets, and the v0.55.0 candidates have no notes.

## When it is fixed

Adopt `delivery: inline` in one change, once an sbx release implements it.

1. Move the kit frontend digest in every descriptor, and kit-tck in [[scripts/validate-spec.sh]] and [[.github/workflows/ci.yml]], to the revision that release bundles. The m.12 frontend rejects unknown config fields, so `delivery` cannot come first.
2. Add `delivery: inline` to the `@2` entries in [[kits/md2okf-claude/md2okf-claude.yaml]] and [[kits/md2okf-codex/md2okf-codex.yaml]].
3. Check the pinned workloads ([[src/md2okf/agents.py#CLAUDE_WORKLOAD]], [[src/md2okf/agents.py#CODEX_WORKLOAD]]) with `kit-tck inspect --descriptor`: their `agent-context` entries decide the profile. Re-pin if a newer workload is needed.
4. Raise [[SBX_VERSION]] by "The sbx minimum" checklist in [[CONTRIBUTING.md]], but only after a fresh pilot on that release passes both instruction checks for Claude and Codex.
5. Correct what still describes inline delivery as current: [[lat.md/kits#Kits#Shared contract]], [[lat.md/kits#Kits#Assembled sandbox]], both kit READMEs and the descriptor comments. Then remove this page.
