#!/usr/bin/env bash
set -uo pipefail

# Create the wiki's root files with okfctl, but only in a directory that holds
# no wiki yet. The one way md2okf creates the bundle-root index.md and log.md.
#
# Usage: init-okf.sh [bundle]
#   bundle  wiki root (default: ., the workspace, which IS the wiki root)
#
# It decides from what is on disk, ignoring dot-entries, which are not part of
# the bundle (OKF §3.2):
#   nothing else there      run `okfctl bundle init`, exit 0
#   an index.md is there    an existing bundle: write nothing, exit 0
#   anything else           write nothing, exit 1 (e.g. a lone log.md mid-run)
#
# `okfctl bundle init` never checks for a bundle that is already there: it
# overwrites index.md and log.md, which would erase the owner's root metadata
# and the whole change history. That is why nothing else may call it.
#
# Exit codes:
#   0  initialised, or an existing bundle left as it is
#   1  refused: the directory holds something, but no index.md
#   2  usage or runtime error (bad path, okfctl missing, or init failed)

bundle="${1:-.}"

if ! command -v okfctl >/dev/null 2>&1; then
	echo "Error: 'okfctl' not found in PATH." >&2
	exit 2
fi

if [[ ! -d "${bundle}" ]]; then
	echo "Error: wiki bundle not found: ${bundle}" >&2
	exit 2
fi

if [[ -e "${bundle}/index.md" || -L "${bundle}/index.md" ]]; then
	echo "OK: ${bundle} is an existing bundle; nothing written."
	exit 0
fi

# A directory that cannot be listed is an error, never an empty one. -H follows
# the bundle path itself when it is a symlink: without it, find lists the link
# rather than the directory, finds nothing, and init would overwrite a log.md
# that is there.
if ! entry="$(find -H "${bundle}" -mindepth 1 -maxdepth 1 ! -name '.*' -print -quit)"; then
	echo "Error: could not list ${bundle}." >&2
	exit 2
fi
if [[ -n "${entry}" ]]; then
	echo "Error: ${bundle} is not empty and has no index.md; refusing to initialise (found ${entry})." >&2
	exit 1
fi

if ! okfctl bundle init "${bundle}"; then
	echo "Error: 'okfctl bundle init ${bundle}' failed." >&2
	exit 2
fi
