"""One question to the program `claude`, without a UI: the other way to ask a small model.

`llm.py` asks here while `[llm].provider` is `claude`, the default. The call runs on the login
of the human who started lean-herdr and needs no key. It knows nothing but its prompt: no
tools, no MCP server, no hook, no settings, no CLAUDE.md, no saved session, an empty
directory -- and nothing of the agent in whose pane it runs.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Mapping
from typing import Any

#: Looked up on PATH. `workspace check` warns when it is not there.
PROGRAM = "claude"

#: The levels `--effort` knows. It warns about any other one and goes on without it.
EFFORTS = ("low", "medium", "high", "xhigh", "max")

#: Without a system prompt of its own the program would send the one of a coding agent.
SYSTEM = "Follow the instructions in the message. Reply with the answer alone."

#: Measured on 2.1.358 (2026-12-31): the model saw neither a tool nor an instruction file.
FLAGS = (
    "--print",
    "--output-format=json",
    "--tools=",
    "--strict-mcp-config",
    "--setting-sources=",
    "--safe-mode",
    "--disable-slash-commands",
    "--no-session-persistence",
)

#: What of the pane's environment stays behind: the session, the role and the order of the
#: agent that works there.
DROPPED = ("CLAUDE", "LEAN_", "HERDR_", "ANTHROPIC_MODEL")
#: ...and what of it says how the human is logged in, and has to come along.
LOGIN = (
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_FOUNDRY",
    "CLAUDE_CODE_USE_VERTEX",
)


def _environment(env: Mapping[str, str]) -> dict[str, str]:
    return {k: v for k, v in env.items() if k in LOGIN or not k.startswith(DROPPED)}


def _result(stdout: str) -> str | None:
    """The answer, or None. An error stands in `result` as well, and with `subtype: success`:
    `is_error` alone tells the two apart, and an error must never pass for an answer."""
    data = json.loads(stdout)
    if not isinstance(data, dict) or data.get("is_error") is not False:
        return None
    text = data.get("result")
    return text if isinstance(text, str) and text.strip() else None


def ask(
    prompt: str,
    *,
    model: str,
    effort: str = "",
    system: str | None = None,
    timeout_s: float,
    env: Mapping[str, str] | None = None,
    runner: Any = subprocess.run,
) -> str | None:
    """The answer, or None for every reason there is not to have one. Never raises.

    The prompt goes through stdin: in the command line every process of the machine could read
    it. An effort outside EFFORTS is left out.
    """
    cmd = [PROGRAM, *FLAGS, f"--model={model}", f"--system-prompt={system or SYSTEM}"]
    if effort in EFFORTS:
        cmd.append(f"--effort={effort}")
    try:
        with tempfile.TemporaryDirectory(prefix="lean-herdr-claude-") as empty:
            done = runner(
                cmd,
                input=prompt,
                cwd=empty,
                env=_environment(os.environ if env is None else env),
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                check=False,
            )
        return _result(done.stdout) if done.returncode == 0 else None
    except OSError, subprocess.SubprocessError, ValueError, RecursionError:
        # A missing program, a run-out time, an answer that is no JSON.
        return None
