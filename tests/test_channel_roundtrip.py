#!/usr/bin/env python3
# The full update loop, end to end (SOM-DOC-11064): a scratch
# bare remote stands in for the preflight repo; the two
# plugins' real verbs turn the crank —
#
#   seed (W-001 in the remote)
#     -> preflight-channel sync: pull lands W-001 locally and
#        the injection hand-off fires the conversation verb
#     -> conversation-channel sync: the channel record lands
#        in the thread log, the scripted agent (a fake
#        tesserax server) answers, the TESSERA turn is
#        written into the local channel.md
#     -> preflight-channel sync: the answer is pushed
#     -> the remote's channel.md carries BOTH turns
#   ...and a second full turn of the loop (W-002) proves the
#   crank keeps turning.
#
# This test spans two plugin trees: it runs in the fleet
# super-tree layout and skips, stated, in a standalone clone
# (the fleet's discipline — the plugin itself never
# hard-depends on the sibling).
#
# Run: python3 -m unittest discover -s tests -v

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")

sys.path.insert(0, HERE)
from test_channel import FakeTessera, HEADER, W1, W2  # noqa: E402


def find_preflight_bin():
    cand = os.environ.get("PREFLIGHT_BIN")
    if cand and os.path.isfile(os.path.join(cand,
                                            "preflight-channel")):
        return cand
    sib = os.path.normpath(os.path.join(PLUGIN, "..",
                                        "preflight-panel", "bin"))
    if os.path.isfile(os.path.join(sib, "preflight-channel")):
        return sib
    return None


PREFLIGHT_BIN = find_preflight_bin()
requires_preflight = unittest.skipUnless(
    PREFLIGHT_BIN,
    "preflight checkout not present (standalone clone): the "
    "round-trip proof runs in the fleet super-tree layout")


def run(argv, env):
    p = subprocess.run(argv, capture_output=True, text=True,
                       env=env)
    return p.returncode, p.stdout, p.stderr


def git(args, cwd, env):
    rc, out, err = run(["git"] + args, env)
    assert rc == 0, (args, out, err)
    return out


@requires_preflight
class TestFullLoop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="channel-loop-")
        self.env0 = dict(os.environ)
        self.work = os.path.join(self.tmp, "work")
        self.bare = os.path.join(self.tmp, "remote.git")
        self.box_file = os.path.join(self.tmp, "box", "channel.md")
        self.pf_state = os.path.join(self.tmp, "pf-state")
        self.conv_dir = os.path.join(self.tmp, "conversation")
        self.tess_dir = os.path.join(self.tmp, "tessera")
        for d in (self.work, os.path.dirname(self.box_file),
                  self.conv_dir, self.tess_dir):
            os.makedirs(d)
        git(["init", "--quiet", self.work], self.tmp, self.env0)
        git(["-C", self.work, "config", "user.email", "w@t"],
            self.tmp, self.env0)
        git(["-C", self.work, "config", "user.name", "witness"],
            self.tmp, self.env0)
        with open(os.path.join(self.work, "manifest.json"),
                  "w") as fh:
            json.dump({"id": "somacomarchy.preflight",
                       "version": "0.0.0"}, fh)
        self.write_remote(HEADER + W1)
        git(["clone", "--quiet", "--bare", self.work, self.bare],
            self.tmp, self.env0)
        with open(self.box_file, "w") as fh:
            fh.write(HEADER + W1)
        FakeTessera.bodies = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                          FakeTessera)
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write(str(self.server.server_address[1]))

    def tearDown(self):
        self.server.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_remote(self, text):
        with open(os.path.join(self.work, "channel.md"),
                  "w") as fh:
            fh.write(text)
        git(["-C", self.work, "add", "-A"], self.tmp, self.env0)
        git(["-C", self.work, "commit", "--quiet", "-m", "turn"],
            self.tmp, self.env0)

    def push_remote(self):
        git(["-C", self.work, "push", "--quiet", self.bare,
             "HEAD"], self.tmp, self.env0)

    def env(self):
        env = dict(os.environ)
        env.update({
            "PREFLIGHT_STATE_DIR": self.pf_state,
            "PREFLIGHT_REPO_URL": self.bare,
            "PREFLIGHT_CHANNEL_FILE": self.box_file,
            "PREFLIGHT_CHANNEL_CONVERSATION_VERB":
                os.path.join(BIN, "conversation-channel"),
            "CONVERSATION_STATE_DIR": self.conv_dir,
            "TESSERA_STATE_DIR": self.tess_dir,
            "CONVERSATION_CHANNEL_FILE": self.box_file,
        })
        return env

    def crank(self):
        rc, out, err = run(
            [os.path.join(PREFLIGHT_BIN, "preflight-channel"),
             "sync"], self.env())
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    def remote_channel(self):
        probe = os.path.join(self.tmp, "probe-clone")
        if os.path.exists(probe):
            shutil.rmtree(probe)
        git(["clone", "--quiet", self.bare, probe], self.tmp,
            self.env0)
        with open(os.path.join(probe, "channel.md")) as fh:
            return fh.read()

    def test_two_full_turns_of_the_loop(self):
        # Crank 1: W-001 is already local; the hand-off
        # injects it, the scripted agent answers, the
        # TESSERA turn is written into the local file.
        out = self.crank()
        self.assertTrue(out["inject"]["ran"], out["inject"])
        self.assertTrue(
            out["inject"]["result"]["processed"]["answered"])
        with open(self.box_file) as fh:
            box = fh.read()
        self.assertIn("## TESSERA W-001", box)
        self.assertIn("Hello world", box)
        # The injection is recorded in the thread log.
        with open(os.path.join(self.tess_dir, "mem.jsonl")) as fh:
            kinds = [json.loads(line).get("kind")
                     for line in fh if line.strip()]
        self.assertIn("channel", kinds)
        self.assertIn("ask", kinds)

        # Crank 2: the answer rides home.
        out = self.crank()
        self.assertEqual(out["push"]["grade"], "pushed")
        remote = self.remote_channel()
        self.assertIn("## WITNESS W-001", remote)
        self.assertIn("## TESSERA W-001", remote)
        self.assertIn("Hello world", remote)

        # Witness fetches the answer, then issues W-002 on
        # top of it; crank 3 lands and answers it; crank 4
        # carries that answer home too.
        git(["-C", self.work, "fetch", "--quiet", self.bare],
            self.tmp, self.env0)
        git(["-C", self.work, "reset", "--quiet", "--hard",
             "FETCH_HEAD"], self.tmp, self.env0)
        with open(os.path.join(self.work, "channel.md")) as fh:
            current = fh.read()
        self.write_remote(current.rstrip("\n") + "\n\n" + W2)
        self.push_remote()
        out = self.crank()
        self.assertEqual(out["pull"]["landed"], ["W-002"])
        self.assertTrue(
            out["inject"]["result"]["processed"]["answered"])
        out = self.crank()
        self.assertEqual(out["push"]["grade"], "pushed")
        remote = self.remote_channel()
        for marker in ("## WITNESS W-001", "## TESSERA W-001",
                       "## WITNESS W-002", "## TESSERA W-002"):
            self.assertIn(marker, remote)


if __name__ == "__main__":
    unittest.main()
