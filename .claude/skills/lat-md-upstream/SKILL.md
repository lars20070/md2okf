---
name: lat-md-upstream
description: >-
  Maintain lat.md/upstream/, the watch list of open upstream GitHub issues
  md2okf works around: one page per issue, with its URL, its effect here,
  every workaround and switched-off test, and what to undo once a fix is
  released. Use whenever you upgrade or bump a dependency (SBX_VERSION, a
  pinned digest or workload, a kit-spec or kit-tck revision, a tool pin, a
  lockfile entry), to check whether a tracked issue is fixed in that release
  and roll back its workaround or switch its tests back on. Also use when you
  add or remove a workaround for a bug in a dependency, switch off or xfail a
  test because of one, after debug-third-party finds an open issue md2okf
  will work around, when a switched-off check prints its "may be fixed" NOTE,
  when asked to review the upstream issues, and before editing any file in
  lat.md/upstream/. Load lat-md alongside it for lat syntax.
---

# Tracking upstream issues in lat.md/upstream/

`lat.md/upstream/upstream.md` is a watch list of open GitHub issues in
md2okf's dependencies, one page per issue. Each page records everything
md2okf changed because of its issue: workarounds, switched-off tests, held-back
pins. When a release we upgrade to fixes the issue, the page says exactly what
to roll back. These are the graph's only forward-looking pages; `lat-md`'s
current-state rule applies everywhere else. Copy the structure of
`lat.md/upstream/sbx-releases-878.md`.

## On every dependency upgrade

This is what the list is for. Whenever a change raises a dependency's
version, check that dependency's pages in the same change:

1. Find its pages in the index. Each index line starts with the dependency.
2. Read each issue and its comments (`issue_read` with `method: "get"`, then
   `"get_comments"`), and the notes of the release you are moving to
   (`get_release_by_tag`, `list_releases`).
3. Act on what you find:
   - **Fixed in the release you are moving to:** retire the page in this
     upgrade change (see "Retiring a page").
   - **Fixed, but released later or not yet:** keep everything; note the fix
     and its state on the page.
   - **Still open:** update the status if upstream said anything new.
4. Trust the switched-off checks over the tracker. A closed issue is not a fix
   you have; the checks passing again on the new version (their `NOTE` line, or
   an XPASS) is.
5. Once every page has been checked, set `Last reviewed:` to today.

## When an issue gets a page

Only when md2okf changes because of it: a workaround, a switched-off test, a
held-back pin or floor, or behaviour that holds only until it is fixed. An
issue that changes nothing here gets no page; mention it in a related page's
"Upstream direction" if it is a possible route to a fix.

Each page tracks one GitHub issue and links it,
`https://github.com/<owner>/<repo>/issues/<number>`. No GitHub issue, no page:
the upgrade check reads issues through the GitHub MCP server. If the bug has
no issue yet, file one or ask the user to.

## The page

File `lat.md/upstream/<repo>-<number>.md` (prefix the owner only on a name
clash). The stem is the id other pages link with, so keep it stable.

```markdown
# <repo> <number>: <the defect, stated plainly>

[<owner>/<repo>#<number>](https://github.com/<owner>/<repo>/issues/<number>): <one-line defect>. <Status>.

<Filed when, against which version, upstream's triage.>

## Effect on md2okf
<What breaks, for which components; what is unaffected; how it was reproduced.>

## Workaround
<What md2okf does instead, linked to the narrowest symbols; why this shape; dated verification; the tests that pin it.>

### Revert checklist
1. <Every file, test block and lat.md section to undo.>

## Switched-off <what>
<A table of each check and its file; how it is switched off; the signal that it passes again.>

### Switching them back on
1. <Each step.>

## Upstream direction
<Optional: upstream's plan, related issues, which releases do or do not have the fix.>

## When it is fixed
1. <Ordered steps for the upgrade that adopts the fix, ending with the revert checklist.>
```

"Effect on md2okf" and "When it is fixed" are always required; "Workaround"
and "Switched-off …", each with its checklist, as soon as one exists;
"Upstream direction" is optional. The leading paragraph is limited to 250
characters by `lat check` and must carry the link and status.

Add one index line to `upstream.md`: the dependency and the version it affects
first, then the effect on md2okf, then the status:

```markdown
- [[<page-stem>]] — sbx 0.54.0 puts …, so Claude Code and Codex do not load …. Open.
```

## Marking workarounds and switched-off tests

Every site that exists because of the issue names `<owner>/<repo>#<number>`
in a comment, so `git grep '<owner>/<repo>#<number>'` lists the whole
footprint, and must match the page.

- **Python:** open the block with
  `# --- Workaround for <owner>/<repo>#<number> ---` and
  `# @lat: [[<page-stem>#Workaround]]`, which `lat check` validates.
- **Shell, YAML and other files lat does not scan:** the page path and section
  name in plain text.
- **Kits:** any kit comment rebuilds the sandbox, so mark a kit only when the
  workaround itself lives there.
- **lat.md:** a current-state section that describes the workaround links the
  page, and the revert checklist names that section.

A switched-off test keeps running and is reported, never silenced:

- Report its failure under its own uncounted label, and print a line naming the
  issue when it passes again (`known` and `profile_ok` in
  `tests/test-sandbox-guest-common.sh`). In pytest, use
  `xfail(strict=True, reason="<owner>/<repo>#<number> …")`, never `skip`.
- Never loosen or delete the assertion: it would pass forever and hide the fix.

## Adding a page

1. Run `debug-third-party` to confirm the issue is open, and read its comments.
2. Write the page, the markers and the index line together with the
   workaround, not afterwards.
3. Reconcile the `git grep` with the page and run `lat check`.

## Retiring a page

In the upgrade change that brings in the fix, never before, so no release ships
with neither:

1. Work through the page's "When it is fixed", revert checklist and switching
   back on.
2. Run `lat refs` on the page's sections, and rewrite each current-state section
   that linked it to describe the new behaviour.
3. Delete the page and its index line. `git grep '<owner>/<repo>#<number>'`
   should now find only `CHANGELOG.md`. Add a changelog entry.

If upstream closes the issue without a fix, the workaround becomes permanent
design: move its reasoning into the section that owns the behaviour, drop the
markers, agree with the user what happens to each switched-off check, and
remove the page.

## Finishing

Run `lat check` and `make lint`. Stage the changes and draft the commit
message; never commit or push (`AGENTS.md`).
