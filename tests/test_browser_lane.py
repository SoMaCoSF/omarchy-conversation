#!/usr/bin/env python3
# Tests for the browser lane (SOM-DOC-11049): the conversation
# panel's wiring to the browser-host crate — the Tessera
# harness's browser vector (a clean-room capability build of
# the pattern harvested from Aside; pattern only).
#
# Layers, fastest first:
#   - validation/extraction units (no binaries);
#   - the spec mirror cross-checked against the crate's own
#     registration + tool listing whenever they resolve
#     (skipped, stated, in a standalone clone);
#   - the broker against a FAKE tools server (the seam's
#     shape without Chromium);
#   - the install verb's cargo-absent refusal (the box's
#     actual grade today);
#   - one real end-to-end run: the install verb stages the
#     engine from the crate tree, a scripted model drives
#     open -> click -> type in round one and read_text ->
#     screenshot in the feedback round, sensitive calls
#     card instead of running, the panel gate and the
#     crate's gate each refuse on their own side of the
#     wire, and the proposal tap runs fill + submit through
#     both locks against local fixture pages only.
#
# Run: python3 -m unittest tests.test_browser_lane -v
# (or via discover, like the rest of the suite)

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
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
BIN = os.path.join(PLUGIN, "bin")
sys.path.insert(0, BIN)

import surfacelib as lib  # noqa: E402
import browserlib as bl  # noqa: E402


def _load(name, fname):
    loader = importlib.machinery.SourceFileLoader(
        name, os.path.join(BIN, fname))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


ask = _load("conversation_ask", "conversation-ask")
proposal = _load("conversation_proposal", "conversation-proposal")

CRATE = bl.find_crate_source()
RESOLVED = bl.resolve_binaries()
CHROME = os.path.expanduser(
    "~/workspace/tools/browsers/chrome/"
    "linux-157.0.8103.78/chrome-linux64/chrome")
requires_crate = unittest.skipUnless(
    CRATE and RESOLVED["present"] and os.path.isfile(CHROME),
    "browser-host crate/binaries/Chromium not present in this "
    "layout: the real end-to-end lane tests run where the "
    "crate resolves")


def fence(obj):
    return "```chat-proposal\n" + json.dumps(obj) + "\n```"


class LaneCase(unittest.TestCase):
    """Isolated conversation + tessera state dirs."""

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
        try:
            bl.broker_stop("default")
        except Exception:
            pass
        self._env.stop()
        self.tmp.cleanup()

    def records(self, kind=None):
        out = lib.read_records()
        if kind:
            out = [r for r in out if r.get("kind") == kind]
        return out


# ----------------------------------------------------------------
# Validation + extraction (no binaries).

class TestValidation(LaneCase):

    def test_closed_set_and_shapes(self):
        ok, problem = bl.validate_call("open", {"url": "http://x/"})
        self.assertTrue(ok, problem)
        ok, problem = bl.validate_call("delete_cookies", {})
        self.assertFalse(ok)
        self.assertIn("undeclared tool", problem)
        ok, problem = bl.validate_call("click", {})
        self.assertFalse(ok)
        self.assertIn("selector", problem)
        ok, problem = bl.validate_call(
            "open", {"url": "http://x/", "extra": 1})
        self.assertFalse(ok)
        self.assertIn("not in open's declared shape", problem)

    def test_model_never_supplies_a_token(self):
        ok, problem = bl.validate_call(
            "submit", {"selector": "#go",
                       "approval_token": "tok-1"})
        self.assertFalse(ok)
        self.assertIn("never model-supplied", problem)

    def test_extraction_declared_risk_wins(self):
        reply = ("Working.\n" + fence(
            {"kind": "submit", "label": "send it",
             "payload": {"selector": "#go"}, "risk": "act"})
            + "\n" + fence(
                {"kind": "open", "payload": {"url": "http://x/"}}))
        calls, refusals = bl.extract_tool_calls(reply)
        self.assertEqual(refusals, [])
        self.assertEqual([c["kind"] for c in calls],
                         ["submit", "open"])
        # The block claimed 'act'; the surface's declared
        # class governs.
        self.assertEqual(calls[0]["risk"], "destructive")
        self.assertEqual(calls[0]["runVerb"],
                         "bin/conversation-browser")

    def test_extraction_refusals_and_prose(self):
        reply = (fence({"kind": "delete_cookies", "payload": {}})
                 + "\nnot json at all\n```chat-proposal\n{bad\n```\n"
                 + fence({"kind": "click", "payload": {}}))
        calls, refusals = bl.extract_tool_calls(reply)
        self.assertEqual(calls, [])
        self.assertEqual(len(refusals), 2)
        self.assertEqual(refusals[0]["tool"], "delete_cookies")
        self.assertIn("undeclared", refusals[0]["reason"])
        self.assertEqual(refusals[1]["tool"], "click")


@unittest.skipUnless(CRATE, "browser-host crate tree not present")
class TestSpecMirror(unittest.TestCase):
    """The panel's mirror of the declared set, cross-checked
    against the crate's own artifacts."""

    def test_registration_risk_matches_spec_classes(self):
        with open(os.path.join(CRATE, "chat-surface.json"),
                  encoding="utf-8") as fh:
            reg = json.load(fh)
        self.assertEqual(sorted(reg["proposalKinds"]),
                         sorted(bl.TOOL_SPEC))
        for name, risk in reg["proposalRisk"].items():
            want = "destructive" \
                if bl.TOOL_SPEC[name]["class"] == "sensitive" \
                else "act"
            self.assertEqual(risk, want, name)

    @unittest.skipUnless(RESOLVED["present"],
                         "crate binaries do not resolve here")
    def test_binary_tool_listing_matches_spec(self):
        out = subprocess.run([RESOLVED["cli"], "tools"],
                             capture_output=True, text=True,
                             timeout=30)
        listed = {t["name"]: t for t in
                  json.loads(out.stdout)["tools"]}
        self.assertEqual(sorted(listed), sorted(bl.TOOL_SPEC))
        for name, spec in bl.TOOL_SPEC.items():
            self.assertEqual(listed[name]["class"], spec["class"],
                             name)
            declared_args = listed[name]["args"]
            for req in spec["required"]:
                self.assertIn(req, declared_args, (name, req))


# ----------------------------------------------------------------
# The broker against a fake tools server (seam shape, fast).

FAKE_TOOLS = r'''
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    if req.get("method") == "tools/list":
        result = {"tools": []}
    else:
        name = req["params"]["name"]
        args = req["params"].get("arguments") or {}
        if name == "submit" and "approval_token" not in args:
            result = {"ok": False, "refused": True, "tool": name,
                      "class": "sensitive",
                      "receipt": {"action": name, "approved": False,
                                  "reason": "no approval token presented"}}
        elif name == "explode":
            result = {"ok": False, "tool": name,
                      "error": "kaboom (fixture)"}
        else:
            result = {"ok": True, "tool": name, "class": "interact",
                      "result": {"echo": args}}
    sys.stdout.write(json.dumps(
        {"jsonrpc": "2.0", "id": req.get("id"), "result": result}) + "\n")
    sys.stdout.flush()
'''

FAKE_CLI = r'''
import json, os, sys
verb = sys.argv[1] if len(sys.argv) > 1 else ""
if verb == "tools":
    print(json.dumps({"tools": []}))
elif verb == "context":
    print("[agent browser — session context]\npage: none opened yet")
elif verb == "approve":
    token = sys.argv[sys.argv.index("--token") + 1]
    d = os.environ["BROWSER_HOST_APPROVAL_DIR"]
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, token), "w") as fh:
        fh.write("{}")
    print(json.dumps({"token": token}))
else:
    sys.exit(2)
'''


class FakeLaneCase(LaneCase):

    def setUp(self):
        super().setUp()
        fake_dir = os.path.join(self.tmp.name, "fakebin")
        os.makedirs(fake_dir)
        for name, body in (("browser-host-tools", FAKE_TOOLS),
                           ("browser-host", FAKE_CLI)):
            path = os.path.join(fake_dir, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("#!/usr/bin/env python3\n" + body)
            os.chmod(path, 0o755)
        self._env2 = mock.patch.dict(
            os.environ,
            {"BROWSER_HOST_TOOLS":
             os.path.join(fake_dir, "browser-host-tools")})
        self._env2.start()

    def tearDown(self):
        self._env2.stop()
        super().tearDown()


class TestBrokerFake(FakeLaneCase):

    def test_dispatch_receipts_and_stop(self):
        outcome, record = bl.dispatch(
            "default", "open", {"url": "http://fixture/"})
        self.assertTrue(outcome["ok"])
        body = record["body"]
        self.assertEqual(body["surface"], "conversation")
        self.assertEqual(body["tool"], "open")
        self.assertTrue(body["parent"])  # the session UUID
        state = bl.broker_state("default")
        self.assertEqual(body["parent"], state["sessionUuid"])
        self.assertTrue(bl.broker_stop("default"))
        # The broker unlinks its state as it exits; the stop
        # is acknowledged first, so allow it a moment.
        for _ in range(50):
            if bl.broker_state("default") is None:
                break
            time.sleep(0.1)
        self.assertIsNone(bl.broker_state("default"))

    def test_crate_gate_refusal_rides_the_wire(self):
        # Direct broker dispatch — no panel gate involved:
        # the crate-side refusal is the outcome.
        outcome, record = bl.dispatch(
            "default", "submit", {"selector": "#go"})
        self.assertFalse(outcome["ok"])
        self.assertTrue(outcome["refused"])
        self.assertEqual(record["body"]["outcome"]["receipt"]
                         ["reason"],
                         "no approval token presented")

    def test_panel_gate_refuses_before_the_wire(self):
        out = subprocess.run(
            [sys.executable,
             os.path.join(BIN, "conversation-browser"),
             "call", "submit", '{"selector": "#go"}'],
            capture_output=True, text=True, timeout=30,
            env=dict(os.environ))
        self.assertEqual(out.returncode, 2)
        verdict = json.loads(out.stdout)
        self.assertEqual(verdict["gate"], "panel")
        # Receipted, and the broker was never started.
        tools = self.records("tool")
        self.assertEqual(len(tools), 1)
        self.assertIn("panel gate",
                      tools[0]["body"]["outcome"]["adapterRefusal"])
        self.assertIsNone(bl.broker_state("default"))


class TestInstallRefusal(LaneCase):

    def test_no_cargo_named_refusal(self):
        shim = os.path.join(self.tmp.name, "shim")
        os.makedirs(shim)
        for tool in ("jq", "git"):
            src = subprocess.run(["which", tool],
                                 capture_output=True,
                                 text=True).stdout.strip()
            os.symlink(src, os.path.join(shim, tool))
        env = dict(os.environ)
        env["PATH"] = shim
        out = subprocess.run(
            [os.path.join(BIN, "conversation-browser-install")],
            capture_output=True, text=True, timeout=30, env=env)
        self.assertEqual(out.returncode, 1)
        verdict = json.loads(out.stdout)
        self.assertFalse(verdict["ok"])
        self.assertIn("cargo not found", verdict["error"])
        self.assertIn("does not install toolchains",
                      verdict["error"])


# ----------------------------------------------------------------
# The real end-to-end run (crate + Chromium + scripted model).

PAGE = """<!doctype html><html><head><title>Lane Fixture</title></head>
<body>
<h1>Lane Fixture</h1>
<p id="msg">The fixture fox reads 42 tokens.</p>
<button id="bump" onclick="var e=document.getElementById('count');e.textContent=String(parseInt(e.textContent)+1)">Bump</button>
<span id="count">0</span>
<label>Note <input id="note" type="text"></label>
<form id="login" method="GET" action="/done">
<label>User <input id="user" name="user" type="text"></label>
<label>Pass <input id="pass" name="pass" type="password"></label>
<button id="go" type="submit">Sign in</button>
</form>
</body></html>"""


class FixtureSite(BaseHTTPRequestHandler):
    done_queries = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/done"):
            FixtureSite.done_queries.append(self.path)
            body = ("<!doctype html><html><body>"
                    "<p id=\"done\">SUBMITTED</p></body></html>")
        else:
            body = PAGE
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ScriptedModel(BaseHTTPRequestHandler):
    base = None
    bodies = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/v1/models":
            data = json.dumps(
                {"data": [{"id": "fake-model-1"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()

    def _reply(self, text):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunk = {"choices": [{"delta": {"content": text},
                              "finish_reason": "stop"}]}
        self.wfile.write(("data: " + json.dumps(chunk) + "\n\n")
                         .encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        ScriptedModel.bodies.append(body)
        contents = [m.get("content") or ""
                    for m in body.get("messages") or []]
        if any("Tool results from the browser lane" in c
               for c in contents):
            text = ("Results noted.\n" + fence(
                {"kind": "read_text", "payload": {}})
                + "\n" + fence({"kind": "screenshot",
                                "payload": {}})
                + "\n" + fence(
                    {"kind": "fill_credentials",
                     "label": "fill the fixture login",
                     "payload": {"username_selector": "#user",
                                 "password_selector": "#pass"}})
                + "\nAll driven.")
        else:
            text = ("Driving the fixture.\n" + fence(
                {"kind": "open",
                 "payload": {"url": ScriptedModel.base + "/"}})
                + "\n" + fence({"kind": "click",
                                "payload": {"selector": "#bump"}})
                + "\n" + fence(
                    {"kind": "type",
                     "payload": {"selector": "#note",
                                 "text": "hello lane"}})
                + "\n" + fence(
                    {"kind": "submit", "label": "sign in",
                     "payload": {"selector": "#go"}})
                + "\n" + fence({"kind": "delete_cookies",
                                "payload": {}}))
        self._reply(text)


@requires_crate
class TestEndToEnd(LaneCase):

    @classmethod
    def setUpClass(cls):
        cls.site = ThreadingHTTPServer(("127.0.0.1", 0),
                                       FixtureSite)
        cls.site_thread = threading.Thread(
            target=cls.site.serve_forever, daemon=True)
        cls.site_thread.start()
        cls.base = "http://127.0.0.1:%d" % cls.site.server_address[1]
        ScriptedModel.base = cls.base
        cls.model = ThreadingHTTPServer(("127.0.0.1", 0),
                                        ScriptedModel)
        cls.model_thread = threading.Thread(
            target=cls.model.serve_forever, daemon=True)
        cls.model_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.site.shutdown()
        cls.model.shutdown()

    def setUp(self):
        super().setUp()
        FixtureSite.done_queries = []
        ScriptedModel.bodies = []
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write(str(self.model.server_address[1]))
        # Stage the engine from the crate tree (debug profile
        # against the warm target dir — the install verb's
        # documented test seam).
        env = dict(os.environ)
        env["BROWSER_HOST_SRC"] = CRATE
        env["BROWSER_HOST_BUILD_PROFILE"] = "debug"
        out = subprocess.run(
            [os.path.join(BIN, "conversation-browser-install")],
            capture_output=True, text=True, timeout=600, env=env)
        verdict = json.loads(out.stdout)
        self.assertTrue(verdict["ok"], out.stdout + out.stderr)
        self.assertEqual(bl.resolve_binaries()["source"],
                         "engine install")

    def run_ask(self, prompt):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ask.main(["conversation-ask", prompt])
        events = [json.loads(line)
                  for line in out.getvalue().splitlines()
                  if line.strip()]
        return rc, events

    def tool_records(self):
        return self.records("tool")

    def ask_record(self):
        asks = self.records("ask")
        self.assertEqual(len(asks), 1)
        return asks[0]

    def test_full_turn_cards_taps_and_gates(self):
        rc, events = self.run_ask(
            "browser-host: drive the fixture page")
        self.assertEqual(rc, 0)
        meta = events[0]
        self.assertEqual(meta["event"], "meta")
        self.assertTrue(meta["browser"]["present"], meta)
        done = events[-1]
        self.assertEqual(done["event"], "done")
        # The turn's reply is the final (feedback) round's
        # text — the record keeps every round's in
        # body.laneReplies.
        self.assertTrue(done["reply"].endswith("All driven."),
                        done["reply"])

        # Tool records: the act sequence ran in the loop,
        # parented to the broker session, turned to this ask.
        by_tool = {}
        for r in self.tool_records():
            by_tool.setdefault(r["body"]["tool"], []).append(r)
        for name in ("open", "click", "type", "read_text",
                     "screenshot"):
            self.assertIn(name, by_tool)
            self.assertTrue(
                by_tool[name][0]["body"]["outcome"]["ok"], name)
        ask_rec = self.ask_record()
        state = bl.broker_state("default")
        for r in self.tool_records():
            # Dispatched calls parent to the browser
            # session's UUID; a call refused in the adapter
            # before any dispatch parents to the turn (no
            # session existed yet — the record says so by
            # its via).
            if r["body"]["via"] == "adapter":
                self.assertEqual(r["body"]["parent"],
                                 ask_rec["id"])
            else:
                self.assertEqual(r["body"]["parent"],
                                 state["sessionUuid"])
            self.assertEqual(r["body"]["turn"], ask_rec["id"])
            self.assertEqual(r["body"]["surface"], "conversation")
        self.assertEqual(
            set(ask_rec["body"]["toolCalls"]),
            {r["id"] for r in self.tool_records()})
        self.assertEqual(ask_rec["body"]["surface"],
                         "browser-host")
        # The typed text and the click landed (read back by
        # the model's own round-two read).
        read = by_tool["read_text"][0]["body"]["outcome"]
        self.assertIn("fixture fox reads 42 tokens",
                      read["result"]["text"])
        # The screenshot became a capture artifact, not a
        # base64 blob in the log.
        shot = by_tool["screenshot"][0]["body"]["outcome"]
        self.assertIn("capture", shot)
        self.assertTrue(os.path.isfile(os.path.join(
            self.conv_dir, "captures", shot["capture"])))
        self.assertNotIn("base64", json.dumps(shot))
        # The undeclared tool was refused in the adapter.
        refusal = by_tool["delete_cookies"][0]["body"]["outcome"]
        self.assertIn("undeclared",
                      refusal["adapterRefusal"])
        # Sensitive calls carded, never dispatched in the loop.
        self.assertNotIn("submit", by_tool)
        self.assertNotIn("fill_credentials", by_tool)
        cards = {p["kind"]: p
                 for p in ask_rec["body"]["proposals"]}
        self.assertEqual(sorted(cards),
                         ["fill_credentials", "submit"])
        for card in cards.values():
            self.assertEqual(card["risk"], "destructive")
            self.assertEqual(card["runVerb"],
                             "bin/conversation-browser")

        # The crate's gate refuses on the same wire, with no
        # panel gate involved (direct broker request).
        outcome = bl.broker_request(
            "default", {"tool": "submit",
                        "args": {"selector": "#go"}})
        self.assertFalse(outcome["ok"])
        self.assertTrue(outcome["refused"])

        # The taps: fill first (fixture seam), then submit.
        proposals = ask_rec["body"]["proposals"]
        index = {p["kind"]: i for i, p in enumerate(proposals)}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = proposal.run(ask_rec["id"],
                              index["fill_credentials"])
        self.assertEqual(rc, 0, out.getvalue())
        verdict = json.loads(out.getvalue())
        self.assertTrue(verdict["ok"], verdict)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = proposal.run(ask_rec["id"], index["submit"])
        self.assertEqual(rc, 0, out.getvalue())
        verdict = json.loads(out.getvalue())
        self.assertTrue(verdict["ok"], verdict)
        self.assertTrue(FixtureSite.done_queries)
        self.assertIn("user=fixture-user",
                      FixtureSite.done_queries[-1])
        # The fixture password reached the page and never
        # the log: no record anywhere carries the value —
        # not even via the submit outcome's landing URL,
        # whose query string echoes the form's fields.
        with open(lib.mem_file(), encoding="utf-8") as fh:
            whole_log = fh.read()
        self.assertNotIn("fixture-pass", whole_log)
        # Nor does any approval token value: the crate's
        # receipts name the action and the verdict; the
        # lane's records drop the token itself.
        self.assertNotIn("tap-", whole_log)
        # A second tap of the same card refuses.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = proposal.run(ask_rec["id"], index["submit"])
        self.assertEqual(rc, 2)
        self.assertIn("already ran", out.getvalue())

    def test_lane_absent_grades_and_refuses(self):
        with mock.patch.dict(os.environ,
                             {"BROWSER_HOST_TOOLS":
                              "/nonexistent/browser-host-tools"}):
            rc, events = self.run_ask(
                "browser-host: drive the fixture page")
        self.assertEqual(rc, 0)
        meta = events[0]
        self.assertFalse(meta["browser"]["present"])
        self.assertIn("BROWSER_HOST_TOOLS", meta["browser"]
                      ["reason"])
        refusals = [r for r in self.tool_records()
                    if "adapterRefusal" in r["body"]["outcome"]]
        self.assertTrue(refusals)
        self.assertTrue(any(
            "$BROWSER_HOST_TOOLS is set" in
            r["body"]["outcome"]["adapterRefusal"]
            for r in refusals))
        # Nothing carded either: a card that can never run
        # is not offered.
        ask_rec = self.ask_record()
        self.assertFalse(ask_rec["body"].get("proposals"))


if __name__ == "__main__":
    unittest.main()
