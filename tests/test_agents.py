"""Tests for md2okf.agents: the registry and Pi's entry in it."""

from __future__ import annotations

from pathlib import Path

import pytest

from md2okf import agents, resources, sandbox, workbench
from md2okf.protocols import claude as claude_protocol
from md2okf.protocols import codex as codex_protocol
from md2okf.protocols import pi as pi_protocol

_REPO_ROOT = Path(__file__).resolve().parents[1]
PI_SANDBOX = workbench.sandbox_name("pi")
CLAUDE_SANDBOX = workbench.sandbox_name("claude")
CODEX_SANDBOX = workbench.sandbox_name("codex")

# The first-turn prompt before prompts became agent-owned, verbatim. Pi's must
# not drift from it: the kit's compile-okf skill is what it activates.
_LEGACY_PI_PROMPT = (
    "Load the compile-okf skill: read ~/.pi/agent/skills/compile-okf/SKILL.md, "
    "then follow it to compile {document} directly into the workspace root. "
    "You are already in the OKF wiki; never create an okf/ child directory."
)


# --- the registry ------------------------------------------------------------


def test_only_agents_with_a_shipped_kit_are_registered():
    """A value is only valid once its kit exists; see pyproject.toml's force-include."""
    assert sorted(agents.AGENTS) == ["claude", "codex", "pi"]
    for name, agent in agents.AGENTS.items():
        assert agent.name == name
        assert (_REPO_ROOT / "kits" / f"md2okf-{name}" / f"md2okf-{name}.yaml").is_file()


def test_resolve_returns_the_registered_agent():
    assert agents.resolve("pi") is agents.PI
    assert agents.resolve("claude") is agents.CLAUDE
    assert agents.resolve("codex") is agents.CODEX


@pytest.mark.parametrize("value", ["bogus", "Pi", "Claude", "gemini", " pi", ""])
def test_resolve_rejects_anything_unregistered_and_lists_the_valid_names(value):
    with pytest.raises(agents.UnknownAgentError) as excinfo:
        agents.resolve(value)
    message = str(excinfo.value)
    assert "MD2OKF_AGENT" in message
    assert "valid: claude, codex, pi" in message


def test_from_env_defaults_to_pi_when_unset_or_empty(monkeypatch):
    monkeypatch.delenv("MD2OKF_AGENT", raising=False)
    assert agents.from_env() is agents.PI
    monkeypatch.setenv("MD2OKF_AGENT", "")
    assert agents.from_env() is agents.PI


def test_from_env_honours_an_explicit_value(monkeypatch):
    monkeypatch.setenv("MD2OKF_AGENT", "pi")
    assert agents.from_env() is agents.PI
    monkeypatch.setenv("MD2OKF_AGENT", "bogus")
    with pytest.raises(agents.UnknownAgentError):
        agents.from_env()


# --- Pi ----------------------------------------------------------------------


def test_pi_compile_args_run_pi_json_mode():
    assert agents.PI.compile_args("do it") == [
        "pi",
        "--mode",
        "json",
        "--no-mcp",
        "--tools",
        "-tool_search",
        "do it",
    ]


def test_pi_compile_carries_no_mcp_tools_but_interactive_does():
    """A compile runs without the kit's GitHub MCP server or its deferred-tool loader.

    `md2okf --agent` keeps both: the flags belong to the compile alone.
    """
    compile_argv = agents.PI.compile_args("do it")
    assert "--no-mcp" in compile_argv
    assert compile_argv[compile_argv.index("--tools") + 1] == "-tool_search"
    assert "--no-mcp" not in agents.PI.interactive_args
    assert "--tools" not in agents.PI.interactive_args


def test_pi_interactive_args_run_bare_pi():
    assert agents.PI.interactive_args == ("pi",)


@pytest.mark.parametrize("name", sorted(agents.AGENTS))
def test_every_agent_process_starts_with_the_agent_itself(name):
    """No wrapper: the trace directory is a host mount, so nothing has to run before the agent."""
    agent = agents.AGENTS[name]
    assert agent.compile_args("p")[0] == name
    assert agent.interactive_args[0] == name


@pytest.mark.parametrize("name", sorted(agents.AGENTS))
def test_every_trace_target_is_an_absolute_path_in_the_agents_home(name):
    target = agents.AGENTS[name].trace_target
    assert target.startswith("/home/agent/.")
    assert ":" not in target, "a colon would split the PATH:TARGET workspace argument"


@pytest.mark.parametrize("name", sorted(agents.AGENTS))
def test_a_kit_is_a_workload_exactly_when_no_workload_is_pinned(name):
    """Pi's kit is the whole sandbox; the others are mixins composed onto a pinned workload."""
    agent = agents.AGENTS[name]
    descriptor = (_REPO_ROOT / "kits" / f"md2okf-{name}" / f"md2okf-{name}.yaml").read_text(encoding="utf-8")
    if agent.workload_ref is None:
        assert "\nkind: workload\n" in descriptor
    else:
        assert "\nkind: mixin\n" in descriptor


@pytest.mark.parametrize("name", sorted(n for n, a in agents.AGENTS.items() if a.workload_ref))
def test_a_mixin_requires_the_workload_its_agent_pins(name):
    """`requires` names the published workload, and the pin is a multi-platform index digest."""
    ref = agents.AGENTS[name].workload_ref
    assert ref is not None
    repository, _, digest = ref.partition("@")
    assert repository == f"docker.io/sbx/{name}"
    assert len(digest) == len("sha256:") + 64
    assert digest.startswith("sha256:")
    descriptor = (_REPO_ROOT / "kits" / f"md2okf-{name}" / f"md2okf-{name}.yaml").read_text(encoding="utf-8")
    assert f'\nrequires: ["{name}"]\n' in descriptor


def test_pi_prompt_is_byte_identical_to_the_legacy_prompt():
    document = Path("/state/md2okf/pi/work/md/doc.md")
    assert agents.PI.compile_prompt(document) == _LEGACY_PI_PROMPT.format(document=document)


def test_pi_prompt_names_a_skill_its_kit_installs():
    """The prompt tells the agent to read a file; the kit must actually carry it."""
    assert "~/.pi/agent/skills/compile-okf/SKILL.md" in agents.PI.compile_prompt(Path("/x.md"))
    skill = _REPO_ROOT / "kits" / "md2okf-pi" / "files" / "home" / ".pi" / "agent" / "skills" / "compile-okf"
    skill = skill / "SKILL.md"
    assert skill.is_file()


def test_pi_prompt_ends_with_the_shared_workspace_rule():
    assert agents.PI.compile_prompt(Path("/x.md")).endswith(agents.WORKSPACE_ROOT_RULE)


def test_pi_uses_the_pi_protocol():
    assert agents.PI.protocol is pi_protocol


def test_pi_credentials_are_ready_when_the_key_is_proxy_managed(fake_sbx):
    fake_sbx.register(PI_SANDBOX)
    fake_sbx.openrouter_key = "proxy-managed"
    assert agents.PI.check_credentials(PI_SANDBOX) is None


def test_pi_credential_remedy_names_the_openrouter_command(fake_sbx):
    """Regression.

    This used to tell the user to run a GitHub secret command for an
    OpenRouter key problem -- the wrong provider entirely. Since sbx 0.48 the
    global `openrouter` secret alone is enough, so the remedy no longer adds a
    sandbox-scoped custom secret, which would override the global one.
    """
    fake_sbx.register(PI_SANDBOX)
    fake_sbx.openrouter_key = "sk-literal-value"

    remedy = agents.PI.check_credentials(PI_SANDBOX)

    assert remedy is not None
    assert "sbx secret set openrouter" in remedy
    assert "set-custom" not in remedy
    assert f"sbx rm --force {PI_SANDBOX}" in remedy
    assert "github" not in remedy.lower()


def test_pi_credential_check_is_local_and_unpaid(fake_sbx):
    """It runs on every create and reuse, so it may only read the env -- never start a model turn."""
    fake_sbx.register(PI_SANDBOX)
    agents.PI.check_credentials(PI_SANDBOX)
    assert fake_sbx.turn_argvs == []
    assert fake_sbx.calls[-1] == ["sbx", "exec", PI_SANDBOX, "--", "sh", "-lc", 'echo "$OPENROUTER_API_KEY"']


def test_pi_remedy_ends_by_rebuilding_the_sandbox(fake_sbx):
    """Credentials are injected at create time, so a fixed secret needs a new sandbox."""
    fake_sbx.register(PI_SANDBOX)
    fake_sbx.openrouter_key = "sk-literal-value"
    remedy = agents.PI.check_credentials(PI_SANDBOX)
    assert remedy.splitlines()[-1].endswith(f"sbx rm --force {PI_SANDBOX}")


# --- Claude --------------------------------------------------------------------
#
# Every value here is the one the Claude spike measured; see its findings in
# .claude/plans/generalise-agent-framework.md.


def test_claude_compile_args():
    assert agents.CLAUDE.compile_args("do it") == [
        "claude",
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "bypassPermissions",
        "--strict-mcp-config",
        "--append-system-prompt",
        resources.kit_instructions("claude"),
        "do it",
    ]


def test_claude_interactive_args_keep_mcp_but_bypass_prompts():
    assert agents.CLAUDE.interactive_args == ("claude", "--permission-mode", "bypassPermissions")


def test_claude_prompt_names_a_skill_its_kit_installs():
    prompt = agents.CLAUDE.compile_prompt(Path("/state/md2okf/claude/work/md/doc.md"))
    assert "read ~/.claude/skills/compile-okf/SKILL.md" in prompt
    assert "compile /state/md2okf/claude/work/md/doc.md directly into the workspace root" in prompt
    assert prompt.endswith(agents.WORKSPACE_ROOT_RULE)
    skill = _REPO_ROOT / "kits" / "md2okf-claude" / "files" / "skills" / "compile-okf" / "SKILL.md"
    assert skill.is_file()
    descriptor = (_REPO_ROOT / "kits" / "md2okf-claude" / "md2okf-claude.yaml").read_text(encoding="utf-8")
    assert "path: /usr/share/md2okf-claude/skills/compile-okf\n" in descriptor


def test_claude_parses_claude_output():
    assert agents.CLAUDE.protocol is claude_protocol


def test_claude_credentials_are_ready_when_logged_in(fake_sbx):
    fake_sbx.register(CLAUDE_SANDBOX)
    assert agents.CLAUDE.check_credentials(CLAUDE_SANDBOX) is None


def test_claude_credential_check_is_local_and_unpaid(fake_sbx):
    """`claude auth status` reads the injected credential; it must never start a model turn."""
    fake_sbx.register(CLAUDE_SANDBOX)
    agents.CLAUDE.check_credentials(CLAUDE_SANDBOX)
    assert fake_sbx.turn_argvs == []
    assert fake_sbx.calls[-1] == ["sbx", "exec", CLAUDE_SANDBOX, "--", "claude", "auth", "status"]


def test_claude_remedy_names_both_host_credentials_and_the_rebuild(fake_sbx):
    fake_sbx.register(CLAUDE_SANDBOX)
    fake_sbx.claude_logged_in = False
    remedy = agents.CLAUDE.check_credentials(CLAUDE_SANDBOX)
    assert remedy is not None
    assert f"inside {CLAUDE_SANDBOX!r} is not logged in" in remedy
    assert "sbx run claude, then /login" in remedy
    assert "sbx secret set anthropic " in remedy
    # sbx 0.45 refuses it: --oauth is "openai/global only".
    assert "anthropic --oauth" not in remedy
    assert remedy.splitlines()[-1].endswith(f"sbx rm --force {CLAUDE_SANDBOX}")


@pytest.mark.parametrize(
    ("returncode", "stdout"),
    [
        (0, '{"loggedIn": false}'),
        (0, "not json at all"),
        (0, '["loggedIn"]'),
        (0, '{"loggedIn": "true"}'),
        (1, '{"loggedIn": true}'),
    ],
)
def test_anything_but_a_clean_logged_in_status_is_not_ready(monkeypatch, returncode, stdout):
    monkeypatch.setattr(
        sandbox,
        "exec_capture",
        lambda _name, argv: __import__("subprocess").CompletedProcess(argv, returncode, stdout, ""),
    )
    assert agents.CLAUDE.check_credentials(CLAUDE_SANDBOX) is not None


# --- Codex ---------------------------------------------------------------------
#
# Every value here is the one the Codex spike (stages 3.1 and 3.1b) measured;
# see its findings in .claude/plans/generalise-agent-framework.md.


def test_codex_compile_args():
    assert agents.CODEX.compile_args("do it") == [
        "codex",
        "exec",
        "--json",
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "-c",
        "mcp_servers.mcp-gateway.enabled=false",
        "-c",
        "developer_instructions=" + agents._toml_string(resources.kit_instructions("codex")),
        "do it",
    ]


def test_codex_interactive_args_keep_the_gateway():
    assert agents.CODEX.interactive_args == ("codex", "--dangerously-bypass-approvals-and-sandbox")


def test_codex_prompt_activates_a_skill_its_kit_installs():
    prompt = agents.CODEX.compile_prompt(Path("/state/md2okf/codex/work/md/doc.md"))
    assert prompt.startswith("$compile-okf Compile /state/md2okf/codex/work/md/doc.md directly into")
    assert prompt.endswith(agents.WORKSPACE_ROOT_RULE)
    skill = _REPO_ROOT / "kits" / "md2okf-codex" / "files" / "skills" / "compile-okf" / "SKILL.md"
    assert "name: compile-okf" in skill.read_text(encoding="utf-8")
    descriptor = (_REPO_ROOT / "kits" / "md2okf-codex" / "md2okf-codex.yaml").read_text(encoding="utf-8")
    assert "path: /usr/share/md2okf-codex/skills/compile-okf\n" in descriptor


def test_codex_parses_codex_output():
    assert agents.CODEX.protocol is codex_protocol


def test_codex_credentials_are_ready_when_logged_in(fake_sbx):
    fake_sbx.register(CODEX_SANDBOX)
    assert agents.CODEX.check_credentials(CODEX_SANDBOX) is None
    assert fake_sbx.calls[-1] == ["sbx", "exec", CODEX_SANDBOX, "--", "codex", "login", "status"]
    assert fake_sbx.turn_argvs == []


def test_codex_credentials_are_ready_from_the_workloads_proxy_sentinel(fake_sbx):
    """Under ChatGPT OAuth `codex login status` reports no login, yet the seeded sentinel is there."""
    fake_sbx.register(CODEX_SANDBOX)
    fake_sbx.codex_auth_json = '{\n  "OPENAI_API_KEY": "proxy-managed"\n}\n'
    fake_sbx.codex_logged_in = False
    assert agents.CODEX.check_credentials(CODEX_SANDBOX) is None
    assert fake_sbx.calls[-1] == ["sbx", "exec", CODEX_SANDBOX, "--", "cat", agents.CODEX_AUTH_JSON]
    assert fake_sbx.turn_argvs == []


@pytest.mark.parametrize(
    "auth_json",
    ['{"OPENAI_API_KEY": "sk-real"}', '{"tokens": {}}', "not json", '["proxy-managed"]', ""],
)
def test_codex_without_the_sentinel_falls_back_to_login_status(fake_sbx, auth_json):
    fake_sbx.register(CODEX_SANDBOX)
    fake_sbx.codex_auth_json = auth_json
    assert agents.CODEX.check_credentials(CODEX_SANDBOX) is None
    assert fake_sbx.calls[-1] == ["sbx", "exec", CODEX_SANDBOX, "--", "codex", "login", "status"]
    fake_sbx.codex_logged_in = False
    assert agents.CODEX.check_credentials(CODEX_SANDBOX) is not None


def test_codex_remedy_names_both_host_credentials_and_the_rebuild(fake_sbx):
    fake_sbx.register(CODEX_SANDBOX)
    fake_sbx.codex_logged_in = False
    remedy = agents.CODEX.check_credentials(CODEX_SANDBOX)
    assert f"inside {CODEX_SANDBOX!r} is not logged in" in remedy
    assert "sbx secret set openai --oauth" in remedy
    assert remedy.splitlines()[-1].endswith(f"sbx rm --force {CODEX_SANDBOX}")


@pytest.mark.parametrize(
    ("returncode", "stdout", "stderr"), [(0, "", "Not logged in"), (1, "", "Logged in"), (0, "", "")]
)
def test_codex_anything_but_a_clean_login_is_not_ready(monkeypatch, returncode, stdout, stderr):
    monkeypatch.setattr(
        sandbox,
        "exec_capture",
        lambda _name, argv: __import__("subprocess").CompletedProcess(argv, returncode, stdout, stderr),
    )
    assert agents.CODEX.check_credentials(CODEX_SANDBOX) is not None


# --- Workaround for docker/sbx-releases#878 ----------------------------------
#
# Remove this block with the workaround (lat.md/upstream/sbx-releases-878.md).

_TOML_HARD = 'line one\nsay "hi" C:\\path\ttab \x7f \x00 \U0001F600 é\n'


# @lat: [[sbx-releases-878#Workaround]]
@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_the_kit_instructions_are_the_whole_authoring_contract(agent):
    body = resources.kit_instructions(agent)
    assert body.startswith("# OKF Wiki Maintainer\n")
    assert f"generated: {{ by: {agent}/" in body
    assert body.endswith("\n")
    assert not body.endswith("\n\n")


def test_the_reader_never_takes_a_later_capabilitys_body():
    descriptor = (
        "capabilities:\n"
        "  - type: com.docker.sandbox/agent-context@2\n"
        "    config: {}\n"
        "  - type: com.docker.sandbox/other@1\n"
        "    config:\n"
        "      content: |\n"
        "        not ours\n"
    )
    assert resources.context_body(descriptor) is None


@pytest.mark.parametrize(
    "descriptor",
    [
        "capabilities: []\n",
        "capabilities:\n  - type: com.docker.sandbox/agent-context@2\n    config:\n      content: |\n",
        "capabilities:\n  - type: com.docker.sandbox/agent-context@2\n    config:\n      content: |\n\n   \n",
        "capabilities:\n  - type: com.docker.sandbox/agent-context@2\n    config:\n      content: |\nother: 1\n",
    ],
)
def test_the_reader_reports_a_missing_or_empty_body_as_none(descriptor):
    assert resources.context_body(descriptor) is None


def test_the_reader_keeps_inner_blank_lines_and_clips_the_end():
    descriptor = (
        "capabilities:\n"
        "  - type: com.docker.sandbox/agent-context@2\n"
        "    config:\n"
        "      content: |\n"
        "        # Title\n"
        "\n"
        "          indented\n"
        "        end\n"
        "\n"
        "  - type: com.docker.sandbox/other@1\n"
    )
    assert resources.context_body(descriptor) == "# Title\n\n  indented\nend\n"


def test_an_unreadable_kit_body_names_the_agent_and_descriptor(tmp_path, monkeypatch):
    kit = tmp_path / "md2okf-claude"
    kit.mkdir()
    (kit / "md2okf-claude.yaml").write_text("capabilities: []\n", encoding="utf-8")
    monkeypatch.setattr(resources, "kit_dir", lambda _agent: kit)
    resources.kit_instructions.cache_clear()
    try:
        with pytest.raises(resources.ResourcesError, match=r"the claude kit descriptor .*md2okf-claude\.yaml"):
            resources.kit_instructions("claude")
    finally:
        resources.kit_instructions.cache_clear()


@pytest.mark.parametrize("text", [_TOML_HARD, "plain"])
def test_the_codex_override_is_a_toml_string_that_round_trips(text):
    import tomllib

    assert tomllib.loads("v = " + agents._toml_string(text))["v"] == text


def test_the_codex_override_carries_the_real_contract_exactly():
    import tomllib

    argv = agents.CODEX.compile_args("do it")
    override = argv[argv.index("do it") - 1]
    key, _, value = override.partition("=")
    assert key == "developer_instructions"
    assert tomllib.loads("v = " + value)["v"] == resources.kit_instructions("codex")


def test_abbreviate_shortens_only_the_injected_contract():
    for agent in (agents.CLAUDE, agents.CODEX):
        argv = agent.compile_args("the prompt")
        shown = agents.abbreviate(argv)
        assert shown[-1] == "the prompt"
        assert len(shown) == len(argv)
        assert sum(a != b for a, b in zip(argv, shown, strict=True)) == 1
        assert any("<md2okf instructions: " in arg for arg in shown)
    assert agents.abbreviate(agents.PI.compile_args("p")) == agents.PI.compile_args("p")
