#!/usr/bin/env python3
"""`ttt do`: one lackpy intent, under a read-only profile.

    <lackpy's python> tiiny-do.py WORKSPACE INTENT      -> lackpy's JSON result

lackpy's command takes only the NAME of a profile in WORKSPACE/.lackpy/config.toml,
and ttt does not write into your directory, so this passes the profile through
the library. The workspace's default profile still picks the model; its policy
is replaced.
"""
import asyncio
import dataclasses
import json
import sys
from pathlib import Path


def run(workspace, intent):
    from lackpy.profiles import Profile
    # An older lackpy parses `policy` and ignores it. Without this, refuse to run.
    from lackpy.run.paths import read_only_policy  # noqa: F401
    from lackpy.service import LackpyService

    svc = LackpyService(workspace=Path(workspace))
    table = svc._config.profiles.get(svc._config.profile_default)
    base = Profile.from_config(table) if table else Profile()
    profile = dataclasses.replace(base, policy={"read_only": True})
    return asyncio.run(svc.delegate(intent, profile=profile))


try:
    result = run(*sys.argv[1:])
except Exception as e:  # one JSON envelope for every outcome, as lackpy's command does
    result = {"success": False, "error": "%s: %s" % (type(e).__name__, e)}
print(json.dumps(result, default=str))
sys.exit(0 if result.get("success") else 1)
