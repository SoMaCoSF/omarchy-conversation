#!/usr/bin/env python3
# Ghost Catalog: SOM-DOC-11042 | somacomarchy.conversation | SoMaCoSF
"""Shared machinery for the conversation panel's chat-contract
conformance (SOM-DOC-11042): surface registration and discovery
(chat contract §1, SOM-DOC-11018), the routed-adapter invocation
(§2), the proposal vocabulary's extraction and validation (§3),
and the decision seam's cache/digest arithmetic (§9,
SOM-DOC-11029).

Imported by bin/conversation-context, bin/conversation-decide,
bin/conversation-proposal and bin/conversation-ask (the
updatelib.py precedent: one lib in bin/, the verbs stay thin).
Stdlib only, like every verb in this tree.

Discovery (§6a step 1): registrations are read from
chat-surface.json files — this tree's own first, then every
sibling plugin dir's. The scan roots, in order:

  1. $CONVERSATION_PLUGINS_DIR, when set (tests, and any host
     whose plugins live somewhere unusual);
  2. the parent dir of this plugin's root — the installed
     layout, where the shell keeps every plugin side by side;
  3. ~/.config/omarchy/plugins, when it is a different dir.

An unparseable or invalid registration is skipped, never
fatal: a surface that does not register does not get spoken
into (§1). The first registration seen for a surface id wins;
this tree's own registration is loaded before any scan, so a
stale installed copy of this same plugin can never shadow the
tree a verb is running from.
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
from datetime import datetime

SURFACE = "conversation"
PLUGIN_ID = "somacomarchy.conversation"

# The conversation adapter's closed emission list (chat
# contract §2: anything not on the list does not cross).
# Order is the context-compose precedence (SOM-DOC-11030
# class (d)): the routed surface's adapter block outranks the
# fleet memory block, which outranks the thread history; the
# machine line is the operator's own readings, last.
EMISSIONS = ["routed-adapter", "mem-context", "history",
             "machine-context"]

RISKS = ("edit", "act", "destructive", "design")
MAX_PROPOSALS = 4
PROPOSAL_FENCE = "```chat-proposal"

_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")


# ----------------------------------------------------------------
# State dirs and the shared thread (the Tessera harness log).

def state_home():
    return os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state")


def conversation_state_dir():
    return os.environ.get("CONVERSATION_STATE_DIR") or os.path.join(
        state_home(), "omarchy", "conversation")


def tessera_state_dir():
    return os.environ.get("TESSERA_STATE_DIR") or os.path.join(
        state_home(), "omarchy", "tessera")


def mem_file():
    return os.path.join(tessera_state_dir(), "mem.jsonl")


def plugin_dir():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def mint_id():
    """A PROVISIONAL IMBUUID-shaped id (version nibble 8,
    variant 8/9/a/b) minted locally from os.urandom — the same
    posture as the harness's records: it keys the local log
    only and claims no substrate authority."""
    raw = bytearray(os.urandom(16))
    raw[6] = (raw[6] & 0x0F) | 0x80
    raw[8] = (raw[8] & 0x3F) | 0x80
    hexed = raw.hex()
    return "%s-%s-%s-%s-%s" % (hexed[0:8], hexed[8:12], hexed[12:16],
                               hexed[16:20], hexed[20:32])


def read_records(path=None):
    """Every parseable record in the shared log, oldest first,
    per-line tolerant (one corrupt line never blanks the log —
    the v0.10.0 lesson)."""
    records = []
    try:
        with open(path or mem_file(), "r", encoding="utf-8",
                  errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return records
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def append_record(record, path=None):
    """Append one envelope record to the shared log.
    Best-effort: a failed append never fails the caller."""
    try:
        os.makedirs(tessera_state_dir(), exist_ok=True)
        with open(path or mem_file(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False


def append_verdict(line):
    """One line in the State tab's verdicts (ST5): the same
    {ts, line} shape bin/conversation-update writes, in the
    same file — decision receipts surface there through the
    existing mechanism, beside the update verdicts."""
    try:
        base = conversation_state_dir()
        os.makedirs(base, exist_ok=True)
        entry = {"ts": datetime.now().astimezone().isoformat(),
                 "line": line}
        with open(os.path.join(base, "verdicts.jsonl"), "a",
                  encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # the receipt record stands; the line is best-effort


# ----------------------------------------------------------------
# Registration (§1): parse, validate, discover.

def validate_registration(reg):
    """The contract's field list, checked. Returns a list of
    problems (empty = valid). Extra fields are tolerated —
    the contract names the fields a registration must carry,
    not a ceiling on what else it may say."""
    problems = []
    if not isinstance(reg, dict):
        return ["registration is not a JSON object"]
    surface = reg.get("surface")
    if not isinstance(surface, str) or not _SLUG.match(surface):
        problems.append("surface must be a slug string")
    if not isinstance(reg.get("displayName"), str) \
            or not reg.get("displayName"):
        problems.append("displayName must be a non-empty string")
    if not isinstance(reg.get("adapter"), str) \
            or not reg.get("adapter"):
        problems.append("adapter must be a non-empty string")
    modes = reg.get("modes")
    if not isinstance(modes, list) or not modes \
            or not all(isinstance(m, str) for m in modes):
        problems.append("modes must be a non-empty list of strings")
    if not isinstance(reg.get("threadKey"), str) \
            or not reg.get("threadKey"):
        problems.append("threadKey must be a non-empty string")
    kinds = reg.get("proposalKinds")
    if not isinstance(kinds, list) \
            or not all(isinstance(k, str) for k in kinds):
        problems.append("proposalKinds must be a list of strings")
    classes = reg.get("decisionClasses")
    if classes is not None:
        if not isinstance(classes, list):
            problems.append("decisionClasses must be a list")
        else:
            for entry in classes:
                problems.extend(_validate_class(entry))
    return problems


def _validate_class(entry):
    """One decisionClasses entry (§9.1): class, options,
    deciders, safeDefault are required; backend may be a
    string or null."""
    problems = []
    if not isinstance(entry, dict):
        return ["decisionClasses entry is not an object"]
    name = entry.get("class")
    if not isinstance(name, str) or not name:
        problems.append("decision class needs a class name")
    options = entry.get("options")
    if not isinstance(options, list) or not options \
            or not all(isinstance(o, str) for o in options):
        problems.append("class %r: options must be a non-empty "
                        "list of strings" % (name,))
    deciders = entry.get("deciders")
    if not isinstance(deciders, list) or not deciders \
            or not all(isinstance(d, str) for d in deciders):
        problems.append("class %r: deciders must be a non-empty "
                        "list of strings" % (name,))
    if "backend" not in entry \
            or not (entry["backend"] is None
                    or isinstance(entry["backend"], str)):
        problems.append("class %r: backend must be a string or "
                        "null" % (name,))
    if not isinstance(entry.get("safeDefault"), str) \
            or not entry.get("safeDefault"):
        problems.append("class %r: safeDefault is required"
                        % (name,))
    return problems


def load_registration(root):
    """The chat-surface.json at a plugin root, parsed and
    annotated with its root — or None when absent, unreadable
    or invalid."""
    path = os.path.join(root, "chat-surface.json")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            reg = json.load(fh)
    except (OSError, ValueError):
        return None
    if validate_registration(reg):
        return None
    reg = dict(reg)
    reg["_root"] = root
    reg["_path"] = path
    return reg


def _scan_roots():
    roots = []
    override = os.environ.get("CONVERSATION_PLUGINS_DIR")
    if override:
        roots.append(override)
    roots.append(os.path.dirname(plugin_dir()))
    config = os.path.join(os.path.expanduser("~"), ".config",
                          "omarchy", "plugins")
    if config not in roots:
        roots.append(config)
    return roots


def load_lane_registration():
    """The browser-host surface's registration (SOM-DOC-11049:
    the Tessera harness's browser vector), which does not
    live in a plugin dir: the engine install stages a copy in
    this panel's state dir (browser-engine/, its adapter
    rewritten to the engine layout), and a source checkout
    carries the original. First hit wins; browserlib holds
    the same candidates for the lane's own work — this is
    the discovery half of that seam, kept here because
    discovery is this module's job and browserlib imports
    this module, not the reverse."""
    staged = os.path.join(conversation_state_dir(),
                          "browser-engine", "chat-surface.json")
    try:
        with open(staged, "r", encoding="utf-8") as fh:
            reg = json.load(fh)
    except (OSError, ValueError):
        reg = None
    if isinstance(reg, dict) and not validate_registration(reg):
        reg = dict(reg)
        reg["_root"] = os.path.dirname(staged)
        reg["_path"] = staged
        if reg.get("surface") == "browser-host":
            return reg
    candidates = []
    override = os.environ.get("BROWSER_HOST_SRC")
    if override:
        candidates.append(override)
    candidates.append(os.path.join(os.path.expanduser("~"),
                                   "workspace", "browser-host"))
    candidates.append(os.path.normpath(os.path.join(
        plugin_dir(), "..", "..", "browser-host")))
    for root in candidates:
        reg = load_registration(root)
        if reg and reg.get("surface") == "browser-host":
            return reg
    return None


def discover_registrations():
    """All valid registrations, keyed by surface id. This
    tree's own registration loads first and cannot be shadowed
    (see the header)."""
    found = {}
    own = load_registration(plugin_dir())
    if own:
        found[own["surface"]] = own
    for base in _scan_roots():
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for name in names:
            root = os.path.join(base, name)
            if not os.path.isdir(root):
                continue
            if os.path.abspath(root) == os.path.abspath(plugin_dir()):
                continue
            reg = load_registration(root)
            if reg and reg["surface"] not in found:
                found[reg["surface"]] = reg
    lane = load_lane_registration()
    if lane and lane["surface"] not in found:
        found[lane["surface"]] = lane
    return found


def decision_class(reg, name):
    """The registration's decisionClasses entry for a class,
    or None."""
    for entry in (reg or {}).get("decisionClasses") or []:
        if isinstance(entry, dict) and entry.get("class") == name:
            return entry
    return None


# ----------------------------------------------------------------
# The routed adapter (§2): run a registered surface's adapter
# verb and take its ONE context block.

def run_adapter(reg, timeout=20):
    """Run the surface's adapter verb (the registration's
    `adapter` string, resolved inside the surface's own root).
    Returns {"block": str|None, "reason": str|None}.

    The wire shape is the forma precedent: the verb prints
    either a JSON object carrying "block", or the block as
    plain text. The adapter decides what crosses; this runner
    adds nothing and trims nothing but the outer whitespace.
    The mode is the surface's own posture (its adapter reads
    its own state); the hub does not pass one."""
    parts = shlex.split(reg.get("adapter") or "")
    if not parts:
        return {"block": None, "reason": "the registration "
                "names no adapter verb"}
    exe = parts[0]
    if not os.path.isabs(exe):
        exe = os.path.join(reg["_root"], exe)
    if not (os.path.isfile(exe) and os.access(exe, os.X_OK)):
        return {"block": None,
                "reason": "adapter %s is not an executable in "
                          "the surface's tree" % parts[0]}
    try:
        out = subprocess.run([exe] + parts[1:], capture_output=True,
                             text=True, timeout=timeout,
                             cwd=reg["_root"])
    except (OSError, subprocess.SubprocessError) as exc:
        return {"block": None, "reason": "adapter failed — %s" % exc}
    text = (out.stdout or "").strip()
    if out.returncode != 0 or not text:
        return {"block": None,
                "reason": "adapter %s answered nothing usable "
                          "(exit %d)" % (parts[0], out.returncode)}
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict):
        block = data.get("block")
        if isinstance(block, str) and block.strip():
            return {"block": block.strip(), "reason": None}
        return {"block": None,
                "reason": "adapter %s returned no block"
                          % parts[0]}
    return {"block": text, "reason": None}


# ----------------------------------------------------------------
# Proposals (§3): extraction from a reply + validation against
# the active surface's registered vocabulary.

def _validate_proposal(raw, kinds, host_root):
    """One fenced block's object, in the fleet shape
    {kind, label, payload, runVerb, risk} — or None. The forma
    discipline: kind from the host's registered vocabulary,
    risk one of the four classes, and a runVerb that names a
    bin of the HOST plugin (a relative bin/ path resolving to
    an executable inside the host root — never another
    plugin's verb, a shell, or an outside path). A design
    proposal names no execution, so it may carry no runVerb;
    every other class must."""
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    if kind not in kinds:
        return None
    risk = raw.get("risk")
    if risk not in RISKS:
        return None
    label = raw.get("label")
    if not isinstance(label, str) or not label.strip():
        label = kind
    payload = raw.get("payload")
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return None
    verb = raw.get("runVerb")
    if verb is None and risk == "design":
        return {"kind": kind, "label": label, "payload": payload,
                "runVerb": None, "risk": risk}
    if not isinstance(verb, str) or not verb.startswith("bin/"):
        return None
    resolved = os.path.normpath(os.path.join(host_root, verb))
    if not resolved.startswith(os.path.normpath(host_root) + os.sep):
        return None
    if not (os.path.isfile(resolved) and os.access(resolved, os.X_OK)):
        return None
    return {"kind": kind, "label": label, "payload": payload,
            "runVerb": verb, "risk": risk}


def extract_proposals(reply, kinds, host_root):
    """Typed proposals from a reply, in order, capped at
    MAX_PROPOSALS. A block that does not parse or does not
    validate is not a proposal — it stays prose (the forma
    discipline)."""
    proposals = []
    if not reply or not kinds:
        return proposals
    lines = reply.splitlines()
    i = 0
    while i < len(lines) and len(proposals) < MAX_PROPOSALS:
        if lines[i].strip() == PROPOSAL_FENCE:
            j = i + 1
            buf = []
            while j < len(lines) and lines[j].strip() != "```":
                buf.append(lines[j])
                j += 1
            if j < len(lines):
                try:
                    raw = json.loads("\n".join(buf))
                except ValueError:
                    raw = None
                prop = _validate_proposal(raw, kinds, host_root)
                if prop:
                    proposals.append(prop)
                i = j
        i += 1
    return proposals


# ----------------------------------------------------------------
# The decision seam (§9.2): digests and the cache key.

def context_digest(text):
    return "sha256:" + hashlib.sha256(
        (text or "").encode("utf-8")).hexdigest()


def cache_key(class_name, options, digest, backend_id):
    """sha256 over the canonical form of {class ‖ option
    (id, description) pairs sorted by id ‖ contextDigest ‖
    backend id} — §9.2's spending discipline: a repeat call
    with the same key returns the receipted decision without
    a new backend call and writes no duplicate record."""
    pairs = sorted(({"id": o["id"],
                     "description": o.get("description") or ""}
                    for o in options), key=lambda p: p["id"])
    canonical = json.dumps(
        {"class": class_name, "options": pairs,
         "contextDigest": digest, "backend": backend_id},
        sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(
        canonical.encode("utf-8")).hexdigest()


def find_decision(cache, records=None):
    """The receipted decision for a cache key, from the
    thread's note records — or None."""
    for record in (records if records is not None
                   else read_records()):
        body = record.get("body") or {}
        decision = body.get("decision")
        if record.get("kind") == "note" and isinstance(decision, dict) \
                and decision.get("cacheKey") == cache:
            return decision
    return None
