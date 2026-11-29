# sbx-releases 767: on-demand kit instructions are lost after compaction

[docker/sbx-releases#767](https://github.com/docker/sbx-releases/issues/767): kit instructions read through tool calls are not restored after context compaction, so the agent forgets them. Open enhancement, unassigned.

Filed 2026-10-26 and seen with OpenCode. It asks for a flag that turns off lazy loading, or for a second field that always goes into the profile. Its workaround is to put key information in the kit's `description`, which the `## Kits` entry shows in the profile.

## Effect on md2okf

While [[sbx-releases-878]] is open, Claude and Codex receive the OKF contract only on demand, so a turn that compacts its context can lose it even after reading it once.

This compounds [[sbx-releases-878]]: that issue keeps the contract out of the profile, and this one means a read of the per-kit file does not last. Neither kit's `description` carries an instruction today; it describes the kit. Putting "read the per-kit file before any task" there is the upstream workaround. md2okf has not adopted it.

## When it is fixed

If [[sbx-releases-878]] lands first, `delivery: inline` puts the contract in the profile, the context the agent keeps across compaction, and this page can go with it.

If this issue is resolved first, by a flag or a field that turns off lazy loading, prefer whichever of the two fixes sbx releases first. Adopt it under the same steps as [[sbx-releases-878#When it is fixed]], then remove both pages.
