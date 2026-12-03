#!/usr/bin/env python3
# Tests for the Witness channel, conversation side
# (SOM-DOC-11064): bin/conversation-channel injects a landed
# WITNESS instruction into the conversation box (a
# kind:"channel" record in the shared thread log,
# system-marked, carrying its id), issues it to the host
# agent through bin/conversation-ask, and writes the reply
# back into channel.md as the TESSERA turn. A fake tesserax
# server (stdlib http.server, the test_conversation shape)
# stands in for the real one. QML rendering of the channel
# turn is graded UNVERIFIED in BUILD.md, like the rest of
# the panel.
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
sys.path.insert(0, BIN)
import channellib as chan  # noqa: E402

HEADER = "# The Witness channel\n\nheader text\n\n---\n\n"
W1 = ("## WITNESS W-001 2026-12-03T00:00:00+00:00\n\n"
      "Report your serve state.\n")
W2 = ("## WITNESS W-002 2026-12-03T02:00:00+00:00\n\n"
      "Report again.\n")


class FakeTessera(BaseHTTPRequestHandler):
    bodies = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/v1/models":
            payload = {"data": [{"id": "fake-model-1"}]}
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        FakeTessera.bodies.append(body)
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            chunks = [
                {"choices": [{"delta": {"content": "Hello "},
                              "finish_reason": None}]},
                {"choices": [{"delta": {"content": "world"},
                              "finish_reason": "stop"}]},
                {"choices": [], "usage": {"total_tokens": 12}},
            ]
            for chunk in chunks:
                self.wfile.write(
                    ("data: " + json.dumps(chunk) + "\n\n")
                    .encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        else:
            payload = {"choices": [{"message": {"content": "whole"},
                                    "finish_reason": "stop"}]}
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


class ChannelCase(unittest.TestCase):
    serve = True

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conv_dir = os.path.join(self.tmp.name, "conversation")
        self.tess_dir = os.path.join(self.tmp.name, "tessera")
        os.makedirs(self.conv_dir)
        os.makedirs(self.tess_dir)
        self.channel_path = os.path.join(self.tmp.name,
                                         "channel.md")
        with open(self.channel_path, "w") as fh:
            fh.write(HEADER + W1)
        self.server = None
        if self.serve:
            FakeTessera.bodies = []
            self.server = ThreadingHTTPServer(
                ("127.0.0.1", 0), FakeTessera)
            threading.Thread(target=self.server.serve_forever,
                             daemon=True).start()
            with open(os.path.join(self.tess_dir, "port"),
                      "w") as fh:
                fh.write(str(self.server.server_address[1]))

    def tearDown(self):
        if self.server:
            self.server.shutdown()
        self.tmp.cleanup()

    def env(self):
        env = dict(os.environ)
        env.update({
            "CONVERSATION_STATE_DIR": self.conv_dir,
            "TESSERA_STATE_DIR": self.tess_dir,
            "CONVERSATION_CHANNEL_FILE": self.channel_path,
        })
        return env

    def channel(self, verb):
        p = subprocess.run(
            [os.path.join(BIN, "conversation-channel"), verb],
            capture_output=True, text=True, env=self.env())
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def mem_records(self):
        path = os.path.join(self.tess_dir, "mem.jsonl")
        if not os.path.exists(path):
            return []
        out = []
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        return out

    def channel_text(self):
        with open(self.channel_path) as fh:
            return fh.read()


class TestRoundTrip(ChannelCase):
    def test_inject_issue_writeback(self):
        report = self.channel("sync")
        self.assertEqual(report["state"], "awaiting-witness")
        proc = report["processed"]
        self.assertEqual(proc["id"], "W-001")
        self.assertTrue(proc["injected"])
        self.assertTrue(proc["answered"])

        # The injection is recorded: a kind:"channel" record
        # in the shared log, carrying the id and the text.
        records = self.mem_records()
        marked = [r for r in records if r.get("kind") == "channel"]
        self.assertEqual(len(marked), 1)
        self.assertEqual(marked[0]["body"]["channelId"], "W-001")
        self.assertIn("Report your serve state.",
                      marked[0]["body"]["text"])
        # And the ask itself was issued, framed as a channel
        # instruction (the model's first user message says so).
        asks = [r for r in records if r.get("kind") == "ask"]
        self.assertTrue(asks)
        self.assertTrue(FakeTessera.bodies)
        sent = FakeTessera.bodies[0]["messages"][-1]["content"]
        self.assertIn("channel instruction W-001", sent)
        self.assertIn("Report your serve state.", sent)

        # The reply is written back as the TESSERA turn.
        text = self.channel_text()
        self.assertIn("## TESSERA W-001", text)
        self.assertIn("Hello world", text)
        # The original turn is byte-identical (append-only).
        self.assertTrue(text.startswith(HEADER + W1))

    def test_second_sync_is_a_noop(self):
        self.channel("sync")
        before = self.channel_text()
        report = self.channel("sync")
        self.assertIsNone(report["processed"])
        self.assertEqual(self.channel_text(), before)
        marked = [r for r in self.mem_records()
                  if r.get("kind") == "channel"]
        self.assertEqual(len(marked), 1)

    def test_one_live_instruction_at_a_time(self):
        with open(self.channel_path, "a") as fh:
            fh.write("\n" + W2)
        report = self.channel("sync")
        self.assertEqual(report["processed"]["id"], "W-001")
        self.assertEqual(report["pending"], ["W-002"])
        report = self.channel("sync")
        self.assertEqual(report["processed"]["id"], "W-002")
        self.assertEqual(report["pending"], [])


class TestModelDown(ChannelCase):
    serve = False

    def test_injected_but_unanswered_no_fake_turn(self):
        report = self.channel("sync")
        proc = report["processed"]
        self.assertTrue(proc["injected"])
        self.assertFalse(proc["answered"])
        self.assertIn("no model answering", proc["reason"])
        self.assertEqual(report["state"], "awaiting-agent")
        # The marker landed; no TESSERA turn was fabricated.
        marked = [r for r in self.mem_records()
                  if r.get("kind") == "channel"]
        self.assertEqual(len(marked), 1)
        self.assertNotIn("## TESSERA", self.channel_text())
        # A retry does not re-inject the marker.
        report = self.channel("sync")
        self.assertFalse(report["processed"]["injected"])
        marked = [r for r in self.mem_records()
                  if r.get("kind") == "channel"]
        self.assertEqual(len(marked), 1)


class TestStatusAndParse(unittest.TestCase):
    def test_parse_and_unanswered(self):
        turns = chan.parse_turns(HEADER + W1 + W2)
        self.assertEqual([t["id"] for t in chan.unanswered(turns)],
                         ["W-001", "W-002"])

    def test_absent_file_is_stated(self):
        env = dict(os.environ)
        env["CONVERSATION_CHANNEL_FILE"] = os.path.join(
            tempfile.gettempdir(), "definitely-no-channel.md")
        p = subprocess.run(
            [os.path.join(BIN, "conversation-channel"), "status"],
            capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0)
        data = json.loads(p.stdout)
        self.assertFalse(data["present"])
        self.assertEqual(data["state"], "absent")


if __name__ == "__main__":
    unittest.main()
