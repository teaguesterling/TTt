#!/usr/bin/env python3
"""A small MCP server over stdio, for tests/test_tools.py. It needs fastmcp.

    python3 tests/mcp_echo.py [PID_FILE]

With PID_FILE, the server writes its pid there, and the pid of each child that
`wait`, `child` or `stubborn` starts, one on a line. ECHO_START_WAIT=N: wait N
seconds before the server answers anything. ECHO_START_CHILD=1: first start a
child process that ignores SIGTERM and SIGINT.
"""
import os
import subprocess
import sys
import time

os.environ["FASTMCP_ENV_FILE"] = "/dev/null"
os.environ["FASTMCP_LOG_LEVEL"] = "ERROR"  # no start line on stderr: a test counts the lines of ttt
from fastmcp import FastMCP  # noqa: E402

PIDS = sys.argv[1] if len(sys.argv) > 1 else ""
mcp = FastMCP("echo")


def record(pid):
    if PIDS:
        with open(PIDS, "a") as f:
            f.write("%d\n" % pid)


@mcp.tool
def echo(text: str) -> str:
    """Give the text back."""
    return "echo: " + text


@mcp.tool
def env() -> str:
    """The environment of this server, one NAME=VALUE on a line."""
    return "\n".join("%s=%s" % kv for kv in sorted(os.environ.items()))


@mcp.tool
def big(n: int) -> str:
    """n characters."""
    return "x" * n


@mcp.tool
def wait(seconds: float) -> str:
    """Start a child process, then answer after that many seconds."""
    child = subprocess.Popen(["sleep", "600"])
    record(child.pid)
    time.sleep(seconds)
    return "waited"


@mcp.tool
def child() -> str:
    """Start a child process that stays, and answer at once."""
    kid = subprocess.Popen(["sleep", "600"])
    record(kid.pid)
    return "started"


STUBBORN = [sys.executable, "-c", "import signal, time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            "signal.signal(signal.SIGINT, signal.SIG_IGN)\ntime.sleep(600)"]


@mcp.tool
def stubborn() -> str:
    """Start a child process that ignores SIGTERM and SIGINT, and answer at once."""
    kid = subprocess.Popen(STUBBORN)
    record(kid.pid)
    return "started"


@mcp.tool
def die() -> str:
    """The server exits in the middle of the call."""
    os._exit(1)


if __name__ == "__main__":
    record(os.getpid())
    if os.environ.get("ECHO_START_CHILD"):
        record(subprocess.Popen(STUBBORN).pid)
    time.sleep(float(os.environ.get("ECHO_START_WAIT") or 0))  # a server that does not come up
    mcp.run(show_banner=False)
