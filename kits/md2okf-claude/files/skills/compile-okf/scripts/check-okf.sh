#!/usr/bin/env bash
set -uo pipefail

# Check an OKF wiki bundle with okfctl (https://github.com/cwest/okfctl) and the
# frontmatter guard that ships beside this script.
#
# Usage: check-okf.sh [bundle]
#   bundle  wiki root to check (default: ., the workspace, which IS the wiki root)
#
# Every check runs even after one fails, so a single pass reports everything
# there is to fix. Exit codes:
#   0  clean
#   1  findings
#   2  usage or runtime error (bad path, or a required tool is missing)
#
# The guard reads the expected okf_version from md2okf's own SPEC.md, never from
# a spec beside the bundle: the repository's (or the packaged copy) on the host,
# and the read-only `../SPEC.md` mount md2okf stages from it in the sandbox. So a
# bundle copied somewhere else — `cp -r okf /tmp/okf-check`, say, to try a
# negative case — is checked in place, against that same spec.
#
# What blocks and what only advises:
#   BLOCK   okfctl validate            OKF spec floor: frontmatter parses, every
#                                      concept and reserved file is UTF-8, and the
#                                      reserved files follow §8 and §9
#   BLOCK   frontmatter-guard.py       a string `type` on every page, and the wiki's
#                                      own frontmatter and log conventions
#   BLOCK   okfctl lint                defect checks only — see BLOCKING_CHECKS below
#   BLOCK   okfctl analyze             internal links that resolve to nothing
#   BLOCK   okfctl index check         a stale, hand-edited or wrong index.md
#   advise  okfctl lint                missing-xref, coverage-gap, tag-hygiene,
#                                      footnote-definition and footnote-ref-repeat,
#                                      printed not enforced
#
# The lint split is deliberate. A defect has one correct fix; a judgment finding
# may not, and this gate runs unattended inside the compile loop. The list is an
# allowlist, so a check a new okfctl adds only advises until someone decides it
# should block.
#
# Every okfctl walk passes --no-ignore. okfctl's own default skips directories
# such as build/, dist/ and vendor/ at any depth, but the spec excludes only
# dot-paths (§3.2), so a topic directory with one of those names is part of the
# wiki and must be checked like any other.

# Lint checks that fail the gate. Everything else okfctl lint reports is printed
# as advice. Keep in sync with the curate-okf skill.
BLOCKING_CHECKS='["broken-link","orphan","type-hygiene","status-lifecycle","spec-version",'\
'"source-missing-resource","timestamp-form","verified-event","superseded-by"]'

script_dir="$(CDPATH='' cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
guard="${script_dir}/frontmatter-guard.py"

bundle="${1:-.}"

for tool in okfctl jq python3; do
	if ! command -v "${tool}" >/dev/null 2>&1; then
		echo "Error: '${tool}' not found in PATH." >&2
		exit 2
	fi
done

if [[ ! -d "${bundle}" ]]; then
	echo "Error: wiki bundle not found: ${bundle}" >&2
	exit 2
fi

if [[ ! -f "${guard}" ]]; then
	echo "Error: frontmatter guard not found: ${guard}" >&2
	exit 2
fi

status=0

# 1. OKF spec floor. Deliberately without --strict: a floor violation fails
# regardless, while git drift stays advisory — okf/ is gitignored, so on the
# host every node looks drifted and --strict would be pure noise.
echo "== okfctl validate =="
if ! okfctl validate --no-ignore "${bundle}"; then
	status=1
fi

# 2. The conventions okfctl's floor deliberately does not encode.
echo
echo "== frontmatter guard =="
python3 "${guard}" "${bundle}"
guard_status=$?
if [[ "${guard_status}" -eq 2 ]]; then
	exit 2
elif [[ "${guard_status}" -ne 0 ]]; then
	status=1
fi

# 3. Curation health. One lint run feeds both the defect gate and the advice,
# so the two can never disagree about what was found.
echo
echo "== okfctl lint =="
lint_json="$(okfctl lint --json --no-ignore "${bundle}")"
lint_status=$?
if [[ "${lint_status}" -ne 0 ]] || [[ -z "${lint_json}" ]]; then
	echo "Error: could not read 'okfctl lint --json --no-ignore ${bundle}'." >&2
	exit 2
fi

# Parse before counting: jq prints nothing on invalid JSON, and [[ "" -eq 0 ]]
# is true, so an unreadable report would otherwise pass as "no findings".
if ! jq -e 'type == "array"' <<<"${lint_json}" >/dev/null; then
	echo "Error: 'okfctl lint --json --no-ignore ${bundle}' did not print a JSON array." >&2
	exit 2
fi

if [[ "$(jq 'length' <<<"${lint_json}")" -eq 0 ]]; then
	echo "OK: no lint findings"
else
	jq -r --argjson blocking "${BLOCKING_CHECKS}" \
		'.[] | (if (.check | IN($blocking[])) then "BLOCK " else "advise " end) + .message' \
		<<<"${lint_json}"
	if ! jq -e --argjson blocking "${BLOCKING_CHECKS}" \
		'[.[] | select(.check | IN($blocking[]))] | length == 0' \
		<<<"${lint_json}" >/dev/null; then
		echo "okfctl lint: blocking finding(s) above" >&2
		status=1
	fi
fi

# 4. Links that resolve to nothing. Not the same question as lint's broken-link,
# which only fires when a node of the same basename exists somewhere else to
# suggest: that one asks "is this path wrong", this one asks "does this link go
# anywhere". A link to a page nobody has written is silent in lint.
#
# This walks concept nodes only — index.md and log.md are reserved files, not
# nodes, so a bad link in an index is invisible here. Step 5 is what covers
# those: an index that points at a missing page cannot be one `index build`
# would have written.
echo
echo "== dangling links =="
analyze_json="$(okfctl analyze --json --no-ignore "${bundle}")"
analyze_status=$?
if [[ "${analyze_status}" -ne 0 ]] || [[ -z "${analyze_json}" ]]; then
	echo "Error: could not read 'okfctl analyze --json --no-ignore ${bundle}'." >&2
	exit 2
fi

dangling="$(jq -r '.coverage_gaps.dangling_links[]? | "dangling-link: \(.from) -> \(.target)"' \
	<<<"${analyze_json}")"
jq_status=$?
if [[ "${jq_status}" -ne 0 ]]; then
	echo "Error: could not parse 'okfctl analyze --json --no-ignore ${bundle}'." >&2
	exit 2
fi

if [[ -n "${dangling}" ]]; then
	echo "${dangling}"
	status=1
else
	echo "OK: no dangling internal links"
fi

# 5. The reserved index.md files are generated, never hand-written. This fails
# closed on a stale index (a page added without a rebuild), on a hand-edited
# one, and on an index entry pointing at a page that does not exist. Regenerate
# with `okfctl index build --no-ignore`. An index.md that build keeps because it
# holds prose okfctl does not write keeps failing here: that is the signal to
# the wiki's owner, and no unattended run may force a rebuild over it.
echo
echo "== index check =="
if ! okfctl index check --no-ignore "${bundle}"; then
	status=1
fi

echo
if [[ "${status}" -eq 0 ]]; then
	echo "OK: ${bundle} passes every check."
else
	echo "FAIL: ${bundle} has findings above." >&2
fi
exit "${status}"
