"""The agent frameworks md2okf can drive, and everything that differs between them.

An :class:`Agent` owns what is specific to one runtime -- its command lines,
its first-turn prompt, how to tell whether its credential is ready, and the
parser for its event stream -- so the workbench, the Ralph loop and the CLI
stay agent-neutral. MD2OKF_AGENT picks one; only registered agents are
accepted, and each registers only once its kit ships.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from md2okf import resources, sandbox
from md2okf.protocols import EventProtocol
from md2okf.protocols import claude as claude_protocol
from md2okf.protocols import codex as codex_protocol
from md2okf.protocols import pi as pi_protocol

ENV_VAR = "MD2OKF_AGENT"
DEFAULT_AGENT = "pi"

# The one sentence every agent's first-turn prompt ends with. The agent starts
# in the wiki root; told nothing, agents have created okf/okf/.
WORKSPACE_ROOT_RULE = "You are already in the OKF wiki; never create an okf/ child directory."


class UnknownAgentError(Exception):
    """MD2OKF_AGENT names no registered agent -- exit 2."""


# @lat: [[agents#Agent contract]]
@dataclass(frozen=True)
class Agent:
    """One agent framework: how to run it, prompt it, check it and parse it."""

    name: str
    """Registry key; also names the kit (kits/md2okf-<name>), sandbox and workbench."""

    compile_args: Callable[[str], list[str]]
    """Prompt -> the full in-sandbox argv for one Ralph-loop turn."""

    interactive_args: tuple[str, ...]
    """The in-sandbox argv `md2okf --agent` hands the terminal to."""

    compile_prompt: Callable[[Path], str]
    """Staged document path -> the first-turn prompt, naming this kit's procedure."""

    check_credentials: Callable[[str], str | None]
    """Sandbox name -> None when the credential is ready, else the remedy to print.

    Runs on every create and every reuse, so it must be local, unpaid and
    non-interactive: an env sentinel or an auth-status command, never a model
    request.
    """

    protocol: EventProtocol
    """The parser for this agent's streamed output."""

    trace_target: str
    """The agent's native trace directory in the guest, where the workbench's sessions/ is mounted."""

    workload_ref: str | None = None
    """The published workload this agent's kit is a mixin for, pinned by index digest.

    None when the kit is itself the workload (Pi). Otherwise the kit is
    composed onto this reference with `sbx run --kit`. Pinned rather than a
    bare agent name, which resolves through the user's `kit.shortcuts` and
    floats with upstream: the digest is part of the sandbox fingerprint, so a
    deliberate bump rebuilds the sandbox and nothing else does.
    """


def _pi_compile_prompt(document: Path) -> str:
    return (
        "Load the compile-okf skill: read ~/.pi/agent/skills/compile-okf/SKILL.md, "
        f"then follow it to compile {document} directly into the workspace root. "
        f"{WORKSPACE_ROOT_RULE}"
    )


def _pi_check_credentials(name: str) -> str | None:
    """OPENROUTER_API_KEY must be the proxy-managed sentinel, never a literal key.

    The remedy names the setup in README.md, "Set up the OpenRouter key".
    Regression: it once named `sbx secret set github ...` -- the wrong
    provider entirely, copied from an unrelated GitHub-auth pattern.
    """
    if sandbox.key_is_proxy_managed(name):
        return None
    return (
        f"OPENROUTER_API_KEY inside {name!r} is not proxy-managed.\n"
        '  Set it via sbx secret (see README.md, "Set up the OpenRouter key"):\n'
        '  echo "$OPENROUTER_API_KEY" | sbx secret set openrouter\n'
        f"{_rebuild_hint(name)}"
    )


def _rebuild_hint(name: str) -> str:
    """The last line of every remedy: sbx injects credentials only when a sandbox is created.

    Measured by the Claude spike, and what `sbx secret set-custom` itself warns
    about: a secret set afterwards does not reach a sandbox that already
    exists, so re-running would reuse the same unready one.
    """
    return f"  Then remove the sandbox so the next run rebuilds it with the credential: sbx rm --force {name}"


def _claude_compile_prompt(document: Path) -> str:
    """The same shape as Pi's: name the skill file, which works however skills are activated.

    The plan proposed `/compile-okf`; whether a slash-invoked skill works in
    `claude -p` was not measured by the spike, and reading the file is what
    Pi already does reliably.
    """
    return (
        "Load the compile-okf skill: read ~/.claude/skills/compile-okf/SKILL.md, "
        f"then follow it to compile {document} directly into the workspace root. "
        f"{WORKSPACE_ROOT_RULE}"
    )


def _claude_check_credentials(name: str) -> str | None:
    """`claude auth status` must report `"loggedIn": true`.

    Local, non-interactive and unpaid: it reads the credential sbx injected at
    create time (the host's `anthropic` secret, OAuth or API key) and starts no
    model turn. Anything else -- a non-zero exit, output that is not that JSON
    -- is "not ready".

    The remedy's subscription route is a sign-in inside a Claude sandbox: sbx
    0.45 refuses `sbx secret set anthropic --oauth` ("openai/global only") and
    says to sign in from inside the Claude sandbox instead.
    """
    result = sandbox.exec_capture(name, ["claude", "auth", "status"])
    try:
        status = json.loads(result.stdout)
    except ValueError:
        status = None
    if result.returncode == 0 and isinstance(status, dict) and status.get("loggedIn") is True:
        return None
    return (
        f"Claude Code inside {name!r} is not logged in.\n"
        "  Give sbx the credential on the host, as one of:\n"
        "  sbx run claude, then /login in it    # a Claude subscription; sbx keeps the sign-in\n"
        "  sbx secret set anthropic            # an Anthropic API key\n"
        f"{_rebuild_hint(name)}"
    )


# The published workloads the Claude Code and Codex kits are mixins for, by
# multi-platform index digest. Bumping one is a deliberate change: it rebuilds
# every sandbox of that agent on its next use (see Agent.workload_ref). Check
# a candidate's descriptor before bumping, as kits/md2okf-claude/README.md describes.
CLAUDE_WORKLOAD = "docker.io/sbx/claude@sha256:a91195e9e3b6f316fda9afd5228b26d65abd486dc6e627682c2aabbd59747886"
CODEX_WORKLOAD = "docker.io/sbx/codex@sha256:eb621d203636085c03be079c27439c805c8e46927c27f5daf6210ed8e6c62cd8"

# --- Workaround for docker/sbx-releases#878 -------------------------------------
#
# sbx 0.54.0 puts a mixin's agent-context@2 body in a per-kit file behind a
# "read only when relevant" pointer, not in the agent's profile, so Claude
# Code and Codex would compile without the authoring contract. Until a fixed
# sbx ships `delivery: inline`, every compile turn hands the agent the kit's
# own body through the agent's instruction channel. Revert by the Rollback
# section in lat.md/upstream/sbx-releases-878.md.
# @lat: [[sbx-releases-878#Workaround]]

_INSTRUCTIONS_PLACEHOLDER = "<md2okf instructions: {n} characters>"
_CODEX_INSTRUCTIONS_KEY = "developer_instructions="


def _toml_string(text: str) -> str:
    r"""`text` as a TOML basic string, for Codex's `-c key=value` override.

    Escapes the backslash, the quote and every control character TOML forbids
    raw (U+0000-U+001F but tab, and U+007F) as \uXXXX. Everything else stays
    literal UTF-8: `json.dumps` would write astral characters as surrogate
    pairs, which TOML rejects.
    """
    out = []
    for char in text:
        if char in ('"', "\\"):
            out.append("\\" + char)
        elif (ord(char) < 0x20 and char != "\t") or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04X}")
        else:
            out.append(char)
    return '"' + "".join(out) + '"'


def _claude_workaround_args() -> list[str]:
    """Claude Code reads the contract from its system prompt (sbx-releases#878 workaround)."""
    return ["--append-system-prompt", resources.kit_instructions("claude")]


def _codex_workaround_args() -> list[str]:
    """Codex reads the contract as developer instructions (sbx-releases#878 workaround)."""
    return ["-c", _CODEX_INSTRUCTIONS_KEY + _toml_string(resources.kit_instructions("codex"))]


def abbreviate(argv: list[str]) -> list[str]:
    """`argv` with the injected contract shortened, for --dry-run's printout only.

    Shortens exactly the two values the workaround helpers inject -- the
    argument after `--append-system-prompt`, and a `-c developer_instructions=`
    override -- so every other argument, the prompt included, is printed as it
    would run.
    """
    shown = []
    for i, arg in enumerate(argv):
        previous = argv[i - 1] if i else ""
        if previous == "--append-system-prompt":
            shown.append(_INSTRUCTIONS_PLACEHOLDER.format(n=len(arg)))
        elif previous == "-c" and arg.startswith(_CODEX_INSTRUCTIONS_KEY):
            value = arg[len(_CODEX_INSTRUCTIONS_KEY) :]
            shown.append(_CODEX_INSTRUCTIONS_KEY + _INSTRUCTIONS_PLACEHOLDER.format(n=len(value)))
        else:
            shown.append(arg)
    return shown


PI = Agent(
    name="pi",
    # --no-mcp: no MCP servers, so not the kit's GitHub one, which a compile
    # does not use -- the counterpart of Claude's --strict-mcp-config.
    # `--tools -tool_search` drops the loader settings.json adds for those
    # deferred tools, leaving the compile the tool set Pi 0.86 gave it. This
    # removes MCP *tools*, not GitHub access: a bound `github` secret still
    # reaches `gh` and `git` through bash (see kits/md2okf-pi/README.md).
    compile_args=lambda prompt: ["pi", "--mode", "json", "--no-mcp", "--tools", "-tool_search", prompt],
    interactive_args=("pi",),
    compile_prompt=_pi_compile_prompt,
    check_credentials=_pi_check_credentials,
    protocol=pi_protocol,
    trace_target="/home/agent/.pi/agent/sessions",
)

CLAUDE = Agent(
    name="claude",
    # --permission-mode: the workload already defaults to bypassPermissions, but
    # a compile must not depend on a workload default. --strict-mcp-config with
    # no --mcp-config: no MCP servers at all -- neither the workload's gateway
    # nor the logged-in account's claude.ai connectors, none of which a
    # compile uses.
    compile_args=lambda prompt: [
        "claude",
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "bypassPermissions",
        "--strict-mcp-config",
        *_claude_workaround_args(),
        prompt,
    ],
    interactive_args=("claude", "--permission-mode", "bypassPermissions"),
    compile_prompt=_claude_compile_prompt,
    check_credentials=_claude_check_credentials,
    protocol=claude_protocol,
    trace_target="/home/agent/.claude/projects",
    workload_ref=CLAUDE_WORKLOAD,
)


def _codex_compile_prompt(document: Path) -> str:
    """`$compile-okf` activates the skill directly (measured by the Codex spike).

    Naming the file path also worked, but only after the model first guessed
    `~` as the host's home; `$name` found the skill at once.
    """
    return f"$compile-okf Compile {document} directly into the workspace root. {WORKSPACE_ROOT_RULE}"


CODEX_AUTH_JSON = "/home/agent/.codex/auth.json"


def _codex_check_credentials(name: str) -> str | None:
    """Ready when the workload seeded the proxy sentinel, or `codex login status` reports a login.

    Local, non-interactive and unpaid. When the host binds an `openai`
    secret (API key or ChatGPT OAuth), the codex workload's install hook
    writes `auth.json` holding `"OPENAI_API_KEY": "proxy-managed"`, which the
    sandbox proxy swaps for the real credential; with no secret bound it
    deletes the file. That sentinel is the signal, as Pi's is
    `OPENROUTER_API_KEY`. It is needed because under OAuth the workload
    routes Codex through sbx's own model provider, and `codex login status`
    then reports no login although model calls work. A real login made
    inside the sandbox still passes through the `codex login status`
    fallback.
    """
    seeded = sandbox.exec_capture(name, ["cat", CODEX_AUTH_JSON])
    if seeded.returncode == 0:
        try:
            auth = json.loads(seeded.stdout)
        except ValueError:
            auth = None
        if isinstance(auth, dict) and auth.get("OPENAI_API_KEY") == "proxy-managed":
            return None
    result = sandbox.exec_capture(name, ["codex", "login", "status"])
    if result.returncode == 0 and "Logged in" in f"{result.stdout}\n{result.stderr}":
        return None
    return (
        f"Codex inside {name!r} is not logged in.\n"
        "  Store the credential on the host with sbx secret, as one of:\n"
        "  sbx secret set openai --oauth    # a ChatGPT subscription\n"
        "  sbx secret set openai            # an OpenAI API key\n"
        f"{_rebuild_hint(name)}"
    )


CODEX = Agent(
    name="codex",
    # Neither --skip-git-repo-check nor --dangerously-bypass-... was
    # load-bearing in the spike (the workload's config already allows both), but
    # a compile must not depend on a workload default. The -c override switches
    # off the workload's MCP gateway, which a compile does not use -- the
    # counterpart of Claude's --strict-mcp-config (measured: `-c
    # mcp_servers={}` does not remove it, `enabled=false` does).
    compile_args=lambda prompt: [
        "codex",
        "exec",
        "--json",
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "-c",
        "mcp_servers.mcp-gateway.enabled=false",
        *_codex_workaround_args(),
        prompt,
    ],
    interactive_args=("codex", "--dangerously-bypass-approvals-and-sandbox"),
    compile_prompt=_codex_compile_prompt,
    check_credentials=_codex_check_credentials,
    protocol=codex_protocol,
    trace_target="/home/agent/.codex/sessions",
    workload_ref=CODEX_WORKLOAD,
)

AGENTS: dict[str, Agent] = {PI.name: PI, CLAUDE.name: CLAUDE, CODEX.name: CODEX}


def resolve(value: str) -> Agent:
    """The registered agent called `value`, or UnknownAgentError naming the valid ones."""
    try:
        return AGENTS[value]
    except KeyError:
        valid = ", ".join(sorted(AGENTS))
        raise UnknownAgentError(f"{ENV_VAR}={value!r} is not a known agent (valid: {valid})") from None


def from_env() -> Agent:
    """The agent MD2OKF_AGENT selects; unset or empty means the default."""
    return resolve(os.environ.get(ENV_VAR) or DEFAULT_AGENT)
