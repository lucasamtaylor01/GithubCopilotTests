"""
hooks_demo.py - see GitHub Copilot SDK hooks in action.

What it does:
  1. Starts a Copilot session with three hooks registered.
  2. Asks the agent to list files and read one, so it has to call tools.
  3. Every hook prints a line, so you can watch WHEN each one fires.
  4. The pre-tool hook BLOCKS any tool that isn't read-only.

Setup (Debian / Pop!_OS):
  - Install the GitHub Copilot CLI and sign in (the SDK talks to it).
  - python3 -m venv .venv && source .venv/bin/activate
  - pip install github-copilot-sdk
  - python hooks_demo.py

The SDK is in public preview, so names may change. If something breaks,
check the hooks docs: https://docs.github.com/en/copilot/how-tos/copilot-sdk/features/hooks
"""

import asyncio
from datetime import datetime

from copilot import CopilotClient
from copilot.session import PermissionHandler

# Tools the agent is allowed to use. Anything else gets denied by the hook.
READ_ONLY_TOOLS = ["read_file", "glob", "grep", "view", "ls"]


def log(tag: str, msg: str) -> None:
    """Print a timestamped line so you can see the order hooks run in."""
    print(f"{datetime.now():%H:%M:%S}  [{tag}] {msg}")


# ---------------------------------------------------------------------------
# HOOK 1: runs once, when the session starts
# ---------------------------------------------------------------------------
async def on_session_start(input_data, invocation):
    log("SESSION START", f"session id = {invocation.get('session_id')}")
    return None  # None = "I have nothing to change"


# ---------------------------------------------------------------------------
# HOOK 2: runs BEFORE every tool call (the "checkpoint guard")
# ---------------------------------------------------------------------------
async def on_pre_tool_use(input_data, invocation):
    tool = input_data["toolName"]
    args = input_data.get("toolArgs")
    log("PRE TOOL", f"agent wants to call {tool!r} with {args}")

    if tool not in READ_ONLY_TOOLS:
        log("PRE TOOL", f"DENIED {tool!r}")
        return {
            "permissionDecision": "deny",
            "permissionDecisionReason": f"Only read-only tools are allowed; {tool!r} was blocked.",
        }

    log("PRE TOOL", f"allowed {tool!r}")
    return {"permissionDecision": "allow"}


# ---------------------------------------------------------------------------
# HOOK 3: runs AFTER a tool finishes (good for logging / auditing)
# ---------------------------------------------------------------------------
async def on_post_tool_use(input_data, invocation):
    tool = input_data["toolName"]
    result = str(input_data.get("toolResult", ""))[:80]  # first 80 chars only
    log("POST TOOL", f"{tool!r} finished -> {result!r}...")
    return None


async def main():
    client = CopilotClient()
    await client.start()

    # This is where the hooks get plugged in.
    session = await client.create_session(
        on_permission_request=PermissionHandler.approve_all,
        hooks={
            "on_session_start": on_session_start,
            "on_pre_tool_use": on_pre_tool_use,
            "on_post_tool_use": on_post_tool_use,
        },
    )

    log("APP", "sending prompt...")
    response = await session.send_and_wait(
        {
            "prompt": (
                "List the files in the current folder, read hooks_demo.py, "
                "then create a file called notes.txt with a one-line summary."
            )
        }
    )

    # The agent should report that creating notes.txt was blocked.
    log("APP", "final answer:")
    print(response.data.content if response else "(no response)")

    await client.stop()


if __name__ == "__main__":
    asyncio.run(main())