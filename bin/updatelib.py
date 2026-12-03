#!/usr/bin/env python3
# Ghost Catalog: SOM-DOC-11038 | somacomarchy.conversation | SoMaCoSF
"""Shared update logic for somacomarchy.conversation: the check
behind bin/conversation-update-check and the apply behind
bin/conversation-update, per the fleet UPDATE contract
(SOM-DOC-11016) and the Panel Standard's state-from-bytes rule
(SOM-DOC-11033, clause C4).

The state machine, in one paragraph: the installed version is
read from the installed copy's manifest in the shell's
plugins dir when one is present and verifiably this plugin,
else from the tree the verb runs from (on the box the two are
the same directory). Upstream is graded from BYTES, not
claims: the repo is cloned (or pulled) into this plugin's state
dir and its manifest is read — the clone is the authoritative
witness. The raw manifest fetch is advisory only: it can lag
the repo (a CDN serving yesterday's manifest), so it never
vetoes the grade; a disagreement between the fetch and the
clone is noted in the output with both numbers named, and the
grade follows the clone (C4; inverted 2026-12-02 on the device
finding that a stale fetch over a fresh clone graded a real
update `unknown` and greyed the panel's Update button).
Versions compare as versions (numeric dotted
compare); an installed build newer than the repo is `ahead` —
a fact to state, never an update to offer, and the apply verb
refuses to overwrite it. When the clone cannot be made and the
installed copy is a git checkout, pins order by ancestry
(ls-remote fallback); when nothing can be verified, the state
is `unknown` with the reason named. Every source failure
degrades into the JSON, never a crash and never a false
verdict.

The check's only writes are in this plugin's own state dir:
the clone cache and the persisted result (update-check.json),
which the State tab renders. The installed plugin and the repo
are never written by the check.

Environment overrides (tests, and the fleet's standing seams):
  CONVERSATION_REPO_URL        clone/ls-remote source
  CONVERSATION_UPDATE_RAW_URL  raw manifest fetch URL
  CONVERSATION_STATE_DIR       this panel's state dir
  CONVERSATION_PLUGINS_DIR     the shell's plugins dir (apply)
"""

import datetime
import json
import os
import re
import shutil
import subprocess
import urllib.request

PLUGIN_ID = "somacomarchy.conversation"
REPO_URL = "https://github.com/SoMaCoSF/omarchy-conversation"
RAW_URL = ("https://raw.githubusercontent.com/SoMaCoSF/"
           "omarchy-conversation/main/manifest.json")
BRANCH = "main"


# ---------------------------------------------------------------- paths

def plugin_dir():
    """The tree the calling verb runs from: bin/ is one level
    under the plugin root. On the box that IS the installed
    copy; in the source tree it is the tree under test."""
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def state_dir():
    return os.environ.get(
        "CONVERSATION_STATE_DIR",
        os.path.join(os.environ.get(
            "XDG_STATE_HOME", os.path.expanduser("~/.local/state")),
            "omarchy", "conversation"))


def plugins_dir():
    return os.environ.get(
        "CONVERSATION_PLUGINS_DIR",
        os.path.join(os.environ.get(
            "XDG_CONFIG_HOME", os.path.expanduser("~/.config")),
            "omarchy", "plugins"))


def clone_dir():
    return os.path.join(state_dir(), "clones", PLUGIN_ID)


def repo_url():
    return os.environ.get("CONVERSATION_REPO_URL", REPO_URL)


def raw_url():
    return os.environ.get("CONVERSATION_UPDATE_RAW_URL", RAW_URL)


# ---------------------------------------------------------------- helpers

def read_json_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def run_cmd(argv, timeout=120):
    try:
        out = subprocess.run(argv, capture_output=True, text=True,
                             timeout=timeout)
        return out.returncode, (out.stdout or "") + (out.stderr or "")
    except Exception as exc:  # missing binary, timeout, ...
        return 1, str(exc)


def _tail(text, limit=200):
    text = (text or "").strip()
    return text[-limit:] if text else ""


def compare_versions(a, b):
    """Dotted-numeric compare: -1, 0, 1, or None when either
    side is not a dotted-numeric version (unorderable is
    unknown, never a guess — the contract's compare rule)."""
    def parts(v):
        if not isinstance(v, str) or not v:
            return None
        out = []
        for piece in v.strip().lstrip("v").split("."):
            m = re.match(r"^(\d+)", piece)
            if not m:
                return None
            out.append(int(m.group(1)))
        return out
    pa, pb = parts(a), parts(b)
    if pa is None or pb is None:
        return None
    n = max(len(pa), len(pb))
    pa += [0] * (n - len(pa))
    pb += [0] * (n - len(pb))
    if pa < pb:
        return -1
    if pa > pb:
        return 1
    return 0


def versions_agree(claim, actual):
    """True when a claimed version and a manifest's own version
    say the same thing. Orderable versions compare as versions;
    anything else must match as strings."""
    if claim is None or actual is None:
        return claim is actual
    cmp = compare_versions(claim, actual)
    if cmp is not None:
        return cmp == 0
    return str(claim).strip() == str(actual).strip()


def classify(current, latest):
    """current|available|ahead|unknown from two version strings."""
    cmp = compare_versions(current, latest)
    if cmp is None:
        return "unknown"
    if cmp < 0:
        return "available"
    if cmp > 0:
        return "ahead"
    return "current"


# ---------------------------------------------------------------- sources

def fetch_claim(url):
    """The advisory source: the repo's raw manifest, fetched.
    It can lag the repo, so when the clone answers it never
    grades — it is carried for the disagreement note.
    Returns (version, error) — exactly one of them is set."""
    try:
        req = urllib.request.Request(
            url, headers={"User-Agent": "somacomarchy-conversation-update"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return None, _tail(str(exc), 120)
    if not isinstance(data, dict) or not data.get("version"):
        return None, "the fetched manifest carried no version"
    return str(data["version"]), None


def clone_or_pull(url, dest):
    """Clone url into dest, or pull when dest already clones
    it. A dest whose origin names a different repo is
    re-cloned. Returns (ok, action, error)."""
    git_dir = os.path.join(dest, ".git")
    if os.path.isdir(git_dir):
        rc, out = run_cmd(["git", "-C", dest, "remote", "get-url",
                           "origin"])
        if rc == 0 and out.strip() == url:
            rc, out = run_cmd(["git", "-C", dest, "pull", "--ff-only"],
                              timeout=180)
            if rc == 0:
                return True, "pulled", ""
            return False, "pull", _tail(out)
        shutil.rmtree(dest, ignore_errors=True)
    elif os.path.exists(dest):
        shutil.rmtree(dest, ignore_errors=True)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    rc, out = run_cmd(["git", "clone", "--quiet", url, dest],
                      timeout=300)
    if rc == 0:
        return True, "cloned", ""
    return False, "clone", _tail(out)


def git_head(path):
    if not os.path.isdir(os.path.join(path, ".git")):
        return None
    rc, out = run_cmd(["git", "-C", path, "rev-parse", "HEAD"])
    return out.strip() if rc == 0 and out.strip() else None


def manifest_of(path):
    data = read_json_file(os.path.join(path, "manifest.json"))
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------- the check

def compute_check():
    """The contract check (SOM-DOC-11016 §2) for this plugin's
    single component. Returns the typed JSON object as a dict;
    also persists it to the state dir (update-check.json) on a
    best-effort basis — the panel stores the typed result in
    the plugin's own state (contract §4)."""
    installed_path = plugin_dir()
    installed = manifest_of(installed_path)
    target = os.path.join(plugins_dir(), PLUGIN_ID)
    if os.path.isdir(target):
        occupant = manifest_of(target)
        if occupant and occupant.get("id") == PLUGIN_ID:
            installed_path, installed = target, occupant
    installed = installed or {}
    cur_version = installed.get("version")
    cur_pin = git_head(installed_path)

    claim, claim_err = fetch_claim(raw_url())
    clone_ok, _action, clone_err = clone_or_pull(repo_url(),
                                                 clone_dir())
    clone_manifest = manifest_of(clone_dir()) if clone_ok else None
    clone_version = clone_manifest.get("version") \
        if clone_manifest else None
    clone_pin = git_head(clone_dir()) if clone_ok else None

    state = "unknown"
    reason = None
    note = None
    source = None
    graded = None
    checked = False
    up_version = None
    up_pin = None

    if clone_ok and clone_version:
        up_version = clone_version
        up_pin = clone_pin
        checked = True
        # The clone is the authoritative witness; the fetch is
        # advisory and never vetoes the grade. A disagreement
        # is noted with both numbers named; the grade follows
        # the clone. (Device finding, 2026-12-02: a stale
        # fetch over a fresh clone graded a real update
        # `unknown` and greyed the Update button.)
        if claim is not None and not versions_agree(claim,
                                                    clone_version):
            note = ("the manifest fetch claims %s but the cloned "
                    "repo's manifest reads %s — graded on the "
                    "clone's bytes; the fetch is advisory"
                    % (claim, clone_version))
            source, graded = "clone", "primary"
        elif claim is not None:
            source, graded = "manifest", "primary"
        else:
            source, graded = "clone", "fallback"
        state = classify(cur_version, clone_version)
        if state == "unknown":
            reason = ("versions could not be compared "
                      "(installed %r, published %r)"
                      % (cur_version, clone_version))
    elif claim is not None:
        # The clone could not be made, so the claim stands
        # unverified. The contract fallback: pins against the
        # installed checkout's own remote, ordered by ancestry.
        up_pin = None
        if cur_pin:
            rc, out = run_cmd(["git", "-C", installed_path,
                               "ls-remote", "origin", "HEAD"])
            remote_head = out.split()[0] if rc == 0 and out.split() \
                else None
            if remote_head:
                checked = True
                source, graded = "ls-remote", "fallback"
                up_pin = remote_head
                if remote_head == cur_pin:
                    state = "current"
                else:
                    rc2, _ = run_cmd(["git", "-C", installed_path,
                                      "cat-file", "-e", remote_head])
                    if rc2 != 0:
                        state = "unknown"
                        reason = ("pins differ and ancestry cannot "
                                  "be checked without fetching")
                    else:
                        rc3, _ = run_cmd(
                            ["git", "-C", installed_path, "merge-base",
                             "--is-ancestor", cur_pin, remote_head])
                        rc4, _ = run_cmd(
                            ["git", "-C", installed_path, "merge-base",
                             "--is-ancestor", remote_head, cur_pin])
                        if rc3 == 0:
                            state = "available"
                        elif rc4 == 0:
                            state = "ahead"
                        else:
                            state = "unknown"
                            reason = ("pins differ and neither is "
                                      "an ancestor of the other "
                                      "(diverged checkouts)")
        if not checked:
            state = "unknown"
            reason = ("the manifest fetch claims %s but the repo "
                      "could not be cloned to verify it (%s), and "
                      "the installed copy is not a git checkout — "
                      "state is graded from bytes, not claims"
                      % (claim, clone_err or "clone failed"))
    else:
        state = "unknown"
        reason = ("no upstream answer: the manifest fetch failed "
                  "(%s) and the repo clone failed (%s)"
                  % (claim_err or "no answer", clone_err or "failed"))

    out = {
        "contract": 1,
        "pluginId": PLUGIN_ID,
        "plugin": {
            "current": cur_version, "latest": up_version,
            "source": source, "checked": checked,
            "updateAvailable": state == "available",
            "state": state, "reason": reason, "note": note,
        },
        "components": [{
            "name": "plugin",
            "current": {"version": cur_version, "pin": cur_pin},
            "upstream": {"version": up_version, "pin": up_pin,
                         "source": source, "graded": graded},
            "checked": checked,
            "state": state,
            "reason": reason,
            "note": note,
        }],
        "state": state,
        "checkedAt": datetime.datetime.now(
            datetime.timezone.utc).astimezone().isoformat(),
    }
    try:
        os.makedirs(state_dir(), exist_ok=True)
        with open(os.path.join(state_dir(), "update-check.json"),
                  "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2)
            fh.write("\n")
    except Exception:
        pass  # the printed verdict stands; persistence is best-effort
    return out
