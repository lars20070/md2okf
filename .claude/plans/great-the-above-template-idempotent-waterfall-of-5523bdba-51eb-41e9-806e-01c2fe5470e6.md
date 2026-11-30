# Plan: generic upstream-page template, applied to sbx-releases-878

## Context

The `lat-md-upstream` skill tells agents to "copy the structure of `sbx-releases-878.md`". That page's outline is specific to md2okf ("Effect on md2okf", "Switched-off profile checks"), and its undo steps are spread over three chained sections. We agreed a flat, general template, with second-level headings only:

`# <repo> <number>: <defect>` → `## Status` · `## Impact` · `## Workaround` · `## Disabled tests` · `## Upstream` · `## Rollback`

Goal: rewrite the skill so it is not tied to md2okf, ship the template as an asset, and move the one existing page to the template.

User decisions:
- The template goes in `assets/page-template.md`.
- Update the code and test comments that point to the old section names.
- Drop the index's `Last reviewed:` line. The per-page `Last checked` replaces it.

## 1. New file `.claude/skills/lat-md-upstream/assets/page-template.md`

The template agreed earlier, written as is. Only three changes, all from the review, differ from that version: the Rollback steps are marked optional where they apply, the leading sentence names the evidence, and step 4 finds references before deleting the page.

```markdown
# {{repo}} {{number}}: {{the defect, stated plainly}}

[{{owner}}/{{repo}}#{{number}}](https://github.com/{{owner}}/{{repo}}/issues/{{number}}): {{one-line defect}}. {{State}}.

## Status

{{One sentence on where the issue stands.}}

- **State:** {{open | fixed in vX.Y.Z, not yet adopted}}
- **Affects:** {{versions}}
- **Fixed in:** {{release | no fixing release confirmed}}
- **Filed:** {{YYYY-MM-DD}}
- **Last checked:** {{YYYY-MM-DD}}

## Impact

{{What breaks and in which components; what is unaffected; how it was reproduced.}}

## Workaround

{{Optional: delete if there is none. What we do instead, including held-back pins, linked to the narrowest symbols; why this shape; dated verification; the tests that cover it.}}

## Disabled tests

{{Optional: delete if there are none. One sentence, then a table of check | file; how a failure is reported; the signal that they pass again.}}

## Upstream

{{Optional: upstream's plan, related issues, which releases carry the fix.}}

## Rollback

{{One sentence: the evidence that proves the fix; do this in the change that adopts it, never before.}}

1. {{Adopt the fix: bump the version or lift the pin.}}
2. {{Optional: revert the workaround, each file and test block.}}
3. {{Optional: re-enable the disabled tests.}}
4. {{While this page exists, find its references (`lat refs` on its sections, `git grep '<owner>/<repo>#<number>'`) and rewrite or remove each one; run the checks; then delete this page and its index line.}}
```

A pin-only page keeps Status, Impact, Workaround and Rollback, and drops Rollback step 3.

## 2. Rewrite `.claude/skills/lat-md-upstream/SKILL.md` (general)

Remove every md2okf reference: the name, `SBX_VERSION`, kit-spec/kit-tck, kits, `known`/`profile_ok`, `tests/test-sandbox-guest-common.sh`, `make lint`, `AGENTS.md` and the 878 example index line. Keep what is inherent to lat: the `lat.md/upstream/` path, `lat check`, `lat refs` and `@lat:` markers. Use "disabled tests" throughout instead of "switched-off".

Sections:
- **Frontmatter description:** the same triggers, phrased generically (bumping a version floor, pinned digest, tool pin or lockfile entry; adding or removing a workaround; disabling or xfailing a test; a disabled check reporting that it passes again; reviewing the list; editing `lat.md/upstream/`).
- **Intro:** a watch list, one page per issue. These are the only forward-looking pages; elsewhere lat.md describes the current state. One sentence, since it explains why only `## Rollback` looks ahead.
- **On every dependency upgrade:**
  - Read the issue, its comments and the release notes; the GitHub MCP server is one way to get them.
  - Trust a disabled check that passes again over the tracker.
  - Set `Last checked` on each page you actually checked.
  - When the state changes, update the leading sentence, the `Status` field and the index line together.
- **When an issue gets a page:** unchanged in substance. "Upstream direction" becomes `## Upstream`. A page needs an issue URL.
- **The page:**
  - Path: `lat.md/upstream/<repo>-<number>.md`, with the owner as a prefix only on a name clash. The stem is the link id, so keep it stable.
  - "Copy `assets/page-template.md`, fill it in, then `grep -n '{{' <page>` must find nothing." The check runs on the filled page, never on the template.
  - Rules, each with its reason:
    - Headings are fixed; leave out optional sections, never rename them, because other files point to them by name.
    - All undo steps live in `## Rollback`, in the order they are carried out; the other sections describe only the current state.
    - A held-back pin or floor goes under `## Workaround`.
    - The leading paragraph is at most 250 chars and carries the link and the state.
  - The index line format, with a generic placeholder example.
- **Marking workarounds and disabled tests:**
  - A Python marker's `@lat:` targets the section that describes that site: `#Workaround` for a workaround, `#Disabled tests` for an xfail. A page about tests only has no `#Workaround`.
  - Files lat does not scan: the page path and section name in plain text.
  - Build inputs where a comment has side effects: mark them only when the workaround lives there.
  - lat.md sections link the page.
  - Disabled tests keep running, report under an uncounted label and print a notice when they pass again; in pytest use `xfail(strict=True)`, never `skip`; never loosen the assertion.
- **Adding a page:** confirm the issue is open; write the page, markers and index line with the workaround; reconcile `git grep '<owner>/<repo>#<n>'`; run `lat check`.
- **Retiring a page:** in the upgrade change that brings in the fix, work through the page's `## Rollback` in order. Its last phase collects references before deleting, so nothing runs against a deleted page. Afterwards `git grep` should find only the changelog; add a changelog entry if the project keeps one. Keep the paragraph on an issue closed without a fix.
- **Finishing:** run `lat check` and the project's linters, and follow the repository's commit rules.

## 3. Restructure `lat.md/upstream/sbx-releases-878.md`

The facts stay the same; this only rehomes the content.
- **Title and leading paragraph:** unchanged.
- **`## Status`:** a leading sentence, then these fields:
  - State: open, assigned.
  - Affects: sbx 0.54.0 (`4bec4a5c`).
  - Fixed in: no fixing release confirmed.
  - Filed: 2026-11-17, moved from docker/sandbox-kit-spec#233.
  - Last checked: 2026-11-29, the existing date, since restructuring the page adds no new release evidence.
- **`## Impact`:** the current "Effect on md2okf" text, with links retargeted to `#Disabled tests`.
- **`## Workaround`:** the current text without its `###`. "**Unchanged:**" is trimmed to the workaround's own scope (interactive `--agent` sessions; the profile). Pi already appears under Impact.
- **`## Disabled tests`:** the current "Switched-off profile checks" text. "The signal" now points to `#Rollback`.
- **`## Upstream`:** the current "Upstream direction" text (`delivery: inline`, and #767 as the alternative route), plus Docker's triage quote moved out of the intro.
- **`## Rollback`:**
  - **Leading sentence.** It gates on evidence, not on one mechanism: do all of this in one change once a fresh pilot on a candidate sbx release, using whichever route that release supports (`delivery: inline`, or #767's switch), prints `ok` plus the `NOTE` for both profile checks of each agent. Never do it before.
  - **The phases.** Four numbered phases with nested steps, merging today's three lists in execution order:
    1. **Adopt the fix:**
       - For the `delivery: inline` route: move the frontend digest and kit-tck, add `delivery: inline` to the two descriptors and check the pinned workloads.
       - Pilot gate as above.
       - Raise the floor by "The sbx minimum" checklist in `CONTRIBUTING.md`, linked rather than shortened. It covers the CI checksum, README and changelog.
    2. **Revert the workaround:** `agents.py`, `resources.py`, `cli.py`, the test blocks and the restored tests.
    3. **Re-enable the disabled tests:** the `AGENT_PROFILE_ISSUE` lines, the helpers, the call sites.
    4. **Clean up:**
       - While the page exists, run `lat refs` (today two `lat.md/driver` sections and four Python `@lat:` refs) and `git grep 'docker/sbx-releases#878'` for the shell pointers.
       - Correct `lat.md/kits` "Shared contract" and "Assembled sandbox", the kit READMEs and the descriptor comments.
       - Run shellcheck, `make test-md2okf`, `make lint`, `make validate` (the descriptors and `scripts/validate-spec.sh` change), and `make test-sandbox` for both agents, now with normal failure reporting.
       - Then delete the page and its index line.

## 4. Pointer updates (comments and wording only, no logic)

- `tests/test-sandbox-guest-{claude,codex}.sh` (two each) and `tests/test-sandbox-guest-common.sh:27,336`: six comments change from section "Switched-off profile checks" to "Disabled tests".
- `tests/test-sandbox-guest-common.sh:50` NOTE line (user-visible): "follow the revert checklist in …" becomes "follow the Rollback section in …".
- `src/md2okf/agents.py:168` ("Revert by the checklist") and `src/md2okf/resources.py:77` ("see the revert checklist"): both now point to the page's Rollback section.
- `lat.md/upstream/upstream.md`: delete the `Last reviewed: 2026-11-29.` line.

Not touched: `CHANGELOG.md`, `AGENTS.md` (its one-line skill summary is already generic), and the `review-*.md` scratch files.

## Verification

This change edits prose, comments and one notice string, so no `make validate` or `make test-sandbox` is needed now.

- `lat check` passes: links, leading paragraphs ≤250 chars, `@lat:` refs to `#Workaround` still resolve.
- `make lint`: markdownlint and cspell on `lat.md/`, shellcheck on the three guest scripts, ruff.
- `make test-md2okf`.
- `grep '^## ' lat.md/upstream/sbx-releases-878.md` prints exactly the six agreed headings, in order.
- `grep -n '{{' lat.md/upstream/*.md` finds nothing, and `grep -rn -i md2okf .claude/skills/lat-md-upstream` finds nothing.
- Stale names: `git grep -n -E 'Switched-off profile checks|[Rr]evert checklist|Switching them back on|When it is fixed|Effect on md2okf|Upstream direction|Last reviewed' -- .claude/skills/lat-md-upstream lat.md src tests` finds nothing.
- Pointers still in place: `git grep -c 'section "Disabled tests"' tests/` totals 6, and `grep -n 'Rollback' tests/test-sandbox-guest-common.sh` shows the NOTE line.
- Stage the changes and draft the commit message; don't commit.
