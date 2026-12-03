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
        self.assertEqual(m["version"], "0.4.9")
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


if __name__ == "__main__":
    unittest.main()
