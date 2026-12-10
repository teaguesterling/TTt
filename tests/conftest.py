"""The tests are plain scripts (`python3 tests/<file>.py`). Under pytest, each
file is one item that runs the script and passes if it exits 0."""
import subprocess
import sys

import pytest


class ScriptItem(pytest.Item):
    def runtest(self):
        r = subprocess.run([sys.executable, str(self.path)], capture_output=True, text=True,
                           timeout=900)
        assert r.returncode == 0, r.stdout[-6000:] + r.stderr[-2000:]


class Script(pytest.File):
    def collect(self):
        yield ScriptItem.from_parent(self, name="script")


def pytest_pycollect_makemodule(module_path, parent):
    # Never import these: they run, and exit, at module level.
    return Script.from_parent(parent, path=module_path)
