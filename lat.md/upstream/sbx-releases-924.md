# sbx-releases 924: offline kit validation rejects v3 source kits

[docker/sbx-releases#924](https://github.com/docker/sbx-releases/issues/924): sbx v0.54.0's `sbx kit validate --offline` and `sbx kit inspect --offline` stop on a local v3 source kit. Open.

## Status

Open and unassigned upstream; an enhancement request with no reply yet.

- **State:** open, auto-routed for triage.
- **Affects:** sbx 0.54.0, the commit md2okf's floor ships (`4bec4a5c`).
- **Fixed in:** no fixing release confirmed; v0.54.1 fixes only macOS secrets, and the v0.55.0 candidates have no notes.
- **Filed:** 2026-11-30.
- **Last checked:** 2026-11-30.

## Impact

md2okf cannot check its kits with sbx's own loader, so `make validate` and CI's `validate-kit` job carry a second toolchain beside sbx.

Every md2okf kit is a v3 source kit (see [[kits]]). On sbx 0.54.0, `sbx kit validate --offline` and `sbx kit inspect --offline` reject each of the three with "is a v3 source kit and this load path has no kit builder configured", reproduced on 2026-11-30 with no daemon. Only v2 kits get the offline check.

The cost is maintenance, not correctness:

- **A second pin.** kit-tck must match the kit spec the sbx floor bundles, so raising [[SBX_VERSION]] to a release with a newer spec also moves kit-tck's version and checksum (step 5 of "The sbx minimum" in [[CONTRIBUTING.md]]).
- **A second download in CI.** The `validate-kit` job installs kit-tck by checksum next to sbx.
- **A second loader.** kit-tck judges the artifact by the spec, not by the code sbx runs at create, so the two could disagree.

Users are unaffected: sbx builds a local source kit itself during sandbox creation.

## Workaround

[[scripts/validate-spec.sh]] builds each kit with `docker buildx` into a local OCI layout and checks it with `kit-tck validate --layout`, at the kit-tck version the sbx floor's spec pins.

- **The build.** One `docker-container` Buildx builder, both platforms, `--output type=oci`. The kit frontend in each descriptor's `# syntax=` line validates the descriptor before it builds anything.
- **The pin.** `KIT_TCK_VERSION` in the script, which refuses any other kit-tck, and the "Install kit-tck" step of the `validate-kit` job in [[.github/workflows/ci.yml]], which downloads it by checksum.

Why this shape: it checks the artifact sbx would load, and it needs neither `sandboxd` nor a sign-in, so it runs on the host, in a sandbox and in CI. The issue's second request, reading an existing OCI layout, would let the script keep this build and swap only the checker.

Not part of the workaround, and kept whatever #924 brings:

- **Overlay ownership.** The script's own check that a mixin ships nothing owned by anyone but root and the agent reads the built layout, which sbx does not check.
- **Workload inspection.** `kit-tck inspect --descriptor` reads Docker's published workloads by registry digest ("The pinned workloads" in [[CONTRIBUTING.md]], both mixin READMEs). #924 covers only local kits.

There are no unit tests: `make validate` is itself the check, and CI runs it for both architectures.

## Upstream

The request names two routes, and either would let the script drop kit-tck for local kits.

1. **Source directory.** `--offline` builds the kit with a reachable BuildKit builder, such as the local Docker Engine's, then loads it with the same checks as sandbox creation.
2. **OCI layout.** `--offline` reads the output of `docker buildx build --output type=oci,dest=…,tar=false`. This is the better fit for md2okf, which already builds that layout and checks its ownership.

Context in the issue: [docker/sbx-releases#685](https://github.com/docker/sbx-releases/issues/685) brought the offline check for v2 kits in v0.49.1. [docker/sbx-releases#829](https://github.com/docker/sbx-releases/issues/829) records that a v2 kit validating alone says nothing about how it composes with a v3 workload. md2okf covers composition with `make test-sandbox` either way.

## Rollback

Do this in one change, never before, and only once the new release's `sbx kit validate --offline` checks every md2okf kit and fails a broken one.

1. **Adopt the fix.**
   - Raise [[SBX_VERSION]] to that release by "The sbx minimum" checklist in [[CONTRIBUTING.md]], unless it is already there.
   - Prove it, with the workaround still in place. With `sandboxd` stopped and no sign-in, run `sbx kit validate --offline` and `sbx kit inspect --offline` on each built layout (route 2) or kit directory (route 1), for both platforms. A deliberately broken descriptor must fail. Stop here and keep everything if either does not hold.
2. **Revert the workaround.**
   - In [[scripts/validate-spec.sh]], replace `kit-tck validate --layout` with `sbx kit validate --offline`. Delete `KIT_TCK_VERSION` and its two checks, and make a missing `sbx` an error rather than a note. Keep the Buildx build and the ownership check on route 2. On route 1, keep the layout export only for the ownership check.
   - In [[.github/workflows/ci.yml]], delete the "Install kit-tck" step and its comment. The job already installs sbx.
   - Drop the kit-tck version from step 5 of "The sbx minimum" in [[CONTRIBUTING.md]], and the kit-tck download from the CI instructions in `.coderabbit.yaml`.
   - kit-tck stays a host tool for `kit-tck inspect --descriptor` on published workloads unless the release's `sbx kit inspect --offline` also reads a registry reference. If it does, move "The pinned workloads", both mixin READMEs and step 1 of [[sbx-releases-878#Rollback]] (while that page exists) to it too.
3. **Clean up.**
   - While this page exists, run `lat refs` on its sections, and `git grep -F` for `docker/sbx-releases#924` and for `sbx-releases-924`. Rewrite each reference to describe the sbx check, including [[lat.md/development#Development#Testing]], the intro of [[kits]], AGENTS.md ("Commands", "Always validate the sandbox kits before finishing"), CONTRIBUTING.md ("Validate the kits before you finish"), the `validate` comment in the [[Makefile]] and the docstring of [[tests/test_kits.py]].
   - Delete this page and its index line.
   - Then run `make validate`, `make lint` (which runs `lat check`) and `make test-md2okf`.
