#!/usr/bin/env python3
# Wrapper for the output-browser render check
# (tests/qml_browser_view_check.py): the Browser tab is
# DRIVEN under the fleet qml-rig with the real probe's
# output over a fixture session — the session line names
# the session, the acts stand in order, the screenshot
# Image reaches Ready with its per-act cache-bust, and a
# second pass over an empty log shows the honest empty
# state standing alone.
#
# The check needs the qml-rig (PySide6 lives in its venv).
# Located the fleet way: CONVERSATION_QML_RIG, else the
# dev sibling ../qml-rig. When no rig is reachable the
# test SKIPS with the reason stated — the fleet's
# stated-skip discipline; on any box with the rig beside
# the tree the check runs and binds.

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
CHECK = os.path.join(HERE, "qml_browser_view_check.py")


def _find_rig():
    env = os.environ.get("CONVERSATION_QML_RIG")
    candidates = []
    if env:
        candidates.append(env)
    candidates.append(os.path.join(os.path.dirname(PLUGIN),
                                   "qml-rig"))
    for path in candidates:
        python = os.path.join(path, "venv", "bin", "python")
        if os.path.isfile(os.path.join(path, "render.py")) \
                and os.path.isfile(python):
            return path
    return None


RIG = _find_rig()

RIGGED = unittest.skipUnless(
    RIG is not None,
    "no qml-rig reachable (CONVERSATION_QML_RIG unset and no "
    "../qml-rig sibling) — the browser-view render check "
    "skips; QML device rendering stays the box's grade")


@RIGGED
class TestBrowserViewRender(unittest.TestCase):

    def test_browser_tab_renders_the_session(self):
        python = os.path.join(RIG, "venv", "bin", "python")
        env = dict(os.environ)
        env["CONVERSATION_QML_RIG"] = RIG
        syslibs = os.path.join(
            RIG, "syslibs", "usr", "lib", "x86_64-linux-gnu")
        if os.path.isdir(syslibs):
            env["LD_LIBRARY_PATH"] = syslibs + os.pathsep + \
                env.get("LD_LIBRARY_PATH", "")
        with tempfile.TemporaryDirectory() as home:
            env["HOME"] = home
            proc = subprocess.run(
                [python, CHECK], env=env,
                capture_output=True, text=True, timeout=300)
        rows = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if line.startswith("{"):
                rows.append(json.loads(line))
        self.assertEqual(len(rows), 1,
                         "check printed no verdict; stdout:\n"
                         + proc.stdout + "\nstderr tail:\n"
                         + proc.stderr[-2000:])
        verdict = rows[0]
        self.assertTrue(
            verdict["ok"],
            "browser view did not render: %s\nstderr tail:\n%s"
            % (json.dumps(verdict, indent=2), proc.stderr[-2000:]))
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
