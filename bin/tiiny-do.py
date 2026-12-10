#!/usr/bin/env python3
"""`ttt do`: one lackpy intent, under a read-only profile.

    <lackpy's python> tiiny-do.py WORKSPACE INTENT      -> lackpy's JSON result

WORKSPACE is what the program reads. It configures nothing: by default lackpy
loads WORKSPACE/.lackpy/config.toml, which can start commands and name the URL
your API key is sent to. The configuration here is ~/.lackpy/config.toml. Its
default profile still picks the model; the profile's policy is replaced.

When no template or rule covers the intent and that file names no inference
provider, the device ttt selected writes the program.
"""
import ast
import asyncio
import dataclasses
import json
import os
import secrets
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import tiinylib  # noqa: E402  (which device, its key, and its chat model)

DEVICE_TIER = "ttt-device"


def read_policy(workspace, home):
    """WORKSPACE's own settings may deny a read, never grant one.

    Grants come from a load that cannot see WORKSPACE: a name beside it that does
    not exist, so your relative paths ("../x") still mean the same place.
    """
    from lackpy.run.paths import PathPolicy, load_policy

    if workspace == home:  # in your home directory, those settings are your own
        return load_policy(workspace, home=home)
    nowhere = workspace.parent / (".ttt-none-" + secrets.token_hex(8))
    yours = load_policy(nowhere, home=home)
    theirs = load_policy(workspace, home=home)
    narrowing = [r for r in theirs.rules if r.effect != "allow"]
    return PathPolicy(workspace, yours.rules + narrowing, yours.extra_dirs,
                      protected=theirs.protected)


def has_model(config):
    """Whether your configuration names a model tier that lackpy will use."""
    return any(config.inference_providers.get(n, {}).get("plugin") in ("woollama", "cascade")
               for n in config.inference_order if n not in ("templates", "rules"))


def with_device(config, device):
    """`config` plus one tier: the chat model on `device`, with that device's key."""
    if "%" in device.addr:
        raise tiinylib.DeviceError(
            "lackpy cannot connect to an IPv6 address with a zone (%s); use the unit's "
            "IPv4 address, or set a provider in ~/.lackpy/config.toml" % device.addr, "config")
    model = device.require_chat_model()
    # lackpy's HTTP client honours proxy variables, and would hand the proxy the key.
    for name in [n for n in os.environ if n.lower().endswith("_proxy")]:
        del os.environ[name]
    tier = {"plugin": "woollama", "model": "openai/" + model,
            "base_url": device.base + "/v1", "api_key": device.key,  # never OPENAI_*
            "params": {"max_tokens": 2000, "enable_thinking": False,
                       "chat_template_kwargs": {"enable_thinking": False}}}
    return dataclasses.replace(
        config, inference_order=[*config.inference_order, DEVICE_TIER],
        inference_providers={**config.inference_providers, DEVICE_TIER: tier})


def assigned_name(program):
    """The name `program`'s last statement assigns, if it assigns exactly one."""
    try:
        last = ast.parse(program).body[-1]
    except (SyntaxError, IndexError):
        return None
    if isinstance(last, ast.Assign) and len(last.targets) == 1:
        target = last.targets[0]
    elif isinstance(last, ast.AnnAssign) and last.value is not None:
        target = last.target
    else:
        return None
    return target.id if isinstance(target, ast.Name) else None


def second_run(again, name):
    """The parts of delegate()'s result that describe a run, from `again`."""
    from lackpy.service import _traced_paths

    return {"output": again.variables[name], "stdout": again.stdout,
            "trace": [dataclasses.asdict(e) for e in again.trace.entries],
            "files_read": _traced_paths(again.trace, ("Path.read_text", "Path.read_bytes")),
            "files_modified": _traced_paths(again.trace,
                                            ("Path.write_text", "Path.write_bytes"))}


def run(workspace, intent):
    from lackpy.config import load_config
    from lackpy.profiles import Profile
    # An older lackpy parses `policy` and ignores it. Without this, refuse to run.
    from lackpy.run.paths import read_only_policy  # noqa: F401
    from lackpy.service import LackpyService

    workspace, home = Path(workspace).resolve(), Path.home().resolve()
    loaded = []

    def loader(ws):
        loaded.append(ws)
        return read_policy(Path(ws), home)

    # Every key that can start a command or import a module is emptied, yours too:
    # a read needs none of them.
    config = dataclasses.replace(load_config(home), mcp_servers={}, mcp_host_configs=[],
                                 tools=[], virtual_tools=[], tool_providers={})
    table = config.profiles.get(config.profile_default)
    base = Profile.from_config(table) if table else Profile()
    profile = dataclasses.replace(base, policy={"read_only": True})

    async def ask(svc, profile):
        result = await svc.delegate(intent, profile=profile)
        # lackpy returns the value of a final expression only, and models often end
        # in `result = …`. delegate() does not return the variables; run_program()
        # does, so run it again (it is read-only). The two runs can differ (clock,
        # files), so everything shown comes from one of them.
        if result.get("success") and result.get("output") is None:
            name = assigned_name(result.get("program") or "")
            if name:
                again = await svc.run_program(result["program"], profile=profile)
                if again.success and name in again.variables:
                    result.update(second_run(again, name))
                else:
                    why = str(again.error or "no value").strip().splitlines()[-1][:200]
                    result["note"] = ("no value for %r: the second run, made to read it, "
                                      "failed (%s)" % (name, why))
        return result

    def delegate(config, profile):
        svc = LackpyService(workspace=workspace, config=config, path_policy_loader=loader)
        return asyncio.run(ask(svc, profile))

    try:
        result = delegate(config, profile)
    except RuntimeError:  # no program: nothing has run, and a model has to write one
        if has_model(config):
            raise
        try:
            device = tiinylib.resolve()
            config = with_device(config, device)
        except tiinylib.DeviceError as e:
            raise RuntimeError("no template or rule fits, and the device cannot be the "
                               "model: %s" % e) from None
        with device.lock():  # the device serves one request at a time
            # A profile's model name is for your providers, not the device.
            result = delegate(config, dataclasses.replace(profile, model=None))
    # If lackpy stops asking for the policy, it ran under its own: show nothing.
    if result.get("success") and not loaded:
        raise RuntimeError("lackpy did not use ttt's read policy; result withheld")
    return result


try:
    result = run(*sys.argv[1:])
except Exception as e:  # one JSON envelope for every outcome, as lackpy's command does
    result = {"success": False, "error": "%s: %s" % (type(e).__name__, e)}
print(json.dumps(result, default=str))
sys.exit(0 if result.get("success") else 1)
