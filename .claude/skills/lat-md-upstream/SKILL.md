---
name: lat-md-upstream
description: >-
  Maintain lat.md/upstream/, the watch list of upstream GitHub issues this
  project still works around: one page per issue, with its URL, its impact
  here, every workaround and disabled test, and the rollback to do once a fix
  is released. Use whenever you upgrade or bump a dependency (a version floor,
  a pinned digest or image, a tool pin, a lockfile entry), to check whether a
  tracked issue is fixed in that release and roll back its workaround or
  re-enable its tests. Also use when you add or remove a workaround for a bug
  in a dependency, disable or xfail a test because of one, when a disabled
  check reports that it passes again, when asked to review the upstream
  issues, and before editing any file in lat.md/upstream/. Load lat-md
  alongside it for lat syntax.
---

# Tracking upstream issues in lat.md/upstream/

`lat.md/upstream/upstream.md` is a watch list of GitHub issues in the
project's dependencies that the project still works around, one page per
issue. An issue closed upstream keeps its page until the fix is adopted here. Each page records everything the
project changed because of its issue (workarounds, disabled tests, held-back
pins) and the exact rollback once a release fixes it. Everywhere else
`lat.md/` describes the current state; these pages look ahead, and only in
their `## Rollback` section.

## On every dependency upgrade

This is what the list is for. Whenever a change raises a dependency's
version, check that dependency's pages in the same change:

1. Find its pages in the index. Each index line starts with the dependency.
2. Read each issue, its comments and the notes of the release you are moving
   to. The GitHub MCP server is one way (`issue_read` with `method: "get"` and
   `"get_comments"`, `get_release_by_tag`, `list_releases`).
3. Act on what you find:
   - **Fixed in the release you are moving to:** retire the page in this
     upgrade change (see "Retiring a page"), but only once the first Rollback
     step proves the fix locally. If it does not, keep everything and record
     why.
   - **Fixed, but released later or not yet:** keep everything; set the state
     to "fixed upstream, unreleased".
   - **Still open:** record anything new upstream said.
4. Trust the disabled tests over the tracker. A closed issue is not a fix you
   have; the tests passing again on the new version is.
5. Set `Last checked` on each page you actually checked. When the state
   changes, update the leading sentence, the `Status` fields and the index line
   together, so the three never disagree.

## When an issue gets a page

Only when the project changes because of it: a workaround, a disabled test, a
held-back pin or floor, or behaviour that holds only until it is fixed. An
issue that changes nothing here gets no page; mention it in a related page's
`## Upstream` if it is a possible route to a fix.

Each page tracks one GitHub issue and links it,
`https://github.com/<owner>/<repo>/issues/<number>`. No issue, no page: the
upgrade check starts from the tracker. If the bug has no issue yet, file one
or ask the user to.

## The page

Name it `lat.md/upstream/<repo>-<number>.md`, prefixing the owner only on a
name clash. The stem is the id other files link with, so keep it stable.

Copy [assets/page-template.md](assets/page-template.md), fill in every
`{{…}}`, and delete the optional sections and rollback steps that do not
apply. Then `grep -n '{{' <page>` must find nothing. Run it on the filled page,
never on the template.

- **Fixed headings.** Leave optional sections out; never rename one. Code
  markers and plain-text comments point to sections by name.
- **One undo list.** Every undo step lives in `## Rollback`, in the order it is
  carried out. The other sections describe only what is true now, so nothing
  chains from one checklist to another.
- **Pins are workarounds.** A held-back pin or version floor goes under
  `## Workaround`, and lifting it is a Rollback step.
- **Leading paragraph.** It carries the issue link and the state, within the
  250 characters `lat check` allows. Every other section also opens with a
  sentence, which lat requires.

Add one index line to `upstream.md`: the dependency and the version it affects
first, then the impact here, then the state:

```markdown
- [[<page-stem>]] — <dependency> <version> <does what>, so <what breaks here>. Open.
```

## Marking workarounds and disabled tests

Every site that exists because of the issue names `<owner>/<repo>#<number>`
in a comment, so `git grep '<owner>/<repo>#<number>'` lists the whole
footprint, and it must match the page.

- **Source that lat scans:** open the block with
  `# --- Workaround for <owner>/<repo>#<number> ---` and an `@lat:` link to the
  section that describes it: `[[<page-stem>#Workaround]]`, or
  `[[<page-stem>#Disabled tests]]` for an xfailed test. A page with only
  disabled tests has no `#Workaround`.
- **Files lat does not scan** (shell, YAML, config): the page path and section
  name in plain text.
- **Files where a comment has side effects** (a build input whose hash
  triggers a rebuild): mark them only when the workaround itself lives there.
- **lat.md:** a current-state section that describes the workaround links the
  page.

A disabled test keeps running and is reported, never silenced:

- Report its failure under its own uncounted label, and print a notice naming
  the issue when it passes again. In pytest, use
  `xfail(strict=True, reason="<owner>/<repo>#<number> …")`, never `skip`.
- Never loosen or delete the assertion: it would pass forever and hide the fix.

## Adding a page

1. Confirm the issue is open, and read its comments.
2. Write the page, the markers and the index line together with the
   workaround, not afterwards.
3. Reconcile the `git grep` with the page and run `lat check`.

## Retiring a page

In the upgrade change that brings in the fix, never before, so no release ships
with neither: work through the page's `## Rollback` in order.

- **First step:** it produces the evidence while the workaround and disabled
  tests are still in place. Nothing is undone unless it passes.
- **Last step:** while the page still exists, it finds every reference and
  rewrites each current-state section to describe the new behaviour. Search
  with `lat refs` and with `git grep -F` for both the issue id and the page
  stem; the stem catches pointers that build the id from a variable. Then it
  deletes the page and its index line, and runs `lat check` after the
  deletion, so a dangling link cannot slip through.

Afterwards both searches should find only the changelog; add an entry there
if the project keeps one.

If upstream closes the issue without a fix, the workaround becomes permanent
design: move its reasoning into the section that owns the behaviour, drop the
markers, agree with the user what happens to each disabled test, and remove
the page.

## Finishing

Run `lat check` and the project's linters, and follow the repository's rules
for committing.
