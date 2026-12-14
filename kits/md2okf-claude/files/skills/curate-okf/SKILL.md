---
name: curate-okf
description: Check the wiki against the OKF spec and its curation health, and maintain nodes and indexes without breaking links. Use before finishing a run, and whenever adding, moving or removing a page.
---

# Curate the wiki with `okfctl`

Use the `okfctl` CLI (on `PATH`) to check the wiki and to maintain its nodes and
reserved `index.md` files. The skill name is `curate-okf`; the binary is
`okfctl` — never shell the skill id.

## Invocation

```bash
okfctl index build --no-ignore "$PWD"   # after any page change: see "Indexes" in your instructions
okfctl index check --no-ignore "$PWD"   # the gate's index check alone; writes nothing
okfctl analyze --no-ignore "$PWD"       # where the wiki is weak — advice, never a gate
```

- **Always name the wiki as `"$PWD"`.** You are already in the wiki root, and
  okfctl's own default is the current directory, but the explicit path keeps a
  command copied into a skill or a log unambiguous.
- **Pass `--no-ignore` to every command that walks the wiki**: `validate`,
  `lint`, `analyze`, `search`, `graph export`, `index build` and
  `index check`. Without it okfctl skips directories named `build`, `dist`, `vendor`, `target`, `env`, `node_modules`
  and the like, at any depth. The spec leaves out only dot-paths, so a topic
  directory with one of those names is part of the wiki.
- `index build` regenerates every `index.md` it wrote from the pages on disk,
  so an index can never promise a page that does not exist. It keeps the root
  index's frontmatter and heading, and the sentence directly after a
  subdirectory link. It leaves alone any `index.md` holding prose it does not
  write, names it, and exits `1`; "Indexes" in your instructions says what to
  do.
- `index check` compares every `index.md` with what `index build` would write,
  and exits `1` on the first difference. A link without its directory
  sentence still passes it.
- Allowed beyond the above: `validate`, `lint`, `bundle info`,
  `node list|show`, `log show`, `search`, `graph export`,
  `template list|show`, `version`. `node list` takes no `--no-ignore`, so it
  leaves out pages in the directories above; survey the wiki with
  `inspectokf` instead.
- Exit codes: `0` ok, `1` findings, `2` usage or runtime error.

## Reading the output

`lint` findings come in two classes, and the gate treats them differently:

| Class | Checks | What to do |
| --- | --- | --- |
| Defect | `broken-link`, `orphan`, `type-hygiene`, `status-lifecycle`, `spec-version`, `source-missing-resource`, `timestamp-form`, `verified-event`, `superseded-by` | **Blocks the run.** Each has one correct fix — repair the path or link, rebuild the index, or complete or remove the faulty metadata (the `compile-okf` skill says which). Never invent a value to pass. |
| Judgment | `missing-xref`, `coverage-gap`, `tag-hygiene`, `footnote-definition`, `footnote-ref-repeat` | Printed, never blocking. Act on it when the wiki genuinely reads better for it. |

`analyze` is a report, not a gate: thin pages, uncited pages and tag clusters are
prompts for judgment. It exits `0` however much it finds.

## Renaming a page

Keep page paths stable. A later source that names a topic differently is a
reason to enrich the existing page, not to move it. When a rename is truly
necessary, take these steps in order, and stop at the first one that says so:

1. **Survey the references.** Search the whole wiki for the old path, in its
   bundle-absolute and relative forms:

   ```bash
   rg --no-ignore -n 'old-name\.md' "$PWD"
   rg --no-ignore -n '%[0-9A-Fa-f]{2}' "$PWD"
   ```

   `--no-ignore` keeps an `.ignore` or `.gitignore` file from hiding a
   directory the gate checks; dot-paths stay skipped. Link targets and path
   fields are URI references, so any character of a path may be
   percent-encoded, as in `old%2Dname.md`, which the first search misses. The
   second lists every escape: decode the link targets and path fields among
   its hits, and add those that name the old path. Each hit is only a
   candidate: keep those that resolve to this page from the file they are in,
   and drop links to a same-named page elsewhere. Then sort what is left:

   - a link in an `index.md` okfctl wrote: the rebuild rewrites it;
   - an entry under an earlier date in `log.md`: history, left as it is;
   - a prose link in a page, or a path field you wrote: you rewrite it in
     step 5;
   - anything else, such as a Markdown file that is not a page, an
     `index.md` okfctl did not write, the root frontmatter, or a field you
     did not write, like the owner's `sources` entry: **do not rename**. The
     rename would break a reference you may not edit. Keep the page where it
     is and report the conflict.
2. **Check that the destination is vacant.** If anything already exists at the
   new path, **do not move**: a move would replace that page and its prose
   could not be recovered. Choose another path, or keep the page where it is,
   and report it.
3. **Fix the page's own references first.** Rewrite each relative link and
   relative path field in the page to the bundle-absolute form of the target
   it resolves to now. Left relative, it can silently point at a different page
   of the same name in the new directory, and no check can see that. Check the
   fields first: if one you did not write, like the owner's `sources` entry,
   is relative and would resolve to another target from the new directory,
   **do not rename**. You may not edit it. Keep the page where it is and
   report the conflict.
4. **Move it** with `mv -n old.md new.md`, which never replaces an existing
   file, and confirm that `old.md` is gone and `new.md` holds the page.
5. **Fix the inbound references** that step 1 left to you: rewrite each to
   the new path, keeping any `#fragment`, in prose links and in path fields
   such as `sources[].resource` and `superseded_by`.
6. **Rebuild and check.** Run `okfctl index build --no-ignore "$PWD"`, then the
   gate.

## Removing a page

Remove a page only when a source shows it should go; deprecating it (see
"Changes to existing pages" in your instructions) keeps its path working.

1. **Survey and sort the references**, as in step 1 of the rename. If one
   you may not edit refers to the page, **do not remove it**: keep it and
   report the conflict.
2. **Fix the inbound references** left to you. Point each one at the page
   that now covers the topic, or drop the link and keep its text.
3. **Remove it** with `rm old.md`.
4. **Rebuild and check.** Run `okfctl index build --no-ignore "$PWD"`, then the
   gate.

## Limits

- **Write `log.md` by hand**, as `CLAUDE.md` describes, and never run
  `log append`. It writes the spec's dated `##` groups, but one documented way
  to write the log keeps every run's entries alike.
- **Never run `bundle init`.** It overwrites an existing `index.md` and
  `log.md`, the owner's root metadata and the whole change history with them.
  `init-okf.sh` (the `compile-okf` skill) runs it, and only on an empty
  workspace.
- **Run no `node` command but `node list` and `node show`.** The others
  write pages, `log.md` and indexes on their own terms. `node mv`, for one,
  rewrites anything shaped like a link to the page, in code blocks and in
  files that are not pages too. Some add keys this wiki does not use
  (`created`, `modified`), and each rewrites `log.md` whole: it adds a line of
  its own, regroups legacy entries and reformats earlier ones. Write, move and
  remove page files directly, as above, then rebuild.
- **Never run `migrate`.** It upgrades older bundles, and md2okf writes only the
  spec's version.
- **Never run `eval`, `serve`, `registry`, `connect`, or anything semantic**
  (`okfctl-search`, `lint --semantic`). They need a network or a model this
  sandbox does not have.
- A clean gate means the wiki is well-formed and well-linked. It says nothing
  about whether the prose is faithful to the source — that is `compile-okf`'s
  fidelity rule, and it outranks a clean report.
