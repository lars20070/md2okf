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
okfctl index build --no-ignore "$PWD"   # after adding, moving or removing a page
okfctl analyze --no-ignore "$PWD"       # where the wiki is weak — advice, never a gate
okfctl node mv old.md new.md --bundle "$PWD"   # rename: see "Renaming a page"
```

- **Always name the wiki as `"$PWD"`.** You are already in the wiki root, and
  okfctl's own default is the current directory, but the explicit path keeps a
  command copied into a skill or a log unambiguous.
- **Pass `--no-ignore` to every command that walks the wiki**: `validate`,
  `lint`, `analyze`, `index build` and `index check`. Without it okfctl skips
  directories named `build`, `dist`, `vendor`, `target`, `env`, `node_modules`
  and the like, at any depth. The spec leaves out only dot-paths, so a topic
  directory with one of those names is part of the wiki.
- `index build` writes every `index.md` — never hand-edit one, apart from the
  description after a subdirectory link. It regenerates the link lists from
  what is on disk, so an index can never promise a page that does not exist.
  It keeps the root index's frontmatter and heading, and any description after
  a subdirectory link. It also keeps any `index.md` that holds prose it does
  not write: it names that file and exits `1`. Leave such a file byte-for-byte and report it.
- Allowed beyond the above: `validate`, `lint`, `bundle info`, `index check`,
  `node list|show|new|rm`, `log show`, `search`, `graph export`,
  `template list|show`, `version`. `node mv`, `node new` and `node rm` add a
  line of their own under today's date in `log.md`; keep it, and write your
  entries beside it. Before running any of the three, check that the root log
  decodes as UTF-8 and holds no entry in the legacy dated form:

  ```bash
  python3 -c 'open("log.md", encoding="utf-8").read()'
  grep -nE '^- [0-9]{4}-[0-9]{2}-[0-9]{2} — ' log.md
  ```

  If the first fails or the second prints anything, do not run them: each
  rewrites `log.md`, and would silently move a legacy entry under its own date,
  rewriting the owner's history. Write a new page by hand
  instead, leave a rename or removal undone, and report it together with what
  the check found (see the `compile-okf` skill).
- Exit codes: `0` ok, `1` findings, `2` usage or runtime error.

## Workflow

Write the pages first, then `okfctl index build --no-ignore "$PWD"`, then the gate —
`~/.pi/agent/skills/compile-okf/scripts/check-okf.sh`, which runs `validate`,
the frontmatter guard, `lint`, the dangling-link check and `index check` in one
pass. Rebuild the index *before* the gate: `index check` fails closed, so a page
added without a rebuild is reported as both a stale index and an orphan.

`okfctl node new` writes `created`/`modified`, **not** the `generated: { by, at }`
this wiki uses — fill the frontmatter in yourself afterwards, as `AGENTS.md`
describes. The guard catches it if you forget.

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
   ```

   `--no-ignore` keeps an `.ignore` or `.gitignore` file from hiding a
   directory the gate checks; dot-paths stay skipped. If a Markdown file that
   is not a page, or an `index.md` okfctl did not write, refers to the old
   path, **do not rename**: `okfctl node mv` would rewrite that file, and it
   is not yours to edit. Keep the page where it is and report the conflict.
2. **Check that the destination is vacant.** If anything already exists at the
   new path, **do not move**: a move would replace that page and its prose
   could not be recovered. Choose another path, or keep the page where it is,
   and report it.
3. **Fix the page's own references first.** Rewrite each relative link and
   relative path field in the page to the bundle-absolute form of the target
   it resolves to now. Left relative, it can silently point at a different page
   of the same name in the new directory, and no check can see that.
4. **Move it.** Use `okfctl node mv old.md new.md --bundle "$PWD"`, unless the
   page, its destination or any page linking to it sits in a directory okfctl
   skips by default (see `--no-ignore` above). `node mv` cannot see those, so
   use `mv -n old.md new.md` there, which never replaces an existing file, and
   confirm that `old.md` is gone and `new.md` holds the page.
5. **Fix the inbound references that are left.** Rewrite every reference from
   step 1 that still names the old path: prose links `node mv` did not reach,
   and frontmatter path fields such as `sources[].resource` and
   `superseded_by`, which it never rewrites.
6. **Rebuild and check.** Run `okfctl index build --no-ignore "$PWD"`, then the
   gate.

## Limits

- **Write `log.md` by hand**, as `AGENTS.md` describes, and never run
  `log append`. It writes the spec's dated `##` groups, but one documented way
  to write the log keeps every run's entries alike.
- **Never run `bundle init`.** It overwrites an existing `index.md` and
  `log.md`, the owner's root metadata and the whole change history with them.
  `init-okf.sh` (the `compile-okf` skill) runs it, and only on an empty
  workspace.
- **Never pass `--overwrite-hand-written`** to `index build`. It replaces every
  hand-written `index.md` in the wiki, and erases the owner's prose in them.
- **Never run `migrate`.** It upgrades older bundles, and md2okf writes only the
  spec's version.
- **Never run `eval`, `serve`, `registry`, `connect`, or anything semantic**
  (`okfctl-search`, `lint --semantic`). They need a network or a model this
  sandbox does not have.
- A clean gate means the wiki is well-formed and well-linked. It says nothing
  about whether the prose is faithful to the source — that is `compile-okf`'s
  fidelity rule, and it outranks a clean report.
