# Conversation — an Omarchy plugin

The talk surface for the local Tessera model on Omarchy: a thread-aware chat panel, so the model sees the conversation instead of one-shot prompts.

## Install

```bash
omarchy plugin add https://github.com/SoMaCoSF/omarchy-conversation --enable
```

- **Plugin:** `somacomarchy.conversation`
- **Version:** 0.1.0
- **Status:** built

QML rendering is unverified until a device install; the panel logic is covered by the test suite in `tests/`, run green from this repo. The Tessera panel (somacomarchy.tessera) installs and runs the model; this panel is where you talk to it.

---

<!-- SOM-DOC-11005-v1.0.0 -->
<!-- Ghost Catalog: SOM-DOC-11005 | Conversation panel somacomarchy.conversation | SoMaCoSF -->

# Conversation — somacomarchy.conversation

The talk surface for the local Tessera model, split out of the
Tessera installer/control panel (founder directive, 2026-12-02).
The Tessera panel installs, starts, stops and diagnoses; this
panel is where you actually talk to the model.

## Why it exists

The control panel's Conversation section was a viewer over
one-shot completions: each ask sent exactly one message, so the
model never saw the thread — "keep going" was a brand-new
question — and replies truncated against a fixed 2048-token
budget that the model's reasoning spends from. This panel fixes
the conversation UX altogether:

- **Thread-aware asks.** Each ask sends the recent exchanges from
  the shared memory log as prior messages before your new one, so
  the model sees the conversation and continuation works. The
  number of exchanges sent is the History depth setting.
- **Streamed replies.** The ask streams and the reply grows in
  the thread as it generates. (Streaming is documented for the
  endpoint in the Tessera feature map; if a server refuses a
  streamed request, one whole-reply retry follows.)
- **Settings are panel controls.** Max tokens, history depth,
  machine context, expanded window — changed in the panel,
  persisted by the panel (`bin/conversation-state`), applied to
  the next ask. No file editing, ever (founder law, 2026-12-02).
- **Honest down state.** This panel starts nothing: the server
  lifecycle belongs to the Tessera panel. When the server is
  down, the panel says so and names the route to start it.

## The contract

Same serving contract as the Tessera panel, unchanged:

- Server discovery: the serve guard's port file at
  `~/.local/state/omarchy/tessera/port` (a hand-started server is
  found on the default port 8080).
- Model: read from `GET /v1/models`, never invented.
- Ask: `POST /v1/chat/completions` on loopback, OpenAI shape.
- Memory: the shared append-only log at
  `~/.local/state/omarchy/tessera/mem.jsonl` — one thread across
  both panels. Reads are per-line tolerant (one corrupt line
  never blanks the thread); this panel's asks append in the same
  record envelope, with the full prompt and reply (the control
  panel truncates its records; history built from older records
  inherits their truncation, history from this panel's records
  does not).

## Settings

| Setting | Control | Default | Range |
| --- | --- | --- | --- |
| Max tokens | spin box | 8192 | 256–32768 |
| History depth | spin box | 8 exchanges | 0–50 |
| Machine context | check box | off | prepends GPU/CPU/RAM/disk readings to the outgoing prompt |
| Expanded | header button | off | the window's big shape |

Persisted at `~/.local/state/omarchy/conversation/ui-state.json`
by `bin/conversation-state`; a state file that does not parse is
preserved aside (`.corrupt-<ts>`), never silently wiped.

## Pieces

- `Panel.qml` — the surface: thread, composer, settings.
- `Probe.qml` / `bin/conversation-probe` — one JSON status
  object: server up/port/models, settings, thread.
- `Service.qml` — keepLoaded probe owner; owns no lifecycle.
- `bin/conversation-ask` — the thread-aware ask (Python, stdlib
  only). Emits JSON-lines events: `meta`, `delta`, `done`,
  `error` — every failure is an event with its real reason.
- `bin/conversation-state` — the panel's settings store.
- `bin/conversation-mem` — shared-log reader (`tail`, `thread`,
  `path`), per-line tolerant.

## Tests

VM-side logic tests (fake tesserax server included):
`python3 -m unittest discover -s tests -v` — 19 tests. QML
device rendering is UNVERIFIED (no QML runtime on the build VM);
see BUILD.md.
