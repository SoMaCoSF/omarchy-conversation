#!/usr/bin/env python3
# The output browser's feed and face (v0.4.9).
#
# The Browser tab renders the probe's browserView block:
# the most recent browser session's acts, assembled by
# bin/conversation-probe from the lane's own tool records
# in the shared log. These tests pin the assembly against
# fixture records written in the lane's exact grammar
# (browserlib.receipt_tool_call / receipt_adapter_refusal):
#
#   - a record belongs to a session when its parent is the
#     session's UUID; a call refused in the adapter before
#     any session existed parents to its turn and belongs
#     to no session — it can neither create nor displace
#     one;
#   - the acts ride in record order, each with its tool,
#     its gate mark (the closed sensitive pair), its
#     verdict, and a one-line headline of its outcome;
#   - a read_text act carries the record's text block (the
#     summarized text and its true length);
#   - a screenshot act carries the capture's name and the
#     path the probe joined it to — the panel never builds
#     a path;
#   - no tool records (or none parented to a session) is
#     the honest empty block, never a dressed demo.
#
# And the face: the Browser tab exists in Panel.qml, its
# section holds no control that could send a browser act
# (read-only by construction), and Probe.qml carries the
# block to the panel.

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
PROBE = os.path.join(PLUGIN, "bin", "conversation-probe")

SESSION = "11111111-2222-8333-8444-555555555555"
OLD_SESSION = "99999999-8888-8777-8666-555555555555"


def record(idx, tool, parent, turn, via, outcome, args=None):
    return {
        "id": "rec-%02d" % idx, "idStatus": "PROVISIONAL",
        "ts": "2026-12-03T05:%02d:00-08:00" % idx,
        "kind": "tool", "summary": "browser %s" % tool,
        "body": {"surface": "conversation",
                 "toolSurface": "browser-host",
                 "parent": parent, "turn": turn, "via": via,
                 "tool": tool, "args": args or {},
                 "outcome": outcome},
    }


def fixture_records():
    return [
        # A pre-session adapter refusal: parented to its
        # turn, belongs to no session.
        record(0, "delete_cookies", "turn-0", "turn-0", "adapter",
               {"ok": False,
                "adapterRefusal": "undeclared tool — the closed "
                                  "set is the whole surface"}),
        # An older session, superseded by the newer one.
        record(1, "open", OLD_SESSION, "turn-1", "loop",
               {"ok": True,
                "result": {"url": "https://old.example/",
                           "title": "Old"}},
               {"url": "https://old.example/"}),
        # The current session, every tool in the closed set.
        record(2, "open", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"url": "https://example.org/page",
                           "title": "Fixture Page"}},
               {"url": "https://example.org/page"}),
        record(3, "read_text", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"text": "fixture fox reads 42 tokens",
                           "textChars": 5000}}),
        record(4, "click", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"clicked": "#go",
                           "url": "https://example.org/next"}},
               {"selector": "#go"}),
        record(5, "type", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"selector": "#q", "chars": 5}},
               {"selector": "#q", "text": "hello"}),
        record(6, "eval", SESSION, "turn-2", "loop",
               {"ok": True, "result": {"value": "Fixture Page"}},
               {"expression": "document.title"}),
        record(7, "screenshot", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"format": "png", "byte_len": 1234},
                "capture": "browser-fixture.png"}),
        # The gate refusing: no token, no dispatch.
        record(8, "submit", SESSION, "turn-2", "tap",
               {"ok": False, "refused": True,
                "receipt": {"action": "submit", "approved": False,
                            "reason": "no approval token"}},
               {"selector": "#go"}),
        # The same gated act, tapped and run.
        record(9, "submit", SESSION, "turn-2", "tap",
               {"ok": True,
                "result": {"submitted": True,
                           "url": "https://example.org/done"}},
               {"selector": "#go"}),
        record(10, "fill_credentials", SESSION, "turn-2", "adapter",
               {"ok": False,
                "adapterRefusal": "credential seam not configured"},
               {"username_selector": "#u",
                "password_selector": "#p"}),
        record(11, "open", SESSION, "turn-2", "loop",
               {"ok": False, "error": "net::ERR_NAME_NOT_RESOLVED"},
               {"url": "https://gone.example/"}),
        # A later turn's pre-session refusal: still no
        # session of its own, and it must not displace the
        # standing one.
        record(12, "eval", "turn-9", "turn-9", "adapter",
               {"ok": False, "adapterRefusal": "lane absent"}),
    ]


class ProbeCase(unittest.TestCase):

    def run_probe(self, records):
        tmp = tempfile.mkdtemp(prefix="browser-view-")
        tessera = os.path.join(tmp, "tessera")
        conv = os.path.join(tmp, "conversation")
        os.makedirs(os.path.join(conv, "captures"))
        os.makedirs(tessera)
        with open(os.path.join(tessera, "mem.jsonl"), "w") as fh:
            for row in records:
                fh.write(json.dumps(row) + "\n")
        env = dict(os.environ)
        env["TESSERA_STATE_DIR"] = tessera
        env["CONVERSATION_STATE_DIR"] = conv
        env["HOME"] = tmp
        out = subprocess.run([PROBE], env=env, capture_output=True,
                             text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr[-500:])
        self.conv = conv
        return json.loads(out.stdout)


class TestBrowserViewAssembly(ProbeCase):

    def test_most_recent_session_in_order(self):
        status = self.run_probe(fixture_records())
        view = status["browserView"]
        self.assertTrue(view["present"])
        self.assertEqual(view["session"], SESSION)
        self.assertEqual(view["sessions"], 2)
        self.assertFalse(view["windowBounded"])
        tools = [a["tool"] for a in view["acts"]]
        self.assertEqual(tools, ["open", "read_text", "click",
                                 "type", "eval", "screenshot",
                                 "submit", "submit",
                                 "fill_credentials", "open"])

    def test_headlines_and_verdicts(self):
        view = self.run_probe(fixture_records())["browserView"]
        acts = {a["id"]: a for a in view["acts"]}
        self.assertEqual(acts["rec-02"]["headline"],
                         "opened https://example.org/page — "
                         "Fixture Page")
        self.assertEqual(acts["rec-02"]["verdict"], "ok")
        self.assertEqual(acts["rec-03"]["headline"],
                         "read 5000 chars of page text")
        self.assertEqual(acts["rec-04"]["headline"],
                         "clicked #go → https://example.org/next")
        self.assertEqual(acts["rec-05"]["headline"],
                         "typed 5 chars into #q")
        self.assertEqual(acts["rec-06"]["headline"],
                         "eval — document.title")
        self.assertEqual(acts["rec-08"]["verdict"], "refused")
        self.assertEqual(acts["rec-08"]["headline"],
                         "refused at the approval gate — "
                         "no approval token")
        self.assertEqual(acts["rec-09"]["headline"],
                         "submitted via #go → "
                         "https://example.org/done")
        self.assertEqual(acts["rec-10"]["verdict"],
                         "refused-adapter")
        self.assertEqual(acts["rec-10"]["headline"],
                         "refused in the adapter — "
                         "credential seam not configured")
        self.assertEqual(acts["rec-11"]["verdict"], "error")
        self.assertEqual(acts["rec-11"]["headline"],
                         "error — net::ERR_NAME_NOT_RESOLVED")

    def test_gate_marks_the_sensitive_pair_only(self):
        view = self.run_probe(fixture_records())["browserView"]
        gated = {a["tool"] for a in view["acts"] if a["gated"]}
        self.assertEqual(gated, {"submit", "fill_credentials"})

    def test_text_block_carries_the_records_bound(self):
        view = self.run_probe(fixture_records())["browserView"]
        text = {a["id"]: a for a in view["acts"]}["rec-03"]["text"]
        self.assertEqual(text["text"], "fixture fox reads 42 tokens")
        self.assertEqual(text["textChars"], 5000)
        self.assertEqual(text["shownChars"],
                         len("fixture fox reads 42 tokens"))

    def test_screenshot_capture_path_joined_by_the_probe(self):
        view = self.run_probe(fixture_records())["browserView"]
        shot = {a["id"]: a for a in view["acts"]}["rec-07"]
        self.assertEqual(shot["headline"],
                         "screenshot — browser-fixture.png "
                         "(1234 bytes)")
        self.assertEqual(shot["capture"]["name"],
                         "browser-fixture.png")
        self.assertEqual(
            shot["capture"]["path"],
            os.path.join(self.conv, "captures",
                         "browser-fixture.png"))

    def test_no_sessions_is_the_honest_empty_block(self):
        rows = [r for r in fixture_records()
                if r["body"]["parent"] == r["body"]["turn"]]
        view = self.run_probe(rows)["browserView"]
        self.assertFalse(view["present"])
        self.assertIsNone(view["session"])
        self.assertEqual(view["acts"], [])

    def test_no_log_at_all_is_the_empty_block(self):
        tmp = tempfile.mkdtemp(prefix="browser-view-empty-")
        env = dict(os.environ)
        env["TESSERA_STATE_DIR"] = os.path.join(tmp, "tessera")
        env["CONVERSATION_STATE_DIR"] = os.path.join(tmp, "conv")
        env["HOME"] = tmp
        out = subprocess.run([PROBE], env=env, capture_output=True,
                             text=True, timeout=60)
        view = json.loads(out.stdout)["browserView"]
        self.assertFalse(view["present"])
        self.assertEqual(view["acts"], [])


class TestBrowserFace(unittest.TestCase):

    def setUp(self):
        with open(os.path.join(PLUGIN, "Panel.qml"),
                  encoding="utf-8") as fh:
            self.panel = fh.read()
        with open(os.path.join(PLUGIN, "Probe.qml"),
                  encoding="utf-8") as fh:
            self.probe = fh.read()

    def test_tab_button_and_section_exist(self):
        self.assertIn('text: "Browser"', self.panel)
        self.assertIn('root.selectTab("browser")', self.panel)
        self.assertIn('visible: root.activeTab === "browser"',
                      self.panel)

    def test_section_is_read_only_by_construction(self):
        start = self.panel.index("// ---- Browser tab")
        end = self.panel.index("// end Browser tab")
        section = self.panel[start:end]
        # No control, no process, no act verb: the section
        # renders records and nothing else. (The tab BUTTON
        # lives in the tab bar, outside this section.)
        self.assertNotIn("Button", section)
        self.assertNotIn("Process", section)
        self.assertNotIn("onClicked", section)
        self.assertIn("Watching only", section)

    def test_empty_state_words(self):
        self.assertIn("no browser session yet — the lane stands "
                      "when the model first drives it", self.panel)

    def test_image_discipline(self):
        start = self.panel.index("// ---- Browser tab")
        end = self.panel.index("// end Browser tab")
        section = self.panel[start:end]
        self.assertIn('objectName: "browserShotImage"', section)
        self.assertIn('"?act=" + String(modelData.id)', section)
        self.assertIn("cache: false", section)
        # The path is the record's, joined by the probe —
        # the panel never constructs one from a file name.
        self.assertIn("String(modelData.capture.path)", section)
        self.assertNotIn("captures/", section)

    def test_probe_carries_the_block(self):
        self.assertIn("browserView", self.probe)
        self.assertIn("browserActs", self.probe)
        self.assertIn("browserSessionPresent", self.probe)


if __name__ == "__main__":
    unittest.main()
