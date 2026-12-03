#!/usr/bin/env python3
# Tests for the Tessera lane talk verdict in this panel
# (v0.4.8): bin/conversation-lane carries forma 0.4.4's
# connection contract — health, model, then the TALK check
# (one bounded minimal exchange through the lane's own chat
# path) plus the serve-log read — in the same words, so the
# surfaces that consume the lane never disagree. The lane
# grades "serving" only when the exchange returns an answer.
#
# The check runs on the operator's acts, never on the
# probe's poll timer: bin/conversation-probe embeds the
# CACHED verdict (with its age) and the channel standing —
# both asserted here against a fake tesserax server (stdlib
# http.server, the test_channel shape) and fixture state
# dirs.
#
# Run: python3 -m unittest discover -s tests -v

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")
LANE = os.path.join(BIN, "conversation-lane")
PROBE = os.path.join(BIN, "conversation-probe")

TALK_PROMPT = "Reply with one word: ready"


class FakeLane(BaseHTTPRequestHandler):
    """A tesserax-shaped stub. Class knobs stage the states:
    models (list of ids), chat_mode ("answer" | "http500" |
    "empty"), and every POST body is recorded."""

    models = ["fake-model-1"]
    chat_mode = "answer"
    posts = []
    gets = []

    def log_message(self, *args):
        pass

    def _json(self, code, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        FakeLane.gets.append(self.path)
        if self.path == "/health":
            self._json(200, {"status": "ok"})
        elif self.path == "/v1/models":
            self._json(200, {"data": [{"id": m}
                                      for m in FakeLane.models]})
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        FakeLane.posts.append((self.path, body))
        if FakeLane.chat_mode == "http500":
            self._json(500, {"error": "boom"})
        elif FakeLane.chat_mode == "empty":
            self._json(200, {"choices": [
                {"message": {"content": "  "}}]})
        else:
            self._json(200, {"choices": [
                {"message": {"content": "ready"}}]})


class LaneCase(unittest.TestCase):
    def setUp(self):
        FakeLane.models = ["fake-model-1"]
        FakeLane.chat_mode = "answer"
        FakeLane.posts = []
        FakeLane.gets = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                          FakeLane)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.tmp = tempfile.mkdtemp(prefix="lane-test-")
        self.tess_state = os.path.join(self.tmp, "tessera")
        self.conv_state = os.path.join(self.tmp, "conversation")
        os.makedirs(self.tess_state)
        os.makedirs(self.conv_state)
        with open(os.path.join(self.tess_state, "port"),
                  "w", encoding="utf-8") as fh:
            fh.write("%d\n" % self.port)
        self.env = dict(os.environ)
        self.env["TESSERA_STATE_DIR"] = self.tess_state
        self.env["CONVERSATION_STATE_DIR"] = self.conv_state
        self.env["HOME"] = self.tmp

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def run_lane(self, *args):
        out = subprocess.run([sys.executable, LANE] + list(args),
                             capture_output=True, text=True,
                             env=self.env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def write_log(self, text):
        with open(os.path.join(self.tess_state, "serve.log"),
                  "w", encoding="utf-8") as fh:
            fh.write(text)


class TestTalkCheck(LaneCase):
    def test_serving_only_when_the_exchange_answers(self):
        block = self.run_lane("check")
        self.assertEqual(block["state"], "serving")
        self.assertEqual(block["model"], "fake-model-1")
        self.assertEqual(block["port"], self.port)
        self.assertIsNone(block["reason"])
        self.assertIsNone(block["remedy"])
        self.assertIsNone(block["log"])
        # Health gated everything: /health was read before
        # the model, and the talk exchange is ONE bounded
        # POST with forma's constants.
        self.assertEqual(FakeLane.gets[0], "/health")
        self.assertEqual(len(FakeLane.posts), 1)
        path, body = FakeLane.posts[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["messages"][0]["content"],
                         TALK_PROMPT)
        self.assertEqual(body["max_tokens"], 32)
        # The verdict is cached for the probe, stamped.
        cache = os.path.join(self.conv_state, "lane-state.json")
        with open(cache, encoding="utf-8") as fh:
            record = json.load(fh)
        self.assertEqual(record["lane"]["state"], "serving")
        self.assertTrue(record["checkedAt"])

    def test_status_reads_the_cache_with_its_age(self):
        self.run_lane("check")
        block = self.run_lane("status")
        self.assertEqual(block["state"], "serving")
        self.assertIsNotNone(block["checkedAt"])
        self.assertGreaterEqual(block["ageSec"], 0)

    def test_status_before_any_check_is_unchecked(self):
        block = self.run_lane("status")
        self.assertEqual(block["state"], "unchecked")
        self.assertIsNone(block["checkedAt"])
        self.assertIn("has not run yet", block["reason"])
        self.assertEqual(FakeLane.posts, [])

    def test_http_failure_is_unreachable_model(self):
        FakeLane.chat_mode = "http500"
        block = self.run_lane("check")
        self.assertEqual(block["state"], "unreachable-model")
        self.assertEqual(block["model"], "fake-model-1")
        self.assertEqual(
            block["reason"],
            "model unreachable: POST /v1/chat/completions "
            "on port %d answered HTTP 500" % self.port)
        self.assertIn("Tessera panel", block["remedy"])

    def test_empty_answer_is_unreachable_model(self):
        FakeLane.chat_mode = "empty"
        block = self.run_lane("check")
        self.assertEqual(block["state"], "unreachable-model")
        self.assertEqual(
            block["reason"],
            "model unreachable: POST /v1/chat/completions "
            "on port %d returned an empty answer" % self.port)

    def test_no_model_named_is_unreachable_model(self):
        FakeLane.models = []
        block = self.run_lane("check")
        self.assertEqual(block["state"], "unreachable-model")
        self.assertIsNone(block["model"])
        self.assertEqual(
            block["reason"],
            "model unreachable: GET /v1/models on port %d "
            "reported no model — nothing to talk to" % self.port)
        # No model named: the talk check never runs.
        self.assertEqual(FakeLane.posts, [])

    def test_log_errors_ride_beside_a_serving_verdict(self):
        self.write_log("boot line\nerror: nvrtc failed once\n"
                       "ok line\nERROR: a second failure\n")
        block = self.run_lane("check")
        self.assertEqual(block["state"], "serving")
        self.assertEqual(block["log"]["errors"], 2)
        self.assertEqual(block["log"]["latest"],
                         "ERROR: a second failure")


class TestDownStates(LaneCase):
    def dead_port(self):
        # A port nothing listens on: bind, take the number,
        # close.
        import socket
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        return port

    def test_refused_with_port_recorded(self):
        port = self.dead_port()
        with open(os.path.join(self.tess_state, "port"),
                  "w", encoding="utf-8") as fh:
            fh.write("%d\n" % port)
        block = self.run_lane("check")
        self.assertEqual(block["state"], "down")
        self.assertEqual(
            block["reason"],
            "no serve process: GET /health on port %d was "
            "refused — the Tessera server is not running" % port)

    def test_refused_without_a_port_file(self):
        port = self.dead_port()
        os.remove(os.path.join(self.tess_state, "port"))
        block = self.run_lane("check", "--port=%d" % port)
        self.assertEqual(block["state"], "down")
        self.assertEqual(
            block["reason"],
            "lane not standing: no serve port is recorded "
            "in the Tessera state dir, and no serve process "
            "answers on port %d" % port)


class TestProbeEmbedding(LaneCase):
    def test_probe_carries_lane_and_channel(self):
        self.run_lane("check")
        channel_file = os.path.join(self.tmp, "channel.md")
        with open(channel_file, "w", encoding="utf-8") as fh:
            fh.write("# The Witness channel\n\n"
                     "## WITNESS W-001 2026-12-03T00:00:00+00:00\n\n"
                     "Report your serve state.\n")
        env = dict(self.env)
        env["CONVERSATION_CHANNEL_FILE"] = channel_file
        out = subprocess.run([PROBE], capture_output=True,
                             text=True, env=env, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        status = json.loads(out.stdout)
        # Health-grade server block, unchanged in shape.
        self.assertTrue(status["server"]["up"])
        # The talk verdict rides beside it, from the cache.
        self.assertEqual(status["lane"]["state"], "serving")
        self.assertEqual(status["lane"]["model"],
                         "fake-model-1")
        # The channel standing: one unanswered instruction.
        self.assertTrue(status["channel"]["present"])
        self.assertEqual(status["channel"]["state"],
                         "awaiting-agent")
        self.assertEqual(status["channel"]["pending"], ["W-001"])


class TestPanelWiring(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(PLUGIN, name),
                  encoding="utf-8") as fh:
            return fh.read()

    def test_premise_on_the_panels_face(self):
        panel = self.read("Panel.qml")
        self.assertIn("how instructions reach the agent on "
                      "this box", panel)

    def test_channel_crank_is_in_the_panel(self):
        panel = self.read("Panel.qml")
        self.assertIn("Sync channel", panel)
        self.assertIn("Channel — the Witness update loop",
                      panel)
        probe_qml = self.read("Probe.qml")
        self.assertIn("bin/conversation-channel", probe_qml)
        self.assertIn("runChannelSync", probe_qml)

    def test_talk_verdict_is_in_the_panel(self):
        panel = self.read("Panel.qml")
        self.assertIn("talk check: ", panel)
        self.assertIn("runLaneCheck", panel)
        probe_qml = self.read("Probe.qml")
        self.assertIn("bin/conversation-lane", probe_qml)
        self.assertIn("laneState", probe_qml)


if __name__ == "__main__":
    unittest.main()
