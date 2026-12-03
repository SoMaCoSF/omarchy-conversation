#!/usr/bin/env python3
# Ghost Catalog: SOM-DOC-11049 | somacomarchy.conversation | SoMaCoSF
"""The browser lane: the conversation panel's wiring to the
browser-host crate (SOM-DOC-11049) — the Tessera harness's
browser vector.

The doctrine is the vectored harness: this panel is the
harness, the crate is the vector. The crate (a clean-room
capability build of the pattern extracted from Aside's
agentic browser — pattern only, no Aside code or runtime)
owns the browser: a local Chromium over CDP, one persistent
session, a CLOSED set of eight tools behind a stdio
JSON-RPC front-end (`browser-host-tools`), an approval gate
for its sensitive class, and a credential seam that never
lets a value cross. This module owns the seam on the panel
side:

  - resolution: where the crate's binaries are (an explicit
    override, the engine install in this panel's state dir,
    a source checkout's build products, PATH — in that
    order; absence is graded with its reason, never faked);
  - validation: a model-proposed call is checked against
    the closed set and the surface's DECLARED classes
    (chat-surface.json's proposalRisk) before anything is
    dispatched — an undeclared name is refused here, in the
    adapter, mirroring the crate's own refusal on the wire;
  - the broker: one `browser-host-tools` process per
    conversation session, spawned on first use, stopped by
    the lane verb or by its own idle timeout;
  - receipts: every dispatched call and every adapter
    refusal lands in the shared thread log as a record of
    kind "tool" (envelope per the harness grammar), body
    surface "conversation", parented to the browser
    session's UUID. Approval tokens are never recorded;
    credential values never exist on this side at all.

Stdlib only, like every verb in this tree. Imported by
bin/conversation-browser, bin/conversation-ask,
bin/conversation-context and bin/conversation-proposal.
"""

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import surfacelib as lib  # noqa: E402

SURFACE = "browser-host"
LANE_VERB = "bin/conversation-browser"
TOOLS_BIN = "browser-host-tools"
CLI_BIN = "browser-host"

# The crate's declared argument shapes (src/tools.rs
# tool_defs — the mirror is stated as a mirror; the crate is
# the authority and the panel suite cross-checks this table
# against the binary's own `tools` listing whenever a binary
# resolves). "class" is the crate's action class; the risk a
# call carries in the thread is the registration's
# proposalRisk, which the suite also cross-checks.
TOOL_SPEC = {
    "open": {"class": "interact", "required": ["url"],
             "optional": []},
    "read_text": {"class": "read", "required": [], "optional": []},
    "click": {"class": "interact", "required": ["selector"],
              "optional": []},
    "type": {"class": "interact", "required": ["selector", "text"],
             "optional": []},
    "eval": {"class": "interact", "required": ["expression"],
             "optional": []},
    "screenshot": {"class": "read", "required": [], "optional": []},
    "submit": {"class": "sensitive", "required": ["selector"],
               "optional": ["expect_url_contains"]},
    "fill_credentials": {"class": "sensitive",
                         "required": ["username_selector",
                                      "password_selector"],
                         "optional": []},
}

SENSITIVE = [name for name, spec in TOOL_SPEC.items()
             if spec["class"] == "sensitive"]

CALL_TIMEOUT = 120          # CDP work is not instant
BROKER_WAIT = 20            # socket appearance after spawn
_FENCE = "```chat-proposal"
_SESSION_KEY = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


# ----------------------------------------------------------------
# Paths.

def engine_dir():
    """The engine install's home: this panel's state dir,
    browser-engine/ (the forma-install shape)."""
    return os.path.join(lib.conversation_state_dir(), "browser-engine")


def lane_state_dir():
    """The crate's state under this panel's roof: its
    receipts/last-state and its approval-token dir live here,
    so the CLI (context, approve) and the broker's tools
    server always read ONE config. The Chromium profile is
    NOT here — the crate's default is a throwaway profile
    under the system temp dir, and the lane keeps it."""
    return os.path.join(lib.conversation_state_dir(), "browser-host-state")


def broker_dir():
    return os.path.join(lib.conversation_state_dir(), "browser")


def lane_env():
    """The env additions every crate process of this lane
    runs with (broker child, context, approve)."""
    state = lane_state_dir()
    return {"BROWSER_HOST_STATE_DIR": state,
            "BROWSER_HOST_APPROVAL_DIR": os.path.join(state, "approvals")}


def crate_source_candidates():
    """Where a browser-host source checkout may live, in
    order: the explicit seam, the estate's dev tree, a
    checkout beside the plugins dir. Stated, never guessed
    beyond this list."""
    out = []
    override = os.environ.get("BROWSER_HOST_SRC")
    if override:
        out.append(override)
    home = os.path.expanduser("~")
    out.append(os.path.join(home, "workspace", "browser-host"))
    out.append(os.path.normpath(os.path.join(
        lib.plugin_dir(), "..", "..", "browser-host")))
    seen = []
    for path in out:
        if path not in seen:
            seen.append(path)
    return seen


def find_crate_source():
    """The first candidate holding the crate's manifest and
    registration — or None."""
    for path in crate_source_candidates():
        if os.path.isfile(os.path.join(path, "Cargo.toml")) \
                and os.path.isfile(os.path.join(path, "chat-surface.json")):
            return path
    return None


# ----------------------------------------------------------------
# Binary resolution: the lane exists only when a real pair of
# binaries resolves. Absence is a grade with a reason.

def _pair_in(directory):
    """(tools, cli) when both binaries are executable in a
    directory, else None."""
    tools = os.path.join(directory, TOOLS_BIN)
    cli = os.path.join(directory, CLI_BIN)
    if os.path.isfile(tools) and os.access(tools, os.X_OK) \
            and os.path.isfile(cli) and os.access(cli, os.X_OK):
        return tools, cli
    return None


def resolve_binaries():
    """Resolve the crate's binaries. Returns a dict:
    {present, tools, cli, source} or {present: False,
    reason}. Order (the fleet's discipline — an explicit
    override wins outright and set-but-invalid means absent,
    never a fallthrough):
      1. $BROWSER_HOST_TOOLS (its sibling CLI beside it);
      2. the engine install ($CONVERSATION_STATE_DIR/
         browser-engine/bin, with its install.json receipt);
      3. a source checkout's build products (release, then
         debug) — the dev layout;
      4. PATH."""
    override = os.environ.get("BROWSER_HOST_TOOLS")
    if override:
        if os.path.isfile(override) and os.access(override, os.X_OK):
            cli = os.path.join(os.path.dirname(override), CLI_BIN)
            if os.path.isfile(cli) and os.access(cli, os.X_OK):
                return {"present": True, "tools": override, "cli": cli,
                        "source": "env override"}
            return {"present": False,
                    "reason": "$BROWSER_HOST_TOOLS resolves but its "
                              "sibling browser-host CLI is not beside it"}
        return {"present": False,
                "reason": "$BROWSER_HOST_TOOLS is set but not an "
                          "executable file"}
    pair = _pair_in(os.path.join(engine_dir(), "bin"))
    if pair:
        return {"present": True, "tools": pair[0], "cli": pair[1],
                "source": "engine install"}
    src = find_crate_source()
    if src:
        for profile in ("release", "debug"):
            pair = _pair_in(os.path.join(src, "target", profile))
            if pair:
                return {"present": True, "tools": pair[0], "cli": pair[1],
                        "source": "source checkout (%s, %s)"
                                  % (src, profile)}
    tools = shutil.which(TOOLS_BIN)
    cli = shutil.which(CLI_BIN)
    if tools and cli:
        return {"present": True, "tools": tools, "cli": cli,
                "source": "PATH"}
    return {"present": False,
            "reason": "no browser-host binaries resolvable — run "
                      "bin/conversation-browser-install on a machine "
                      "with cargo, or set $BROWSER_HOST_TOOLS"}


# ----------------------------------------------------------------
# The lane's registration: the staged engine copy first (its
# adapter names the engine's own bin/), then the crate
# tree's own registration.

def load_lane_registration():
    """The browser-host surface's registration, annotated
    with its root — or None. The staged copy's adapter is
    rewritten by the install verb to the engine layout; the
    crate tree's copy names the crate CLI by its bare name,
    which the lane runs from the resolved binaries instead
    (see context_block)."""
    staged = os.path.join(engine_dir(), "chat-surface.json")
    for path, root in ((staged, engine_dir()),
                       ):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                reg = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(reg, dict) and not lib.validate_registration(reg):
            reg = dict(reg)
            reg["_root"] = root
            reg["_path"] = path
            return reg
    src = find_crate_source()
    if src:
        reg = lib.load_registration(src)
        if reg and reg.get("surface") == SURFACE:
            return reg
    return None


def declared_tools(reg=None):
    """The closed set as the panel knows it: name ->
    {class (the crate's), risk (the registration's declared
    proposalRisk — the class a call carries in the thread)}.
    The registration is the law for risk; TOOL_SPEC is the
    law for shape."""
    reg = reg or load_lane_registration() or {}
    risks = reg.get("proposalRisk") or {}
    out = {}
    for name, spec in TOOL_SPEC.items():
        risk = risks.get(name)
        if risk not in lib.RISKS:
            risk = "destructive" if spec["class"] == "sensitive" \
                else "act"
        out[name] = {"class": spec["class"], "risk": risk}
    return out


# ----------------------------------------------------------------
# Validation + extraction: the adapter's half of the closed
# set. Nothing dispatches from here that has not passed.

def validate_call(name, args, reg=None):
    """One proposed call against the closed set and the
    declared shapes. Returns (ok, problem)."""
    tools = declared_tools(reg)
    if name not in tools:
        return False, ("undeclared tool: %s — a tool not in the "
                       "declared set does not exist" % (name,))
    if not isinstance(args, dict):
        return False, "tool arguments must be a JSON object"
    if "approval_token" in args:
        return False, ("approval tokens are never model-supplied — "
                       "a sensitive call rides the approval card "
                       "and the person's tap issues the token")
    spec = TOOL_SPEC[name]
    allowed = set(spec["required"]) | set(spec["optional"])
    for key in args:
        if key not in allowed:
            return False, ("argument %r is not in %s's declared "
                           "shape" % (key, name))
    for key in spec["required"]:
        if not isinstance(args.get(key), str) or not args[key]:
            return False, ("%s requires a non-empty string "
                           "argument %r" % (name, key))
    for key in spec["optional"]:
        if key in args and not isinstance(args[key], str):
            return False, ("argument %r of %s must be a string"
                           % (key, name))
    return True, None


def extract_tool_calls(reply, reg=None):
    """Browser tool calls from a reply's fenced blocks, in
    order. Returns (calls, refusals): a call is the thread's
    proposal shape {kind, label, payload, runVerb, risk}
    with the risk taken from the surface's DECLARED classes
    (never the model's say-so — a sensitive tool mislabeled
    'act' in the block still carries its declared class);
    a refusal is {tool, reason} for a block that named the
    lane's fence but failed validation — refused here, in
    the adapter, and receipted by the caller. A block that
    does not parse is prose, not a call (the forma
    discipline)."""
    calls, refusals = [], []
    if not reply:
        return calls, refusals
    tools = declared_tools(reg)
    lines = reply.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].strip() == _FENCE:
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
                if isinstance(raw, dict) and isinstance(
                        raw.get("kind"), str):
                    name = raw["kind"]
                    payload = raw.get("payload")
                    if payload is None:
                        payload = {}
                    ok, problem = validate_call(name, payload, reg)
                    if ok:
                        label = raw.get("label")
                        if not isinstance(label, str) \
                                or not label.strip():
                            label = name
                        calls.append({
                            "kind": name, "label": label,
                            "payload": payload,
                            "runVerb": LANE_VERB,
                            "risk": tools[name]["risk"]})
                    else:
                        refusals.append({"tool": name,
                                         "reason": problem})
                i = j
        i += 1
    return calls, refusals


def teaching(reg=None):
    """The tool-lane instruction the context seam appends
    for a browser-host turn: the closed set, the call form,
    and the two disciplines (act calls run in the loop;
    sensitive calls become approval cards — the model
    proposes, the person taps, the crate's gate is the
    second lock)."""
    tools = declared_tools(reg)
    lines = []
    for name in sorted(tools):
        spec = TOOL_SPEC[name]
        args = ", ".join(spec["required"] +
                         ["%s?" % o for o in spec["optional"]])
        gate = " — APPROVAL-GATED" \
            if tools[name]["risk"] == "destructive" else ""
        lines.append("  %s(%s) [%s]%s"
                     % (name, args, tools[name]["class"], gate))
    return (
        "You are driving the agent browser of this harness "
        "through a closed, typed tool set. To call a tool, "
        "attach a fenced block to your reply, one JSON object "
        "per block, in exactly this form:\n"
        "```chat-proposal\n"
        "{\"kind\": \"<tool name>\", \"label\": \"<what this "
        "does>\", \"payload\": {<the tool's arguments>}}\n"
        "```\n"
        "Declared tools (name(arguments) [class]):\n"
        + "\n".join(lines) + "\n"
        "Calls at risk 'act' run in this turn, in order, and "
        "their results return to you for one follow-up. Calls "
        "marked APPROVAL-GATED never run from your reply: "
        "they become cards, and only the person's tap runs "
        "them, through a one-shot approval token you never "
        "see or supply. A tool not in the declared set does "
        "not exist; do not invent one. Nothing is ever sent "
        "or published beyond the local browser.")


# ----------------------------------------------------------------
# The broker: one tools-server process per session, owned by
# bin/conversation-browser-broker, spoken to over a Unix
# socket in this panel's state dir.

def session_key(raw=None):
    """The broker session's key: the explicit value, else
    $CONVERSATION_SESSION_ID, else 'default'. Sanitized to
    a slug — anything else is refused by name at the verb."""
    key = raw or os.environ.get("CONVERSATION_SESSION_ID") \
        or "default"
    if not _SESSION_KEY.match(key):
        raise ValueError("session key %r is not a slug" % (key,))
    return key


def _broker_paths(key):
    base = broker_dir()
    return (os.path.join(base, key + ".sock"),
            os.path.join(base, key + ".json"))


def broker_state(key):
    """The broker's state file for a session, or None."""
    _, state_path = _broker_paths(key)
    try:
        with open(state_path, "r", encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def _socket_alive(sock_path):
    if not os.path.exists(sock_path):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(sock_path)
        return True
    except OSError:
        return False


def ensure_broker(key):
    """Start the session's broker if it is not answering.
    Returns the broker state dict. Raises RuntimeError with
    the real reason — the lane states its failures, it does
    not hide them."""
    resolved = resolve_binaries()
    if not resolved["present"]:
        raise RuntimeError(resolved["reason"])
    sock_path, _ = _broker_paths(key)
    state = broker_state(key)
    if state and _socket_alive(sock_path):
        return state
    os.makedirs(broker_dir(), exist_ok=True)
    broker = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "conversation-browser-broker")
    log_path = os.path.join(broker_dir(), key + ".log")
    env = dict(os.environ)
    env.update(lane_env())
    env["BROWSER_HOST_TOOLS_BIN"] = resolved["tools"]
    with open(log_path, "ab") as log:
        subprocess.Popen(
            [sys.executable, broker, "--session", key],
            stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            env=env, start_new_session=True)
    deadline = time.time() + BROKER_WAIT
    while time.time() < deadline:
        state = broker_state(key)
        if state and _socket_alive(sock_path):
            return state
        time.sleep(0.1)
    raise RuntimeError(
        "the browser broker for session %r did not come up — "
        "see %s" % (key, log_path))


def broker_request(key, request, timeout=CALL_TIMEOUT):
    """One request line to the session's broker; returns
    its response object. Raises RuntimeError on transport
    failure."""
    sock_path, _ = _broker_paths(key)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            s.connect(sock_path)
            s.sendall((json.dumps(request) + "\n").encode("utf-8"))
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
    except OSError as exc:
        raise RuntimeError("browser broker unreachable — %s" % exc)
    try:
        data = json.loads(buf.decode("utf-8", "replace"))
    except ValueError:
        raise RuntimeError("browser broker answered nothing readable")
    if not isinstance(data, dict):
        raise RuntimeError("browser broker answered a non-object")
    return data


def broker_call(key, tool, args, timeout=CALL_TIMEOUT):
    """Dispatch one validated call through the broker.
    Returns the crate's outcome object."""
    ensure_broker(key)
    return broker_request(key, {"tool": tool, "args": args or {}},
                          timeout=timeout)


def broker_stop(key):
    """Stop the session's broker (and with it the tools
    server and its Chromium). Returns True when a broker
    was stopped."""
    sock_path, _ = _broker_paths(key)
    if not _socket_alive(sock_path):
        return False
    try:
        broker_request(key, {"stop": True}, timeout=10)
    except RuntimeError:
        pass
    return True


# ----------------------------------------------------------------
# Receipts: tool records in the shared thread log.

def _scrub_url(text):
    """A URL's query string never enters a record or a
    display: a form submitted by GET echoes its fields —
    credentials included — into the landing URL, and the
    crate reports that URL as the outcome. Scheme, host
    and path are the evidence; the query is dropped."""
    if text.startswith(("http://", "https://")) and "?" in text:
        return text.split("?", 1)[0] + "?\u2026"
    return text


def _scrub_value(value, depth=0):
    """Recursively make a result value record-safe: token
    values dropped by key name wherever they nest (the
    crate's approval receipt carries the spent token —
    spent or not, a token is never recorded), URL query
    strings scrubbed, depth bounded."""
    if depth > 5:
        return "\u2026"
    if isinstance(value, dict):
        return {k: _scrub_value(v, depth + 1)
                for k, v in value.items()
                if k not in ("token", "approval_token")}
    if isinstance(value, list):
        return [_scrub_value(v, depth + 1) for v in value[:20]]
    if isinstance(value, str):
        return _scrub_url(value)
    return value


def _summarize_outcome(outcome):
    """The outcome as a record may carry it: verdicts and
    small values whole; page text truncated; a screenshot
    reduced to its byte count and digest — the PNG itself
    is saved as a capture artifact by dispatch(), never
    inlined into the log. Everything passes _scrub_value:
    no token value and no URL query string survives into
    a record, a note, or the model's feedback — dispatch
    returns this summarized shape, never the raw outcome."""
    if not isinstance(outcome, dict):
        return {"ok": False, "error": "outcome was not an object"}
    out = {"ok": bool(outcome.get("ok"))}
    if outcome.get("refused"):
        out["refused"] = True
        receipt = outcome.get("receipt") or {}
        out["receipt"] = {k: receipt.get(k)
                          for k in ("action", "approved", "reason")
                          if k in receipt}
    if outcome.get("undeclared"):
        out["undeclared"] = True
    result = outcome.get("result")
    if isinstance(result, dict):
        keep = {}
        for key, value in result.items():
            if key == "base64" or key in ("token",
                                          "approval_token"):
                continue
            if key == "text" and isinstance(value, str):
                keep["text"] = value[:2000]
                # Idempotent: a second pass over an already
                # summarized outcome keeps the true length.
                keep["textChars"] = max(
                    len(value), result.get("textChars") or 0)
            else:
                keep[key] = _scrub_value(value)
        out["result"] = keep
    if outcome.get("error"):
        out["error"] = str(outcome["error"])[:500]
    return out


def _save_screenshot(outcome):
    """A screenshot outcome's PNG, saved under this panel's
    captures dir (the container registration's declared
    artifact). Returns the file name, or None."""
    result = outcome.get("result") or {}
    b64 = result.get("base64")
    if not isinstance(b64, str) or not b64:
        return None
    import base64
    try:
        data = base64.b64decode(b64)
    except ValueError:
        return None
    cap_dir = os.path.join(lib.conversation_state_dir(), "captures")
    try:
        os.makedirs(cap_dir, exist_ok=True)
        name = "browser-%s.png" % time.strftime("%Y%m%d-%H%M%S")
        path = os.path.join(cap_dir, name)
        n = 1
        while os.path.exists(path):
            n += 1
            name = "browser-%s-%d.png" % (time.strftime("%Y%m%d-%H%M%S"), n)
            path = os.path.join(cap_dir, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return name
    except OSError:
        return None


def receipt_tool_call(tool, args, outcome, session_uuid,
                      turn=None, via=None):
    """Append the tool record to the shared thread log and
    return it. The recorded args never carry an approval
    token; the summary carries the crate's verdict."""
    clean_args = {k: v for k, v in (args or {}).items()
                  if k != "approval_token"}
    summary_outcome = _summarize_outcome(outcome)
    if outcome.get("ok") and tool == "screenshot":
        shot = _save_screenshot(outcome)
        if shot:
            summary_outcome["capture"] = shot
            result = summary_outcome.get("result") or {}
            result.pop("base64", None)
            summary_outcome["result"] = result
    verdict = "ok" if summary_outcome.get("ok") else (
        "refused" if summary_outcome.get("refused") else "error")
    record = {
        "id": lib.mint_id(),
        "idStatus": "PROVISIONAL",
        "ts": lib.now_iso(),
        "kind": "tool",
        "summary": ("browser %s — %s" % (tool, verdict))[:240],
        "body": {"surface": lib.SURFACE, "toolSurface": SURFACE,
                 "parent": session_uuid, "turn": turn,
                 "via": via or "lane", "tool": tool,
                 "args": clean_args, "outcome": summary_outcome},
    }
    lib.append_record(record)
    return record


def receipt_adapter_refusal(tool, reason, session_uuid=None,
                            turn=None):
    """An adapter-side refusal, receipted the same way: the
    call never dispatched, and the record says why."""
    record = {
        "id": lib.mint_id(),
        "idStatus": "PROVISIONAL",
        "ts": lib.now_iso(),
        "kind": "tool",
        "summary": ("browser %s — refused in the adapter"
                    % (tool,))[:240],
        "body": {"surface": lib.SURFACE, "toolSurface": SURFACE,
                 "parent": session_uuid, "turn": turn,
                 "via": "adapter", "tool": tool,
                 "outcome": {"ok": False, "adapterRefusal": reason}},
    }
    lib.append_record(record)
    return record


def dispatch(key, tool, args, turn=None, via=None, reg=None):
    """Validate, dispatch through the broker, receipt.
    Returns (outcome, record). A validation failure is an
    adapter refusal: receipted, never dispatched. The
    validation runs on the args WITHOUT any approval token:
    validate_call's token refusal binds model-proposed
    calls (a model never supplies one); the tap path and
    the lane verb legitimately carry a token the person
    issued, and it rides to the crate, whose gate consumes
    it — it is never recorded (receipt_tool_call strips
    it)."""
    check = {k: v for k, v in (args or {}).items()
             if k != "approval_token"}
    ok, problem = validate_call(tool, check, reg)
    state = broker_state(key)
    session_uuid = (state or {}).get("sessionUuid")
    if not ok:
        record = receipt_adapter_refusal(tool, problem,
                                         session_uuid, turn)
        return {"ok": False, "adapterRefusal": problem}, record
    outcome = broker_call(key, tool, args)
    state = broker_state(key)
    session_uuid = (state or {}).get("sessionUuid") or session_uuid
    record = receipt_tool_call(tool, args, outcome, session_uuid,
                               turn=turn, via=via)
    # Callers (the loop's feedback, the proposal note, the
    # lane verb's printout) get the record's summarized
    # outcome — the raw outcome never leaves this function.
    return record["body"]["outcome"], record


# ----------------------------------------------------------------
# The crate CLI through the lane's env: context + approve.

def _run_cli(cli, verb_args, timeout=30):
    env = dict(os.environ)
    env.update(lane_env())
    out = subprocess.run([cli] + verb_args, capture_output=True,
                         text=True, timeout=timeout, env=env)
    return out


def context_block():
    """The crate's own context block (its receipts, its
    last state — the adapter's closed emission), run with
    the lane's env so it reads the lane's state dir.
    Returns {"block": str|None, "reason": str|None} in the
    routed-adapter runner's shape."""
    resolved = resolve_binaries()
    if not resolved["present"]:
        return {"block": None, "reason": resolved["reason"]}
    try:
        out = _run_cli(resolved["cli"], ["context"])
    except (OSError, subprocess.SubprocessError) as exc:
        return {"block": None,
                "reason": "browser-host context failed — %s" % exc}
    text = (out.stdout or "").strip()
    if out.returncode != 0 or not text:
        return {"block": None,
                "reason": "browser-host context answered nothing "
                          "usable (exit %d)" % out.returncode}
    return {"block": text, "reason": None}


def issue_token():
    """The human side of the gate, run by the proposal tap:
    mint a one-shot token through the crate CLI (the token
    file lands in the lane's approval dir, the same dir the
    broker's server reads). Returns the token string.
    Raises RuntimeError with the reason."""
    resolved = resolve_binaries()
    if not resolved["present"]:
        raise RuntimeError(resolved["reason"])
    token = "tap-" + lib.mint_id()
    try:
        out = _run_cli(resolved["cli"], ["approve", "--token", token])
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError("approval issue failed — %s" % exc)
    if out.returncode != 0:
        raise RuntimeError("approval issue failed (exit %d): %s"
                           % (out.returncode,
                              (out.stderr or "").strip()[:200]))
    return token


def lane_status(key=None):
    """The lane's grade, for the probe and the ask's meta
    event: presence with its source, or absence with its
    reason; the broker's standing when a session is named
    or defaulted."""
    resolved = resolve_binaries()
    status = {"present": bool(resolved["present"]),
              "surface": SURFACE}
    if resolved["present"]:
        status["source"] = resolved["source"]
        status["tools"] = resolved["tools"]
    else:
        status["reason"] = resolved["reason"]
    try:
        k = session_key(key)
    except ValueError:
        k = None
    if k:
        state = broker_state(k)
        sock_path, _ = _broker_paths(k)
        status["broker"] = {
            "session": k,
            "running": bool(state and _socket_alive(sock_path)),
            "sessionUuid": (state or {}).get("sessionUuid"),
        }
    return status
