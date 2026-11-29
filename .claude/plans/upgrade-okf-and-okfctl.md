# Plan: upgrade md2okf to OKF v0.3 and okfctl v0.12.1

## Context

md2okf vendors the OKF v0.2 spec (`SPEC.md`, GoogleCloudPlatform repo @ `0b87c52`, now
deprecated upstream) and pins okfctl 0.4.0 in all three kit recipes. OKF v0.3 was released on
2026-11-18 at `open-knowledge-format/open-knowledge-format`, and okfctl 0.12.1 is the current
release. After this change md2okf writes OKF v0.3 only, with okfctl 0.12.1.

**Scope rule: backward compatibility is not a goal.** Existing v0.2 wikis are not migrated; they
are refused. There is no support for older okfctl builds and no fallback for legacy OKF
versions. Where the current code or text carries a v0.1/v0.2 special case, it is removed rather
than updated.

## What was verified

I ran okfctl 0.12.1 on scratch copies of the current `okf/` wiki, on empty directories and on
small purpose-built bundles, together with the current gate scripts and the v0.3 spec.
Everything ran in the scratchpad; nothing in the repo or `okf/` was touched.

1. **The gate has a real gap.** okfctl `validate` now only *warns* about a `.md` file with no
   `type`, because v0.3 §3.2 says such a file isn't a concept. The guard never checked `type`, so a
   page that loses its `type` passes the whole gate and quietly drops out of the index.
   - okfctl also treats `type: null`, `~`, `false`, `123` and a comment-only value as no type.
   - A check for a non-empty value would wrongly pass all of them.
2. **Directories okfctl skips.** By default okfctl skips `node_modules`, `venv`, `env`,
   `__pycache__`, `site-packages`, `vendor`, `target`, `dist` and `build` at any depth.
   - A topic directory `build/` is left out of the index, while the default `index check` still
     passes.
   - `--no-ignore` on `index build`, `index check`, `validate`, `lint` and `analyze` restores
     the full walk. Dot directories stay excluded.
   - `node mv` has no `--no-ignore`. It reports "node not found" for a page inside `build/`, and
     doesn't rewrite links from pages inside it.
3. **Root-index metadata.** v0.3 §8.1 allows `title`, `description`, `license` and extension
   keys in the root `index.md`, and says a producer that regenerates it MUST keep them.
   - The guard rejects them ("may contain only okf_version").
   - The driver's adoption check (`src/md2okf/workbench.py#_is_okf_bundle_root`) rejects them
     too, yet accepts any `okf_version` value, `"0.2"` included.
   - `index build` keeps a curated root frontmatter (title, folded `description: >`, `license`,
     unprefixed `owner:`) byte-for-byte while adding a new page.
   - `validate` fails a root index that carries a concept key such as `type`.
   - Both frontmatter readers, the driver's and the guard's, mis-read some valid YAML. An inline
     comment (`okf_version: "0.3" # curated`) is taken as part of the value. A duplicate key
     silently overwrites the first. The driver also ends the block at an *indented* `---`.
4. **Creating a wiki.** `okfctl bundle init <dir>` works on an existing empty directory. It writes
   `index.md` with `okf_version: "0.3"`, plus a `log.md` holding `# Change Log` and a placeholder
   line.
   - It **overwrites** an existing `index.md` and `log.md`: a log-only directory loses its
     history.
   - A plain `index build` on an uninitialised directory writes a listing with **no** marker.
5. **Indexes.** `index build` now appends a summary to each subdirectory entry, e.g.
   `(10 concepts · Chapter · shared tags: …)`.
   - A second build gives byte-identical indexes, and `index check` passes.
   - `index check --no-shape` reports the same output as stale.
   - `index build` keeps an `index.md` it didn't write and exits 1.
   - `--overwrite-hand-written` then replaces *every* such file in the bundle, erasing authored
     paragraphs in subdirectory indexes. Only the root frontmatter and H1 survive.
6. **An empty wiki passes.** A wiki with only `index.md` and a dated `log.md` passes every gate
   check. The driver's "wiki is still empty" verdict (`compile.py`, `workbench.has_markdown`)
   counts those reserved files as content, so a scaffold-only run would count as success once
   `bundle init` runs.
7. **Renames.** `okfctl node mv` rewrites inbound prose links, but not an inbound
   `sources[].resource`, and not the moved page's own relative links.
   - The gate's dangling-link check reports those leftovers when the old target no longer
     exists.
   - A relative link can also silently re-resolve to a *different* page of the same name in the
     new directory. The gate can't see that.
8. **New lint checks, all printing as advice today.** 0.12.1 adds `tag-hygiene`,
   `source-missing-resource`, `timestamp-form`, `verified-event`, `superseded-by`,
   `footnote-definition` and `footnote-ref-repeat`. They are advice-only because
   `BLOCKING_CHECKS` is an allowlist.
9. **Stale skill text.** `curate-okf` bans `log append` because it "writes a second
   `# Change Log` heading". 0.12.1 writes §9 date groups instead.

Release digests for okfctl v0.12.1, checked against the release's `checksums.txt`:
`linux_amd64` `6c66ed868feadcba6f89df45d70cf15226af4385ed5f1a7246a2f20033fe7b61`,
`linux_arm64` `e63d04fef0c3709236aa6c5813e2fb5131087c377193de21287527c2f484df1e`.

## Design

### The root index: md2okf writes the marker; the owner writes the metadata

md2okf writes only `okf_version`. The optional metadata (`title`, `description`, `license`, and
extension keys with or without `x-`) belongs to the bundle owner. md2okf preserves it and never
writes it.

- **Why not generate a title and description?** md2okf compiles one document at a time, so the
  first source describes only part of the eventual collection. A description written then would
  outlive the scope it described.
- **Why not invent a licence?** A bundle-wide licence is a declaration about the compiled
  content, and the agent can't know it.
- **Why not allow only known keys?** An allowlist would reject valid metadata such as
  `owner: docs-team`, and an unattended agent might then delete a key it is required to keep.
- **Creating a wiki.** A new gate-side script, `init-okf.sh`, decides from what is on disk,
  ignoring dot-entries (§3.2):
  - a workspace with nothing else in it is initialised with `okfctl bundle init`;
  - a workspace with an `index.md` is an existing bundle, and nothing happens;
  - anything else (e.g. a lone `log.md` mid-run) is refused with exit 1, and nothing is written.
    The agent stops and reports.
- **Extending a wiki.** The driver adopts a non-empty `-o` only when its root `index.md` declares,
  as a top-level key, exactly the bundled spec's `okf_version`. It checks this before any file
  changes, so a `"0.2"` wiki is refused with exit 2.
  - Other root keys are allowed. `okfctl validate` reports misplaced concept keys such as
    `type`.
  - The agent never edits the root frontmatter, and the guard checks only the version.
- **One marker rule for both readers.** The driver and the guard read the marker the same way,
  and a shared table of cases pins it in both test suites.
  - The block ends at a line that is exactly `---`.
  - Only unindented keys count.
  - An inline comment is not part of the value, and matching quotes are removed.
  - A duplicate top-level key is ambiguous: the driver refuses adoption, and the guard reports a
    finding (§4: producers MUST NOT write duplicate keys).
  - The refusal message shows the value it observed.

### What the gate blocks

Of the new lint checks, the four metadata checks block and the two footnote checks and
`tag-hygiene` stay advice. md2okf generates the wiki's metadata, so it can answer for its
accuracy. Footnotes can come straight from the source, and `compile-okf` already ranks source
fidelity above a clean lint report.

| Check | Gate | Why |
| --- | --- | --- |
| `source-missing-resource` | **Block** | A `sources` entry claims to say where the information came from, so every entry needs a `resource`. A page may still have no `sources` list at all. |
| `timestamp-form` | **Block** | Readers and tools must read dates the same way. The guard still also requires a time and offset for `generated.at` specifically. |
| `verified-event` | **Block** | A verification without who and when gives readers false trust information. The agent must never invent a `by` or an `at` to pass the check. |
| `superseded-by` | **Block** | A replacement pointer on a current page, or one that points at a missing concept, can send readers to the wrong page. It only fires when the field is used. |
| `footnote-definition` | Advise | Duplicate or empty definitions deserve attention but needn't stop a run. When combining two sources that each use `[^1]`, relabel them so both citations survive. When the original itself is ambiguous, report it and don't guess which citation the author meant. |
| `footnote-ref-repeat` | Advise | An adjacent repeat such as `[^1][^1]` is redundant. It rarely justifies blocking an otherwise faithful compile, especially when the repeat is in the source. |
| `tag-hygiene` | Advise | Similar tags can mean different things. Merge them only when the content supports it. |

The blocking list stays an explicit allowlist, so maintainers review each new upstream check
before it can stop an unattended compile.

- **`type`.** The guard now checks `type`, resolving the value as YAML 1.2's core schema does.
  A null form, a boolean, a number, an empty value or a comment-only value is a finding. Any
  string passes, quoted `"Null"` included, as does an unfamiliar type such as `Glossary Term`.
- **Every page in the wiki is a concept.** The guard still reports any non-reserved `.md` that
  isn't one, such as a `README.md` without frontmatter. It may be an agent page that lost its
  frontmatter.
  - The agent never edits or deletes a Markdown file it didn't write. It reports it instead.
  - `docs/usage.md` says to keep ancillary Markdown outside the wiki directory.
- **Bundle boundary in the guard.**
  - Dot-paths are excluded relative to the bundle root, never by absolute path. The workbench
    lives under `~/.local/state`, which an absolute check would skip whole.
  - A symlink that resolves outside the root is reported and not read, whether it is a page,
    the root index or the log.
- **The whole bundle is checked.** Every okfctl walk in the gate and in the instructions passes
  `--no-ignore`: `index build`, `index check`, `validate`, `lint` and `analyze`. That way a topic
  directory named `build/` or `dist/` is part of the wiki. The spec excludes only dot-paths; the
  skip list is okfctl's own default.
- **The run must produce a concept.** The driver's empty-wiki verdict counts concept pages
  (non-reserved `.md` outside dot-paths), not `index.md` or `log.md`. A run that leaves only the
  scaffold fails as "still empty".

### Generated indexes keep okfctl's subdirectory summaries

okfctl's default summary stays on, e.g. `Guides (1 concept · Chapter)`. A reader or agent sees
what a folder holds before opening it, and the CLI derives the summary from the pages, so the
compiler has no extra prose to invent or maintain. The cost is visual noise, plus index changes
whenever a folder's count, types or shared tags change. That is acceptable, because the build is
deterministic.

- The default is used everywhere: all three kits and the shared host gate. `--no-shape` appears
  at no call site, and `--no-ignore` doesn't change the summaries.
- Repeatability matters because the compile loop's change detection hashes the indexes. A
  nested-fixture check, including a `build/` directory, covers discovery, freshness and
  repeatability, without pinning the punctuation of a generated label.
- **A hand-written `index.md` is never forced.** `--overwrite-hand-written` acts on every such
  file in the bundle and erases authored prose, so an unattended run never passes it.
  - When `index build` keeps hand-written files, the agent leaves them byte-for-byte, finishes
    the rest of its work, and names them in its final message.
  - The gate's `index check` keeps failing on them, which is the intended signal to the owner.
  - The agent doesn't move the prose either: where it belongs is the owner's call. The owner's
    remedy, in `docs/usage.md`, is to move the prose into a page, then run `okfctl index build
    --no-ignore --overwrite-hand-written`.

### Pages keep their paths; retirement is the exception

Pages are updated in place, and their paths stay stable. md2okf folds one source at a time, and a
later document may use a different name for the same topic. That is a reason to enrich the
existing page, not evidence that it is obsolete or that another page replaces it.

- **Deprecating.** A short `status: deprecated` page at an old path helps people who bookmarked
  it, and other bundles that cite it, but md2okf can't see those references. Every such page also
  needs a title, description, tags and provenance. OKF §5.4 offers this only as informative
  guidance. So deprecate only when the source establishes a genuine retirement, or when a
  published path must be preserved. Set `superseded_by` only when a replacement concept is known.
- **A necessary rename:**
  1. **Choose the tool.** Use `okfctl node mv`, unless the page, its destination or any page
     linking to it sits in a directory okfctl skips by default. `node mv` can't see those, so use
     plain `mv` there.
  2. **Fix inbound references.** Search the whole bundle with `rg` for the old path, in
     bundle-absolute and relative forms, and rewrite every remaining reference: prose links and
     frontmatter path fields such as `sources[].resource`.
  3. **Fix the moved page's own references.** Rewrite each relative link or relative path field
     to the bundle-absolute form of the target it resolved to *before* the move. Otherwise it may
     silently point at a same-named page in the new directory.
  4. **Rebuild and check.** Run `index build --no-ignore`, then run the gate.
- **Edits keep unknown keys.** When editing any page, keep every frontmatter key you did not
  write, at any level: inside `generated`, inside a `sources` entry, and elsewhere (§4.1 MUST).

### Other conventions

- Keep requiring a date-time with an offset for `generated.at`. v0.3 §5 makes date-only valid,
  but says producers SHOULD use date-time, because §5.3 compares these timestamps.
- A trivial edit (formatting, whitespace, link repair) leaves `generated.at` alone (§5.2).
- Accept any `<scheme>:<id>` actor (§7: `human:`, `team:`, `process:` and other schemes), plus
  `<producer>/<version>`.
- The guard checks `type` as above. It doesn't require `Chapter|GlossaryTerm|Section`.
- Prose links stay bundle-absolute. v0.3 allows both forms.
- `log.md` stays hand-written, as the one documented way. The false claim about `log append`
  goes, and the first entry replaces the `bundle init` placeholder line.
- Fix the existing "OKF (Open Knowledge Foundation)" error to "Open Knowledge Format" in all
  three instruction bodies, since those lines are being edited anyway.
- The gate doesn't check okfctl's version at startup, since older okfctl builds are out of scope.
  The sandbox suite asserts the pinned version in every kit, and the contributor docs say which
  version the host needs.

### Versioning and the release note

The upgrade is recorded under `## [Unreleased]`, and `VERSION` stays at `0.4.1`. OKF v0.3 names
the bundle format, okfctl 0.12.1 the linter, and the md2okf version the package users install.
`make lint` compares `VERSION` with the first *numbered* changelog heading, so an Unreleased
section can sit above it.

- **The note leads with the effect on existing output.** md2okf now creates OKF v0.3 bundles and
  refuses a v0.2 destination before modifying it. A user who still has the Markdown sources can
  compile them into a new directory and keep the old wiki.
- **It then says** that curated root metadata survives later runs, that the kits ship okfctl
  0.12.1 with the revised checks, and that each agent's owned sandbox rebuilds on its next use.
- **At release time, `0.5.0` is the recommendation** (the maintainer decides the version and
  date). Refusing a wiki that 0.4.1 could extend changes a user-visible workflow, and a minor
  bump signals that better than a patch. Cutting the release is outside this change:
  - move the notes into a dated section;
  - update `VERSION`;
  - run `./scripts/sync-versions.sh`;
  - check `./scripts/release-notes.sh 0.5.0`.

## Implementation steps

The kits share files, and `tests/test_kits.py` enforces that they match: the gate scripts must be
byte-identical in all three kits, the pins must be equal, and the shared-contract phrases must be
present. Every kit edit therefore goes to Pi
(`kits/md2okf-pi/files/home/.pi/agent/…`), Claude Code (`kits/md2okf-claude/…`) and Codex
(`kits/md2okf-codex/…`) at once.

### 1. Vendor the v0.3 spec
- `SPEC.md`: replace it verbatim with `open-knowledge-format/open-knowledge-format@527e81aff559…`,
  the latest commit touching SPEC.md (released text, no "(draft)"). Its `**Version 0.3**` line
  still matches the guard's `SPEC_VERSION` regex.
- `NOTICE-OKF-SPEC.md`: update the source repo, revision, "v0.3" and both `curl` commands to the
  new org. Remove the closing "a new OKF revision is a wiki migration" paragraph.
  `LICENSE-OKF-SPEC.txt` stays as it is: it is the same git blob (`6b0b127`) as the new repo's
  `LICENSE.md`, Apache-2.0, and upstream has no NOTICE file.
- Point the spec links in `README.md:13` and `docs/architecture.md:190` at the new org.

### 2. Bump okfctl in the three recipes, and test it in each sandbox
- `kits/md2okf-{pi,claude,codex}/md2okf-*.dockerfile`: the comment, the release URL
  (`v0.12.1/okfctl_0.12.1_linux_${TARGETARCH}.tar.gz`) and both `okfctl_sha256` values (above).
  Also add a `chmod 0755` for the new `init-okf.sh`, next to the existing one for `check-okf.sh`.
- `tests/test_kits.py`:
  - `test_the_mixin_recipes_fetch_the_same_pinned_binaries`: also compare the okfctl release URL.
  - A new test: the version the guest suite expects equals the recipes' version.
  - A new static test: every `okfctl index build|index check|validate|lint|analyze` in kit text
    (instructions, skills, scripts) carries `--no-ignore`.
- `tests/test-sandbox-guest-common.sh` runs in all three kits, with the real pinned binary. Next
  to `check okfctl`, it gets three new checks:
  - **Pinned version.** `okfctl version` reports `0.12.1`.
  - **Index fixture**, in a `mktemp -d` bundle, never the wiki:
    - `init-okf.sh`, then pages in `guides/`, `guides/deep/` and `build/`;
    - `index build --no-ignore` twice;
    - the root index links `guides/` and `build/`, and each nested index lists its own pages;
    - every `index.md` is byte-identical between the builds;
    - `index check --no-ignore` passes.
    - It asserts nothing about the label text.
  - **Gate contract**, one planted bundle per check ID, each otherwise clean. For each, run
    `check-okf.sh` and assert both the printed class and the exit status:
    - the four blocking IDs exit 1 with a `BLOCK <id>:` line;
    - the three advisory IDs exit 0 with an `advise <id>:` line.
- `tests/test-sandbox-guest-{pi,claude,codex}.sh`: `check_exec` the new `init-okf.sh`.
- `lat.md/development.md` (Testing): mention the new guest checks.

### 3. Gate scripts: `compile-okf/scripts/` (×3, identical)
- `check-okf.sh`:
  - `BLOCKING_CHECKS`: add `source-missing-resource`, `timestamp-form`, `verified-event` and
    `superseded-by`. The footnote checks and `tag-hygiene` stay off the list, and the header's
    "advise" line names them.
  - Pass `--no-ignore` to `validate`, `lint --json`, `analyze --json` and `index check`.
  - Header comment: `validate` now enforces "frontmatter parses and the reserved files follow
    §8/§9", not "a non-empty `type`". `type` moves to the guard's line.
- `init-okf.sh` (new): `[bundle]`, default `.`.
  - Exit 2 if the directory or `okfctl` is missing.
  - Nothing but dot-entries in the directory: run `okfctl bundle init`, exit 0.
  - `index.md` present: exit 0 with "existing bundle", and write nothing.
  - Otherwise: exit 1 with "not empty and no index.md; refusing to initialise", and write
    nothing.
- `tests/test_kits.py`: add `init-okf.sh` to the byte-identity test. `tests/test_package.py`
  needs no change: it samples one gate path, and the whole kit directory is force-included.
- `tests/test_init_okf.py` (new, offline) runs the script as a subprocess, with a stub `okfctl`
  on `PATH` that records its calls:
  - an empty directory calls `bundle init` once;
  - a directory holding only a `.hidden` entry counts as empty;
  - an existing bundle makes no call;
  - a log-only directory exits 1, the stub isn't called, and `log.md`'s bytes are unchanged.

### 4. Frontmatter guard: `compile-okf/scripts/frontmatter-guard.py` (×3, identical)
- Parsing (`parse_frontmatter`, `parse_scalar`, `strip_quotes`) follows the shared marker rule:
  - the block ends at a line that is exactly `---`;
  - inline ` #` comments are stripped from unquoted values and after a closing quote;
  - top-level keys only;
  - a duplicate top-level key becomes a "duplicate key" finding.
- `check_node`: add a `type` finding using core-schema resolution: null, `~`, empty, booleans,
  numbers or comment-only values are all findings.
- `main`: exclude dot-paths by parts relative to the bundle root. Report and skip a symlink that
  resolves outside the root. Apply the same symlink check before reading `index.md` and
  `log.md`.
- `ACTOR`: `<producer>/<version>` or any `<scheme>:<id>`. Update the message text.
- `check_root_index`: keep "frontmatter present" and "`okf_version` equals the spec's version";
  drop the `extra` keys finding. Cite §8.1.
- `check_provenance`: remove the legacy v0.1 `timestamp` branch and its docstring. A page without
  `generated` simply gets the "records no provenance" finding.
- Comments: the `ISO_UTC` rationale cites v0.3 §5 and §5.3 in place of the removed v0.2 sentence
  and the okfctl migrate bug. The docstring changes "OKF v0.2 §11" to v0.3 §3.2/§11.1.
- `tests/test_frontmatter_guard.py`: add rule tests next to the existing spec-lookup tests,
  reusing `_bundle`/`_run`/`_GUARD`.
  - **Type cases.** `null`, `~`, `false`, `123` and a comment-only value fail. Quoted `"Null"`
    and `Glossary Term` pass.
  - **The shared marker cases:**
    - `okf_version: "0.3" # curated` passes;
    - conflicting duplicate markers fail;
    - a marker present only as a nested key fails;
    - an indented `---` inside a block scalar doesn't end the block.
  - **Other rules:**
    - a `team:` actor passes;
    - a root `title`, folded `description`, `license` and `owner:` pass;
    - a wrong `okf_version` fails;
    - `.hidden/x.md` is ignored, and so is nothing else when the bundle itself sits under a
      dot-directory such as `tmp/.state/wiki`;
    - an outside symlink is reported and not read;
    - a `README.md` without frontmatter is a finding.

### 5. Driver: adoption and completion (`src/md2okf/resources.py`, `workbench.py`, `compile.py`, `cli.py`)
- `resources.spec_version()`: new, stdlib only. It reads the `**Version X.Y**` line from
  `spec_md()` and raises `ResourcesError` when the line is missing, which `cli` already turns into
  exit 2.
- `_parse_simple_frontmatter`: implement the shared marker rule, and report duplicate top-level
  keys. Change the "OKF spec §12" comment to §8.1.
- `workbench.is_adoptable_output(output_dir, version)`: missing and empty directories stay
  adoptable. A non-empty directory is adoptable only when its root `index.md` has exactly one
  top-level `okf_version`, equal to `version`. Any other keys may sit beside it. The function
  also returns the observed value, for the diagnostic.
- `cli.py:113`: pass `resources.spec_version()`. The refusal names what it saw, e.g.
  `-o X declares okf_version "0.2"; md2okf writes OKF 0.3 only; refusing to adopt it`. It stays
  before the workbench, sandbox and staging steps, so nothing changes on refusal.
- `workbench.has_markdown`: replace it with `has_concept_page` (a non-reserved `*.md` outside
  dot-paths, relative to the root). Use it in `compile.py`'s before and after checks.
- Tests:
  - `tests/test_workbench.py`: rework the adoption tests.
    - Adoptable: curated metadata, and a value with an inline comment.
    - Refused: a `"0.2"` marker, no `okf_version`, a nested-only marker, and duplicate markers.
    - The indented `---` case.
    - Pass the version explicitly.
    - Rework the `has_markdown` tests for scaffold-only and dot-path cases.
  - `tests/test_cli.py`:
    - A `"0.2"` `-o` exits 2, its files' bytes and mtimes are unchanged, and the fake sbx
      receives no `run` or `exec` calls.
    - `--dry-run` refuses the same way.
    - `_write_a_page` writes the spec's version, not a literal.
  - `tests/test_compile.py`: a turn that leaves only `index.md` and `log.md` fails as "still
    empty".
  - A test that `resources.spec_version()` and the guard's regex read the same version from
    `SPEC.md`.

### 6. Agent instructions: Pi `AGENTS.md`, plus the `agent-context@2` bodies in `md2okf-claude.yaml` and `md2okf-codex.yaml`
- **Root index:**
  - Create it only through `init-okf.sh`. If the script refuses, write nothing and report.
  - Never write or edit the root frontmatter by hand. Keep every key already there exactly as
    written.
  - If the root index declares a version other than `../SPEC.md`'s, write nothing and say so.
    Remove the old "update it to the one in `../SPEC.md`" sentence.
- **Indexes:**
  - Build with `okfctl index build --no-ignore "$PWD"`, and never pass
    `--overwrite-hand-written`.
  - Leave a kept hand-written index byte-for-byte, and name it in the final message.
- **Page edits:**
  - Keep every frontmatter key you did not write, at any level (§4.1).
  - Never edit or delete a Markdown file you didn't write, such as a `README.md`. Report it.
- **Update log:** `bundle init`'s `# Change Log` heading is the log's title, and the first entry
  replaces its placeholder line. Align the example's heading.
- **`generated.at`:** "a trivial edit (formatting, whitespace, link repair) does not change it
  (spec §5.2)".
- **Idempotency:** keep page paths stable. When a later source names an existing topic
  differently, enrich that page in place rather than renaming it. Deprecate a page
  (`status: deprecated`) only when the source establishes a genuine retirement, or when a
  published path must be preserved. Add `superseded_by` only when the replacement is known.
- Correct the OKF name expansion. Leave the `_SHARED_INVARIANTS` phrases unchanged; "okfctl
  index build" still appears.

### 7. Skills (×3): `compile-okf/SKILL.md`, `curate-okf/SKILL.md`
- `compile-okf` procedure:
  - New first writing step: run `init-okf.sh` by its full path, and stop on exit 1.
  - Step 5 becomes `okfctl index build --no-ignore "$PWD"`. If it reports kept hand-written
    files, leave them and report them; don't force a rebuild.
  - The "five checks" list:
    - Describe what `validate` now means, and add `type` to the guard bullet.
    - Add the four new BLOCK checks to the `okfctl lint` bullet, with one line each on the fix.
      For `verified-event`, the fix is to complete or remove the event, never to invent a
      `by` or an `at`.
    - Extend the `advise` bullet with the footnote checks: relabel colliding `[^1]` labels when
      combining sources so both citations survive, and report an ambiguous original instead of
      guessing. `tag-hygiene`: merge tags only when the content supports it.
    - An `index check` failure caused by a hand-written index is reported, not fixed.
- `curate-okf`:
  - The invocation block uses `--no-ignore`, and says it belongs on every walk command:
    `validate`, `lint`, `analyze` and `index`.
  - `bundle init` is never run directly; `init-okf.sh` owns it.
  - Defect/judgment table. Defect: the existing five plus the four metadata checks. Judgment:
    `missing-xref`, `coverage-gap`, `tag-hygiene`, `footnote-definition`, `footnote-ref-repeat`.
  - Replace "index build owns every index.md" with the kept-hand-written behaviour and the
    never-force rule.
  - The corrected `log append` limit.
  - Keep `migrate` banned, with the reason "it upgrades older bundles, and md2okf writes only
    the spec's version". Add `--overwrite-hand-written` to the limits.
  - The rename procedure from the design, replacing the old `node mv` bullet: tool choice,
    inbound search, the moved page's own references, rebuild and gate.

### 8. Docs, design graph, changelog, memory
- `lat.md/lat.md`: the Authority order section names v0.3.
- `lat.md/kits.md` (Skills):
  - the blocking checks and `--no-ignore`;
  - `check_root_index` checks the version only;
  - the guard now checks `type`, the bundle boundary and duplicates;
  - `init-okf.sh` creates the wiki;
  - hand-written indexes are never forced.
- `lat.md/driver/workbench.md` (Output adoption): the check now compares the value with the
  bundled spec's version, under the shared marker rule. That replaces the "deliberately about the
  key set only" paragraph. Link the new tests and `resources.spec_version`.
- `lat.md/driver/compile-loop.md:21`: the empty verdict now counts concept pages, not any
  Markdown.
- `CONTRIBUTING.md` "Checking the wiki": the blocking list, `--no-ignore`, and the host okfctl
  version. `okfctl version` must report 0.12.1; if Homebrew offers another release, install the
  0.12.1 binary from the GitHub release.
- `docs/usage.md`:
  - `:111-113`: the root frontmatter declares `okf_version`; the owner may add metadata, which
    md2okf preserves.
  - `:170`: the "still empty" verdict means no concept page.
  - `:186-188`: the output directory rule becomes "declares `okf_version: "0.3"`".
  - New: keep non-concept Markdown outside the wiki; what to do with a hand-written subdirectory
    index.
- `CHANGELOG.md` `## [Unreleased]`, as set out under "Versioning and the release note".
  `VERSION` stays `0.4.1`, and there is no migration guidance.
- Memory:
  - Update `okf-spec-fixed.md`. The vendored spec is now v0.3 and is still never edited, only
    replaced verbatim from upstream.
  - Add a dated *project* memory: for the 2026-11 OKF v0.3 / okfctl 0.12.1 upgrade, the user
    ruled out backward compatibility (no migration, v0.2 output refused). It records this
    upgrade's decision, not a standing rule for later releases.
- No commit or push. Stage the changes and hand over a draft commit message.

## Verification
1. `make lint`: markdownlint, cspell (new words such as SPDX), shellcheck (including the new
   `init-okf.sh`), ruff, `lat check`, and the VERSION/CHANGELOG check.
2. `make test-md2okf` covers:
   - the guard rule and marker tests;
   - the `init-okf.sh` tests;
   - the adoption, CLI refusal and scaffold-only tests;
   - the spec-version agreement test;
   - the kit-contract tests: identical gate scripts, equal pins and URL, the guest version,
     and `--no-ignore` on every walk.
3. `make validate`, required by `AGENTS.md` for any `kits/` edit. It builds all three kits and
   fetches the new pinned tarballs, so a wrong digest fails here.
4. `make test-sandbox AGENT=pi`, then `claude` and `codex`. In each sandbox: the pinned
   version, the nested index fixture, and the classification and exit status of all seven new
   check IDs.
5. Gate regression in the scratchpad, using the edited scripts and okfctl 0.12.1:
   - a clean v0.3 wiki passes;
   - a page without `type`, or with `type: null`, fails;
   - a root `type:` fails (via `validate`);
   - a page in `build/` is indexed, and its omission is caught;
   - a hand-written subdirectory index fails `index check`, and its paragraph stays intact.
   - **Move cases**, following the rename procedure:
     - after a `node mv`, the leftover `sources[].resource` and relative link are caught;
     - for a page linking `terms.md`, moved between two directories that each hold a different
       `terms.md`, each link resolves to the same target before and after the move.
6. Live create run, `uv run md2okf -o "$OUT" tests/fixtures/smoke.md` with `OUT=$(mktemp -d)`:
   - the root `index.md` came from `init-okf.sh` and declares `"0.3"`;
   - `log.md` has no placeholder line;
   - at least one indexed concept contains a distinctive smoke-source sentence, e.g. "between 70
     and 80 degrees Celsius";
   - the host gate passes when run directly:
     `kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/check-okf.sh "$OUT"`.
7. Live extend run. Before it, edit `$OUT`:
   - add `title`, a folded `description: >`, `license: CC-BY-4.0` and `owner: docs-team` to
     `$OUT/index.md`;
   - plant `x-acme-note: keep` inside one page's `generated` mapping and inside one of its
     `sources` entries;
   - plant an authored paragraph in a subdirectory `index.md`;
   - save all three.

   Then compile a second short source that extends that page's topic (e.g. more on steeping).
   After it:
   - the root frontmatter block is byte-identical;
   - the planted paragraph is byte-identical, and the agent's final message names that index;
   - both extension keys survive. The check is inconclusive if the agent didn't edit the page;
     rerun with a closer source;
   - the listing contains the new page(s);
   - the host gate, run directly on `$OUT`, fails only on the planted hand-written index.
8. Refusal run: an `-o` whose `index.md` declares `okf_version: "0.2"`.
   - `md2okf` exits 2 with the version message.
   - A before/after hash check shows nothing changed.
   - No sandbox was started, and `--dry-run` refuses the same way.
