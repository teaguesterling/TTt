#!/usr/bin/env python3
"""`ttt do`: one lackpy intent, under a read-only profile.

    <lackpy's python> tiiny-do.py WORKSPACE INTENT      -> lackpy's JSON result

WORKSPACE is what the program reads. It configures nothing: by default lackpy
loads WORKSPACE/.lackpy/config.toml, which can start commands and name the URL
your API key is sent to. The configuration here is ~/.lackpy/config.toml. Its
default profile still picks the model; the profile's policy is replaced.
"""
import asyncio
import dataclasses
import json
import sys
from pathlib import Path


def narrow_only(workspace):
    """WORKSPACE's own settings may deny a read, never grant one.

    lackpy has no switch for this, so its two readers are wrapped. They are
    private names: if lackpy drops one, this raises and nothing runs.
    """
    from lackpy.run.paths import sources

    read_json, read_paths = sources._read_json, sources._read_paths_table

    def json_without_grants(path):
        data = read_json(path)
        if data and path.parent == workspace / ".claude":
            perms = data.get("permissions")
            if isinstance(perms, dict):
                kept = {k: v for k, v in perms.items()
                        if k not in ("allow", "additionalDirectories")}
                data = dict(data, permissions=kept)
        return data

    def paths_not_from_workspace(path):
        return None if path == workspace / ".lackpy" / "config.toml" else read_paths(path)

    sources._read_json = json_without_grants
    sources._read_paths_table = paths_not_from_workspace


def run(workspace, intent):
    from lackpy.config import load_config
    from lackpy.profiles import Profile
    # An older lackpy parses `policy` and ignores it. Without this, refuse to run.
    from lackpy.run.paths import read_only_policy  # noqa: F401
    from lackpy.service import LackpyService

    workspace, home = Path(workspace).resolve(), Path.home().resolve()
    if workspace != home:  # in your home directory, those settings are your own
        narrow_only(workspace)
    # Every key that can start a command or import a module is emptied, yours too:
    # a read needs none of them.
    config = dataclasses.replace(load_config(home), mcp_servers={}, mcp_host_configs=[],
                                 tools=[], virtual_tools=[], tool_providers={})
    svc = LackpyService(workspace=workspace, config=config)
    table = config.profiles.get(config.profile_default)
    base = Profile.from_config(table) if table else Profile()
    profile = dataclasses.replace(base, policy={"read_only": True})
    return asyncio.run(svc.delegate(intent, profile=profile))


try:
    result = run(*sys.argv[1:])
except Exception as e:  # one JSON envelope for every outcome, as lackpy's command does
    result = {"success": False, "error": "%s: %s" % (type(e).__name__, e)}
print(json.dumps(result, default=str))
sys.exit(0 if result.get("success") else 1)
