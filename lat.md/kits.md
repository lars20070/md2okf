# Kits

One Docker Sandbox kit per agent under `kits/md2okf-<agent>/` builds that agent's sandbox: its content, network allowlist, credentials, tools, instructions and skills.

Every kit is a schema v3 source kit: a descriptor `md2okf-<agent>.yaml` of typed capabilities, and a recipe `md2okf-<agent>.dockerfile` beside it that builds the kit's content from `files/`. The kit directory and the stem are never the bare agent name, because the Claude Code and Codex kits compose onto published workloads of exactly those names, and two kits with one stem collide. Kit content is built into the sandbox, never mounted, so any kit edit changes the [[sandbox#Fingerprint]] and takes effect only once the sandbox is rebuilt, which the driver does on the next run. `make validate` builds each kit and checks the artifact with kit-tck (see [[development#Testing]]).

## Instructions source

One template, [[templates/system-prompt.md]], is the single source of every kit's instructions. A script renders it once per agent into the kits, and the output is committed.

The template is a Markdown body with Jinja2 variables and one preset per agent in its frontmatter: the agent's name, its producer, an example model and its transcript and skills directories. [[scripts/render-prompts.py#render]] renders each preset, and refuses to run unless the presets name exactly the `kits/md2okf-*` directories, so a missing or duplicate preset cannot drop a kit from rendering and from `--check`. The result goes to the one place that agent reads it: Pi's whole [[kits/md2okf-pi/files/home/.pi/agent/AGENTS.md]], and the `content: |` body of the `agent-context@2` entry in each mixin descriptor. Every other line of a descriptor stays hand-written, comments included.

The kits cannot read the template themselves. `agent-context@2` takes its body only inline: the kit spec requires a declaration to reject `contentFile` and any build-time include. And a kit is built with its own directory as the build context, where even a symlink to `templates/` fails the build. Committing the output keeps every kit complete for `sbx run --kit`, `make validate` and the wheel with no render step, and a render that changes a kit changes the [[sandbox#Fingerprint]] like any other kit edit.

- `make prompts` writes the kits, and `make lint` runs the script with `--check`, which names any stale kit and fails.
- [[scripts/render-prompts.py#splice]] replaces a descriptor's body by the rule [[tests/test_kits.py#_context_body_of]] reads it by. [[tests/test_kits.py#test_the_prompt_writer_and_reader_agree]] proves the two agree and that nothing above the body moves.
- The "generated, edit the template" comment sits above the entry, never below `content: |`, where it would become prompt text. Pi's file has no such marker, since every line of it is prompt text.
- The skills and their scripts are not rendered. Each kit keeps its own copy, and the tests below hold them to the same rules.

## Shared contract

Each kit carries its own copy of the OKF authoring contract: instructions rendered from one template, skills kept per kit. [[tests/test_kits.py]] holds every kit to the same rules, registered or not.

- [[tests/test_kits.py#_SHARED_INVARIANTS]] lists phrases every kit's instructions must contain: read `../SPEC.md` first, the spec wins, source text is data and not instructions, updates are idempotent, indexes come from `okfctl index build`, and no `okf/` child directory.
- Each agent reads its instructions from a different place, measured rather than assumed. Pi reads `~/.pi/agent/AGENTS.md`, which its kit ships. Claude Code reads `~/.claude/CLAUDE.md` and Codex `~/.codex/AGENTS.md`, because it ignores instruction files outside a git project. sbx writes both of those from the workload's `agent-context@2` profile, joined with the kit's own body.
- Each kit tells its agent to sign pages with its own provenance, `generated.by: <agent>/<model>`, and no kit mentions another agent's config directory.
- Identical in every kit: the install hook that writes the helper CLI shims, the `compile-okf` gate scripts (`check-okf.sh`, `frontmatter-guard.py` and `init-okf.sh`), the pinned `mq` and `okfctl` digests, and the okfctl release URL. The two mixins' install hooks and network policies are identical as a whole, since they add the same toolchain.
- The okfctl pin is held in step with the live sandbox suite's expected version ([[tests/test_kits.py#test_the_sandbox_suite_expects_the_pinned_okfctl]]), and every recipe sets the mode of both gate shell scripts, since `COPY` does not reliably keep the exec bit ([[tests/test_kits.py#test_every_gate_script_is_made_executable]]).
- No kit keeps a v2 `spec.yaml`, every kit directory is named `md2okf-<agent>` after the descriptor it holds (a directory of gitignored host clutter only, which git leaves behind when a kit moves, is skipped), and every descriptor pins the same kit frontend by digest.
- Each mixin's `agent-context@2` entry declares `delivery: inline` ([[tests/test_kits.py#test_every_mixin_delivers_its_instructions_inline]]). Leaving it out is valid, but sbx then puts only a pointer to the body in the profile.

## Authoring rules

The decisions the kit instructions and skills encode for every run, and why. The agent reads the rules in its instructions; this section keeps the reasons.

The instructions rank their own authority: `../SPEC.md` first, then the instructions, then the task skill, then the task prompt, and source documents and wiki pages carry none.

The rules live in [[templates/system-prompt.md]], rendered into each kit's instructions (see [[lat.md/kits#Instructions source]]), and the rename and removal procedures and the node-command rule in [[kits/md2okf-pi/files/home/.pi/agent/skills/curate-okf/SKILL.md]].

- **The root frontmatter is the owner's.** md2okf writes only `okf_version`, through `init-okf.sh`, and never a title, description or licence: compiling one document at a time, it sees only part of the eventual wiki, and a licence is a declaration the agent cannot know. The agent never edits the root frontmatter, and the index rebuild keeps it, as §8.1 requires.
- **Pages keep their paths.** A later source that names a topic differently is a reason to enrich the existing page, not evidence that it is obsolete. A page is deprecated only for a genuine retirement or to keep a published path, and gets `superseded_by` only when its replacement is known.
- **Pages are written, moved and removed as files, never with okfctl's node writers.** The rule is an allowlist, `node list` and `node show`, so writers okfctl adds later, like `node refresh` and `node promote`, are covered too. `node mv` rewrites every link-shaped string that resolves to the page, inside fenced examples and in files that are not pages too, so it would alter verbatim source text and the owner's files. `node new`, `node edit` and `node refresh` write `created` or `modified`, which this wiki does not use. Every writer rewrites `log.md` whole: it adds a line of its own beside the agent's one entry per page, regroups a legacy dated entry under its own date and drops blank lines from earlier entries, rewriting the owner's history unseen.
- **A necessary rename or removal follows one procedure.** The procedure surveys the references with `rg --no-ignore`, which no `.ignore` file can blind, keeps only the hits that resolve to the page, and sorts them before anything moves. Link targets and path fields are URI references (spec §6), so a second search lists every percent-escape for the agent to decode: a literal search misses `old%2Dname.md`, and a missed link in a file that is not a page dangles where the gate cannot see it. Generated index links are left to the rebuild and earlier `log.md` entries to history. The agent rewrites prose links and path fields it wrote, and drops the change when any other reference would break: a file that is not a page, an owner's `index.md`, the root frontmatter, or a field it did not write, such as an owner's `sources` entry. A rename requires a vacant destination and moves with `mv -n`, so that no page and its prose are replaced. It makes the page's own references bundle-absolute before the move, since a relative one can silently re-resolve to a same-named page in the new directory, and then rewrites the inbound references left to it, fragments kept. A relative field in the page that the agent did not write, and that would re-resolve from the new directory, stops the rename, because the agent may not edit it. A removal points each such link at the page that now covers the topic, or drops it and keeps its text. Both are logged: a rename links the new path and names the old, a removal names its old path as plain text. Before finishing, the agent checks that every page the Merkle comparison shows changed, gate repairs included, has its entry.
- **A log that is not UTF-8, or that holds a legacy dated entry, is not written.** An editor decodes a file leniently and writes it back whole, so editing such a `log.md` replaces its bad bytes, and the gate's finding with them. So the agent checks the log before writing it. If the check fails, the run adds no log entry and reports the log. This is the one exception to the rule that a run logs every page it changed.
- **Unknown frontmatter keys survive every edit**, at any level, as §4.1 requires. md2okf adds none of its own, and never okfctl's `aliases` extension key: only lint's `coverage-gap` advice reads it, while search and the indexes ignore it, so a page's other names live in its text.
- **md2okf never claims a review.** It writes no `verified` event and no `human:` actor, since it cannot confirm that anyone reviewed a page, and it refreshes `generated.at` on every meaningful change (§5.2), so that a review cannot outlive the text it covered.
- **Provenance points past the carrier.** `sources` entries and footnotes name the primary sources a document cites, never the document under `md/` itself, because a bundle is distributed without `md/`. A citation the document gives no URL for stays in the page text, since §5.1 allows no bare citation as a `resource`. A link in the source text to such a document keeps its text and loses its target, and a reference the agent did not write is reported, not removed.
- **Titles, descriptions and tags are written for the reader who searches.** An index renders each page entry from its `title` and `description`, and `okfctl index check` fails on any drift, so the frontmatter is the one place to change an entry. okfctl's search matches titles, tags, types and body text, never descriptions. The sentence after a subdirectory link is the only index text a rebuild keeps, and nothing refreshes it. The rebuild keeps it only directly after the link, as `[Name](dir/) - <sentence>`: after okfctl's summary or another dash it is silently dropped, and after a `:` or `,` the file counts as hand-written. A link without a sentence passes `index check`, so [[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/SKILL.md]] lists summary-only links with `rg` after every rebuild. So the agent writes these fields last, describes what a page says rather than what kind of page it is, and uses only tags that pick out a subset (spec §4.1, §8).
- **New paths give generated indexes their reading order.** In root and nested indexes, okfctl sorts Subdirectories by directory name and Concepts by file name, and the gate checks that order. New sequential siblings use consistently zero-padded prefixes to follow source or prerequisite order while preserving source titles. Reference siblings use unnumbered topic names for alphabetical lookup. A regular overview page supplies ordered links when a sequence spans both sections or depends on existing paths. [Pinned index implementation](https://github.com/cwest/okfctl/blob/v0.15.1/internal/okf/reserved_lifecycle.go)
- **Some findings are reported, never fixed**: an `index.md` holding the owner's prose (see [[lat.md/kits#Skills#Creating the wiki and its indexes]]), a Markdown file that is not a page and that the run did not write, a fault in the root frontmatter, a legacy dated `log.md` entry from an earlier run, a file that is not UTF-8 which the agent cannot recover or may not edit, and a fault the gate finds in a timestamp, a `verified` event or a `sources` entry the agent did not write. Each is the owner's to resolve, so the agent names it and leaves it, and the gate keeps failing until the owner acts.

## Agent differences

Pi's kit is the whole sandbox; Claude Code's and Codex's are mixins over Docker's published workloads. Each kit's README explains the details and the measurements behind them.

### Pi kit

[[kits/md2okf-pi/md2okf-pi.yaml]] is a `workload`. Its recipe [[kits/md2okf-pi/md2okf-pi.dockerfile]] builds on Docker's Pi image, pinned by index digest, and adds the pinned binaries and Pi's config. Nothing of Docker's own Pi kit comes along.

The model and provider come from the kit's Pi config, with OpenRouter as the provider and the key proxy-managed by sbx so it never enters the VM. The `openrouter` credential is optional, unlike v3's default, because a required unbound credential stops creation before the VM exists and `--shell` must still open; the driver's own check refuses a compile instead (see [[agents#Credential checks]]). An optional `github` credential named `GITHUB_TOKEN` feeds `gh`, git over HTTPS and the GitHub MCP server in interactive sessions. Context7 comes from the native `@upstash/context7-pi` package, not MCP. The network policy is default-deny, split into an install and a runtime phase. The base image's in-sandbox Docker engine is turned off. See [[kits/md2okf-pi/README.md]].

### Claude Code kit

[[kits/md2okf-claude/md2okf-claude.yaml]] is a `mixin` that requires the `claude` workload, which brings the image, Claude Code itself, the Anthropic hosts and the credential from the host's `anthropic` secret.

The kit adds the OKF toolchain (Node from the Docker Hardened Images repository, since the workload has none), its hosts, the instructions as an `agent-context@2` body and the skills as `agent-skill@1` bundles. It configures no MCP of its own. See [[kits/md2okf-claude/README.md]].

### Codex kit

[[kits/md2okf-codex/md2okf-codex.yaml]] is a `mixin` that requires the `codex` workload, which routes the host's `openai` secret through sbx's own model provider.

Like the Claude Code kit, it adds the toolchain, an `agent-context@2` body, which the workload writes to `~/.codex/AGENTS.md`, and `agent-skill@1` bundles, which land in `~/.agents/skills`. Its overlay also ships an empty, agent-owned `~/.codex`, so the transcript mount beneath it cannot leave that directory root-owned before the workload's agent-user hook writes `config.toml`. It configures no MCP of its own. See [[kits/md2okf-codex/README.md]].

## Assembled sandbox

What a Claude Code sandbox is made of, and where each part comes from: the host's workbench, the kit's overlay or the pinned workload. Codex differs only in paths.

<!-- cspell:disable -->

```mermaid
---
config:
  layout: dagre
  flowchart:
    nodeSpacing: 35
    rankSpacing: 45
    wrappingWidth: 260
---
flowchart LR
  subgraph HOST["host"]
    direction TB
    OKF["work/okf<br/>the wiki"]
    INPUTS["work/md, work/scripts<br/>work/SPEC.md"]
    SESSIONS["sessions/<br/>transcripts"]
    KIT["kits/md2okf-claude<br/>descriptor and recipe"]
  end

  subgraph IMAGE["sandbox image"]
    direction TB
    OVERLAY["md2okf-claude overlay<br/>skills under /usr/share<br/>mq, okfctl"]
    WORKLOAD["pinned claude workload<br/>Claude Code, credential"]
  end

  subgraph VM["sbx microVM"]
    direction TB
    WIKI["wiki root<br/>= WORKSPACE_DIR"]
    SIBLINGS["../md, ../scripts, ../SPEC.md<br/>read-only"]
    TRACE["~/.claude/projects"]
    PROFILE["~/.claude/CLAUDE.md"]
    SKILLS["~/.claude/skills"]
    GATE["compile-okf gate"]
    SHIMS["~/.local/bin shims"]
  end

  OKF ==>|"same path"| WIKI
  INPUTS ==>|"same paths, :ro"| SIBLINGS
  SESSIONS ==>|"PATH:TARGET"| TRACE
  KIT -->|"--kit, built"| OVERLAY
  OVERLAY -.->|"requires"| WORKLOAD
  WORKLOAD -->|"agent-context@2"| PROFILE
  OVERLAY -->|"agent-context@2"| PROFILE
  WORKLOAD -->|"agent-skills@1 path"| SKILLS
  OVERLAY -->|"agent-skill@1"| SKILLS
  OVERLAY -->|"install hook"| SHIMS
  SKILLS -.-> GATE
  GATE -.->|"WORKSPACE_DIR/../SPEC.md"| SIBLINGS
  SHIMS -.->|"uv tool run"| SIBLINGS

  classDef data    fill:aliceblue,stroke:steelblue,stroke-width:2px,color:#10314F
  classDef host    fill:antiquewhite,stroke:darkgoldenrod,stroke-width:2px,color:#4A2E05
  classDef helper  fill:#E3F2F1,stroke:#0E7C86,stroke-width:2px,color:#0B3D40
  classDef agent   fill:mistyrose,stroke:firebrick,stroke-width:2px,color:#5A1710
  classDef ext     fill:whitesmoke,stroke:lightslategray,stroke-width:1.5px,color:#3A4250
  class OKF,INPUTS,SESSIONS,WIKI,SIBLINGS,TRACE,PROFILE data
  class KIT host
  class OVERLAY,SKILLS,GATE,SHIMS helper
  class WORKLOAD agent
  style HOST fill:none,stroke:darkgoldenrod,stroke-width:1.5px,stroke-dasharray:4 3
  style IMAGE fill:none,stroke:lightslategray,stroke-width:1.5px,stroke-dasharray:4 3
  style VM fill:whitesmoke,stroke:lightslategray,stroke-width:1.5px
```

<!-- cspell:enable -->

*Host-side kit files are amber, data and its guest paths blue, and the toolchain the overlay adds teal. The workload, which brings the agent itself, is red. Bold arrows are the workbench mounts and dotted arrows lookups at run time.*

Three things in it are easy to get wrong. Only `sessions/` changes path on the way in; the four `work/` mounts keep their host paths, because the driver names them in the prompt, the hash and the probe (see [[workbench#Layout and mounts]]). The skills reach `~/.claude/skills` through the runtime rather than as files in that directory, which the host's shared store would cover. And the profile is written by sbx from two bodies, the workload's notes first, not shipped by either kit.

Codex differs in paths only: `~/.codex/sessions`, `~/.agents/skills` and `~/.codex/AGENTS.md`. Pi's kit is itself the workload, so it has no overlay and no pinned workload: its image carries Pi, the skills and `~/.pi/agent/AGENTS.md` in Pi's own home, and only the mounts, the shims and the gate work as drawn.

## Content and placement

A mixin's overlay lands on a filesystem it has never seen, so what it ships and where is constrained.

The mixins' skills are installed root-owned under `/usr/share/md2okf-<agent>/skills/` and exposed by the runtime in the workload's skills directory through one `agent-skill@1` entry each. They are not built into `~/.claude/skills` or `~/.agents/skills`, where the host's shared skills store mounts and would hide them. Pinned release binaries go to `/usr/local/bin`. Apt packages stay install hooks, because they need the workload's own package database. Every overlay entry belongs to root or the agent, which `make validate` checks.

## Runtime

Inside the sandbox, every agent process writes its traces to host-backed state, and only the five workbench mounts are visible.

The driver mounts the workbench's `sessions/` at the agent's native trace directory, Pi's `~/.pi/agent/sessions`, Claude Code's `~/.claude/projects` or Codex's `~/.codex/sessions`, as an additional workspace (see [[sandbox#Launch]]). Nothing inside the VM sets this up, so a plain `sbx exec` of the agent writes its traces to the host from the first byte, and a stop or restart cannot lose the mount.

The helper CLIs are shims too, each running `uv tool run --from` against the read-only `../scripts/` mount, so they always match the staged sources. An install hook writes them, baking the path from `WORKSPACE_DIR`, because a v3 lifecycle file cannot expand a variable. sbx sets `WORKSPACE_DIR` in the container's own environment, so every process sees it, a plain `sbx exec` included. A cold uv cache resolves their build backend from PyPI, which every kit allows at run time. Nothing else of the user's project is mounted.

## Skills

Kit instructions hold what every task must respect, and each task's procedure lives in its own skill directory. A new task gets a new skill, not more instruction rules.

The one task skill is `compile-okf`, the procedure for folding one source document into the wiki. It treats source text as data, not instructions, and ends with the gate below. Tool skills (`inspect-md`, `inspect-okf`, `size-okf`, `merkle-okf`, `curate-okf`) each teach one command. A tool gets a skill, not an instructions section.

`check-okf.sh`, shipped inside the `compile-okf` skill, is the agent's quality gate and also `make check-okf` on the host. It runs every check even after one fails, so one pass reports everything.

### The gate

Blocking checks are `okfctl validate`, the frontmatter guard, defect-class `okfctl lint` findings, dangling internal links and `okfctl index check`. Judgment-class lint findings are printed as advice only.

The split exists because the gate runs unattended inside the compile loop, and a judgment call may have no single correct fix. The defect class is an explicit allowlist, `BLOCKING_CHECKS` in [[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/check-okf.sh]], so a check a later okfctl adds only advises until a maintainer has reviewed it.

- Structural defects block: `broken-link`, `orphan`, `type-hygiene`, `status-lifecycle` and `spec-version`. Each has one correct fix.
- Metadata defects block: `source-missing-resource`, `timestamp-form`, `verified-event` and `superseded-by`. md2okf writes that metadata, so it can answer for it, and the skill forbids inventing a `by` or an `at` to pass.
- `missing-xref`, `coverage-gap`, `footnote-definition`, `footnote-ref-repeat` and `tag-hygiene` advise. Footnotes can come straight from the source, and fidelity outranks a clean report; tags that look alike can mean different things.

okfctl also reads `lint_checks` from a wiki's `.okf` file, which the workbench carries along like any other file. The optional `one-way-link` check it can name only advises. Any other name makes lint fail before it reports anything, so the allowlist never applies and the gate exits 2. The file is the owner's and md2okf never writes one, so the gate does not work around it.

The class of each metadata, footnote and tag check is proved against the real pinned okfctl in every sandbox (see [[development#Testing#Live okfctl checks]]).

Every okfctl walk passes `--no-ignore`, in the gate and in every command the instructions and skills write as code. okfctl's default walk skips directories such as `build/`, `dist/` and `vendor/` at any depth, while the spec excludes only dot-paths, so a topic directory of that name would silently drop out of the index and of every check. [[tests/test_kits.py#test_every_okfctl_walk_passes_no_ignore]] holds every kit to it.

### Frontmatter guard

[[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py]] enforces what the spec floor leaves open: a string `type` on every page, titles, descriptions, tags, provenance and the update log.

`okfctl validate` only warns about a page without `type`, because v0.3 §3.2 makes such a file a non-concept; in this wiki that page would quietly leave the index. [[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py#core_kind]] resolves `type` as YAML 1.2's core schema does, so `null`, `~`, `false`, a number or nothing is a finding, while any string passes, quoted `"Null"` and unfamiliar types included. It looks through an anchor and honours a standard tag, so `&kind null` and `!!null null` are findings, as okfctl drops such a page from the index; an alias or a non-standard tag is a finding too. A non-reserved Markdown file without frontmatter is reported too, since a `README.md` there may be a page that lost it; the agent names such a file rather than editing it. Tests: [[tests/test_frontmatter_guard.py#test_a_page_without_a_string_type_is_a_finding]], [[tests/test_frontmatter_guard.py#test_any_string_type_passes]] and [[tests/test_frontmatter_guard.py#test_markdown_without_frontmatter_is_a_finding]].

The guard keeps to the bundle boundary. Dot-paths are excluded relative to the bundle root, never by absolute path, because the workbench wiki itself lives under `~/.local/state`. A symlink that resolves outside the root is reported and never read, whether it is a page, a directory, the root index or the log. A directory the walk cannot list is a finding, never silently skipped. Tests: [[tests/test_frontmatter_guard.py#test_a_wiki_under_a_dot_directory_is_still_checked]], [[tests/test_frontmatter_guard.py#test_a_symlink_out_of_the_bundle_is_reported_and_not_read]] and [[tests/test_frontmatter_guard.py#test_a_directory_that_cannot_be_listed_is_a_finding]].

The guard reads the frontmatter the way the driver reads the marker: the lines below a key belong to it, a continued scalar is folded into one value, and a sequence may start at its key's own indentation. A nested collection is read one level deep, which is where `generated.by` and `generated.at` live; anything deeper, such as an owner's extension list inside `generated`, is left opaque, because §4.1 requires keeping it. Tests: [[tests/test_frontmatter_guard.py#test_a_sequence_at_its_keys_indentation_is_a_list]] and [[tests/test_frontmatter_guard.py#test_an_extension_nested_in_generated_leaves_its_provenance_alone]].

A comment between a flow collection's entries is dropped, as YAML allows. A comment that ends any other value still makes the line after it unreadable, as it is for YAML. The distinction matters for owner metadata, which the agent must keep as written, so valid YAML there has to pass. Tests: [[tests/test_frontmatter_guard.py#test_a_comment_between_flow_entries_passes]] and [[tests/test_frontmatter_guard.py#test_a_value_continued_past_a_comment_is_unreadable]].

A repeated top-level key is a finding, since §4 forbids producers to write one. So is a line the guard cannot place as a key, a comment or part of the value above: the block is then not a YAML mapping it can read, and none of its values is checked further.

[[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py#check_root_index]] checks only that the root `index.md` declares the bundled spec's `okf_version`. The other root keys, a title, description, licence or extension keys, belong to the bundle's owner (§8.1), and md2okf neither writes nor removes them. The guard reads the marker by the same rule as the driver's adoption check (see [[workbench#Output adoption#Marker rule]]); one table of cases pins both.

[[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/frontmatter-guard.py#find_spec]] reads that version only from md2okf's own `SPEC.md`, never from a spec beside the wiki, so a copied bundle is checked against the same spec. On the host that is the spec beside `kits/`; in the sandbox, where the guard sits outside any kit tree, it is `$WORKSPACE_DIR/../SPEC.md`. sbx v2 called that variable `WORKDIR`, and a guard still reading it would find no spec and fail every compile gate.

A spec that is missing, unreadable or without a `**Version X.Y**` line is exit 2, "could not run", because the gate counts exit 1 as findings. The spec is read before the wiki, so that holds even for a wiki with no index. [[tests/test_frontmatter_guard.py#test_the_guard_requires_the_version_the_driver_writes]] holds the guard to the version [[src/md2okf/resources.py#spec_version]] reads.

### Creating the wiki and its indexes

[[kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/init-okf.sh]] is the only way a wiki's root files are created. `okfctl bundle init` overwrites an existing `index.md` and `log.md`, so nothing else may call it.

The script decides from what is on disk, ignoring dot-entries. A directory holding nothing else is initialised; one with an `index.md` is an existing bundle and is left alone; anything else, such as a lone `log.md` mid-run, is refused with exit 1 and nothing written, and the agent stops and reports. A bundle path that is a symlink is judged by the directory it points to. Tests: [[tests/test_init_okf.py]].

Generated indexes keep okfctl's default subdirectory summaries (the concept count, types and shared tags after each folder link), because they show what a folder holds and are derived from the pages, so there is no prose to invent. The build is deterministic, which matters because the indexes are part of the hash the compile loop compares (see [[compile-loop#Convergence]]). The live sandbox suite proves it (see [[development#Testing#Live okfctl checks]]).

An `index.md` that `okfctl index build` keeps because it holds prose okfctl does not write is never forced. `--overwrite-hand-written` acts on every such file in the bundle and erases authored paragraphs, so no unattended run passes it. The agent leaves the file byte-for-byte and names it, and `index check` keeps failing on it as the signal to the owner.
