# okfctl 330: node commands rebuild indexes without --no-ignore

[cwest/okfctl#330](https://github.com/cwest/okfctl/issues/330): `node new|mv|rm|edit` rebuild the indexes with the default walk, dropping a `build/` link and its sentence. Open.

## Status

Filed by md2okf; still open, with no reply, when the kits moved to 0.15.0, which still reproduces it.

- **State:** open
- **Affects:** okfctl 0.14.0 and 0.15.0 (the kits' pin)
- **Fixed in:** no fixing release confirmed
- **Filed:** 2026-12-14
- **Last checked:** 2026-12-14

## Impact

Each of the four node writers ends with an index rebuild that skips `build/`, `dist/` and other derived directory names, and none takes `--no-ignore`.

In a wiki with a topic named like that, a change anywhere else drops the topic's link from its parent index, together with the directory sentence the agent wrote after it (see [[lat.md/kits#Kits#Authoring rules]]). The explicit `okfctl index build --no-ignore` afterwards restores the link without the sentence, and `index check` passes, so the gate cannot see the loss. Reproduced on 0.14.0 and 0.15.0 with all four verbs, by the script in the issue.

## Workaround

The agent never runs a node writer: pages are written, moved with `mv -n` and removed with `rm`, after a reference survey, and only `node list` and `node show` stay allowed.

The rule and both procedures live in [[kits/md2okf-pi/files/home/.pi/agent/skills/curate-okf/SKILL.md]] and its Claude Code and Codex copies, under "Limits", "Renaming a page" and "Removing a page". The writers had other costs this wiki avoids too (`created` and `modified` keys, their own log lines, regrouped legacy log entries), so the workaround also stands on its own.

## Rollback

The evidence is the issue's script passing with `--no-ignore` on the okfctl release that adopts the fix. Even then, decide whether the writers' other costs still rule them out.

1. Raise the okfctl pin in every kit recipe, then run the issue's reproduction with `--no-ignore` on each verb. If the `build/` line changes, stop and keep everything.
2. Only if the writers are wanted back: restore `node mv` in the rename procedure of all three `curate-okf` copies, with `--no-ignore`. Narrow the "Never run" bullet in "Limits" to what still applies, and bring back the log check before each writer.
3. While this page exists, find its references (`lat refs` on its sections; `git grep -F` for `cwest/okfctl#330` and for `okfctl-330`) and rewrite or remove each one. Delete this page and its index line, then run `make lint`, including `lat check`.
