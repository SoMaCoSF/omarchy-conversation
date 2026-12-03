#!/usr/bin/env python3
# Tests for somacomarchy.conversation's logic: the thread-aware
# ask (bin/conversation-ask, imported as a module), the panel
# settings store (bin/conversation-state), the shared-log reader
# (bin/conversation-mem) and the status probe
# (bin/conversation-probe). VM-side and headless: a fake tesserax
# server (stdlib http.server) stands in for the real one. QML
# device rendering is not covered here and is graded UNVERIFIED
# in BUILD.md.
#
# Run: python3 -m unittest discover -s tests -v

import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")

_loader = importlib.machinery.SourceFileLoader(
    "conversation_ask", os.path.join(BIN, "conversation-ask"))
_spec = importlib.util.spec_from_loader("conversation_ask", _loader)
ask = importlib.util.module_from_spec(_spec)
_loader.exec_module(ask)


def write_mem(tessera_dir, lines):
    path = os.path.join(tessera_dir, "mem.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        for line in lines:
            fh.write(line + "\n")
    return path


def record(kind, body, summary="x"):
    return json.dumps({
        "id": "559efef5-d8cd-8000-8200-0341203e5c3f",
        "idStatus": "PROVISIONAL",
        "ts": "2026-12-02T10:00:00-08:00",
        "kind": kind, "summary": summary, "body": body})


class EnvCase(unittest.TestCase):
    """Base: isolated conversation + tessera state dirs."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conv_dir = os.path.join(self.tmp.name, "conversation")
        self.tess_dir = os.path.join(self.tmp.name, "tessera")
        os.makedirs(self.conv_dir)
        os.makedirs(self.tess_dir)
        env = {"CONVERSATION_STATE_DIR": self.conv_dir,
               "TESSERA_STATE_DIR": self.tess_dir}
        self._env = mock.patch.dict(os.environ, env)
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self.tmp.cleanup()

    def run_main(self, prompt):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ask.main(["conversation-ask", prompt])
        events = [json.loads(line) for line in out.getvalue().splitlines()
                  if line.strip()]
        return rc, events


class TestHistoryParsing(EnvCase):

    def test_tolerant_parse_skips_corrupt_and_non_asks(self):
        path = write_mem(self.tess_dir, [
            record("ask", {"model": "m", "prompt": "q1", "reply": "a1"}),
            "{not json at all",
            record("serve", {"model": "m"}),
            record("ask", {"model": "m", "prompt": "q2", "reply": None}),
            "",
            record("ask", {"model": "m", "prompt": "q3", "reply": "a3"}),
            record("ask", {"prompt": "no reply key"}),
            "[1, 2, 3]",
        ])
        exchanges = ask.read_exchanges(path)
        self.assertEqual([e["prompt"] for e in exchanges], ["q1", "q3"])
        self.assertEqual([e["reply"] for e in exchanges], ["a1", "a3"])

    def test_missing_file_is_empty_history(self):
        self.assertEqual(
            ask.read_exchanges(os.path.join(self.tess_dir, "nope.jsonl")),
            [])

    def test_history_bound_and_order(self):
        exchanges = [{"prompt": "q%d" % i, "reply": "a%d" % i}
                     for i in range(10)]
        messages = ask.build_messages(exchanges, "new", 3)
        self.assertEqual(len(messages), 7)
        self.assertEqual(messages[0], {"role": "user", "content": "q7"})
        self.assertEqual(messages[1], {"role": "assistant", "content": "a7"})
        self.assertEqual(messages[-1], {"role": "user", "content": "new"})

    def test_history_depth_zero_sends_only_the_prompt(self):
        exchanges = [{"prompt": "q", "reply": "a"}]
        messages = ask.build_messages(exchanges, "new", 0)
        self.assertEqual(messages, [{"role": "user", "content": "new"}])

    def test_machine_line_prefixes_only_the_new_prompt(self):
        exchanges = [{"prompt": "q", "reply": "a"}]
        messages = ask.build_messages(exchanges, "new", 5,
                                      machine_line="GPU X · 8 cores")
        self.assertEqual(messages[0]["content"], "q")
        self.assertTrue(messages[-1]["content"].startswith(
            "Machine you are running on: GPU X · 8 cores.\n\n"))
        self.assertTrue(messages[-1]["content"].endswith("new"))


class TestSettings(EnvCase):

    def test_defaults(self):
        self.assertEqual(ask.load_settings(),
                         {"maxTokens": 8192, "historyDepth": 8,
                          "machineContext": False})

    def test_stored_values_and_clamps(self):
        with open(os.path.join(self.conv_dir, "ui-state.json"), "w") as fh:
            json.dump({"maxTokens": 999999, "historyDepth": 2,
                       "machineContext": True}, fh)
        settings = ask.load_settings()
        self.assertEqual(settings["maxTokens"], 32768)
        self.assertEqual(settings["historyDepth"], 2)
        self.assertEqual(settings["machineContext"], True)

    def test_corrupt_state_yields_defaults(self):
        with open(os.path.join(self.conv_dir, "ui-state.json"), "w") as fh:
            fh.write("{broken")
        self.assertEqual(ask.load_settings()["maxTokens"], 8192)


class TestSseParsing(unittest.TestCase):

    def test_content_deltas_and_usage(self):
        lines = [
            'data: {"choices":[{"delta":{"content":"Hel"},"finish_reason":null}]}',
            "",
            ": a comment",
            'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":"stop"}]}',
            'data: {"choices":[],"usage":{"total_tokens":9}}',
            "data: [DONE]",
            'data: {"choices":[{"delta":{"content":"LATE"}}]}',
        ]
        pieces = list(ask.parse_sse(iter(lines)))
        content = "".join(p[0] for p in pieces)
        self.assertEqual(content, "Hello")
        finishes = [p[2] for p in pieces if p[2]]
        self.assertEqual(finishes, ["stop"])
        usages = [p[3] for p in pieces if p[3]]
        self.assertEqual(usages, [{"total_tokens": 9}])

    def test_unparseable_payloads_skipped(self):
        lines = ['data: {nope', 'data: {"choices":[{"delta":{"content":"x"}}]}']
        pieces = list(ask.parse_sse(iter(lines)))
        self.assertEqual("".join(p[0] for p in pieces), "x")


class FakeTessera(BaseHTTPRequestHandler):
    bodies = []
    reasoning_only = False
    refuse_stream = False

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/v1/models":
            payload = {"data": [{"id": "fake-model-1"}]}
            self._send_json(payload)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        FakeTessera.bodies.append(body)
        if body.get("stream") and not FakeTessera.refuse_stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            if FakeTessera.reasoning_only:
                chunks = [
                    {"choices": [{"delta": {"reasoning_content": "think "},
                                  "finish_reason": None}]},
                    {"choices": [{"delta": {"reasoning_content": "aloud"},
                                  "finish_reason": "stop"}]},
                ]
            else:
                chunks = [
                    {"choices": [{"delta": {"content": "Hello "},
                                  "finish_reason": None}]},
                    {"choices": [{"delta": {"content": "world"},
                                  "finish_reason": "stop"}]},
                    {"choices": [], "usage": {"total_tokens": 12}},
                ]
            for chunk in chunks:
                self.wfile.write(("data: " + json.dumps(chunk) + "\n\n")
                                 .encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
        elif body.get("stream") and FakeTessera.refuse_stream:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"no streaming"}}')
        else:
            self._send_json({
                "choices": [{"message": {"content": "whole reply"},
                             "finish_reason": "stop"}],
                "usage": {"total_tokens": 5}})

    def _send_json(self, payload):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class TestEndToEnd(EnvCase):

    def setUp(self):
        super().setUp()
        FakeTessera.bodies = []
        FakeTessera.reasoning_only = False
        FakeTessera.refuse_stream = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeTessera)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write(str(self.port))

    def tearDown(self):
        self.server.shutdown()
        super().tearDown()

    def test_thread_aware_ask_and_memory_record(self):
        rc, events = self.run_main("first question")
        self.assertEqual(rc, 0)
        kinds = [e["event"] for e in events]
        self.assertEqual(kinds[0], "meta")
        self.assertEqual(kinds[-1], "done")
        done = events[-1]
        self.assertEqual(done["reply"], "Hello world")
        self.assertEqual(done["finish"], "stop")
        self.assertEqual(done["usage"], {"total_tokens": 12})

        first_body = FakeTessera.bodies[0]
        self.assertEqual(first_body["model"], "fake-model-1")
        self.assertEqual(first_body["max_tokens"], 8192)
        self.assertTrue(first_body["stream"])
        self.assertEqual(first_body["messages"],
                         [{"role": "user", "content": "first question"}])

        # The exchange landed in the shared log, full text, in the
        # harness envelope.
        with open(os.path.join(self.tess_dir, "mem.jsonl")) as fh:
            lines = fh.readlines()
        self.assertEqual(len(lines), 1)
        rec = json.loads(lines[0])
        self.assertEqual(rec["kind"], "ask")
        self.assertEqual(rec["idStatus"], "PROVISIONAL")
        self.assertEqual(rec["body"]["prompt"], "first question")
        self.assertEqual(rec["body"]["reply"], "Hello world")
        self.assertEqual(rec["body"]["surface"], "conversation")

        # Second ask: the model sees the first exchange.
        rc, events = self.run_main("keep going")
        self.assertEqual(events[-1]["event"], "done")
        second_body = FakeTessera.bodies[1]
        self.assertEqual(second_body["messages"], [
            {"role": "user", "content": "first question"},
            {"role": "assistant", "content": "Hello world"},
            {"role": "user", "content": "keep going"},
        ])

    def test_reasoning_only_reply_falls_back(self):
        FakeTessera.reasoning_only = True
        rc, events = self.run_main("think hard")
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["reply"], "think aloud")

    def test_stream_refused_falls_back_to_whole(self):
        FakeTessera.refuse_stream = True
        rc, events = self.run_main("hi")
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["reply"], "whole reply")


class TestServerDown(EnvCase):

    def test_no_port_file_no_server(self):
        rc, events = self.run_main("anyone there")
        self.assertEqual(rc, 0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event"], "error")
        self.assertIn("Tessera panel", events[0]["message"])

    def test_dead_port(self):
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write("1")  # nothing serves on port 1
        rc, events = self.run_main("anyone there")
        self.assertEqual(events[0]["event"], "error")


class ScriptCase(unittest.TestCase):
    """Subprocess tests for the bash scripts (state, mem, probe)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conv_dir = os.path.join(self.tmp.name, "conversation")
        self.tess_dir = os.path.join(self.tmp.name, "tessera")
        os.makedirs(self.conv_dir)
        os.makedirs(self.tess_dir)
        self.env = dict(os.environ,
                        CONVERSATION_STATE_DIR=self.conv_dir,
                        TESSERA_STATE_DIR=self.tess_dir)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, name, *args):
        return subprocess.run(["bash", os.path.join(BIN, name), *args],
                              capture_output=True, text=True, env=self.env)

    def test_state_roundtrip_and_clamps(self):
        out = self.run_script("conversation-state", "get")
        self.assertEqual(json.loads(out.stdout),
                         {"maxTokens": 8192, "historyDepth": 8,
                          "machineContext": False, "expanded": False})
        self.run_script("conversation-state", "set", "maxTokens", "4096")
        self.run_script("conversation-state", "set", "machineContext", "true")
        got = json.loads(self.run_script("conversation-state", "get").stdout)
        self.assertEqual(got["maxTokens"], 4096)
        self.assertEqual(got["machineContext"], True)
        self.run_script("conversation-state", "set", "maxTokens", "10")
        got = json.loads(self.run_script("conversation-state", "get").stdout)
        self.assertEqual(got["maxTokens"], 256)  # clamped to the floor
        bad = self.run_script("conversation-state", "set", "nope", "1")
        self.assertEqual(bad.returncode, 2)

    def test_state_corrupt_file_preserved_aside(self):
        path = os.path.join(self.conv_dir, "ui-state.json")
        with open(path, "w") as fh:
            fh.write("{corrupt")
        self.run_script("conversation-state", "set", "historyDepth", "4")
        names = os.listdir(self.conv_dir)
        self.assertTrue(any(n.startswith("ui-state.json.corrupt-")
                            for n in names))
        got = json.loads(self.run_script("conversation-state", "get").stdout)
        self.assertEqual(got["historyDepth"], 4)
        self.assertEqual(got["maxTokens"], 8192)  # defaults survived

    def test_mem_thread_tolerant(self):
        write_mem(self.tess_dir, [
            record("ask", {"model": "m", "prompt": "q1", "reply": "a1"}),
            "garbage line",
            record("ask", {"model": "m", "prompt": "q2", "reply": None}),
            record("ask", {"model": "m", "prompt": "q3", "reply": "a3"}),
        ])
        out = self.run_script("conversation-mem", "thread")
        thread = json.loads(out.stdout)
        self.assertEqual([e["prompt"] for e in thread], ["q1", "q3"])

    def test_probe_down_with_thread_and_settings(self):
        write_mem(self.tess_dir, [
            record("ask", {"model": "m", "prompt": "q1", "reply": "a1"}),
            "{corrupt",
        ])
        out = self.run_script("conversation-probe")
        status = json.loads(out.stdout)
        self.assertFalse(status["server"]["up"])
        self.assertEqual(status["settings"]["maxTokens"], 8192)
        self.assertEqual([e["prompt"] for e in status["thread"]], ["q1"])
        self.assertEqual(status["memCount"], 2)


class TestMemContextIntegration(TestEndToEnd):
    """The imbuuid-mem integration (SOM-DOC-11009): when the mem
    plugin is present, each ask fetches a context block for the
    prompt and prepends it as a system message; when it is absent
    the ask proceeds without it. Either way the meta event states
    what happened — no silent failure, no hard dependency."""

    def setUp(self):
        super().setUp()
        self.mem_dir = os.path.join(self.tmp.name, "imbuuid-mem")
        os.makedirs(self.mem_dir)
        mem_bin = os.path.normpath(os.path.join(
            PLUGIN, "..", "imbuuid-mem", "bin"))
        loader = importlib.machinery.SourceFileLoader(
            "memlib_integration", os.path.join(mem_bin, "memlib.py"))
        spec = importlib.util.spec_from_loader(
            "memlib_integration", loader)
        self.memlib = importlib.util.module_from_spec(spec)
        loader.exec_module(self.memlib)
        env = {"IMBUUID_MEM_STATE_DIR": self.mem_dir,
               "IMBUUID_MEM_CONTEXT": os.path.join(mem_bin, "mem-context")}
        self._mem_env = mock.patch.dict(os.environ, env)
        self._mem_env.start()
        # Opened only after the env patch: memlib resolves its
        # state dir from the environment at call time.
        self.mem_conn = self.memlib.open_db()

    def tearDown(self):
        self.mem_conn.close()
        self._mem_env.stop()
        super().tearDown()

    def test_context_injected_when_mem_present(self):
        self.memlib.add_record(
            self.mem_conn, kind="note", source="test",
            summary="frobnicator status",
            body={"detail": "the frobnicator hums at 60 hz"})
        rc, events = self.run_main("what does the frobnicator do")
        self.assertEqual(events[-1]["event"], "done")
        meta = events[0]
        self.assertEqual(meta["event"], "meta")
        self.assertTrue(meta["context"]["injected"])
        self.assertGreaterEqual(meta["context"]["records"], 1)
        messages = FakeTessera.bodies[0]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("frobnicator", messages[0]["content"])
        self.assertEqual(messages[1],
                         {"role": "user",
                          "content": "what does the frobnicator do"})

    def test_context_no_match_is_stated(self):
        rc, events = self.run_main("anything at all")
        self.assertEqual(events[-1]["event"], "done")
        context = events[0]["context"]
        self.assertFalse(context["injected"])
        self.assertEqual(context["reason"],
                         "no memory matched this ask")
        roles = [m["role"] for m in FakeTessera.bodies[0]["messages"]]
        self.assertNotIn("system", roles)

    def test_context_absent_is_stated_and_ask_still_works(self):
        with mock.patch.dict(os.environ,
                             {"IMBUUID_MEM_CONTEXT": "/nonexistent/mem-context"}):
            rc, events = self.run_main("first question")
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["reply"], "Hello world")
        context = events[0]["context"]
        self.assertFalse(context["injected"])
        self.assertEqual(context["reason"], "imbuuid-mem not present")


if __name__ == "__main__":
    unittest.main()
