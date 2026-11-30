# Upstream issues

Upstream GitHub issues md2okf still works around, one page each. A page leaves this folder in the change that resolves its issue here.

These are the graph's only forward-looking pages, kept at the maintainer's request; everything else in `lat.md/` describes the current state. Each page names the issue, its effect on md2okf, and what to change once it is fixed. Before working around an upstream error, check the tracker first, as the `debug-third-party` skill in [[AGENTS.md]] describes.

- [[sbx-releases-878]] — sbx 0.54.0 puts a mixin's `agent-context@2` body in a per-kit file, not in the agent's profile, so Claude Code and Codex do not load the OKF contract at startup. Open.
- [[sbx-releases-924]] — sbx 0.54.0's `sbx kit validate --offline` and `sbx kit inspect --offline` reject a v3 source kit, so `make validate` and CI check the kits with Buildx and a pinned kit-tck instead. Open.
