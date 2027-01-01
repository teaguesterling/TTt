#!/usr/bin/env python3
"""The example MCP server of the tutorial: duckdb_mcp (`examples/mcp-duckdb.json`).

    python3 tests/test_mcp_example.py

The mock device runs `ttt ask -M duckdb` and the answer must come from the tool.
Needs fastmcp in some Python, `duckdb` on PATH, and a network that gives
`INSTALL duckdb_mcp FROM community`. Without one of them the cases are skipped by name.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # `python3 -I` drops the script's directory
import test_device as td  # noqa: E402
import test_mock_device as tm  # noqa: E402
from test_device import check  # noqa: E402
from test_tools import fast_python  # noqa: E402

FILE = os.path.join(td.REPO, "examples", "mcp-duckdb.json")


def can_install():
    """duckdb_mcp can be installed and loaded, in a throwaway home."""
    with tempfile.TemporaryDirectory() as home:
        p = subprocess.run(["duckdb", "-no-agent", "-c", "INSTALL duckdb_mcp FROM community; LOAD duckdb_mcp"],
                           capture_output=True, text=True, timeout=120, env=dict(os.environ, HOME=home))
        return p.returncode == 0


def shipped():
    print("== the example MCP file, duckdb_mcp, through ttt -M ==")
    py = fast_python()
    if py is None:
        print("  skip  no Python with fastmcp: install it, or put one on PATH")
        return
    if shutil.which("duckdb") is None or not can_install():
        print("  skip  no duckdb on PATH, or INSTALL duckdb_mcp FROM community fails")
        return
    r = tm.Reader()
    r.env["TTT_CODE_PY"] = py

    out = r.sh('ttt ask -M duckdb "Run this: SELECT 6 * 7 AS answer"')
    check("the mock shell has the MCP file `duckdb`, and the answer holds the result of the SQL tool",
          out[0] == 0 and '"answer":42' in out[1] and "canned answer" not in out[1], out)
    out = r.sh('ttt -v ask -M duckdb "Run this: SELECT 40 + 2 AS answer"')
    check("-v shows that the tool `query` ran, and the answer holds 42",
          out[0] == 0 and "tool query" in out[2] and "42" in out[1], out)
    check("-v lists the tools of duckdb_mcp", "tools: " in out[2] and "query" in out[2] and "describe" in out[2], out[2])
    out = r.sh('ttt ask -M duckdb "Capital of France?"')
    check("a question with no SELECT gets its usual canned answer, with tools on",
          out[0] == 0 and "Paris." in out[1], out)
    out = r.sh("ttt ask -M duckdb \"Run this: SELECT * FROM read_text('/etc/hostname')\"")
    check("a read of a local file is refused: the tool result says so, and holds no file text",
          out[0] == 0 and "disallowed" in out[1] and os.uname().nodename not in out[1], out)
    out = r.sh('ttt ask -M duckdb "Run this: SELECT current_setting(\'enable_external_access\') AS a"')
    check("the shipped file turns external access off before it serves", out[0] == 0 and '"a":false' in out[1], out)
    out = r.sh('ttt ask "Run this: SELECT 6 * 7 AS answer"')
    check("without -M the mock does not call a tool", out[0] == 0 and "canned answer" in out[1], out)
    check("the reader's home is untouched", r.untouched(), r.listing())
    check("the mock leaves no temp files", r.left() == [], r.left())
    with open(FILE) as f:
        text = f.read()
    check("the shipped file starts duckdb with -no-agent and loads the extension",
          "-no-agent" in text and "LOAD duckdb_mcp" in text and "mcp_server_start" in text
          and "enable_external_access=false" in text and "lock_configuration=true" in text, text)


GROUPS = {g.__name__: g for g in (shipped,)}

if __name__ == "__main__":
    for name in sys.argv[1:] or GROUPS:
        GROUPS[name]()
    print("\n%d cases: %d passed, %d failed" % (td.passed + td.failed, td.passed, td.failed))
    sys.exit(1 if td.failed else 0)
