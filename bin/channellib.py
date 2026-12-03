#!/usr/bin/env python3
# somacomarchy.conversation channel library: the conversation
# side of the Witness update loop (SOM-DOC-11064).
#
# The channel is one file — channel.md at the root of the
# preflight plugin's repo — carried by the operator's
# preflight Update presses (bin/preflight-channel, the
# transport and the consent gate; no daemons, no polling).
# This side's half of a round, run by bin/conversation-channel:
#
#   1. a WITNESS turn that has landed in the local channel.md
#      and has no TESSERA answer is INJECTED into the
#      conversation box: a record of kind "channel" in the
#      shared thread log (the system-marked turn — visibly
#      from the channel, carrying its id; never a fake user
#      message), then the instruction is ISSUED to the host
#      agent as an ask through bin/conversation-ask, framed
#      as what it is.
#   2. the agent's reply is WRITTEN BACK into channel.md as
#      the TESSERA turn under the same id (append-only; a
#      turn is never edited), in addition to the ask record
#      the ask itself leaves in the thread.
#
# One live instruction at a time: a sync processes the oldest
# unanswered WITNESS turn only. Ordinary turns are untouched —
# nothing here reads or writes any other part of the thread.
#
# The loop carries instructions and reports; it widens no
# gate. An instruction that asks for a box-changing act meets
# the same buttons and taps as any ask in the room.
#
# Channel file resolution: $CONVERSATION_CHANNEL_FILE wins
# outright (set-but-invalid means absent, the fleet's
# discipline); else the sibling plugin tree
# (../somacomarchy.preflight/channel.md beside this plugin's
# root, the installed layout); else absent, stated.
#
# Injection state (which ids were injected / answered) is
# this panel's own state file (channel-state.json in the
# conversation state dir), so a re-run never re-injects a
# turn and never asks twice for the same instruction.

import json
import os
import re
import subprocess
import sys
from datetime import datetime

TURN_RE = re.compile(
    r"^## (WITNESS|TESSERA) (W-\d{3,}) (\S+)\s*$", re.M)

FRAME = ("[channel instruction {id} — from Witness via "
         "channel.md, the Witness update loop. Your reply is "
         "written back to channel.md as the TESSERA {id} "
         "turn.]\n\n{body}")


# ---------------------------------------------------------------- paths

def plugin_dir():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def channel_state_path():
    return os.path.join(conversation_state_dir(),
                        "channel-state.json")


def channel_file():
    override = os.environ.get("CONVERSATION_CHANNEL_FILE")
    if override:
        return override if os.path.isfile(override) else None
    sibling = os.path.normpath(os.path.join(
        plugin_dir(), "..", "somacomarchy.preflight",
        "channel.md"))
    if os.path.isfile(sibling):
        return sibling
    return None


def ask_verb():
    override = os.environ.get("CONVERSATION_ASK")
    if override:
        if os.path.isfile(override) and os.access(override, os.X_OK):
            return override
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.join(here, "conversation-ask")
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    return None


# ---------------------------------------------------------------- parsing

def parse_turns(text):
    """The turns of a channel.md, in file order — the same
    grammar the preflight side parses (turn headings are the
    whole contract; bodies run to the next heading)."""
    turns = []
    matches = list(TURN_RE.finditer(text or ""))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) \
            else len(text)
        turns.append({
            "who": m.group(1),
            "id": m.group(2),
            "ts": m.group(3),
            "body": text[m.end():end].strip(),
        })
    return turns


def read_channel(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return parse_turns(fh.read())
    except OSError:
        return None


def unanswered(turns):
    answered = {t["id"] for t in turns if t["who"] == "TESSERA"}
    return [t for t in turns
            if t["who"] == "WITNESS" and t["id"] not in answered]


# ---------------------------------------------------------------- state

def load_state():
    try:
        with open(channel_state_path(), "r",
                  encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"injected": list(data.get("injected") or []),
            "answered": list(data.get("answered") or [])}


def save_state(state):
    try:
        os.makedirs(conversation_state_dir(), exist_ok=True)
        tmp = channel_state_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=1)
            fh.write("\n")
        os.replace(tmp, channel_state_path())
    except OSError:
        pass  # state is a guard against double work, not the record


# ---------------------------------------------------------------- thread

def mint_id():
    """A PROVISIONAL IMBUUID-shaped id, the same posture as
    bin/conversation-ask's: it keys this local log only."""
    raw = bytearray(os.urandom(16))
    raw[6] = (raw[6] & 0x0F) | 0x80
    raw[8] = (raw[8] & 0x3F) | 0x80
    hexed = raw.hex()
    return "%s-%s-%s-%s-%s" % (hexed[0:8], hexed[8:12],
                               hexed[12:16], hexed[16:20],
                               hexed[20:32])


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def append_channel_record(turn):
    """The injection marker: one record of kind "channel" in
    the shared thread log — the system-marked turn the box
    renders as from the channel, carrying the instruction id.
    Best-effort like the ask's own appends: a failed append
    is reported by the caller, never fatal to the file."""
    record = {
        "id": mint_id(),
        "idStatus": "PROVISIONAL",
        "ts": now_iso(),
        "kind": "channel",
        "summary": ("channel · %s — instruction from Witness "
                    "via channel.md" % turn["id"])[:240],
        "body": {"channelId": turn["id"], "direction": "in",
                 "text": turn["body"]},
    }
    try:
        os.makedirs(tessera_state_dir(), exist_ok=True)
        with open(mem_file(), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as exc:
        return None, str(exc)
    return record["id"], None


# ---------------------------------------------------------------- the ask

def issue_instruction(turn):
    """Issue one instruction to the host agent through
    bin/conversation-ask. Returns (reply, reason): exactly
    one is set. The ask leaves its own record in the thread;
    here only its outcome is harvested — the done event's
    reply, or the error event's reason (no model answering
    is a stated outcome, not a crash)."""
    exe = ask_verb()
    if not exe:
        return None, "bin/conversation-ask not found"
    prompt = FRAME.format(id=turn["id"], body=turn["body"])
    try:
        out = subprocess.run([exe, prompt], capture_output=True,
                             text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, "the ask could not run — %s" % exc
    reply = None
    reason = None
    for line in (out.stdout or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("event") == "done":
            reply = event.get("reply")
        elif event.get("event") == "error":
            reason = event.get("message") or "the ask errored"
    if reply:
        return reply, None
    return None, reason or "the ask produced no reply"


# ---------------------------------------------------------------- write-back

def append_tessera_turn(path, turn_id, reply):
    """Append the TESSERA turn answering `turn_id` to
    channel.md. Append-only: the file's existing bytes are
    never rewritten — the new turn goes after them, under
    its own heading, timestamped at the write."""
    heading = "## TESSERA %s %s" % (turn_id, now_iso())
    block = "\n%s\n\n%s\n" % (heading, reply.strip())
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(block)
    return heading


# ---------------------------------------------------------------- sync

def status():
    path = channel_file()
    out = {"file": path, "present": path is not None}
    if path is None:
        out.update({"state": "absent", "pending": [],
                    "reason": "no channel.md found (the "
                              "preflight plugin's tree carries "
                              "it; $CONVERSATION_CHANNEL_FILE "
                              "overrides)"})
        return out
    turns = read_channel(path) or []
    state = load_state()
    pending = [t["id"] for t in unanswered(turns)]
    out.update({
        "state": "awaiting-agent" if pending
                 else "awaiting-witness",
        "pending": pending,
        "injected": state["injected"],
        "answered": state["answered"],
        "reason": None,
    })
    return out


def sync():
    """One conversation-side round: inject and issue the
    oldest unanswered WITNESS turn, write the reply back.
    Returns the typed report; every outcome — answered,
    injected-but-unanswered (with the reason), nothing to
    do — is a field, never a crash."""
    path = channel_file()
    report = {"file": path, "processed": None, "pending": []}
    if path is None:
        report["error"] = ("no channel.md found — the "
                           "preflight plugin's tree carries it")
        return report
    turns = read_channel(path)
    if turns is None:
        report["error"] = "channel.md at %s could not be read" % path
        return report
    state = load_state()
    # Reconcile: a turn the file already answers is answered,
    # whatever the local state remembers (a wiped state dir
    # must not re-ask an answered instruction).
    answered_ids = {t["id"] for t in turns if t["who"] == "TESSERA"}
    for tid in answered_ids:
        if tid not in state["answered"]:
            state["answered"].append(tid)
        if tid not in state["injected"]:
            state["injected"].append(tid)
    pending = unanswered(turns)
    report["pending"] = [t["id"] for t in pending]
    if not pending:
        save_state(state)
        report["state"] = "awaiting-witness"
        return report
    turn = pending[0]
    processed = {"id": turn["id"], "injected": False,
                 "answered": False, "reason": None}
    if turn["id"] not in state["injected"]:
        record_id, err = append_channel_record(turn)
        if err:
            processed["reason"] = ("the channel record could "
                                   "not be appended — %s" % err)
            report["processed"] = processed
            save_state(state)
            return report
        state["injected"].append(turn["id"])
        save_state(state)  # the marker lands before the ask
        processed["injected"] = True
        processed["recordId"] = record_id
    reply, reason = issue_instruction(turn)
    if reply is None:
        processed["reason"] = reason
        report["processed"] = processed
        report["state"] = "awaiting-agent"
        save_state(state)
        return report
    append_tessera_turn(path, turn["id"], reply)
    state["answered"].append(turn["id"])
    save_state(state)
    processed["answered"] = True
    report["processed"] = processed
    report["pending"] = [t["id"] for t in unanswered(
        read_channel(path) or [])]
    report["state"] = "awaiting-witness" if not report["pending"] \
        else "awaiting-agent"
    return report
