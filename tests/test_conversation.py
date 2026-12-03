#!/usr/bin/env python3
# Tests for somacomarchy.conversation's logic: the thread-aware
# ask (bin/conversation-ask, imported as a module), the panel
# settings store (bin/conversation-state), the shared-log reader
# (bin/conversation-mem) and the status probe
# (bin/conversation-probe). VM-side and headless: a fake tesserax
# server (stdlib http.server) stands in for the real one. The
# window fixtures (v0.4.10) stand the fake lane up with the
# founder's box's exact behavior (window 4096 on the model card,
# prompt + completion validated against it, refusals in the
# server's own sentence): an 8192 / history-8 ask clamps and
# succeeds, an un-fittable ask refuses pre-send with zero POSTs,
# and a 400's body text reaches the failure line verbatim. QML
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
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")


def find_mem_bin():
    """The imbuuid-mem plugin's bin dir, for the integration
    tests that run against the real mem plugin. Resolution:
    $IMBUUID_MEM_BIN, then the fleet super-tree sibling
    (../imbuuid-mem/bin). A standalone clone has neither: the
    mem-integration tests then skip, stated, rather than fail
    -- the plugin itself never hard-depends on mem, and the
    absence cases are covered by the non-integration tests.
    (Fresh-clone fix, v0.4.5: the sibling path was previously
    hardcoded, so the suite only passed inside the super-tree
    layout.)"""
    cand = os.environ.get("IMBUUID_MEM_BIN")
    if cand and os.path.isfile(os.path.join(cand, "memlib.py")):
        return cand
    sib = os.path.normpath(os.path.join(
        PLUGIN, "..", "imbuuid-mem", "bin"))
    if os.path.isfile(os.path.join(sib, "memlib.py")):
        return sib
    return None


MEM_BIN = find_mem_bin()
requires_mem = unittest.skipUnless(
    MEM_BIN,
    "imbuuid-mem checkout not present (standalone clone): the "
    "mem-integration tests run in the fleet super-tree layout")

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
        # harness envelope. (SOM-DOC-11042: the log also carries
        # the ask's surface-route decision receipt — a note
        # record the decide verb writes before the exchange.
        # The assertion selects the ask record rather than
        # counting lines; the receipt itself is graded by the
        # conformance suite.)
        with open(os.path.join(self.tess_dir, "mem.jsonl")) as fh:
            lines = fh.readlines()
        records = [json.loads(line) for line in lines if line.strip()]
        asks = [r for r in records if r["kind"] == "ask"]
        self.assertEqual(len(asks), 1)
        rec = asks[0]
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


class WindowLaneMixin:
    """A lane with the founder's box's exact validation
    (forma-chat's fixture shape): the model card reports
    max_model_len = the window, and a POST is refused 400
    when prompt + completion exceeds the window — the
    prompt counted from the messages as received (content
    chars over the same 4 chars/token), the refusal in the
    server's own sentence. With always_refuse set, every
    POST is refused with that sentence (the lane whose card
    promises room its validation does not grant)."""

    window = 4096
    always_refuse = False
    posts = 0
    last_refusal = None

    def do_GET(self):
        if self.path == "/v1/models":
            self._send_json({"data": [{
                "id": "fake-model-1",
                "max_model_len": self.window}]})
            return
        FakeTessera.do_GET(self)

    def do_POST(self):
        WindowLaneMixin.posts += 1
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        body = json.loads(raw or b"{}")
        chars = sum(len(m.get("content") or "")
                    for m in body.get("messages") or [])
        prompt_tokens = -(-chars // 4)
        completion = body.get("max_tokens") or 0
        if self.always_refuse \
                or prompt_tokens + completion > self.window:
            message = ("This model's maximum context length "
                       "is %d tokens. However, you requested "
                       "%d tokens (%d in the messages, %d in "
                       "the completion). Please reduce the "
                       "length of the messages or completion."
                       % (self.window,
                          prompt_tokens + completion,
                          prompt_tokens, completion))
            WindowLaneMixin.last_refusal = message
            data = json.dumps({"error": {
                "message": message,
                "type": "invalid_request_error"}}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.rfile = io.BytesIO(raw)
        FakeTessera.do_POST(self)


class FakeTesseraWindow(WindowLaneMixin, FakeTessera):
    """The box's lane: window 4096."""


class FakeTesseraRefusing(WindowLaneMixin, FakeTessera):
    """Window 4096 on the card; every POST refused anyway."""

    always_refuse = True


class WindowCase(EnvCase):
    handler = FakeTesseraWindow

    def setUp(self):
        super().setUp()
        FakeTessera.bodies = []
        FakeTessera.reasoning_only = False
        FakeTessera.refuse_stream = False
        WindowLaneMixin.posts = 0
        WindowLaneMixin.last_refusal = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                          self.handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write(str(self.port))

    def tearDown(self):
        self.server.shutdown()
        super().tearDown()

    def set_settings(self, **kw):
        with open(os.path.join(self.conv_dir, "ui-state.json"),
                  "w") as fh:
            json.dump(kw, fh)

    def seed_history(self, exchanges, reply_chars):
        lines = []
        for i in range(exchanges):
            lines.append(record("ask", {
                "model": "fake-model-1",
                "prompt": "earlier ask %d" % i,
                "reply": "r" * reply_chars,
                "surface": "conversation"}))
        write_mem(self.tess_dir, lines)

    def ask_records(self):
        path = os.path.join(self.tess_dir, "mem.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            records = [json.loads(line) for line in fh
                       if line.strip()]
        return [r for r in records if r.get("kind") == "ask"]


class TestWindowClamp(WindowCase):
    """Fixture: the founder's configuration — max tokens
    8192, history depth 8 — against the box's 4096 window.
    The ask succeeds because the completion budget is
    computed against what the prompt leaves: effective =
    window - prompt estimate - margin, recorded in the
    budget on meta / done / the ask record."""

    def test_8192_setting_8_history_clamps_and_succeeds(self):
        self.set_settings(maxTokens=8192, historyDepth=8)
        self.seed_history(8, 400)
        rc, events = self.run_main("tell me about the podcast")
        self.assertEqual(rc, 0)
        self.assertEqual(events[0]["event"], "meta")
        budget = events[0]["budget"]
        self.assertEqual(budget["setting"], 8192)
        self.assertEqual(budget["capacity"], 4096)
        self.assertGreater(budget["threadEstimate"], 0)
        self.assertLess(budget["effective"], 8192)
        body = FakeTessera.bodies[-1]
        prompt_estimate = ask.estimate_prompt_tokens(
            body["messages"])
        self.assertEqual(budget["promptEstimate"], prompt_estimate)
        self.assertEqual(budget["effective"],
                         4096 - prompt_estimate
                         - ask.WINDOW_MARGIN_TOKENS)
        self.assertEqual(body["max_tokens"], budget["effective"])
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["budget"], budget)
        asks = self.ask_records()
        self.assertEqual(len(asks), 9)
        self.assertEqual(asks[-1]["body"]["budget"], budget)


class TestWindowRefusal(WindowCase):
    """Fixture: history depth 8 over a thread of huge
    replies — the re-sent thread alone overflows the 4096
    window. The ask refuses BEFORE any send: zero POSTs
    reach the lane, the reason carries the numbers and
    names the thread's share, and no ask record is
    written."""

    def test_unfittable_ask_refuses_pre_send(self):
        self.set_settings(maxTokens=8192, historyDepth=8)
        self.seed_history(8, 20000)
        rc, events = self.run_main("keep going")
        self.assertEqual(rc, 0)
        self.assertEqual([e["event"] for e in events],
                         ["meta", "error"])
        budget = events[-1]["budget"]
        self.assertEqual(budget["capacity"], 4096)
        self.assertGreater(budget["promptEstimate"], 4096)
        self.assertGreater(budget["threadEstimate"], 0)
        message = events[-1]["message"]
        self.assertIn("4096-token window", message)
        self.assertIn("the thread alone is ~%d of them"
                      % budget["threadEstimate"], message)
        self.assertIn("History depth", message)
        self.assertEqual(WindowLaneMixin.posts, 0)
        self.assertEqual(len(self.ask_records()), 8)


class TestServerWordsSurface(WindowCase):
    """Fixture: a lane that 400s despite the clamp. The
    failure line carries the server's own sentence
    verbatim — never the bare "HTTP Error 400: Bad
    Request" the founder's box showed."""

    handler = FakeTesseraRefusing

    def test_400_body_text_in_failure_line_verbatim(self):
        rc, events = self.run_main("anyone there")
        self.assertEqual(rc, 0)
        self.assertEqual(events[-1]["event"], "error")
        message = events[-1]["message"]
        self.assertIn("conversation-ask: ask failed", message)
        self.assertIn("HTTP 400", message)
        self.assertIn(WindowLaneMixin.last_refusal, message)
        self.assertNotIn("Bad Request", message)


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
                          "machineContext": False, "expanded": False,
                          "activeTab": "chat",
                          "captureKind": "fullscreen",
                          "captureDir": ""})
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


@requires_mem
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
        mem_bin = MEM_BIN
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


class TestManifestDoors(unittest.TestCase):
    """v0.1.1 (SOM-DOC-11028): the two normal doors. The manifest
    facts are asserted here; the QML behavior they declare is
    pinned by TestBarWidgetStateMapping and TestIpcTarget below.
    QML rendering itself stays UNVERIFIED (BUILD.md)."""

    def manifest(self):
        with open(os.path.join(PLUGIN, "manifest.json"),
                  encoding="utf-8") as fh:
            return json.load(fh)

    def test_version_kinds_and_entry_points(self):
        m = self.manifest()
        self.assertEqual(m["id"], "somacomarchy.conversation")
        self.assertEqual(m["version"], "0.4.12")
        self.assertEqual(m["kinds"], ["service", "bar-widget", "panel"])
        self.assertEqual(m["entryPoints"]["barWidget"], "BarWidget.qml")
        self.assertEqual(m["entryPoints"]["panel"], "Panel.qml")
        self.assertEqual(m["entryPoints"]["service"], "Service.qml")
        self.assertTrue(m["keepLoaded"])

    def test_bar_widget_block(self):
        bw = self.manifest()["barWidget"]
        self.assertIn("chat", bw["aliases"])
        self.assertEqual(bw["displayName"], "Conversation")
        self.assertEqual(bw["defaultSection"], "right")
        self.assertFalse(bw["allowMultiple"])
        self.assertEqual(bw["defaults"]["refreshIntervalSec"], 15)
        schema = {s["key"]: s for s in bw["schema"]}
        entry = schema["refreshIntervalSec"]
        self.assertEqual(entry["type"], "integer")
        self.assertEqual(entry["defaultValue"], 15)
        self.assertLess(entry["min"], entry["max"])
        self.assertTrue(os.path.exists(
            os.path.join(PLUGIN, "BarWidget.qml")))


class FakeProbeServer(FakeTessera):
    """FakeTessera plus the /health route the probe checks."""

    def do_GET(self):
        if self.path == "/health":
            self._send_json({"status": "ok"})
        else:
            super().do_GET()


class TestBarWidgetStateMapping(ScriptCase):
    """The widget's state mapping, tested at the seams the VM
    can reach: the probe fixtures it reads (server up, server
    down) and the mapping branches in BarWidget.qml itself. The
    widget maps probe.state exactly as Probe.qml computes it:
    server.up -> "serving", otherwise "down", "unknown" until
    the first probe lands."""

    def setUp(self):
        super().setUp()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                          FakeProbeServer)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        super().tearDown()

    def probe_with_port(self, port):
        # The real serve guard writes the port with echo (newline
        # included); the probe's `read` depends on it — a bare
        # write reads as failure and the probe falls back to 8080.
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write(str(port) + "\n")
        out = self.run_script("conversation-probe")
        return json.loads(out.stdout)

    def test_probe_fixture_up(self):
        status = self.probe_with_port(self.port)
        self.assertTrue(status["server"]["up"])
        self.assertEqual(status["server"]["models"], ["fake-model-1"])

    def test_probe_fixture_down(self):
        status = self.probe_with_port(1)  # nothing serves on port 1
        self.assertFalse(status["server"]["up"])

    def test_widget_mapping_branches(self):
        with open(os.path.join(PLUGIN, "BarWidget.qml"),
                  encoding="utf-8") as fh:
            qml = fh.read()
        self.assertIn('moduleName: "somacomarchy.conversation"', qml)
        # serving -> the loaded model's id, falling back to "chat"
        self.assertIn('probe.state === "serving"', qml)
        self.assertIn("probe.modelLabel", qml)
        # unknown -> "chat …"; down -> plain "chat"
        self.assertIn('"chat …"', qml)
        # gold only while serving (estate rule)
        self.assertIn('root.serving ? "●" : "○"', qml)
        # left click summons via the shell toggle verb; right
        # click re-probes
        self.assertIn('"omarchy-shell", "shell", "toggle"', qml)
        self.assertIn('"somacomarchy.conversation", "{}"', qml)
        self.assertIn("Qt.RightButton", qml)
        self.assertIn("probe.refresh()", qml)


class TestIpcTarget(unittest.TestCase):
    """The panel's own IPC target, registered by the service
    (SOM-DOC-11028): target is the plugin id, and each function
    delegates to the shell's own verbs for this plugin — the
    same path the bar widget's click takes."""

    def service_qml(self):
        with open(os.path.join(PLUGIN, "Service.qml"),
                  encoding="utf-8") as fh:
            return fh.read()

    def test_target_is_the_plugin_id(self):
        qml = self.service_qml()
        self.assertIn("IpcHandler", qml)
        self.assertIn('target: "somacomarchy.conversation"', qml)

    def test_functions_delegate_to_shell_verbs(self):
        qml = self.service_qml()
        for fn in ("open", "close", "toggle", "show", "hide"):
            self.assertIn("function %s()" % fn, qml)
        self.assertIn('"shell", "summon"', qml)
        self.assertIn('"shell", "hide"', qml)
        self.assertIn('"shell", "toggle"', qml)
        self.assertIn('"somacomarchy.conversation", "{}"', qml)


def make_png(width, height):
    """A real minimal PNG with the given IHDR dimensions."""
    import struct
    import zlib

    def chunk(tag, data):
        raw = tag + data
        return struct.pack(">I", len(data)) + raw + struct.pack(
            ">I", zlib.crc32(raw) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = b""
    for _ in range(height):
        rows += b"\x00" + b"\x00\x00\x00" * width
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))


class TestCapture(unittest.TestCase):
    """v0.2.0 (SOM-DOC-11031): the Capture tab's verb,
    bin/conversation-capture, against fake tools on PATH and a
    fake HOME. The omasnap route is faked at the seam the real
    stack exposes (an `omarchy` command that saves into
    $OMASNAP_SCREENSHOT_DIR); the grim fallback likewise. The
    imbuuid-mem integration runs against the real sibling mem
    plugin with an isolated state dir, as in
    TestMemContextIntegration."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.conv_dir = os.path.join(root, "conversation")
        self.captures = os.path.join(root, "captures")
        self.mem_dir = os.path.join(root, "imbuuid-mem-state")
        self.fakebin = os.path.join(root, "fakebin")
        for path in (self.conv_dir, self.captures, self.mem_dir,
                     self.fakebin):
            os.makedirs(path)
        self.png_path = os.path.join(root, "fixture.png")
        with open(self.png_path, "wb") as fh:
            fh.write(make_png(7, 5))
        mem_bin = MEM_BIN or os.path.join(
            root, "no-mem-bin")  # absent: capture degrades, stated
        self.base_env = dict(
            os.environ,
            CONVERSATION_STATE_DIR=self.conv_dir,
            CONVERSATION_CAPTURE_DIR=self.captures,
            IMBUUID_MEM_STATE_DIR=self.mem_dir,
            IMBUUID_MEM_ADD=os.path.join(mem_bin, "mem-add"),
            IMBUUID_MEM_KIND=os.path.join(mem_bin, "mem-kind"),
            IMBUUID_MEM_TAIL=os.path.join(mem_bin, "mem-tail"),
            FAKE_PNG=self.png_path)

    def tearDown(self):
        self.tmp.cleanup()

    def write_tool(self, name, body):
        path = os.path.join(self.fakebin, name)
        with open(path, "w") as fh:
            fh.write(body)
        os.chmod(path, 0o755)

    def install_omasnap_route(self):
        # Presence is all the discovery checks for omasnap; the
        # omarchy command does the saving, as the real wrapper
        # does via OMASNAP_SCREENSHOT_DIR.
        self.write_tool("omasnap", "#!/bin/sh\nexit 0\n")
        self.write_tool("omarchy", """#!/usr/bin/env python3
import os, shutil, sys
dest = os.path.join(os.environ["OMASNAP_SCREENSHOT_DIR"],
                    "omasnap raw name.png")
shutil.copyfile(os.environ["FAKE_PNG"], dest)
""")

    def install_grim_route(self):
        self.write_tool("grim", """#!/usr/bin/env python3
import os, shutil, sys
shutil.copyfile(os.environ["FAKE_PNG"], sys.argv[-1])
""")

    def run_capture(self, *args, env_extra=None, path=None):
        env = dict(self.base_env)
        env["PATH"] = path if path is not None else (
            self.fakebin + os.pathsep + os.environ["PATH"])
        if env_extra:
            env.update(env_extra)
        out = subprocess.run(
            [sys.executable, os.path.join(BIN, "conversation-capture"),
             *args], capture_output=True, text=True, env=env)
        return out

    def mem_records(self, kind="capture"):
        mem_bin = MEM_BIN
        loader = importlib.machinery.SourceFileLoader(
            "memlib_capture", os.path.join(mem_bin, "memlib.py"))
        spec = importlib.util.spec_from_loader("memlib_capture", loader)
        memlib = importlib.util.module_from_spec(spec)
        loader.exec_module(memlib)
        # memlib resolves its state dir from the environment at
        # call time; the capture subprocess got IMBUUID_MEM_STATE_DIR
        # through base_env, so this reader must be pointed at the
        # same dir explicitly.
        with mock.patch.dict(os.environ,
                             {"IMBUUID_MEM_STATE_DIR": self.mem_dir}):
            conn = memlib.open_db()
            try:
                return memlib.tail(conn, n=50, kind=kind)
            finally:
                conn.close()

    @requires_mem
    def test_capture_writes_file_and_record(self):
        self.install_omasnap_route()
        out = self.run_capture("capture", "fullscreen")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        result = json.loads(out.stdout)
        self.assertTrue(result["ok"])
        entry = result["capture"]
        self.assertEqual(result["route"], "omasnap")
        self.assertTrue(os.path.isfile(entry["path"]))
        self.assertEqual(os.path.dirname(entry["path"]), self.captures)
        self.assertTrue(entry["name"].startswith("capture-"))
        self.assertTrue(entry["name"].endswith("-fullscreen.png"))
        self.assertEqual((entry["width"], entry["height"]), (7, 5))
        self.assertIsNotNone(entry["recordId"])
        records = self.mem_records()
        self.assertEqual(len(records), 1)
        body = records[0]["body"]
        self.assertEqual(body["surface"], "conversation")
        self.assertEqual(body["file"], entry["path"])
        self.assertEqual(body["captureKind"], "fullscreen")
        self.assertEqual((body["width"], body["height"]), (7, 5))

    @requires_mem
    def test_capture_kind_registered_through_mem_kind(self):
        self.install_omasnap_route()
        self.run_capture("capture", "fullscreen")
        mem_bin = MEM_BIN
        env = dict(self.base_env)
        out = subprocess.run(
            [sys.executable, os.path.join(mem_bin, "mem-kind"), "list"],
            capture_output=True, text=True, env=env)
        kinds = [k["name"] for k in json.loads(out.stdout)["kinds"]]
        self.assertIn("capture", kinds)

    def test_capture_without_mem_still_lands(self):
        self.install_omasnap_route()
        out = self.run_capture(
            "capture", "fullscreen",
            env_extra={"IMBUUID_MEM_ADD": "/nonexistent/mem-add",
                       "IMBUUID_MEM_KIND": "/nonexistent/mem-kind",
                       "IMBUUID_MEM_TAIL": "/nonexistent/mem-tail"})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        result = json.loads(out.stdout)
        self.assertTrue(result["ok"])
        self.assertIsNone(result["capture"]["recordId"])
        self.assertIn("imbuuid-mem not present", result["recordNote"])
        self.assertTrue(os.path.isfile(result["capture"]["path"]))

    def test_degradation_is_a_named_line(self):
        empty = os.path.join(self.tmp.name, "emptybin")
        os.makedirs(empty)
        out = self.run_capture("status", path=empty)
        status = json.loads(out.stdout)
        self.assertIsNone(status["tool"]["route"])
        self.assertIn("grim", status["tool"]["degraded"])
        out = self.run_capture("capture", "fullscreen", path=empty)
        self.assertEqual(out.returncode, 1)
        result = json.loads(out.stdout)
        self.assertFalse(result["ok"])
        self.assertIn("no capture tool", result["reason"])
        self.assertEqual(os.listdir(self.captures), [])

    def test_grim_fallback_and_its_kind_limit(self):
        self.install_grim_route()
        out = self.run_capture("capture", "fullscreen")
        result = json.loads(out.stdout)
        self.assertTrue(result["ok"], out.stdout + out.stderr)
        self.assertEqual(result["route"], "grim")
        out = self.run_capture("capture", "windows")
        self.assertEqual(out.returncode, 1)
        result = json.loads(out.stdout)
        self.assertFalse(result["ok"])
        self.assertIn("cannot take a windows capture",
                      result["reason"])

    @requires_mem
    def test_list_is_newest_first_with_records_linked(self):
        self.install_omasnap_route()
        first = json.loads(self.run_capture(
            "capture", "fullscreen").stdout)["capture"]
        second = json.loads(self.run_capture(
            "capture", "fullscreen").stdout)["capture"]
        self.assertNotEqual(first["name"], second["name"])
        os.utime(first["path"], (1000000000, 1000000000))
        os.utime(second["path"], (1000000100, 1000000100))
        out = self.run_capture("list")
        listing = json.loads(out.stdout)["captures"]
        self.assertEqual([c["name"] for c in listing],
                         [second["name"], first["name"]])
        self.assertTrue(all(c["recordId"] for c in listing))

    def test_tab_and_capture_settings_roundtrip(self):
        env = dict(self.base_env)

        def state(*args):
            return subprocess.run(
                ["bash", os.path.join(BIN, "conversation-state"), *args],
                capture_output=True, text=True, env=env)

        self.assertEqual(state("set", "activeTab", "capture").returncode, 0)
        self.assertEqual(state("set", "captureKind", "region").returncode, 0)
        self.assertEqual(state("set", "captureDir", "/tmp/x").returncode, 0)
        got = json.loads(state("get").stdout)
        self.assertEqual(got["activeTab"], "capture")
        self.assertEqual(got["captureKind"], "region")
        self.assertEqual(got["captureDir"], "/tmp/x")
        self.assertEqual(state("set", "activeTab", "bogus").returncode, 2)
        self.assertEqual(state("set", "captureKind", "bogus").returncode, 2)

    def test_panel_declares_the_tab_shell(self):
        with open(os.path.join(PLUGIN, "Panel.qml"),
                  encoding="utf-8") as fh:
            qml = fh.read()
        # the two tabs, the persistence, the capture verb wiring,
        # and the vision honesty line on the tab's face
        self.assertIn('root.selectTab("chat")', qml)
        self.assertIn('root.selectTab("capture")', qml)
        self.assertIn('"activeTab"', qml)
        self.assertIn('capturePath: pluginDir + "bin/conversation-capture"',
                      qml)
        self.assertIn("text-only and cannot see them", qml)


class UsageConversation(FakeTessera):
    """FakeTessera reporting OpenAI-shaped usage (prompt /
    completion / total) on the streaming path — a usage chunk
    ahead of [DONE], forma-chat's UsageTessera shape. With
    `window` set, the model card also states max_model_len, so
    the ask's budget gains a capacity and the projection can
    carry window pressure."""

    usage_payload = {"prompt_tokens": 700,
                     "completion_tokens": 300,
                     "total_tokens": 1000}
    window = None

    def do_GET(self):
        if self.path == "/v1/models" and self.window:
            self._send_json({"data": [{
                "id": "fake-model-1",
                "max_model_len": self.window}]})
            return
        FakeTessera.do_GET(self)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        FakeTessera.bodies.append(body)
        if not body.get("stream"):
            self._send_json({
                "choices": [{"message": {"content": "ready"},
                             "finish_reason": "stop"}],
                "usage": dict(self.usage_payload)})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunk = {"choices": [{"delta": {"content": "ready"},
                              "finish_reason": None}]}
        self.wfile.write(("data: " + json.dumps(chunk)
                          + "\n\n").encode("utf-8"))
        usage_chunk = {"choices": [{"delta": {},
                                    "finish_reason": "stop"}],
                       "usage": dict(self.usage_payload)}
        self.wfile.write(("data: " + json.dumps(usage_chunk)
                          + "\n\n").encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class UsageWindowConversation(UsageConversation):
    """UsageConversation whose model card states the window
    (max_model_len 4096, the box's shape)."""

    window = 4096


class TwoModelUsageConversation(UsageConversation):
    """UsageConversation whose model card names a DIFFERENT
    model per ask: the fixture flips the class-level
    current_model between asks, and each model reports its
    own usage payload, so one surface's ledger must key the
    two asks under two model ids with separated totals."""

    current_model = "fake-model-1"
    usage_by_model = {
        "fake-model-1": {"prompt_tokens": 700,
                         "completion_tokens": 300,
                         "total_tokens": 1000},
        "fake-model-2": {"prompt_tokens": 100,
                         "completion_tokens": 50,
                         "total_tokens": 150},
    }

    def do_GET(self):
        if self.path == "/v1/models":
            self._send_json({"data": [{
                "id": type(self).current_model}]})
            return
        FakeTessera.do_GET(self)

    def do_POST(self):
        type(self).usage_payload = dict(
            self.usage_by_model[type(self).current_model])
        UsageConversation.do_POST(self)


class BrowserFollowupUsageConversation(UsageConversation):
    """UsageConversation scripted for a browser-lane turn:
    the first ask answers with one act-class tool call (an
    `open`, in the chat-proposal fence) and reports the
    first usage; the follow-up round — recognised by the
    lane's own feedback line in its messages — answers
    plainly and reports a DISTINCT second usage. A turn
    whose follow-up spend is dropped folds only the first
    pair; the fixture below pins the sum."""

    first_usage = {"prompt_tokens": 700,
                   "completion_tokens": 300,
                   "total_tokens": 1000}
    followup_usage = {"prompt_tokens": 200,
                      "completion_tokens": 100,
                      "total_tokens": 300}
    first_text = ("Driving the fixture.\n```chat-proposal\n"
                  + json.dumps({"kind": "open",
                                "payload": {"url":
                                            "http://fixture/"}})
                  + "\n```")
    followup_text = "follow-up answer"

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        FakeTessera.bodies.append(body)
        contents = [m.get("content") or ""
                    for m in body.get("messages") or []]
        followup = any("Tool results from the browser lane"
                       in c for c in contents)
        usage = dict(self.followup_usage if followup
                     else self.first_usage)
        text = self.followup_text if followup else self.first_text
        if not body.get("stream"):
            self._send_json({
                "choices": [{"message": {"content": text},
                             "finish_reason": "stop"}],
                "usage": usage})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunk = {"choices": [{"delta": {"content": text},
                              "finish_reason": None}]}
        self.wfile.write(("data: " + json.dumps(chunk)
                          + "\n\n").encode("utf-8"))
        usage_chunk = {"choices": [{"delta": {},
                                    "finish_reason": "stop"}],
                       "usage": usage}
        self.wfile.write(("data: " + json.dumps(usage_chunk)
                          + "\n\n").encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def make_browser_stub():
    """A stub browser lane for the follow-up fixture: present,
    one act-class dispatch that succeeds and receipts a tool
    record, extraction over the chat-proposal fence. It stands
    in for browserlib at the ask's own import seam (the real
    lane's end-to-end is graded in test_browser_lane.py)."""
    stub = types.ModuleType("browserlib")
    stub.session_key = lambda: "default"
    stub.lane_status = lambda key=None: {
        "present": True, "source": "fixture stub",
        "reason": None}
    stub.broker_state = lambda key: {
        "sessionUuid": "559efef5-d8cd-8000-8200-0341203e5c3f"}

    def extract_tool_calls(reply, reg=None):
        marker = "```chat-proposal\n"
        if marker not in reply:
            return [], []
        payload = reply.split(marker, 1)[1].split("```", 1)[0]
        call = json.loads(payload)
        return [{"kind": call["kind"], "risk": "act",
                 "payload": call.get("payload") or {}}], []

    stub.extract_tool_calls = extract_tool_calls
    stub.dispatch = lambda key, kind, payload, turn=None, \
        via=None: ({"ok": True, "tool": kind,
                    "result": {"echo": payload}},
                   {"id": "tool-fixture-1"})
    stub.receipt_adapter_refusal = \
        lambda tool, reason, parent, turn: {"id": "tool-fixture-x"}
    stub._summarize_outcome = \
        lambda outcome: outcome.get("result") or {}
    return stub


# The fixture seam verbs: the decide stub routes an explicit
# "draw:" address prefix to the (short-id) draw surface and
# everything else to conversation, through the ask's own env
# override seam; the context stub answers an empty assembly.
# The fleet super-tree's real discovery cannot see a second
# surface from this tree's layout, so the seam is stubbed —
# stated here, the same discipline as the conformance suite's
# fixture registrations.
DECIDE_STUB = """#!/usr/bin/env python3
import json
import sys

prompt = sys.argv[1] if len(sys.argv) > 1 else ""
if prompt.startswith("draw:"):
    print(json.dumps({"choice": "draw", "decider": "rule",
                      "backend": "rule:explicit-address",
                      "cached": False,
                      "prompt": prompt[len("draw:"):].strip()}))
elif prompt.startswith("browser-host:"):
    print(json.dumps({"choice": "browser-host",
                      "decider": "rule",
                      "backend": "rule:explicit-address",
                      "cached": False,
                      "prompt": prompt[len("browser-host:"):].strip()}))
else:
    print(json.dumps({"choice": "conversation", "decider": "rule",
                      "backend": "rule:explicit-address",
                      "cached": False, "prompt": prompt}))
"""

CONTEXT_STUB = """#!/usr/bin/env python3
import json

print(json.dumps({"emissions": [], "history": [],
                  "context": {"injected": False, "records": 0,
                              "reason": "fixture context seam"}}))
"""


class InfomarchyCase(EnvCase):
    """Base for the Infomarchy tie-in fixtures: the usage lane
    on a port file, isolated XDG state/config homes (the
    usage dir resolves there; seating the tracker there is
    possible but, record-first, never required for a write),
    and the fixture seam verbs above."""

    handler = UsageConversation

    def setUp(self):
        super().setUp()
        FakeTessera.bodies = []
        FakeTessera.reasoning_only = False
        FakeTessera.refuse_stream = False
        self.server = ThreadingHTTPServer(("127.0.0.1", 0),
                                          self.handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,
                         daemon=True).start()
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write(str(self.port))
        root = self.tmp.name
        self.xdg_state = os.path.join(root, "xdg-state")
        self.xdg_config = os.path.join(root, "xdg-config")
        stub_dir = os.path.join(root, "stubs")
        os.makedirs(stub_dir)
        decide = os.path.join(stub_dir, "decide-stub")
        context = os.path.join(stub_dir, "context-stub")
        for path, body in ((decide, DECIDE_STUB),
                           (context, CONTEXT_STUB)):
            with open(path, "w") as fh:
                fh.write(body)
            os.chmod(path, 0o755)
        extra = {"XDG_STATE_HOME": self.xdg_state,
                 "XDG_CONFIG_HOME": self.xdg_config,
                 "CONVERSATION_DECIDE": decide,
                 "CONVERSATION_CONTEXT": context}
        self._xdg = mock.patch.dict(os.environ, extra)
        self._xdg.start()

    def tearDown(self):
        self._xdg.stop()
        self.server.shutdown()
        super().tearDown()

    def seat_tracker(self):
        os.makedirs(os.path.join(
            self.xdg_config, "omarchy", "plugins",
            "nixfred.infomarchy"))

    def usage_dir(self):
        return os.path.join(self.xdg_state, "omarchy", "agents",
                            "usage")

    def usage_path(self, surface):
        return os.path.join(
            self.usage_dir(),
            ask.infomarchy_usage_id(surface) + ".json")

    def projection(self, surface):
        with open(self.usage_path(surface)) as fh:
            return json.load(fh)

    def ask_records(self):
        path = os.path.join(self.tess_dir, "mem.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as fh:
            records = [json.loads(line) for line in fh
                       if line.strip()]
        return [r for r in records if r.get("kind") == "ask"]

    def collector_snapshot(self):
        """Run the REAL Infomarchy collector (the pin worktree)
        against the fixture state and return its snapshot —
        forma's invocation pattern. Skips, stated, when bun or
        the collector is not on this machine."""
        repo = None
        for cand in (os.environ.get("INFOMARCHY_REPO"),
                     os.path.expanduser(
                         "~/workspace/harvest/infomarchy/"
                         "pin-13cc1f9"),
                     os.path.expanduser(
                         "~/workspace/harvest/infomarchy/repo")):
            if cand and os.path.isfile(
                    os.path.join(cand, "collector.ts")):
                repo = cand
                break
        bun = shutil.which("bun")
        if not bun and os.path.isfile("/opt/hatch-image/bin/bun"):
            bun = "/opt/hatch-image/bin/bun"
        if not bun or not repo:
            self.skipTest("the real Infomarchy collector is not "
                          "on this machine (bun + repo required)")
        home = os.path.join(self.tmp.name, "collector-home")
        os.makedirs(home, exist_ok=True)
        env = dict(os.environ)
        env.update({
            "HOME": home, "XDG_STATE_HOME": self.xdg_state,
            "PATH": os.pathsep.join(
                [os.path.dirname(bun), "/usr/bin", "/bin"]),
            "INFOMARCHY_SKIP_GITHUB": "1",
            "INFOMARCHY_SKIP_GIT_REFRESH": "1",
            "INFOMARCHY_SKIP_EXTERNAL_IP": "1"})
        out = subprocess.run(
            [bun, "--preload",
             os.path.join(repo, "tests", "collector-offline.ts"),
             os.path.join(repo, "collector.ts"), "--id", "bg"],
            capture_output=True, text=True, timeout=180, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)
        frames = [json.loads(line) for line in
                  out.stdout.splitlines() if line.strip()]
        return json.loads("".join(
            f.get("data", "") for f in frames
            if f.get("type") == "chunk"))


class TestInfomarchyUsage(InfomarchyCase):
    """The token tie-in (SOM-DOC-11071, phase 4): a completed
    ask folds its lane usage into the projection Infomarchy's
    collector reads — one file per surface under
    <XDG_STATE_HOME>/omarchy/agents/usage/, normalizeUsage's
    shape. RECORD FIRST (v0.4.11): the write is unconditional —
    seating controls only readership, so an absent tracker
    still writes, and the receipts say so."""

    def test_surface_id_rule(self):
        # A short, filename-safe surface rides whole.
        self.assertEqual(ask.infomarchy_usage_id("draw"),
                         "somacomarchy-conversation-draw")
        # A longer one lands exactly on the collector's 32-char
        # stem cap, in the stable hash form…
        long_id = ask.infomarchy_usage_id("conversation")
        self.assertEqual(len(long_id), 32)
        self.assertTrue(long_id.startswith(
            "somacomarchy-conversation-c-"))
        self.assertLessEqual(
            len(ask.infomarchy_usage_id("browser-host")), 32)
        # …and never silently collides with a surface the
        # collector's own truncation would merge it with.
        self.assertNotEqual(long_id,
                            ask.infomarchy_usage_id("converge-x"))

    def test_two_surfaces_write_two_projections(self):
        self.seat_tracker()
        rc, events = self.run_main("first question")
        self.assertEqual(events[-1]["event"], "done")
        receipt_a = events[-1]["infomarchy"]
        self.assertTrue(receipt_a["written"], receipt_a)
        self.assertEqual(receipt_a["inputTokens"], 700)
        self.assertEqual(receipt_a["outputTokens"], 300)
        self.assertEqual(receipt_a["file"],
                         self.usage_path("conversation"))
        rc, events = self.run_main("draw: sketch the flange")
        self.assertEqual(events[-1]["event"], "done")
        self.assertEqual(events[-1]["surface"], "draw")
        receipt_b = events[-1]["infomarchy"]
        self.assertTrue(receipt_b["written"], receipt_b)
        self.assertEqual(receipt_b["file"], self.usage_path("draw"))

        proj_a = self.projection("conversation")
        self.assertEqual(proj_a["id"],
                         ask.infomarchy_usage_id("conversation"))
        self.assertEqual(proj_a["name"],
                         "Conversation · conversation")
        self.assertEqual(proj_a["todayPrompts"], 1)
        self.assertEqual(proj_a["totalPrompts"], 1)
        self.assertEqual(proj_a["todayTotalTokens"], 1000)
        self.assertEqual(proj_a["todayTokensByModel"],
                         {"fake-model-1": 1000})
        self.assertEqual(proj_a["modelUsage"], {"fake-model-1": {
            "inputTokens": 700, "outputTokens": 300,
            "cacheReadInputTokens": 0,
            "cacheCreationInputTokens": 0}})
        today = time.strftime("%Y-%m-%d", time.localtime())
        self.assertEqual(proj_a["recentDays"],
                         [{"date": today, "messageCount": 1000}])
        proj_b = self.projection("draw")
        self.assertEqual(proj_b["id"],
                         "somacomarchy-conversation-draw")
        self.assertEqual(proj_b["name"], "Conversation · draw")
        self.assertEqual(proj_b["totalPrompts"], 1)
        self.assertEqual(proj_b["todayTotalTokens"], 1000)

        # The ledgers are per surface: a second conversation
        # ask moves only its own file.
        rc, events = self.run_main("second question")
        receipt_c = events[-1]["infomarchy"]
        self.assertEqual(
            self.projection("conversation")["totalPrompts"], 2)
        self.assertEqual(
            self.projection("conversation")["todayTotalTokens"],
            2000)
        self.assertEqual(self.projection("draw")["totalPrompts"], 1)
        with open(os.path.join(self.conv_dir,
                               "usage-ledger.json")) as fh:
            ledger = json.load(fh)
        self.assertEqual(sorted(ledger["surfaces"]),
                         ["conversation", "draw"])
        # The receipt rides the persisted ask record too.
        self.assertEqual(
            self.ask_records()[-1]["body"]["infomarchy"], receipt_c)

    def test_absent_tracker_still_writes_and_receipts(self):
        # RECORD FIRST: no tracker is seated in this fixture
        # (seat_tracker is never called) — each surface's
        # projection is still written, with correct totals,
        # and the receipts on the events and the ask records
        # say written, because a record that only exists when
        # the desk is enabled is not a record.
        rc, events = self.run_main("first question")
        self.assertEqual(rc, 0)
        self.assertEqual(events[-1]["event"], "done")
        receipt_a = events[-1]["infomarchy"]
        self.assertTrue(receipt_a["written"], receipt_a)
        self.assertEqual(receipt_a["file"],
                         self.usage_path("conversation"))
        self.assertEqual(receipt_a["inputTokens"], 700)
        self.assertEqual(receipt_a["outputTokens"], 300)
        rc, events = self.run_main("draw: sketch the flange")
        self.assertEqual(events[-1]["event"], "done")
        receipt_b = events[-1]["infomarchy"]
        self.assertTrue(receipt_b["written"], receipt_b)
        self.assertEqual(receipt_b["file"], self.usage_path("draw"))

        proj_a = self.projection("conversation")
        self.assertEqual(proj_a["todayTotalTokens"], 1000)
        self.assertEqual(proj_a["todayTokensByModel"],
                         {"fake-model-1": 1000})
        self.assertEqual(proj_a["modelUsage"], {"fake-model-1": {
            "inputTokens": 700, "outputTokens": 300,
            "cacheReadInputTokens": 0,
            "cacheCreationInputTokens": 0}})
        proj_b = self.projection("draw")
        self.assertEqual(proj_b["todayTotalTokens"], 1000)
        self.assertEqual(proj_b["totalPrompts"], 1)
        records = self.ask_records()
        self.assertEqual(len(records), 2)
        for record in records:
            self.assertTrue(
                record["body"]["infomarchy"]["written"],
                record["body"]["infomarchy"])

    def test_no_window_totals_only(self):
        # The plain lane reports no capacity: the projection
        # keeps the totals-only shape — no window meter, no
        # pressure in the receipt or the status text.
        self.seat_tracker()
        rc, events = self.run_main("first question")
        done = events[-1]
        self.assertIsNone(done["budget"]["capacity"])
        receipt = done["infomarchy"]
        self.assertTrue(receipt["written"], receipt)
        self.assertNotIn("pressure", receipt)
        proj = self.projection("conversation")
        self.assertEqual(proj["limits"], [])
        self.assertEqual(
            proj["usageStatusText"],
            "local session totals from the Tessera lane; "
            "not subscription limits")


class TestInfomarchyCollector(InfomarchyCase):
    """The real collector reads both surfaces' projections
    back as desk rows, and the window pressure as mapped:
    limits[0] is the WINDOW meter at promptEstimate/capacity,
    and the row's usageStatusText is the projection's own."""

    handler = UsageWindowConversation

    def test_real_collector_reads_both_surfaces_and_pressure(self):
        self.seat_tracker()
        rc, events = self.run_main("first question")
        done = events[-1]
        self.assertEqual(done["event"], "done")
        budget = done["budget"]
        self.assertEqual(budget["capacity"], 4096)
        pest = budget["promptEstimate"]
        self.assertEqual(done["infomarchy"]["pressure"], {
            "promptEstimate": pest, "capacity": 4096,
            "effective": budget["effective"]})
        rc, events = self.run_main("draw: sketch the flange")
        self.assertEqual(events[-1]["event"], "done")

        snapshot = self.collector_snapshot()
        usage = snapshot["ai"]["usage"]
        row_a = usage[ask.infomarchy_usage_id("conversation")]
        self.assertEqual(row_a["name"],
                         "Conversation · conversation")
        self.assertTrue(row_a["hasTokenData"])
        self.assertEqual(row_a["models"][0]["id"], "fake-model-1")
        self.assertEqual(row_a["models"][0]["lifetimeTokens"], 1000)
        self.assertEqual(row_a["models"][0]["todayTokens"], 1000)
        row_b = usage[ask.infomarchy_usage_id("draw")]
        self.assertEqual(row_b["name"], "Conversation · draw")
        self.assertEqual(row_b["models"][0]["lifetimeTokens"], 1000)
        self.assertEqual(row_b["models"][0]["todayTokens"], 1000)

        self.assertEqual(len(row_a["limits"]), 1)
        limit = row_a["limits"][0]
        self.assertEqual(limit["label"], "WINDOW · fake-model-1")
        self.assertAlmostEqual(limit["percent"], pest / 4096,
                               places=3)
        proj = self.projection("conversation")
        self.assertEqual(proj["limits"], [{
            "label": "WINDOW · fake-model-1",
            "percent": round(pest / 4096, 4), "resetsAt": ""}])
        self.assertEqual(row_a["usageStatusText"],
                         proj["usageStatusText"])
        self.assertIn("of 4,096 window", row_a["usageStatusText"])


class TestInfomarchyTwoModels(InfomarchyCase):
    """By-model completeness, record-first (v0.4.11): two
    completed asks on ONE surface under two different model
    ids produce BOTH keys in that surface's todayTokensByModel
    and modelUsage with separated totals — and the REAL pin
    collector reads the row back with both model rows. No
    tracker is seated: the record exists regardless."""

    handler = TwoModelUsageConversation

    def setUp(self):
        super().setUp()
        TwoModelUsageConversation.current_model = "fake-model-1"

    def test_two_models_one_surface_both_keys_and_collector(self):
        rc, events = self.run_main("first question")
        self.assertEqual(events[-1]["event"], "done")
        receipt_a = events[-1]["infomarchy"]
        self.assertTrue(receipt_a["written"], receipt_a)
        self.assertEqual(receipt_a["model"], "fake-model-1")
        self.assertEqual(receipt_a["inputTokens"], 700)
        self.assertEqual(receipt_a["outputTokens"], 300)

        TwoModelUsageConversation.current_model = "fake-model-2"
        rc, events = self.run_main("second question")
        self.assertEqual(events[-1]["event"], "done")
        receipt_b = events[-1]["infomarchy"]
        self.assertTrue(receipt_b["written"], receipt_b)
        self.assertEqual(receipt_b["model"], "fake-model-2")
        self.assertEqual(receipt_b["inputTokens"], 100)
        self.assertEqual(receipt_b["outputTokens"], 50)

        proj = self.projection("conversation")
        self.assertEqual(proj["totalPrompts"], 2)
        self.assertEqual(proj["todayTotalTokens"], 1150)
        self.assertEqual(proj["todayTokensByModel"], {
            "fake-model-1": 1000, "fake-model-2": 150})
        self.assertEqual(proj["modelUsage"], {
            "fake-model-1": {
                "inputTokens": 700, "outputTokens": 300,
                "cacheReadInputTokens": 0,
                "cacheCreationInputTokens": 0},
            "fake-model-2": {
                "inputTokens": 100, "outputTokens": 50,
                "cacheReadInputTokens": 0,
                "cacheCreationInputTokens": 0}})

        snapshot = self.collector_snapshot()
        usage = snapshot["ai"]["usage"]
        row = usage[ask.infomarchy_usage_id("conversation")]
        self.assertEqual(row["name"],
                         "Conversation · conversation")
        self.assertTrue(row["hasTokenData"])
        models = {m["id"]: m for m in row["models"]}
        self.assertEqual(sorted(models),
                         ["fake-model-1", "fake-model-2"])
        self.assertEqual(models["fake-model-1"]["todayTokens"],
                         1000)
        self.assertEqual(models["fake-model-1"]["lifetimeTokens"],
                         1000)
        self.assertEqual(models["fake-model-2"]["todayTokens"],
                         150)
        self.assertEqual(models["fake-model-2"]["lifetimeTokens"],
                         150)


class TestInfomarchyBrowserFollowup(InfomarchyCase):
    """The browser-lane follow-up round folds too (v0.4.12):
    a browser-host turn's second model round is part of that
    turn's spend — the founder's rule that the token record
    is kept by model for the whole ask surface. The stub
    lane (make_browser_stub, at the ask's browserlib import
    seam) dispatches the first reply's act call, so the
    lane runs its follow-up round; the scripted lane
    reports 700/300 on the first ask and 200/100 on the
    follow-up, and the surface's projection must fold the
    SUM (900/400, 1300 total) as ONE turn (one prompt
    counted), keyed by the turn's card model."""

    handler = BrowserFollowupUsageConversation

    def setUp(self):
        super().setUp()
        self._real_browserlib = sys.modules.get("browserlib")
        sys.modules["browserlib"] = make_browser_stub()

        def restore():
            if self._real_browserlib is None:
                sys.modules.pop("browserlib", None)
            else:
                sys.modules["browserlib"] = self._real_browserlib
        self.addCleanup(restore)

    def test_followup_round_usage_folds_summed(self):
        rc, events = self.run_main(
            "browser-host: drive the fixture page")
        self.assertEqual(rc, 0)
        done = events[-1]
        self.assertEqual(done["event"], "done")
        self.assertEqual(done["surface"], "browser-host")
        # The turn ran both rounds: the final reply is the
        # follow-up round's, and two POSTs reached the lane.
        self.assertEqual(done["reply"], "follow-up answer")
        self.assertEqual(len(FakeTessera.bodies), 2)
        # The done event carries the turn total, in the
        # lane's own usage shape.
        self.assertEqual(done["usage"], {
            "prompt_tokens": 900, "completion_tokens": 400,
            "total_tokens": 1300})
        receipt = done["infomarchy"]
        self.assertTrue(receipt["written"], receipt)
        self.assertEqual(receipt["model"], "fake-model-1")
        self.assertEqual(receipt["inputTokens"], 900)
        self.assertEqual(receipt["outputTokens"], 400)
        self.assertEqual(receipt["file"],
                         self.usage_path("browser-host"))

        proj = self.projection("browser-host")
        self.assertEqual(proj["totalPrompts"], 1)
        self.assertEqual(proj["todayTotalTokens"], 1300)
        self.assertEqual(proj["todayTokensByModel"],
                         {"fake-model-1": 1300})
        self.assertEqual(proj["modelUsage"], {"fake-model-1": {
            "inputTokens": 900, "outputTokens": 400,
            "cacheReadInputTokens": 0,
            "cacheCreationInputTokens": 0}})
        # The receipt rides the persisted ask record too, and
        # the record keeps both rounds' replies.
        record = self.ask_records()[-1]
        self.assertEqual(record["body"]["infomarchy"], receipt)
        self.assertEqual(len(record["body"]["laneReplies"]), 2)


if __name__ == "__main__":
    unittest.main()
