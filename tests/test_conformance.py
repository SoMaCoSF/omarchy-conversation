# Ghost Catalog: SOM-DOC-11042 | somacomarchy.conversation | SoMaCoSF
# Tests for somacomarchy.conversation v0.4.0 — chat-contract
# conformance (SOM-DOC-11018 §6a + §9; SOM-DOC-11030):
#
#   - the shipped chat-surface.json parses against the
#     contract's §1 field list, decision classes included;
#   - surface discovery (own registration cannot be
#     shadowed; a sibling's is found);
#   - the adapter seam (bin/conversation-context): the
#     emission list is CLOSED (an unlisted emission is a
#     named refusal), precedence is routed adapter >
#     mem-context > history, and truncation drops history
#     first, never a block;
#   - the decide verb (bin/conversation-decide): the rule
#     matrix, the typed step reported unavailable-with-reason
#     and fallen through (never silently to the model), the
#     human selector, the safe default, the §9 receipt in the
#     thread, and the decision cache;
#   - proposals (§3): extraction + validation discipline
#     (unregistered kind refused, runVerb confined to the
#     host tree, the cap), and the tap verb end to end
#     against the faked capture route — run once, second run
#     refused, the result returned as a thread note;
#   - the QML surface, string-level (the fleet's discipline
#     for UNVERIFIED QML): the selector, the cards, the
#     routed caption exist and bind the probe's fields.
#
# Everything runs against temp dirs and fakes; nothing here
# touches a real serve, a real HOME, or the network.

import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BIN = os.path.join(ROOT, "bin")
sys.path.insert(0, BIN)


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lib = load_module("surfacelib", os.path.join(BIN, "surfacelib.py"))


def make_png(width, height):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)
                              & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b""
    for _ in range(height):
        raw += b"\x00" + b"\x10\x20\x30" * width
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def write_registration(base, surface, adapter="bin/x-context",
                       kinds=("capture",), adapter_body=None):
    tree = os.path.join(base, "somacomarchy." + surface)
    os.makedirs(os.path.join(tree, "bin"), exist_ok=True)
    reg = {
        "surface": surface,
        "displayName": surface.title(),
        "adapter": adapter,
        "modes": ["plain"],
        "threadKey": surface,
        "proposalKinds": list(kinds),
        "description": "fixture surface %s" % surface,
    }
    with open(os.path.join(tree, "chat-surface.json"), "w") as fh:
        json.dump(reg, fh)
    if adapter_body is not None:
        verb = os.path.join(tree, "bin", "x-context")
        with open(verb, "w") as fh:
            fh.write(adapter_body)
        os.chmod(verb, 0o755)
    return tree


class ConformanceBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.tess_dir = os.path.join(root, "tessera")
        self.conv_dir = os.path.join(root, "conversation")
        self.plugins_dir = os.path.join(root, "plugins")
        for path in (self.tess_dir, self.conv_dir, self.plugins_dir):
            os.makedirs(path)
        self.env = dict(
            os.environ,
            TESSERA_STATE_DIR=self.tess_dir,
            CONVERSATION_STATE_DIR=self.conv_dir,
            CONVERSATION_PLUGINS_DIR=self.plugins_dir)
        self.env.pop("IMBUUID_MEM_CONTEXT", None)
        self.env.pop("CONVERSATION_DECIDE", None)
        self.env.pop("CONVERSATION_CONTEXT", None)
        self.env.pop("JEVIE_DECIDE", None)

    def tearDown(self):
        self.tmp.cleanup()

    def mem_path(self):
        return os.path.join(self.tess_dir, "mem.jsonl")

    def seed(self, records):
        with open(self.mem_path(), "w") as fh:
            for record in records:
                fh.write(json.dumps(record) + "\n")

    def records(self):
        if not os.path.exists(self.mem_path()):
            return []
        with open(self.mem_path()) as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def ask_record(self, prompt, reply, surface="conversation",
                   proposals=None, rid="rec-1"):
        body = {"model": "fake", "prompt": prompt, "reply": reply,
                "surface": surface}
        if proposals is not None:
            body["proposals"] = proposals
        return {"id": rid, "idStatus": "PROVISIONAL",
                "ts": "2026-12-02T10:00:00-08:00", "kind": "ask",
                "summary": "ask", "body": body}

    def run_verb(self, name, args, env_extra=None):
        env = dict(self.env)
        if env_extra:
            env.update(env_extra)
        out = subprocess.run([os.path.join(BIN, name)] + args,
                             capture_output=True, text=True, env=env,
                             timeout=60)
        return out


class TestRegistration(ConformanceBase):
    def test_shipped_registration_matches_the_contract(self):
        reg = lib.load_registration(ROOT)
        self.assertIsNotNone(reg)
        # §1's field list, by name.
        for field in ("surface", "displayName", "adapter",
                      "modes", "threadKey", "proposalKinds"):
            self.assertIn(field, reg)
        self.assertEqual(reg["surface"], "conversation")
        self.assertEqual(reg["threadKey"], "conversation")
        self.assertEqual(reg["adapter"], "bin/conversation-context")
        self.assertIn("capture", reg["proposalKinds"])
        # The §9 class registration: chain and safe default.
        entry = lib.decision_class(reg, "surface-route")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["deciders"],
                         ["rule", "typed", "human"])
        self.assertEqual(entry["safeDefault"], "conversation")
        self.assertIn("conversation", entry["options"])
        self.assertEqual(entry["backend"], "jevie")

    def test_validation_names_missing_fields(self):
        errors = lib.validate_registration({"surface": "x"})
        self.assertTrue(errors)
        self.assertTrue(any("displayName" in e for e in errors))
        errors = lib.validate_registration({
            "surface": "x", "displayName": "X", "adapter": "bin/a",
            "modes": ["plain"], "threadKey": "x",
            "proposalKinds": [],
            "decisionClasses": [{"class": "c", "options": ["a"],
                                 "deciders": ["rule"]}]})
        self.assertTrue(any("safeDefault" in e for e in errors))

    def test_discovery_own_wins_and_sibling_found(self):
        write_registration(self.plugins_dir, "conversation")
        write_registration(self.plugins_dir, "forma")
        with _patched_env(self.env):
            found = lib.discover_registrations()
        self.assertEqual(found["conversation"]["_root"], ROOT)
        self.assertIn("forma", found)


class _patched_env:
    def __init__(self, env):
        self.env = env
        self.saved = None

    def __enter__(self):
        self.saved = dict(os.environ)
        os.environ.update(self.env)
        return self

    def __exit__(self, *exc):
        os.environ.clear()
        os.environ.update(self.saved)


class TestContextSeam(ConformanceBase):
    def setUp(self):
        super().setUp()
        write_registration(
            self.plugins_dir, "testsur",
            adapter_body="#!/usr/bin/env python3\n"
                         "import json\n"
                         "print(json.dumps("
                         "{'block': 'ADAPTER BLOCK'}))\n")
        self.seed([
            self.ask_record("conv question", "conv answer",
                            rid="rec-c"),
            self.ask_record("routed question " + "x" * 200,
                            "routed answer " + "y" * 200,
                            surface="testsur", rid="rec-t"),
        ])

    def compose(self, args):
        out = self.run_verb("conversation-context", args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_closed_list_refuses_an_unlisted_emission(self):
        out = self.run_verb("conversation-context",
                            ["--only", "everything", "--", "hi"])
        self.assertEqual(out.returncode, 2)
        refusal = json.loads(out.stdout)
        self.assertIn("everything", refusal["error"])
        self.assertEqual(refusal["emissions"], lib.EMISSIONS)

    def test_precedence_and_history_first_truncation(self):
        fake_mem = os.path.join(self.tmp.name, "fake-mem-context")
        with open(fake_mem, "w") as fh:
            fh.write("#!/usr/bin/env python3\n"
                     "import json, sys\n"
                     "print(json.dumps({'block': 'MEM BLOCK',"
                     " 'records': 3}))\n")
        os.chmod(fake_mem, 0o755)
        out = self.run_verb("conversation-context",
                            ["--surface", "testsur",
                             "--budget-chars", "50", "--", "draw it"],
                            env_extra={
                                "IMBUUID_MEM_CONTEXT": fake_mem})
        self.assertEqual(out.returncode, 0, out.stderr)
        data = json.loads(out.stdout)
        # Precedence: the routed adapter's block precedes the
        # memory block in the one composed block.
        self.assertLess(data["block"].index("ADAPTER BLOCK"),
                        data["block"].index("MEM BLOCK"))
        # Truncation dropped history first and said so; both
        # blocks survived intact.
        self.assertEqual(data["truncated"]["historyDropped"], 1)
        self.assertIn("ADAPTER BLOCK", data["block"])
        self.assertIn("MEM BLOCK", data["block"])
        self.assertEqual(data["emissions"],
                         ["routed-adapter", "mem-context"])
        self.assertEqual(data["history"], [])

    def test_conversation_surface_filters_history_by_thread(self):
        data = self.compose(["--", "hello"])
        self.assertNotIn("routed-adapter", data["emissions"])
        self.assertEqual([e["prompt"] for e in data["history"]],
                         ["conv question"])
        routed = self.compose(["--surface", "testsur", "--",
                               "hello"])
        self.assertEqual([e["surface"] for e in routed["history"]],
                         ["testsur"])


class TestDecide(ConformanceBase):
    def setUp(self):
        super().setUp()
        write_registration(self.plugins_dir, "forma")

    def decide(self, prompt):
        out = self.run_verb("conversation-decide", [prompt])
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_explicit_address_routes_by_rule_and_strips(self):
        data = self.decide("forma: draw a cube")
        self.assertEqual(data["choice"], "forma")
        self.assertEqual(data["decider"], "rule")
        self.assertEqual(data["backend"], "rule:explicit-address")
        self.assertEqual(data["prompt"], "draw a cube")
        self.assertFalse(data["cached"])
        # The §9 receipt: a note record in the thread with the
        # decision body, and the verdict line for ST5.
        notes = [r for r in self.records()
                 if r["kind"] == "note"
                 and (r.get("body") or {}).get("decision")]
        self.assertEqual(len(notes), 1)
        decision = notes[0]["body"]["decision"]
        self.assertEqual(notes[0]["body"]["surface"], "conversation")
        self.assertEqual(decision["class"], "surface-route")
        self.assertEqual(decision["choice"], "forma")
        self.assertEqual(decision["backend"],
                         "rule:explicit-address")
        self.assertIn("conversation", decision["options"])
        self.assertIn("forma", decision["options"])
        self.assertTrue(decision["cacheKey"].startswith("sha256:"))
        self.assertTrue(
            decision["contextDigest"].startswith("sha256:"))
        verdicts = os.path.join(self.conv_dir, "verdicts.jsonl")
        with open(verdicts) as fh:
            lines = [json.loads(l)["line"] for l in fh if l.strip()]
        self.assertTrue(any("decision surface-route" in l
                            for l in lines))

    def test_unregistered_address_falls_through(self):
        data = self.decide("nosuch: hello there")
        self.assertEqual(data["choice"], "conversation")
        rule = data["chain"][0]
        self.assertEqual(rule["decider"], "rule")
        self.assertEqual(rule["outcome"], "no-hit")
        self.assertIn("nosuch", rule["note"])
        # The wire prompt keeps the operator's words when no
        # rule claimed the prefix.
        self.assertEqual(data["prompt"], "nosuch: hello there")

    def test_typed_unavailable_falls_to_safe_default(self):
        data = self.decide("a plain question")
        self.assertEqual(data["choice"], "conversation")
        self.assertEqual(data["decider"], "safe-default")
        typed = [s for s in data["chain"]
                 if s["decider"] == "typed"][0]
        self.assertEqual(typed["outcome"], "unavailable")
        self.assertIn("bin/jevie-decide", typed["reason"])
        human = [s for s in data["chain"]
                 if s["decider"] == "human"][0]
        self.assertEqual(human["outcome"], "absent")

    def test_human_selector_decides(self):
        with open(os.path.join(self.conv_dir, "ui-state.json"),
                  "w") as fh:
            json.dump({"activeSurface": "forma"}, fh)
        data = self.decide("a plain question")
        self.assertEqual(data["choice"], "forma")
        self.assertEqual(data["decider"], "human")
        self.assertEqual(data["backend"], "human")

    def test_second_identical_decision_is_cached(self):
        first = self.decide("forma: draw a cube")
        second = self.decide("forma: draw a cube")
        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(second["decider"], "cache")
        self.assertEqual(second["cacheKey"], first["cacheKey"])
        notes = [r for r in self.records()
                 if (r.get("body") or {}).get("decision")]
        self.assertEqual(len(notes), 1)


CAPTURE_PROPOSAL = {
    "kind": "capture", "label": "Capture the screen",
    "payload": {"captureKind": "fullscreen"},
    "runVerb": "bin/conversation-capture", "risk": "act",
}


def fenced(payload):
    return "text before\n```chat-proposal\n%s\n```\ntext after" \
        % json.dumps(payload)


class TestProposals(ConformanceBase):
    def test_extract_and_validate(self):
        found = lib.extract_proposals(
            fenced(CAPTURE_PROPOSAL), ["capture"], ROOT)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["kind"], "capture")
        self.assertEqual(found[0]["runVerb"],
                         "bin/conversation-capture")

    def test_unregistered_kind_is_refused(self):
        bad = dict(CAPTURE_PROPOSAL, kind="send-email")
        self.assertEqual(
            lib.extract_proposals(fenced(bad), ["capture"], ROOT),
            [])

    def test_runverb_confined_to_the_host_tree(self):
        for verb in ("bin/../../etc/passwd", "bin/no-such-verb",
                     "/bin/sh", "scripts/run.sh"):
            bad = dict(CAPTURE_PROPOSAL, runVerb=verb)
            self.assertEqual(
                lib.extract_proposals(fenced(bad), ["capture"],
                                      ROOT),
                [], verb)

    def test_design_needs_no_runverb_and_cap_holds(self):
        design = {"kind": "capture", "label": "A design",
                  "payload": {}, "risk": "design"}
        found = lib.extract_proposals(fenced(design), ["capture"],
                                      ROOT)
        self.assertEqual(len(found), 1)
        reply = "\n".join(fenced(CAPTURE_PROPOSAL)
                          for _ in range(6))
        self.assertEqual(
            len(lib.extract_proposals(reply, ["capture"], ROOT)),
            lib.MAX_PROPOSALS)


class TestProposalRun(ConformanceBase):
    def setUp(self):
        super().setUp()
        root = self.tmp.name
        self.captures = os.path.join(root, "captures")
        self.fakebin = os.path.join(root, "fakebin")
        os.makedirs(self.captures)
        os.makedirs(self.fakebin)
        self.png_path = os.path.join(root, "fixture.png")
        with open(self.png_path, "wb") as fh:
            fh.write(make_png(7, 5))
        self.mem_dir = os.path.join(root, "imbuuid-mem-state")
        os.makedirs(self.mem_dir)
        mem_bin = os.path.normpath(os.path.join(
            ROOT, "..", "imbuuid-mem", "bin"))
        for name, body in (
                ("omasnap", "#!/bin/sh\nexit 0\n"),
                ("omarchy", "#!/usr/bin/env python3\n"
                            "import os, shutil\n"
                            "dest = os.path.join("
                            "os.environ['OMASNAP_SCREENSHOT_DIR'],"
                            " 'raw name.png')\n"
                            "shutil.copyfile("
                            "os.environ['FAKE_PNG'], dest)\n")):
            path = os.path.join(self.fakebin, name)
            with open(path, "w") as fh:
                fh.write(body)
            os.chmod(path, 0o755)
        self.run_env = {
            "PATH": self.fakebin + os.pathsep
                    + os.environ.get("PATH", ""),
            "CONVERSATION_CAPTURE_DIR": self.captures,
            "IMBUUID_MEM_STATE_DIR": self.mem_dir,
            "IMBUUID_MEM_ADD": os.path.join(mem_bin, "mem-add"),
            "IMBUUID_MEM_KIND": os.path.join(mem_bin, "mem-kind"),
            "FAKE_PNG": self.png_path,
        }
        self.seed([self.ask_record(
            "show me", "here:\n" + fenced(CAPTURE_PROPOSAL),
            proposals=[dict(CAPTURE_PROPOSAL)], rid="rec-prop")])

    def test_tap_runs_once_and_notes_the_result(self):
        out = self.run_verb("conversation-proposal",
                            ["run", "rec-prop", "0"],
                            env_extra=self.run_env)
        self.assertEqual(out.returncode, 0, out.stdout)
        result = json.loads(out.stdout)
        self.assertTrue(result["ok"])
        self.assertIn("capture saved", result["note"])
        notes = [r for r in self.records()
                 if r["kind"] == "note"
                 and (r.get("body") or {}).get("ranFor")
                 == "rec-prop"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["body"]["index"], 0)
        # A second tap is refused: one proposal, one run.
        again = self.run_verb("conversation-proposal",
                              ["run", "rec-prop", "0"],
                              env_extra=self.run_env)
        self.assertEqual(again.returncode, 2)
        self.assertIn("already ran", json.loads(again.stdout)
                      ["reason"])

    def test_routed_proposal_does_not_run_from_here(self):
        self.seed([self.ask_record(
            "draw", "ok", surface="forma",
            proposals=[dict(CAPTURE_PROPOSAL)], rid="rec-r")])
        out = self.run_verb("conversation-proposal",
                            ["run", "rec-r", "0"],
                            env_extra=self.run_env)
        self.assertEqual(out.returncode, 2)
        self.assertIn("forma", json.loads(out.stdout)["reason"])


class TestEndToEndConformance(ConformanceBase):
    """The whole chain against a fake serve: the ask verb
    routes (decide), assembles (the seam), and carries
    validated proposals on the done event and the record."""

    REPLY = "Here is the shot:\n" + fenced(CAPTURE_PROPOSAL)

    def setUp(self):
        super().setUp()
        import http.server
        import threading
        bodies = self.bodies = []

        reply = self.REPLY

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                data = json.dumps(
                    {"data": [{"id": "fake-1"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                bodies.append(json.loads(
                    self.rfile.read(length) or b"{}"))
                chunk = {"choices": [{"delta": {"content": reply},
                                      "finish_reason": None}]}
                end = {"choices": [{"delta": {},
                                    "finish_reason": "stop"}],
                       "usage": {"total_tokens": 9}}
                payload = ("data: %s\n\ndata: %s\n\ndata: [DONE]\n\n"
                           % (json.dumps(chunk),
                              json.dumps(end))).encode()
                self.send_response(200)
                self.send_header("Content-Type",
                                 "text/event-stream")
                self.send_header("Content-Length",
                                 str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        self.server = http.server.HTTPServer(("127.0.0.1", 0),
                                             Handler)
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()
        with open(os.path.join(self.tess_dir, "port"), "w") as fh:
            fh.write("%d\n" % self.server.server_address[1])
        write_registration(
            self.plugins_dir, "testsur",
            adapter_body="#!/usr/bin/env python3\n"
                         "import json\n"
                         "print(json.dumps("
                         "{'block': 'ADAPTER BLOCK'}))\n")

    def tearDown(self):
        self.server.shutdown()
        super().tearDown()

    def ask(self, prompt):
        out = self.run_verb("conversation-ask", [prompt])
        self.assertEqual(out.returncode, 0, out.stderr)
        return [json.loads(line) for line in out.stdout.splitlines()
                if line.strip()]

    def test_proposals_ride_the_done_event_and_the_record(self):
        events = self.ask("please capture this")
        kinds = [e["event"] for e in events]
        self.assertEqual(kinds[0], "meta")
        self.assertEqual(events[0]["route"]["surface"],
                         "conversation")
        done = events[-1]
        self.assertEqual(done["event"], "done")
        self.assertEqual(done["surface"], "conversation")
        self.assertEqual(len(done["proposals"]), 1)
        self.assertEqual(done["proposals"][0]["kind"], "capture")
        asks = [r for r in self.records() if r["kind"] == "ask"]
        self.assertEqual(len(asks), 1)
        self.assertEqual(asks[0]["body"]["proposals"],
                         done["proposals"])

    def test_routed_ask_carries_the_adapter_block(self):
        events = self.ask("testsur: draw the thing")
        done = events[-1]
        self.assertEqual(done["surface"], "testsur")
        self.assertEqual(events[0]["route"]["backend"],
                         "rule:explicit-address")
        messages = self.bodies[0]["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("ADAPTER BLOCK", messages[0]["content"])
        # The address prefix never reaches the model.
        self.assertEqual(messages[-1]["content"], "draw the thing")
        asks = [r for r in self.records() if r["kind"] == "ask"]
        self.assertEqual(asks[0]["body"]["surface"], "testsur")
        # …while the record keeps the operator's own words.
        self.assertEqual(asks[0]["body"]["prompt"],
                         "testsur: draw the thing")


class TestQmlSurface(unittest.TestCase):
    """String-level, the fleet's pattern for UNVERIFIED QML:
    the selector, the cards, and the routed caption exist
    and bind the probe's contract fields."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(ROOT, "Panel.qml")) as fh:
            cls.panel = fh.read()
        with open(os.path.join(ROOT, "Probe.qml")) as fh:
            cls.probe = fh.read()

    def test_selector_binds_discovery_and_persists(self):
        self.assertIn("probe.surfaces", self.panel)
        self.assertIn("root.selectSurface(", self.panel)
        self.assertIn('saveSetting("activeSurface", id)',
                      self.panel)
        self.assertIn("readonly property var surfaces", self.probe)
        self.assertIn("readonly property string activeSurface",
                      self.probe)
        self.assertIn("readonly property bool surfacePinned",
                      self.probe)

    def test_proposal_cards_and_tap_discipline(self):
        self.assertIn("modelData.proposals", self.panel)
        self.assertIn("root.runProposal(", self.panel)
        self.assertIn('!== "destructive"', self.panel)
        self.assertIn("bin/conversation-proposal", self.panel)
        self.assertIn("routed to ", self.panel)


if __name__ == "__main__":
    unittest.main()
