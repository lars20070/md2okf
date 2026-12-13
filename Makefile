# md2okf — developer task runner.
#
# Pi runs in one runtime: the Docker Sandbox (sbx) kit under kits/md2okf-pi/, which
# owns the only copy of the agent config (see AGENTS.md).
#
# Tool overrides (defaults suit local dev; CI overrides only MARKDOWNLINT):
#   MARKDOWNLINT  markdownlint-cli2 launcher. Local: the brew-installed command.
#                 CI: `npx --yes markdownlint-cli2` (no global install needed).
#   RUFF          ruff launcher. Ephemeral and pinned, so it belongs to no
#                 project; the pin matches the sandbox (kits/md2okf-*/md2okf-*.yaml).
#   PYTEST        pytest launcher. Default: web2md. Prefer the per-project
#                 targets (`test-web2md`, `test-clis`) which pass `-c`.
#   YAMLLINT      yamllint launcher. Repo-wide (YAML lives outside the Python
#                 projects), so ephemeral and pinned like ruff.
#   CSPELL        cspell launcher. Local and CI: `npx --yes cspell`.
#   LAT           lat.md launcher, for `lat check` on the lat.md/ knowledge graph.
#                 Local and CI: `npx --yes lat.md@0.13.14`, pinned so a new lat
#                 release cannot change what passes. `make lint LAT=lat` uses a
#                 global install instead.
MARKDOWNLINT ?= markdownlint-cli2
RUFF ?= uv tool run ruff@0.17.7
PYTEST ?= uv run --project extras/web2md --group test pytest -c extras/web2md/pyproject.toml
YAMLLINT ?= uv tool run yamllint@1.38.0
CSPELL ?= npx --yes cspell
LAT ?= npx --yes lat.md@0.13.14

# A venv is not portable across platforms, and a direct-mode sandbox shares this
# tree with the macOS host, so Linux gets its own environment directory and the
# default .venv/ stays macOS-only (see AGENTS.md). Relative on purpose: each of
# the seven uv projects then gets its own, where an absolute path would collapse
# them into one shared environment. `?=` so an explicit setting still wins.
ifeq ($(shell uname -s),Linux)
export UV_PROJECT_ENVIRONMENT ?= .venv-linux
endif

.DEFAULT_GOAL := lint
.PHONY: lint prompts check-okf validate test test-web2md test-clis test-md2okf \
	install-clis install dist test-sandbox scrape

# Lint tracked Markdown, JSON, YAML, and shell, spell-check owned Markdown, lint
# Python, validate the lat.md/ knowledge graph, and check that VERSION agrees
# with both CHANGELOG.md's latest release and every subproject's declared
# version (scripts/sync-versions.sh --check), and that every kit carries the
# instructions templates/system-prompt.md renders (scripts/render-prompts.py
# --check; `make prompts` writes them).
# Driving every check off `git ls-files` means a newly added file is covered the
# moment it is tracked, rather than when someone remembers to extend a
# hand-maintained list here.
#
# Exclusions, all deliberate:
#   md/                generated Marker book output — large, and linted manually
#                      (see README), not here.
#   .claude/, .cursor/ agent-tool config rather than project documentation. The
#                      skill files are written to their tools' own conventions
#                      (front matter, no H1), which markdownlint reads as errors.
#   SPEC.md            upstream OKF spec, not project prose.
#   CLAUDE.md          one-line `@AGENTS.md` pointer, not a document.
#   .agents/skills/lat-md/, .codex/skills/lat-md/
#                      the lat-md skill `lat init` writes for Codex and Pi: vendored
#                      tool output (a later `lat init` replaces it), not ours to
#                      restyle. Claude's copy is already under .claude/.
# cspell runs on owned Markdown only (same exclusions as markdownlint).
#
# ruff runs once per tracked subproject rather than once over the tree, because
# each project carries its own [tool.ruff]. Deriving the list from tracked
# pyproject.toml files means a new subproject is linted the moment it is added.
# The bare 'pyproject.toml' pattern adds the root md2okf project alongside the
# '*/pyproject.toml' subprojects; its own [tool.ruff] scopes that walk away
# from md/, okf/, and everything else that isn't its source. That exclude
# also covers scripts/, so scripts/render-prompts.py, which belongs to no
# project, is named on a line of its own; an explicit path is still linted.
#
# `lat check` validates lat.md/: wiki links into the code, the `# @lat:`
# back-references in src/md2okf/, index files and section leading paragraphs.
# It is the one check here that reads the working tree rather than
# `git ls-files`. The tracked lat.md/*.md pages also go through markdownlint
# and cspell above.
lint:
	git ls-files -z -- '*.md' ':!md/' ':!.claude/' ':!.cursor/' ':!CLAUDE.md' ':!SPEC.md' ':!tmp/*' \
		':!.agents/skills/lat-md/' ':!.codex/skills/lat-md/' \
		| xargs -0 $(MARKDOWNLINT)
	git ls-files -z -- '*.json' | xargs -0 -n1 jq empty
	git ls-files -z -- '*.yaml' '*.yml' | xargs -0 $(YAMLLINT)
	git ls-files -z -- '*.sh' | xargs -0 shellcheck
	git ls-files -z -- '*.md' ':!md/' ':!.claude/' ':!.cursor/' ':!CLAUDE.md' ':!SPEC.md' ':!tmp/*' \
		':!.agents/skills/lat-md/' ':!.codex/skills/lat-md/' \
		| xargs -0 $(CSPELL) --no-progress
	git ls-files -- 'pyproject.toml' '*/pyproject.toml' | xargs -n1 dirname | xargs $(RUFF) check
	$(RUFF) check scripts/render-prompts.py
	$(LAT) check
	if [ ! -f VERSION ]; then \
		echo "lint: VERSION is missing" >&2; exit 1; \
	fi; \
	repo_version="$$(grep -m1 -oE '[0-9]+\.[0-9]+\.[0-9]+' VERSION)"; \
	if [ -z "$$repo_version" ]; then \
		echo "lint: could not find X.Y.Z in VERSION" >&2; exit 1; \
	fi; \
	changelog_version="$$(grep -m1 -oE '^## \[[0-9]+\.[0-9]+\.[0-9]+\]' CHANGELOG.md | grep -oE '[0-9]+\.[0-9]+\.[0-9]+')"; \
	if [ -z "$$changelog_version" ]; then \
		echo "lint: could not find a ## [X.Y.Z] release heading in CHANGELOG.md" >&2; exit 1; \
	elif [ "$$repo_version" != "$$changelog_version" ]; then \
		echo "lint: VERSION is $$repo_version but CHANGELOG.md's latest release is $$changelog_version" >&2; \
		exit 1; \
	fi
	./scripts/sync-versions.sh --check
	uv run --script scripts/render-prompts.py --check
	@echo "All lint checks passed."

# Render templates/system-prompt.md into the three kits: Pi's AGENTS.md and
# the agent-context@2 body of each mixin descriptor. The output is committed,
# so a kit stays complete without this step; `make lint` fails while one is
# stale.
prompts:
	uv run --script scripts/render-prompts.py

# Check the generated okf/ wiki with okfctl (https://github.com/cwest/okfctl)
# and the frontmatter guard, using the same script the agent runs inside the
# sandbox — one implementation, two call sites. Needs okfctl on PATH:
# `brew install cwest/tap/okfctl`. Kept out of `make lint` because okf/ is
# generated output and gitignored — this is a host-side developer command,
# not part of the source-tree lint or CI.
check-okf:
	kits/md2okf-pi/files/home/.pi/agent/skills/compile-okf/scripts/check-okf.sh ./okf

# Build every sandbox kit with docker buildx and check the artifact with
# kit-tck (scripts/validate-spec.sh). Needs Docker and kit-tck; KIT_PLATFORMS
# narrows the build to one platform for a quick local run, e.g.
# `make validate KIT_PLATFORMS=linux/arm64`.
validate:
	./scripts/validate-spec.sh

# Host pytest suites plus the sandbox check. Host-only for the sandbox half
# (needs `sbx login`). CI runs each pytest job on its own and does not invoke
# this target.
test: test-web2md test-clis test-md2okf test-sandbox

# Unit-test the web2md scraper (extras/web2md/tests/). Offline: HTTP is mocked with
# httpx.MockTransport, so no test opens a socket. Config is in
# extras/web2md/pyproject.toml, which also puts extras/web2md/src/ on the import path.
test-web2md:
	$(PYTEST) extras/web2md/tests

# Unit-test the four host CLIs (inspectmd, inspectokf, sizeokf, merkleokf).
# Each has its own project and lockfile — nothing shared. Offline; stdlib-only
# subjects under test (inspectokf mocks tree). Explicit suite paths keep
# collection inside each project when pytest is launched from the repo root.
test-clis:
	uv run --project scripts/inspectmd --group test pytest -c scripts/inspectmd/pyproject.toml \
		scripts/inspectmd/tests
	uv run --project scripts/inspectokf --group test pytest -c scripts/inspectokf/pyproject.toml \
		scripts/inspectokf/tests
	uv run --project scripts/sizeokf --group test pytest -c scripts/sizeokf/pyproject.toml \
		scripts/sizeokf/tests
	uv run --project scripts/merkleokf --group test pytest -c scripts/merkleokf/pyproject.toml \
		scripts/merkleokf/tests

# Unit-test the md2okf driver itself. pytest's default discovery already
# collects only tests/test_*.py, leaving the tests/*.sh shell suite (run by
# test-sandbox) untouched. Offline: every sbx call goes
# through the one seam in md2okf.sandbox, which these tests replace with a
# fake.
test-md2okf:
	uv run --group test pytest tests

# Install the four host CLIs onto PATH via uv tool.
#
# inspectokf shells out to `tree`, which the sandbox installs for itself but a
# host may not have. A warning rather than a failure: the other three do not
# need it, the installs themselves succeed either way, and inspectokf already
# reports the missing binary at first use. This only moves that message earlier.
install-clis:
	uv tool install --force ./scripts/inspectmd
	uv tool install --force ./scripts/inspectokf
	uv tool install --force ./scripts/sizeokf
	uv tool install --force ./scripts/merkleokf
	@command -v tree >/dev/null || echo "install-clis: 'tree' is not on PATH;" \
		"inspectokf needs it (brew install tree, or apt-get install tree)" >&2

# Install md2okf itself onto PATH via uv tool. The wheel carries the kit,
# SPEC.md and the four helper CLI projects (see pyproject.toml's
# force-include), so an installed md2okf compiles without a checkout.
install:
	uv tool install --force .

# Build the wheel and the sdist, then prove the artifact works away from this
# checkout. `uv build` builds the wheel from the sdist, so anything the sdist
# omits breaks here rather than after a release; installing that wheel and
# running it from a directory that is not the repository is the only way to
# exercise the *bundled* kit and spec instead of resources.py's checkout
# fallback, which would quietly satisfy every lookup from in here.
dist:
	rm -rf dist
	uv build
	tmp="$$(mktemp -d)"; \
	trap 'rm -rf "$$tmp"' EXIT; \
	tar xzf dist/md2okf-*.tar.gz -C "$$tmp"; \
	( cd "$$tmp"/md2okf-*/ && uv build --wheel --out-dir "$$tmp/out" ); \
	mkdir -p "$$tmp/run/doc"; \
	printf '# Title\n\nProse.\n' >"$$tmp/run/doc/a.md"; \
	cd "$$tmp/run"; \
	uv tool run --from "$$tmp"/out/md2okf-*.whl md2okf --version; \
	uv tool run --from "$$tmp"/out/md2okf-*.whl md2okf --dry-run -o wiki doc/
	@echo "dist: built both artifacts; the sdist-built wheel runs outside the checkout."

# Check that each agent's sandbox delivers the toolchain, agent config and
# credential that kits/md2okf-<agent>/ promises. AGENTS lists the registered
# agents (md2okf.agents.AGENTS); `make test-sandbox AGENT=pi` checks just one.
# The agent is always passed explicitly: test-sandbox.sh has no default, so
# nothing silently falls back to Pi.
AGENTS ?= pi claude codex
test-sandbox:
	@for agent in $(or $(AGENT),$(AGENTS)); do \
		./tests/test-sandbox.sh "$$agent" || exit 1; \
	done

# Fetch the website into md/ as one file.
scrape:
	uv run --project extras/web2md python extras/web2md/src/web2md.py
