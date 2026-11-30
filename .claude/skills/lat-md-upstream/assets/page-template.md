# {{repo}} {{number}}: {{the defect, stated plainly}}

[{{owner}}/{{repo}}#{{number}}](https://github.com/{{owner}}/{{repo}}/issues/{{number}}): {{one-line defect}}. {{State}}.

## Status

{{One sentence on where the issue stands.}}

- **State:** {{open | fixed upstream, unreleased | fixed in vX.Y.Z, not yet adopted}}
- **Affects:** {{versions}}
- **Fixed in:** {{release | no fixing release confirmed}}
- **Filed:** {{YYYY-MM-DD}}
- **Last checked:** {{YYYY-MM-DD}}

## Impact

{{What breaks and in which components; what is unaffected; how it was reproduced.}}

## Workaround

{{Optional: delete if there is none. What we do instead, including held-back pins, linked to the narrowest symbols; why this shape; dated verification; the tests that cover it.}}

## Disabled tests

{{Optional: delete if there are none. One sentence, then a table of check | file; how a failure is reported; the signal that they pass again.}}

## Upstream

{{Optional: upstream's plan, related issues, which releases carry the fix.}}

## Rollback

{{One sentence: the evidence that proves the fix, which step 1 produces; do this in the change that adopts it, never before.}}

1. {{Adopt the fix: bump the version or lift the pin, then produce the evidence while the workaround and disabled tests are still in place. If it fails, stop and keep everything.}}
2. {{Optional: revert the workaround, each file and test block.}}
3. {{Optional: re-enable the disabled tests.}}
4. {{While this page exists, find its references (`lat refs` on its sections; `git grep -F` for `<owner>/<repo>#<number>` and for the page stem) and rewrite or remove each one. Delete this page and its index line, then run the checks, including `lat check`.}}
