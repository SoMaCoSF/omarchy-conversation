# Conversation — an Omarchy plugin

The talk surface for the local Tessera model on Omarchy: a thread-aware chat panel, so the model sees the conversation instead of one-shot prompts.

## Install

```bash
omarchy plugin add https://github.com/SoMaCoSF/omarchy-conversation --enable
```

- **Plugin:** `somacomarchy.conversation`
- **Version:** 0.3.0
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

## Opening the panel

Four doors, all normal shell routes (v0.1.1, SOM-DOC-11028):

- **Bar widget.** The `chat` widget sits in the bar's right
  section: a gold dot and the loaded model's id while the
  server answers, dimmed `chat` when it is down, `chat …`
  before the first probe. Click summons or hides the panel;
  right-click re-probes.
- **The panel's own IPC target.** The target is the plugin id:
  `omarchy-shell somacomarchy.conversation open` (also
  `close`, `toggle`, `show`, `hide`). The service registers the
  target and delegates to the shell's summon/hide/toggle verbs,
  so this takes the same path as the bar widget's click.
- **The generic shell verbs.**
  `omarchy-shell shell toggle somacomarchy.conversation`
  (also `shell summon somacomarchy.conversation "{}"` and
  `shell hide somacomarchy.conversation`) — the path a
  keybinding takes.
- **A Hyprland bind (option, not applied).** In the upstream
  `o.bind` form, in your own bindings configuration:

  ```lua
  o.bind("SUPER + SHIFT + C", "Conversation", { panel = "somacomarchy.conversation" })
  ```

  The plugin never writes your bindings; this is documented
  here so the route exists if you want it.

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

## Tabs

The panel is a capability seat (v0.2.0, SOM-DOC-11031): tabs
carry capabilities, each declaring its own controls, its own
imbuuid-mem records, and its slice of the panel state. Four
tabs today:

- **Chat** — the talk surface below.
- **Capture** — screen captures through the stack's own
  screenshot route (`omarchy capture screenshot`, Omasnap),
  saved to a captures folder in the pictures dir
  (`~/Pictures/Captures` by default; a panel setting), one
  imbuuid-mem record per capture (kind `capture`). The
  loaded model is text-only: a capture is your artifact and
  its record, never something the model is shown. Attaching
  a capture to an ask waits for a vision-capable serve.
- **State** (v0.3.0) — the panel's own truth, rendered from
  its own verbs: identity and version, the update standing
  (below), the serve health it depends on, the state
  footprint, record counts, and the last update verdicts.
- **Docs** (v0.3.0) — the files this tree ships, read
  in-panel: this README, the BUILD record, and the
  chat-contract sections this panel implements. Plain text,
  honestly: the source's own line breaks carry the
  structure, and diagrams appear as their source text.

The active tab persists; the panel reopens where it was left.

## Settings

| Setting | Control | Default | Range |
| --- | --- | --- | --- |
| Max tokens | spin box | 8192 | 256–32768 |
| History depth | spin box | 8 exchanges | 0–50 |
| Machine context | check box | off | prepends GPU/CPU/RAM/disk readings to the outgoing prompt |
| Expanded | header button | off | the window's big shape |
| Capture kind | Capture tab buttons | fullscreen | smart, region, windows, fullscreen, scroll |
| Captures folder | Capture tab field | Pictures/Captures | any folder; empty = the default |

Persisted at `~/.local/state/omarchy/conversation/ui-state.json`
by `bin/conversation-state`; a state file that does not parse is
preserved aside (`.corrupt-<ts>`), never silently wiped.

## Updates

The State tab hosts the panel's Update button — the fleet
update contract's Check / Update / one-verdict shape
(SOM-DOC-11016). **Check** grades this build against the
published repo (`SoMaCoSF/omarchy-conversation`): the
upstream version is read from the repo's own manifest bytes —
the raw-manifest fetch is the claim, a clone kept in this
panel's state dir is the grading — and the standing is one of
four typed states: **current**, **available**, **ahead**, or
**unknown** with the reason. **Update** is enabled only on
`available`: it snapshots the installed copy into this
panel's state-dir `backups/` (never inside the plugins dir —
a stray manifest there breaks plugin add), installs the repo
copy, re-enables the plugin, and prints exactly one
`verdict:` line. A build ahead of the published one is a
fact, never an offer — the panel never downgrades you.

## Pieces

- `Panel.qml` — the surface: thread, composer, settings.
- `BarWidget.qml` — the bar door: chat mark + server state
  from the probe, click summons the panel (v0.1.1).
- `Probe.qml` / `bin/conversation-probe` — one JSON status
  object: server up/port/models, settings, thread.
- `Service.qml` — keepLoaded probe owner; owns no lifecycle.
  Also registers the panel's IPC target
  (`somacomarchy.conversation`) — see "Opening the panel".
- `bin/conversation-ask` — the thread-aware ask (Python, stdlib
  only). Emits JSON-lines events: `meta`, `delta`, `done`,
  `error` — every failure is an event with its real reason.
- `bin/conversation-state` — the panel's settings store.
- `bin/conversation-mem` — shared-log reader (`tail`, `thread`,
  `path`), per-line tolerant.
- `bin/conversation-capture` — the Capture tab's engine
  (Python, stdlib only): `status`, `list`, `capture [kind]`,
  one JSON object per verb. Omasnap first, grim fallback,
  named degradation when neither exists.
- `bin/conversation-update-check` /
  `bin/conversation-update` — the Updates verbs (Python,
  stdlib only; shared logic in `bin/updatelib.py`): the typed
  update state, and the snapshot → install → enable apply
  with exactly one `verdict:` line.
- `bin/conversation-status` — the State tab's surface
  (Python, stdlib only): identity, the last update check,
  footprint, record counts, last verdicts — one JSON object.
- `bin/conversation-docs` — the Docs seat's surface
  (Python, stdlib only): `list` / `read <id>` over the three
  shipped docs; `docs/chat-contract-excerpts.md` carries the
  contract sections verbatim.

## Tests

VM-side logic tests (fake tesserax server included):
`python3 -m unittest discover -s tests -v` — 63 tests,
including the v0.1.1 door tests (manifest bar-widget entry,
widget state mapping from probe fixtures, the IPC target's
delegation), the v0.2.0 capture tests (fake capture tools
on PATH: file + record written, mem-absent degradation, the
grim fallback and its kind limit, newest-first list), and
the v0.3.0 update tests (the check's state matrix against a
local bare remote — current, available, ahead, a
claim-vs-clone mismatch grading unknown, offline grading
unknown — the apply path with stubbed host verbs: snapshot
location asserted outside the plugins dir, the single
verdict line, enable order; the State and Docs surfaces'
data presence). QML device rendering is UNVERIFIED (no QML
runtime on the build VM); see BUILD.md.
