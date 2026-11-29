# Workbench

The fixed host directory tree, one per agent under `$XDG_STATE_HOME/md2okf/<agent>`, that every run is staged through, in [[src/md2okf/workbench.py]].

## Why a fixed workbench

sbx fixes a sandbox's mounts when it is created. A fixed staging tree lets one long-lived sandbox per agent serve every run, whatever inputs and `-o` it is given.

Runs differ only in the contents of the mount roots, never in the roots themselves. So a different input folder or output directory never forces a rebuild, and the kit's agent instructions can rely on one sibling layout: the wiki as the workspace, with `../md/`, `../scripts/` and `../SPEC.md` beside it.

## Layout and mounts

[[src/md2okf/workbench.py#Workbench#mounts]] returns the five `sbx run` mounts in a fixed order. The order is part of the sandbox fingerprint.

1. `work/okf`, read-write: the wiki, and the agent's working directory.
2. `work/md`, read-only: this run's staged documents.
3. `work/scripts`, read-only: the four helper CLI projects.
4. `work/SPEC.md`, read-only: the bundled OKF spec.
5. `sessions`, read-write: the agent's transcripts, the only persistent state inside the sandbox. It is mounted at the agent's own trace directory (`trace_target` on [[src/md2okf/agents.py#Agent]]), not at its host path; the other four keep their host paths.

No read-write mount contains a read-only one: `work/` itself is never mounted, so the agent cannot reach around a read-only mount through a writable parent. [[src/md2okf/workbench.py#Workbench#ensure_roots]] creates the roots before the first `sbx run`, because sbx cannot mount a missing path. After that it never replaces them.

## Run lock

[[src/md2okf/workbench.py#lock]] serialises every md2okf run for a user, across all agents, with a non-blocking `flock`. A second run is refused at once rather than queued.

- The path is per uid in `/tmp`, not under `XDG_STATE_HOME`: two shells with different state homes must still race on the same lock.
- The file sits in a world-writable directory, so it is opened with `O_NOFOLLOW` and then checked with `fstat`. A symlink, a non-regular file or a file owned by someone else is refused, never unlinked.
- One lock covers every agent, because two agents mirroring into one `-o` would need output locking that md2okf does not attempt.
- `survive_exec` makes the descriptor inheritable, so an interactive session that replaces the process with `execvp` keeps the lock until it exits. Every other caller keeps the default close-on-exec.

Tests: [[tests/test_workbench.py#test_lock_is_non_blocking_and_exclusive]] for exclusivity, [[tests/test_workbench.py#test_lock_can_survive_process_replacement]] and [[tests/test_workbench.py#test_lock_is_close_on_exec_by_default]] for descriptor inheritance, and [[tests/test_workbench.py#test_lock_refuses_a_symlinked_lock_path]], [[tests/test_workbench.py#test_lock_refuses_a_lock_path_that_is_not_a_regular_file]] and [[tests/test_workbench.py#test_lock_refuses_a_lock_file_owned_by_someone_else]] for the untrusted path.

## Staging

Staging happens in two steps: the tooling and spec on every sandbox ensure, then the run's own documents and wiki once the sandbox is ready.

[[src/md2okf/workbench.py#stage_tooling]] stages the helper CLIs and the spec at the start of [[src/md2okf/workbench.py#ensure_sandbox]], interactive sessions included, so the sandbox never sees an empty scripts mount. It is the only step that writes `work/scripts` and `work/SPEC.md`, so a compile copies the CLIs once.

[[src/md2okf/workbench.py#restage]] runs only after the ensure, including its credential check, has succeeded. It stages the documents into `work/md` and mirrors `-o` into `work/okf`, so an existing wiki is continued rather than restarted. A run refused at the ensure therefore leaves the previous run's documents and wiki in the workbench.

Tests: [[tests/test_workbench.py#test_ensure_sandbox_stages_tooling_for_every_caller]] and [[tests/test_workbench.py#test_ensure_sandbox_restages_tooling_when_reusing]] for the tooling step, [[tests/test_workbench.py#test_restage_leaves_the_staged_tooling_alone]] for the boundary between the two, and [[tests/test_cli.py#test_a_compile_stages_the_helper_clis_once]] for a whole compile.

[[src/md2okf/workbench.py#stage_clis]] copies only each project's `pyproject.toml` and `src/`, the same subset the wheel ships. A project's `.venv`, caches, tests and lockfile never reach the sandbox.

[[src/md2okf/workbench.py#rewrite_spec]] rewrites `work/SPEC.md` in place, truncating and writing rather than renaming over it, because the bind mount is tied to the file's inode. Because the tooling step calls it on every ensure, even `--shell` and `--agent` never see an empty spec.

## Output adoption

[[src/md2okf/workbench.py#is_adoptable_output]] answers "may md2okf overwrite this folder?" before any work starts. Anything it cannot prove adoptable is refused with exit 2.

Mirroring out propagates deletions, so a wrong `-o` would delete the user's files. Adoption is therefore proved, never guessed:

- A missing or empty directory is adoptable. Tests: [[tests/test_workbench.py#test_missing_output_is_adoptable]] and [[tests/test_workbench.py#test_empty_output_is_adoptable]].
- A non-empty directory is adoptable only as a bundle root of the bundled spec's OKF version: its root `index.md` declares `okf_version` exactly once, as a top-level key, with exactly the version [[src/md2okf/resources.py#spec_version]] reads from `SPEC.md`. Tests: [[tests/test_workbench.py#test_output_declaring_the_spec_version_is_adoptable]], [[tests/test_workbench.py#test_output_of_another_okf_version_is_refused_with_the_value_it_declares]] and [[tests/test_workbench.py#test_output_with_bare_index_md_is_not_adoptable]].
- Other root keys may sit beside the marker. §8.1 lets the owner add a title, description, licence and extension keys, and requires a producer that regenerates `index.md` to keep them. No top-level key may be written twice, since §4 forbids it and okfctl cannot parse such a block. Tests: [[tests/test_workbench.py#test_output_with_curated_root_metadata_is_adoptable]] and [[tests/test_workbench.py#test_any_duplicate_top_level_key_is_refused]].
- A symlink is never adoptable, including a dangling one that would otherwise read as missing. Tests: [[tests/test_workbench.py#test_output_that_is_a_symlink_is_not_adoptable]] and [[tests/test_workbench.py#test_output_that_is_a_dangling_symlink_is_not_adoptable]].

md2okf writes one OKF version, so a wiki of any other, such as a `"0.2"` bundle from an earlier release, is refused rather than migrated. The check runs in [[src/md2okf/cli.py#_resolve_inputs]], before the workbench, the sandbox or any staging, so a refusal changes nothing, and `--dry-run` refuses the same way. [[src/md2okf/workbench.py#Adoption]] carries every marker value the index declares and every repeated key, so the message names what it saw, e.g. `declares okf_version "0.2"; md2okf writes OKF 0.3 only`. Tests: [[tests/test_cli.py#test_an_output_of_another_okf_version_is_refused_before_anything_runs]] and [[tests/test_cli.py#test_an_ambiguous_root_index_is_refused_naming_what_it_saw]].

This is a different question from whether a sandbox may be replaced (see [[sandbox#Create or reuse]]).

### Marker rule

[[src/md2okf/workbench.py#_parse_simple_frontmatter]] reads the marker without a YAML dependency, by the same rule as the kit's frontmatter guard, which runs in the sandbox and cannot import md2okf.

- The block ends at a line that is exactly `---`, so an indented `---` inside a block scalar does not end it.
- Only unindented keys count: a marker present only as a nested key is no marker. The lines below a key belong to it, and a scalar continued on them is folded into one value, as YAML folds it: `0.3` continued by an indented `beta` declares `"0.3 beta"`, as okfctl reads it too. Test: [[tests/test_workbench.py#test_a_continued_marker_is_refused_with_its_whole_value]].
- A sequence may start at its key's own indentation (`x-owners:` then `- docs-team`), as YAML allows; it is not a stray top-level item.
- An inline comment is not part of the value, and matching quotes are removed. Inside a flow collection written over several lines, a comment between entries ends only its own line, as YAML allows, so an owner's commented `x-owner: { … }` beside the marker is read whole. Anywhere else a comment ends the value.
- A marker the reader cannot determine is never accepted: a block scalar, a nested value, an anchor or tag before it, or a scalar continued past a comment.
- A duplicate top-level key, the marker or any other, is ambiguous, since §4 forbids producers to write one. The driver refuses adoption and names the key; the guard reports a finding.
- An unindented line that is neither a key, a comment nor part of the value above means the block is not a YAML mapping. The driver refuses adoption; the guard reports the line and trusts no value of that block.

One table of cases, [[tests/okf_marker_cases.py#marker_cases]], pins the rule in both suites, through [[tests/test_workbench.py#test_the_shared_marker_rule]] for this reader and [[tests/test_frontmatter_guard.py#test_the_shared_marker_rule]] for the guard (see [[lat.md/kits#Skills#Frontmatter guard]]). Change either reader with the other in view.

## Path safety

Two checks keep a run from reading through links or eating its own output, both decided before work starts.

[[src/md2okf/workbench.py#reject_if_unsafe]] refuses a symlink or special file (device, socket, FIFO) as an input, a mirrored entry or a helper CLI file. Mirroring never creates or follows a symlink.

[[src/md2okf/workbench.py#has_concept_page]] reads the agent's wiki after every turn, before mirror-out can refuse what it holds. The workspace mount accepts a FIFO from the guest, and a read of one with no writer never returns. So [[src/md2okf/workbench.py#_read_regular_text]] opens without following a link or waiting, and reads only when the open descriptor is a regular file. Tests: [[tests/test_workbench.py#test_a_fifo_the_agent_left_is_skipped_without_blocking]] and [[tests/test_workbench.py#test_a_symlinked_page_is_not_followed]].

[[src/md2okf/workbench.py#check_no_overlap]] refuses when any two of the inputs, the spec, the output and the workbench resolve to the same path or nest. Otherwise an output inside an input would be compiled as input, or copied into itself.

## Mirror failure recovery

What `-o` holds after a run stops early depends on whether it stopped during an agent turn or during the copy out. The copy is not atomic.

[[src/md2okf/workbench.py#sync_children]] clears the destination's children first and then copies the source in place. So:

- **Stopped during an agent turn** (Ctrl-C, or a failed turn): nothing is copied for that turn. `-o` keeps the last completed pass, or its pre-run content if no pass completed. The workbench wiki may hold the agent's partial work. Tests: [[tests/test_compile.py#test_ctrl_c_mid_stream_does_not_mirror_a_partial_iteration]] and [[tests/test_compile.py#test_exit_zero_with_a_protocol_failure_fails_and_mirrors_nothing]].
- **Stopped during the copy** (Ctrl-C, or an error such as a full disk): `-o` may be incomplete, with old files already removed. The workbench wiki holds the completed pass.

A failed copy raises `MirrorError`. [[src/md2okf/workbench.py#mirror_out]] puts the workbench path in the message itself rather than only on an attribute, because the message is what every caller prints. Tests: [[tests/test_workbench.py#test_mirror_out_failure_names_the_workbench_path]] and [[tests/test_compile.py#test_a_real_mirror_out_failure_names_the_recovery_path_end_to_end]].

A Ctrl-C cannot tell the two cases apart from where it is caught in [[src/md2okf/cli.py#main]]. Its message says `-o` holds the last completed pass and the workbench copy may be partial, which is true only for the first case.

To recover, save the workbench wiki before running again. The next compile mirrors `-o` into the workbench, which replaces the workbench copy, so an incomplete `-o` would overwrite the complete one.
