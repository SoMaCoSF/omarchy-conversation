#!/usr/bin/env python3
# Tests for somacomarchy.conversation v0.3.0 (SOM-DOC-11038):
# the in-panel Update button's verbs (bin/conversation-update-check
# and bin/conversation-update, logic in bin/updatelib.py), the
# State tab's surface (bin/conversation-status) and the Docs
# seat's surface (bin/conversation-docs). The upstream repo is a
# local bare git remote; the host verbs (omarchy-shell,
# omarchy) are PATH stubs logging argv; the installed copy is a
# fake plugins dir. QML rendering stays UNVERIFIED (BUILD.md).
#
# Run: python3 -m unittest discover -s tests -v

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)


def find_mem_bin():
    """See test_conversation.find_mem_bin: $IMBUUID_MEM_BIN,
    then the fleet super-tree sibling (../imbuuid-mem/bin);
    None in a standalone clone, where the one mem-present
    test skips, stated (v0.4.5 fresh-clone fix)."""
    cand = os.environ.get("IMBUUID_MEM_BIN")
    if cand and os.path.isfile(os.path.join(cand, "memlib.py")):
        return cand
    sib = os.path.normpath(os.path.join(
        PLUGIN, "..", "imbuuid-mem", "bin"))
    if os.path.isfile(os.path.join(sib, "memlib.py")):
        return sib
    return None


MEM_BIN = find_mem_bin()
BIN = os.path.join(PLUGIN, "bin")
PLUGIN_ID = "somacomarchy.conversation"

GIT_ENV = dict(os.environ,
               GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="t@example",
               GIT_COMMITTER_NAME="Test",
               GIT_COMMITTER_EMAIL="t@example")


def git(*args, cwd):
    out = subprocess.run(["git", *args], cwd=cwd, env=GIT_ENV,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def write_manifest(directory, version):
    with open(os.path.join(directory, "manifest.json"), "w") as fh:
        json.dump({"id": PLUGIN_ID, "version": version}, fh)


class UpdateCase(unittest.TestCase):
    """Isolated world: a bare remote carrying the plugin repo,
    a fake tree the verbs run from, a fake plugins dir holding
    the installed copy, and a state dir."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.state_dir = os.path.join(root, "state")
        self.plugins_dir = os.path.join(root, "plugins")
        self.tree = os.path.join(root, "tree")
        self.stub_dir = os.path.join(root, "stubbin")
        self.stub_log = os.path.join(root, "stub.log")
        for path in (self.state_dir, self.plugins_dir, self.stub_dir):
            os.makedirs(path)
        # The verbs run from a copied bin/ (their plugin_dir is
        # the copy's parent), with a manifest we control.
        shutil.copytree(BIN, os.path.join(self.tree, "bin"))
        write_manifest(self.tree, "0.3.0")
        # The remote: a work repo + its bare clone.
        self.work = os.path.join(root, "work")
        os.makedirs(self.work)
        git("init", "-b", "main", cwd=self.work)
        self.bare = os.path.join(root, "remote.git")
        self.set_remote("0.1.0")
        git("clone", "--bare", self.work, self.bare, cwd=root)
        # The raw-manifest claim source (file://).
        self.raw_path = os.path.join(root, "raw-manifest.json")
        self.set_claim("0.1.0")
        for name in ("omarchy-shell", "omarchy"):
            stub = os.path.join(self.stub_dir, name)
            with open(stub, "w") as fh:
                fh.write('#!/bin/sh\necho "%s $@" >> "$STUB_LOG"\n'
                         "exit 0\n" % name)
            os.chmod(stub, 0o755)
        self.env = dict(
            os.environ,
            HOME=root,
            CONVERSATION_STATE_DIR=self.state_dir,
            CONVERSATION_PLUGINS_DIR=self.plugins_dir,
            CONVERSATION_REPO_URL=self.bare,
            CONVERSATION_UPDATE_RAW_URL="file://" + self.raw_path,
            STUB_LOG=self.stub_log,
            PATH=self.stub_dir + os.pathsep + os.environ["PATH"])

    def tearDown(self):
        self.tmp.cleanup()

    # -- fixture controls -------------------------------------

    def set_remote(self, version):
        write_manifest(self.work, version)
        with open(os.path.join(self.work, "REMOTE-MARKER"), "w") as fh:
            fh.write("remote " + version + "\n")
        git("add", "-A", cwd=self.work)
        git("commit", "-m", "v" + version, cwd=self.work)
        if os.path.isdir(self.bare):
            git("push", self.bare, "main", cwd=self.work)

    def set_claim(self, version):
        with open(self.raw_path, "w") as fh:
            json.dump({"id": PLUGIN_ID, "version": version}, fh)

    def install_copy(self, version, marker="installed"):
        target = os.path.join(self.plugins_dir, PLUGIN_ID)
        os.makedirs(target, exist_ok=True)
        write_manifest(target, version)
        with open(os.path.join(target, "MARKER"), "w") as fh:
            fh.write(marker + "\n")
        return target

    # -- verb runners ------------------------------------------

    def run_verb(self, name, env_extra=None):
        env = dict(self.env)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, os.path.join(self.tree, "bin", name)],
            capture_output=True, text=True, env=env)

    def check(self, env_extra=None):
        out = self.run_verb("conversation-update-check", env_extra)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)


class TestUpdateCheckMatrix(UpdateCase):

    def test_current(self):
        self.install_copy("0.3.0")
        self.set_remote("0.3.0")
        self.set_claim("0.3.0")
        result = self.check()
        self.assertEqual(result["state"], "current")
        comp = result["components"][0]
        self.assertEqual(comp["current"]["version"], "0.3.0")
        self.assertEqual(comp["upstream"]["version"], "0.3.0")
        self.assertEqual(comp["upstream"]["source"], "manifest")
        self.assertEqual(comp["upstream"]["graded"], "primary")
        self.assertTrue(comp["checked"])
        self.assertFalse(result["plugin"]["updateAvailable"])

    def test_available(self):
        self.install_copy("0.2.0")
        self.set_remote("0.3.0")
        self.set_claim("0.3.0")
        result = self.check()
        self.assertEqual(result["state"], "available")
        self.assertTrue(result["plugin"]["updateAvailable"])

    def test_ahead_is_a_fact_not_an_offer(self):
        # The live truth at build time: the founder's installed
        # 0.1.0 vs the repo's 0.1.0 is current; a local build at
        # 0.3.0 against the repo's 0.1.0 must read ahead and
        # offer nothing.
        self.install_copy("0.3.0")
        result = self.check()  # remote + claim at 0.1.0
        self.assertEqual(result["state"], "ahead")
        self.assertFalse(result["plugin"]["updateAvailable"])
        self.assertIsNone(result["components"][0]["reason"])

    def test_claim_clone_mismatch_grades_on_the_clone(self):
        # The clone is the authoritative witness; the fetch is
        # advisory and never vetoes the grade. The disagreement
        # is noted with both numbers named.
        self.install_copy("0.2.0")
        self.set_remote("0.4.0")
        self.set_claim("9.9.9")  # the fetch claims what the repo denies
        result = self.check()
        self.assertEqual(result["state"], "available")
        self.assertTrue(result["plugin"]["updateAvailable"])
        self.assertIsNone(result["components"][0]["reason"])
        note = result["components"][0]["note"]
        self.assertIn("9.9.9", note)
        self.assertIn("0.4.0", note)
        self.assertEqual(result["components"][0]["upstream"]["source"],
                         "clone")

    def test_stale_fetch_fresh_clone_is_available(self):
        # The device finding (2026-12-02): the raw fetch lags
        # (here: still serving the installed version, the CDN
        # shape) while the freshly fetched clone reads the true
        # new version. The grade follows the clone: available,
        # with the disagreement noted — never unknown.
        self.install_copy("0.2.0")
        self.set_remote("0.4.0")
        self.set_claim("0.2.0")  # the stale fetch
        result = self.check()
        self.assertEqual(result["state"], "available")
        self.assertTrue(result["plugin"]["updateAvailable"])
        note = result["components"][0]["note"]
        self.assertIn("0.2.0", note)
        self.assertIn("0.4.0", note)

    def test_offline_is_unknown_with_reason(self):
        self.install_copy("0.2.0")
        result = self.check(env_extra={
            "CONVERSATION_UPDATE_RAW_URL":
                "http://127.0.0.1:1/manifest.json",
            "CONVERSATION_REPO_URL":
                os.path.join(self.tmp.name, "no-such-repo")})
        self.assertEqual(result["state"], "unknown")
        self.assertFalse(result["components"][0]["checked"])
        self.assertIn("no upstream answer",
                      result["components"][0]["reason"])

    def test_unorderable_version_is_unknown(self):
        self.install_copy("0.2.0")
        self.set_remote("dev")
        self.set_claim("dev")
        result = self.check()
        self.assertEqual(result["state"], "unknown")
        self.assertIn("could not be compared",
                      result["components"][0]["reason"])

    def test_check_persists_its_result_for_the_state_tab(self):
        self.install_copy("0.2.0")
        self.set_remote("0.3.0")
        self.set_claim("0.3.0")
        result = self.check()
        saved = os.path.join(self.state_dir, "update-check.json")
        self.assertTrue(os.path.isfile(saved))
        with open(saved) as fh:
            persisted = json.load(fh)
        self.assertEqual(persisted["state"], result["state"])
        self.assertEqual(persisted["pluginId"], PLUGIN_ID)


class TestUpdateApply(UpdateCase):

    def verdict_lines(self, out):
        return [line for line in out.stdout.splitlines()
                if line.startswith("verdict:")]

    def test_apply_updates_and_snapshots_outside_plugins(self):
        target = self.install_copy("0.2.0")
        self.set_remote("0.3.0")
        self.set_claim("0.3.0")
        out = self.run_verb("conversation-update")
        self.assertEqual(out.returncode, 0, out.stderr)
        verdicts = self.verdict_lines(out)
        self.assertEqual(len(verdicts), 1)
        self.assertEqual(
            verdicts[0],
            "verdict: updated plugin 0.2.0 -> 0.3.0 — restart "
            "the shell to load it")
        self.assertEqual(out.stdout.strip().splitlines()[-1],
                         verdicts[0])
        # The installed copy is now the repo copy.
        with open(os.path.join(target, "manifest.json")) as fh:
            self.assertEqual(json.load(fh)["version"], "0.3.0")
        self.assertTrue(os.path.isfile(
            os.path.join(target, "REMOTE-MARKER")))
        self.assertFalse(os.path.exists(os.path.join(target, "MARKER")))
        # The snapshot sits in the STATE dir's backups/, holds
        # the pre-update copy, and is nowhere near the plugins
        # dir (a backup there breaks plugin add).
        backups = os.path.join(self.state_dir, "backups")
        stamps = os.listdir(backups)
        self.assertEqual(len(stamps), 1)
        snap = os.path.join(backups, stamps[0])
        with open(os.path.join(snap, "MARKER")) as fh:
            self.assertEqual(fh.read().strip(), "installed")
        self.assertFalse(os.path.exists(
            os.path.join(self.plugins_dir, "backups")))
        # Enable ran in the shell's own order.
        with open(self.stub_log) as fh:
            calls = fh.read()
        self.assertLess(calls.index("rescanPlugins"),
                        calls.index("plugin enable"))
        self.assertIn("plugin enable " + PLUGIN_ID, calls)
        # The verdict is on the State tab's record (ST5).
        with open(os.path.join(self.state_dir,
                               "verdicts.jsonl")) as fh:
            entries = [json.loads(line) for line in fh if line.strip()]
        self.assertEqual(entries[-1]["line"], verdicts[0])

    def test_apply_refuses_ahead_and_touches_nothing(self):
        target = self.install_copy("0.3.0")
        out = self.run_verb("conversation-update")  # remote 0.1.0
        verdicts = self.verdict_lines(out)
        self.assertEqual(len(verdicts), 1)
        self.assertTrue(verdicts[0].startswith(
            "verdict: failed at step check:"))
        self.assertIn("ahead of the published 0.1.0", verdicts[0])
        with open(os.path.join(target, "MARKER")) as fh:
            self.assertEqual(fh.read().strip(), "installed")
        with open(os.path.join(target, "manifest.json")) as fh:
            self.assertEqual(json.load(fh)["version"], "0.3.0")
        self.assertFalse(os.path.exists(
            os.path.join(self.state_dir, "backups")))

    def test_apply_already_current(self):
        target = self.install_copy("0.3.0")
        self.set_remote("0.3.0")
        self.set_claim("0.3.0")
        out = self.run_verb("conversation-update")
        self.assertEqual(self.verdict_lines(out),
                         ["verdict: already current (0.3.0)"])
        self.assertTrue(os.path.isfile(os.path.join(target, "MARKER")))
        self.assertFalse(os.path.exists(
            os.path.join(self.state_dir, "backups")))

    def test_apply_proceeds_on_the_clone_despite_claim_disagreement(self):
        # The fetch's disagreement no longer stops the apply:
        # the check grades on the clone and the apply installs
        # the clone's bytes.
        target = self.install_copy("0.2.0")
        self.set_remote("0.4.0")
        self.set_claim("9.9.9")
        out = self.run_verb("conversation-update")
        self.assertEqual(out.returncode, 0, out.stderr)
        verdicts = self.verdict_lines(out)
        self.assertEqual(len(verdicts), 1)
        self.assertEqual(
            verdicts[0],
            "verdict: updated plugin 0.2.0 -> 0.4.0 — restart "
            "the shell to load it")
        with open(os.path.join(target, "manifest.json")) as fh:
            self.assertEqual(json.load(fh)["version"], "0.4.0")


class TestStatusVerb(UpdateCase):

    def status(self, env_extra=None):
        out = self.run_verb("conversation-status", env_extra)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_identity_footprint_records_verdicts(self):
        # State contents the footprint must name.
        with open(os.path.join(self.state_dir, "ui-state.json"),
                  "w") as fh:
            fh.write("{}")
        with open(os.path.join(self.state_dir, "verdicts.jsonl"),
                  "w") as fh:
            fh.write(json.dumps(
                {"ts": "2026-12-02T10:00:00-08:00",
                 "line": "verdict: already current (0.1.0)"}) + "\n")
            fh.write(json.dumps(
                {"ts": "2026-12-02T11:00:00-08:00",
                 "line": "verdict: updated plugin 0.1.0 -> 0.3.0"})
                + "\n")
            fh.write("a corrupt line\n")
        # The shared thread: 3 records in the tessera state dir.
        tess_dir = os.path.join(self.tmp.name, "tessera")
        os.makedirs(tess_dir)
        with open(os.path.join(tess_dir, "mem.jsonl"), "w") as fh:
            for i in range(3):
                fh.write(json.dumps({"kind": "ask", "n": i}) + "\n")
        result = self.status(env_extra={
            "TESSERA_STATE_DIR": tess_dir,
            "IMBUUID_MEM_STATS": "/nonexistent/mem-stats"})
        self.assertEqual(result["identity"]["id"], PLUGIN_ID)
        self.assertEqual(result["identity"]["version"], "0.3.0")
        names = [c["name"] for c in result["footprint"]["contents"]]
        self.assertIn("ui-state.json", names)
        self.assertIn("verdicts.jsonl", names)
        self.assertGreater(result["footprint"]["bytes"], 0)
        self.assertEqual(result["records"]["thread"]["count"], 3)
        self.assertFalse(result["records"]["mem"]["present"])
        self.assertIn("imbuuid-mem not present",
                      result["records"]["mem"]["note"])
        verdicts = result["verdicts"]
        self.assertEqual(len(verdicts), 2)  # corrupt line skipped
        self.assertTrue(verdicts[0]["line"].startswith(
            "verdict: updated plugin"))  # newest first

    @unittest.skipUnless(
        MEM_BIN,
        "imbuuid-mem checkout not present (standalone clone): "
        "the mem-present test runs in the fleet super-tree layout")
    def test_mem_counts_when_present(self):
        mem_bin = MEM_BIN
        mem_state = os.path.join(self.tmp.name, "mem-state")
        os.makedirs(mem_state)
        loader_env = dict(os.environ,
                          IMBUUID_MEM_STATE_DIR=mem_state)
        loader = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r); import memlib;"
             "conn = memlib.open_db();"
             "memlib.add_record(conn, kind='conversation',"
             " source='conversation', summary='one', body={});"
             "memlib.add_record(conn, kind='note',"
             " source='conversation', summary='two', body={})"
             % mem_bin],
            capture_output=True, text=True, env=loader_env)
        self.assertEqual(loader.returncode, 0, loader.stderr)
        result = self.status(env_extra={
            "IMBUUID_MEM_STATS": os.path.join(mem_bin, "mem-stats"),
            "IMBUUID_MEM_STATE_DIR": mem_state})
        mem = result["records"]["mem"]
        self.assertTrue(mem["present"])
        self.assertEqual(mem["records"], 2)
        self.assertEqual(mem["live"], 2)
        kinds = {k["name"]: k["count"] for k in mem["kinds"]}
        self.assertEqual(kinds["conversation"], 1)
        self.assertEqual(kinds["note"], 1)


class TestDocsVerb(UpdateCase):

    def docs(self, *args):
        # The docs live in the REAL tree (README, BUILD, the
        # excerpts) — run the tree's own verb, not the copy.
        return subprocess.run(
            [sys.executable, os.path.join(BIN, "conversation-docs"),
             *args], capture_output=True, text=True, env=self.env)

    def test_list_names_the_shipped_docs(self):
        out = self.docs("list")
        self.assertEqual(out.returncode, 0, out.stderr)
        docs = json.loads(out.stdout)["docs"]
        self.assertEqual([d["id"] for d in docs],
                         ["readme", "build", "chat-contract"])
        self.assertTrue(all(d["present"] for d in docs))
        self.assertTrue(all(d["bytes"] > 0 for d in docs))

    def test_read_returns_the_shipped_text(self):
        out = self.docs("read", "readme")
        data = json.loads(out.stdout)
        self.assertIn("Conversation", data["text"])
        out = self.docs("read", "chat-contract")
        data = json.loads(out.stdout)
        self.assertIn("Surface registration", data["text"])
        self.assertIn("SOM-DOC-11018", data["text"])

    def test_read_unknown_id_refused(self):
        out = self.docs("read", "nope")
        self.assertEqual(out.returncode, 2)
        self.assertIn("error", json.loads(out.stdout))


class TestPanelDeclaresSeats(unittest.TestCase):
    """The State and Docs seats at the seams the VM can reach:
    the tab wiring, the contract's enable gate, and the verb
    paths in Panel.qml, plus the state store's new tab values.
    QML rendering itself stays UNVERIFIED (BUILD.md)."""

    def panel(self):
        with open(os.path.join(PLUGIN, "Panel.qml"),
                  encoding="utf-8") as fh:
            return fh.read()

    def test_tab_bar_and_seats(self):
        qml = self.panel()
        self.assertIn('root.selectTab("state")', qml)
        self.assertIn('root.selectTab("docs")', qml)
        self.assertIn('root.activeTab === "state"', qml)
        self.assertIn('root.activeTab === "docs"', qml)

    def test_update_gate_and_verbs(self):
        qml = self.panel()
        self.assertIn('updateCheckPath: pluginDir + '
                      '"bin/conversation-update-check"', qml)
        self.assertIn('updatePath: pluginDir + '
                      '"bin/conversation-update"', qml)
        self.assertIn('statusPath: pluginDir + '
                      '"bin/conversation-status"', qml)
        self.assertIn('docsPath: pluginDir + '
                      '"bin/conversation-docs"', qml)
        # enabled ONLY on available (SOM-DOC-11016 §4)
        self.assertIn('root.updateState() === "available"', qml)
        # the gloss-first readout lives in the panel
        self.assertIn("function updateGloss()", qml)
        self.assertIn("ahead of", qml)

    def test_state_store_accepts_the_new_tabs(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state_dir = os.path.join(tmp.name, "state")
        os.makedirs(state_dir)
        env = dict(os.environ, CONVERSATION_STATE_DIR=state_dir)

        def state(*args):
            return subprocess.run(
                ["bash", os.path.join(BIN, "conversation-state"),
                 *args], capture_output=True, text=True, env=env)

        for tab in ("state", "docs", "chat", "capture"):
            self.assertEqual(
                state("set", "activeTab", tab).returncode, 0)
            got = json.loads(state("get").stdout)
            self.assertEqual(got["activeTab"], tab)
        self.assertEqual(
            state("set", "activeTab", "bogus").returncode, 2)


if __name__ == "__main__":
    unittest.main()
