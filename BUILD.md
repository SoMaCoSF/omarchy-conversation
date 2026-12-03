<!-- SOM-DOC-11005-v1.0.0 -->
<!-- Ghost Catalog: SOM-DOC-11005 | Conversation panel somacomarchy.conversation, build record | SoMaCoSF -->

# Conversation panel — build record

Founder directive, 2026-12-02 12:30 PT: "fix the conversation UX
altogether and make it its own panel", with the panel-editing law
from the same directive: any edit must be doable via a panel — no
editing files. Stamp SOM-DOC-11005 pre-assigned by Prime and
recorded in ~/workspace/STAMP-LEDGER.md before dispatch.

## What was built

A new plugin, `somacomarchy.conversation`, at
`~/workspace/omarchy-plugin/conversation-panel/`, following the
estate plugin conventions studied in tessera-panel and
anime-panel (manifest shape, panel shell contract with
open/close and an owned FloatingWindow, probe-as-JSON pattern,
ui-state persistence pattern, Python logic tests). All code is
new; nothing was copied from the Tessera plugin's tree.

The split: `somacomarchy.tessera` stays the installer/control
panel (install, serve lifecycle, diagnostics). This panel is the
talk surface. It owns no server lifecycle.

## The ask path

```mermaid
flowchart LR
  OP["Operator"] --> PANEL["Panel.qml<br/>thread + composer + settings"]
  PANEL -->|"Process + SplitParser<br/>JSON-lines events"| ASK["bin/conversation-ask<br/>(Python, stdlib)"]
  ASK -->|"reads"| STATE["bin/conversation-state<br/>ui-state.json (panel-written)"]
  ASK -->|"port file"| PORT["~/.local/state/omarchy/tessera/port"]
  ASK -->|"per-line tolerant read<br/>last N exchanges"| MEM["shared mem.jsonl<br/>(Tessera state dir)"]
  ASK -->|"GET /v1/models"| SRV["tesserax server<br/>127.0.0.1:port"]
  ASK -->|"POST /v1/chat/completions<br/>messages = history + prompt<br/>stream: true, max_tokens = setting"| SRV
  SRV -->|"SSE deltas"| ASK
  ASK -->|"delta events (live reply)"| PANEL
  ASK -->|"append ask record<br/>same envelope, full text"| MEM
  PROBE["bin/conversation-probe"] -->|"one JSON status"| PANEL
  PROBE --> MEM
  PROBE --> PORT
```

## Requirements, as built

- **Same serving contract.** Port file discovery, model from
  `GET /v1/models` (never invented), `POST /v1/chat/completions`
  on loopback. When no model answers, the ask emits one error
  event naming the state and the route ("Start it from the
  Tessera panel"), and the panel shows a Server-not-running box
  with the same route. Nothing fails silently.
- **Thread-aware.** Each ask sends the last `historyDepth`
  exchanges from the shared log as user/assistant message pairs
  before the new prompt. Proven end-to-end in tests: a second
  ask's request body carries the first exchange, so "keep going"
  reaches the model as a continuation.
- **Panel-editing law.** Settings are panel controls only:
  Max tokens (spin box, default 8192, 256–32768), History depth
  (spin box, default 8 exchanges, 0–50), Machine context (check
  box, default off), Expanded (header button). The panel writes
  them through `bin/conversation-state` into its own state file;
  the ask reads that file. No setting requires a hand edit.
- **Memory.** Shared log read per-line tolerant (a corrupt line
  is skipped, never blanks the thread — the v0.10.0 lesson);
  replies persist across panel refresh because the thread is
  re-read from the log. This panel's records store the full
  prompt and reply in the harness envelope
  ({id, idStatus: "PROVISIONAL", ts, kind, summary, body} plus
  `body.surface: "conversation"`).
- **Streaming.** Verdict: SUPPORTED, implemented. Ground:
  the Tessera feature map (tessera-panel/docs/FEATURE-MAP.md
  section 2) documents `POST /v1/chat/completions` as "OpenAI
  chat shape, streaming or whole", graded EXERCISED for the
  route, and section 3 documents usage in streaming via
  `stream_options.include_usage` (used). The ask streams SSE,
  emits one `delta` event per content chunk, and the panel's
  reply grows live via SplitParser. If a server refuses the
  streamed request (non-200), one non-streaming retry follows
  and its reply is emitted whole — tested. Reply selection
  follows the documented shape: content, falling back to
  reasoning_content when content is empty (tested).

## Tests

`python3 -m unittest discover -s tests` — **19 tests, all
passing** on this VM (Python 3.12, jq present). Coverage:

- History: per-line tolerant parse (corrupt lines, non-ask
  kinds, null replies skipped); bound and ordering; depth 0;
  machine line prefixes only the new prompt.
- Settings: defaults; stored values; clamps; corrupt file
  yields defaults (ask side) and is preserved aside with
  defaults intact (state-script side); set/get round trip;
  unknown key refused.
- SSE: content deltas assembled; usage-only final chunk
  captured; [DONE] stops the parse; unparseable payloads
  skipped.
- End-to-end against a fake tesserax (stdlib http.server):
  thread-aware second ask; memory record envelope and full
  text; reasoning-only fallback; stream-refused whole retry.
- Server down: no port file and dead port both yield one
  error event, exit 0.
- Probe and mem scripts as subprocesses: down state, settings
  and tolerant thread in one JSON status.

## Honest remainders

- **QML device rendering: UNVERIFIED.** No QML runtime or
  linter exists on this VM; the QML follows the estate's panel
  patterns but has never been loaded by the real shell. The
  SplitParser streaming hookup in particular is pattern-based,
  not exercised. First device run is the acceptance test.
- History built from the Tessera panel's older records inherits
  that panel's truncation (prompt 240 chars, reply 400 chars in
  its mem records). This panel's own records are untruncated.
- The ask's 600 s ceiling and the server's own limits are
  unchanged; a very slow CPU generation still waits, now with
  the reply visibly growing and an elapsed counter in the slot.
- No bar widget in v0.1.0: the Tessera bar widget already
  carries server state; a second one was not asked for.
  (Closed in v0.1.1, below: the founder went to invoke the
  panel and found neither door.)
- Not pushed, not published, no device touched. The dist zip is
  a local package for Sam's install call.

## v0.1.1 — the two normal doors (SOM-DOC-11028)

Founder, 2026-12-02 17:26 PT, on his box after installing the
fleet: "how to invoke the conversations panel". He was right to
ask. v0.1.0 shipped with kinds service+panel and keepLoaded,
but **no barWidget entry and no IPC target** — the fleet's
other panels open by bar-widget click (RYD's manifest: "Click
summons the panel"), and Omarchy panels also answer a shell
IPC route. This panel had neither door; the only way in was a
shell summon nobody had documented. Stamp SOM-DOC-11028
pre-assigned by Prime, recorded in the ledger before dispatch.

### Door one: the bar widget

`BarWidget.qml` + the manifest `barWidget` entry, modeled on
the fleet's own widgets (tessera, removeyourdata): aliases
`chat`/`conversation`, category AI, right section, not
multi-instance. The widget runs this plugin's own Probe and
shows one glanceable line:

- serving -> gold dot + the loaded model's id (gold only while
  live, the estate rule; the panel's hex mark uses the same
  signal)
- down -> `chat` dimmed (the panel names the start route; the
  widget stays calm)
- unknown -> `chat …` (not probed yet)

Left click summons/hides via `omarchy-shell shell toggle
somacomarchy.conversation "{}"`; right click re-probes. The
one setting (refresh interval, default 15 s) rides the
manifest schema, like the siblings'.

### Door two: the panel's own IPC target

`Service.qml` now registers an `IpcHandler` with target
**`somacomarchy.conversation`** — the plugin id, the
first-party convention (`omarchy-shell omarchy.network open`
"takes the same path as a click on its icon", per upstream's
visual-verification doc). The seat plugin's service
(target `imbue-seat`) is the estate precedent for a third-party
service registering a target. The handler lives in the service
because keepLoaded keeps it mounted between summons; the
service owns no window, so `open`/`close`/`toggle` (plus
`show`/`hide` aliases, parity with the first-party panel base)
delegate to the shell's own summon/hide/toggle verbs for this
plugin — the exact path the bar widget's click takes.

### The invocation lines, as documented

README gained an "Opening the panel" section and the panel
header carries the short form:

- Bar widget: click `chat` in the bar (right section).
- `omarchy-shell somacomarchy.conversation open`
- `omarchy-shell shell toggle somacomarchy.conversation`
  (the generic fallback; also `shell summon … "{}"` /
  `shell hide …`)
- A Hyprland bind in the upstream form, documented as an
  option the plugin does not apply:

  ```lua
  o.bind("SUPER + SHIFT + C", "Conversation", { panel = "somacomarchy.conversation" })
  ```

### Tests

Suite on final bytes: **36/36 OK** (was 25). New coverage:
manifest door facts (version 0.1.1, kinds incl. bar-widget,
entry point, aliases/defaults/schema); widget state mapping
at the VM's seams — probe fixtures up (fake server answering
/health + /v1/models) and down (dead port), plus the mapping
branches asserted in BarWidget.qml; the IPC target's
registration and verb delegation asserted in Service.qml. The
settings round-trip is unchanged and still covered.

One seam the new fixture exposed, recorded not fixed: the
probe reads the tessera port file with `read -r port`, which
fails on a file without a trailing newline and falls back to
8080. The real serve guard writes the port with `echo`
(newline included), so the shipped path is faithful; the
fixture now writes the newline the real writer writes.

### Honest remainders

- **QML rendering UNVERIFIED**, as with every fleet panel: no
  QML runtime on this VM. BarWidget.qml / Service.qml /
  Panel.qml are delimiter-balanced (11/11, 12/12, 81/81
  braces) and pattern-built on device-proven siblings. The
  device summon — bar click or the IPC command on the
  founder's box — is the acceptance test.
- The IPC delegation is source-verified against the seat
  precedent and upstream docs, not device-exercised; if the
  shell refuses a third-party service target, the generic
  `shell toggle` route (the widget's own path) still stands.
- Local only: manifest is 0.1.1 in this tree and the dist zip
  is rebuilt, but the omarchy-conversation repo still serves
  0.1.0 — the bump lands there on the founder's tap.

## v0.2.0 — tabs as capability seats; first capability: capture (SOM-DOC-11031)

Founder, 2026-12-02 17:33 PT, with the panel proven on his
box: "if we extend the conversation panel with its own tabs —
it should have panel attributes and capabilities from imbue —
such as the screen capture. we need a screen capture folder."
Stamp SOM-DOC-11031 pre-assigned by Prime, recorded in the
ledger in the same act.

### The honest constraint, on the face

**The currently served model (qwen3-0.6b) is text-only. A
capture today is the human's artifact and a thread-side
record; nothing in this build sends a capture to the model,
and no surface in the panel implies the model can see one.**
Attaching a capture to an ask is a named follow-on, gated on
a vision-capable serve — the serve-pick decision class in
SOM-DOC-11030 (class b). The Capture tab prints this on its
face, in the first text the operator reads there.

### Design: the tab model

A tab is a capability seat inside the panel, in the Imbue
grammar the founder named: panels are capability carriers,
and a capability arrives with its attributes attached
(contextual imbuements, SOM-DOC lineage in MEMORY.md). A
future tab earns its seat by declaring three things:

```mermaid
flowchart LR
  TAB["a tab (capability seat)"] --> C["controls: every setting<br/>a panel control, persisted<br/>by the panel's state verb"]
  TAB --> R["records: the imbuuid-mem kinds<br/>it writes, registered through<br/>the mem kind mechanism"]
  TAB --> S["state: its slice of the panel<br/>state file — the panel reopens<br/>as it was left"]
  PANEL["the panel shell"] --> TAB
  PANEL --> CHAT["tab: Chat (v0.1.0)"]
  PANEL --> CAP["tab: Capture (this build)"]
```

- **Controls.** Every setting the tab owns is a panel control
  in the tab, written through `bin/conversation-state`. No
  tab may require a file edit (the panel-editing law).
- **Records.** What the tab does that is worth remembering
  lands as imbuuid-mem records of kinds the tab registers
  through the mem kind mechanism — no schema change, no
  private log. Records carry `body.surface: "conversation"`,
  so the provenance pull can extract exactly this panel's
  acts.
- **State.** The tab's slice of the panel's own state file:
  which tab is active (`activeTab`), plus the tab's keys.
  The shell persists the active tab, so the panel reopens on
  the tab it was left on.

The shell itself stays thin: header, tab bar, and one column
per tab. The Chat tab is the v0.1.1 panel unchanged — same
GroupBoxes, same ask path, same settings; the tab shell wraps
it, it does not modify it.

### Design: the capture capability

**Mechanism — the stack's own, researched from the Omarchy
source tree** (`~/workspace/somacomarchy-update-work/repo`),
not invented and not grim-first:

- Primary: `omarchy capture screenshot <kind> save` — the
  Omasnap route Omarchy ships. Its wrapper
  (`bin/omarchy-capture-screenshot`) execs
  `omasnap --notify [--save] <kind>` and documents the output
  override the wrapper honors: `OMASNAP_SCREENSHOT_DIR`
  (legacy `OMARCHY_SCREENSHOT_DIR` is mapped onto it). The
  capture verb points that override at the captures folder,
  snapshots the folder before and after, and takes the file
  that landed.
- Fallback: `grim` (fullscreen; region too when `slurp` is
  present), for a box where the Omarchy router is absent.
- Neither present: the verb refuses with a named reason and
  the tab prints it. A missing tool is a line in the tab,
  never a silent no-op and never a dead tab.

**Kinds, graded by what the stack actually offers.** Omasnap's
modes are `smart | region | windows | fullscreen | scroll`.
`fullscreen` is the only non-interactive kind; `region`,
`windows`, `smart` and `scroll` open Omasnap's own pickers
and take human time (the verb allows 180 s). The grim
fallback honestly covers only `fullscreen` (+ `region` with
slurp); a kind the active route cannot take is refused with
the route's offered kinds named, and the tab greys those
kinds out from the status verb's tool report.

**The captures folder — the XDG pictures dir, and why.**
Default: `<XDG pictures dir>/Captures` (`xdg-user-dir
PICTURES`, else `$XDG_PICTURES_DIR`, else `~/Pictures`).
The rejected alternative was this plugin's state dir.
Captures are the human's artifacts — opened, shared, kept —
not plugin plumbing; the state dir holds ui-state and logs,
is invisible to the user's picture flows, and dies with a
plugin uninstall. The stack's own default agrees
(`~/Pictures/Screenshots` is Omasnap's home). The folder is
overridable by the panel's `captureDir` control (empty =
the computed default) and by `$CONVERSATION_CAPTURE_DIR`
(tests).

**Naming.** A landed capture is renamed to
`capture-<YYYYMMDD>-<HHMMSS>-<kind>.png`, with a numeric
suffix on collision: timestamped and collision-free by
construction, whatever the backend called its file.

**The record.** One imbuuid-mem record per capture, written
through the mem plugin's own verbs (discovery order identical
to the ask's mem-context lookup: env path, sibling plugin
tree, PATH). Kind `capture` is registered through
`mem-kind add` on first use. Body:
`{surface: "conversation", file, captureKind, width, height,
bytes}` — dimensions read from the PNG's IHDR, never guessed.
The thread can then reference a capture by its record id.
When the mem plugin is absent or fails, the capture still
lands as a file and the result carries the reason
(`recordNote`) — a capture never fails for want of a record,
and the tab's list marks such captures "file only".

**The list.** The tab lists the folder's captures newest
first (from the folder, joined with the mem records by file
name for the record id). The folder is the floor truth; the
records enrich it.

**Named follow-on, NOT built:** attach-a-capture to an ask.
It waits for a vision-capable serve (11030 class b); building
the affordance now would invite the operator to believe the
model saw something it cannot see.

### The slice, as built

- `Panel.qml`: tab shell (Chat | Capture bar under the
  header; active tab persisted), the Chat column unchanged,
  and the Capture tab — vision-honesty line, named
  degradation line from the status verb, kind selector
  (selection persists as `captureKind`), Capture button,
  result notice, folder line, captures list, and the
  Capture settings group (folder control).
- `bin/conversation-capture` (new, Python stdlib): verbs
  `status` (folder, tool report with offered kinds or the
  degradation reason, settings, captures), `list`, and
  `capture [kind]` — one JSON object per verb, the probe
  pattern.
- `bin/conversation-state`: three keys under the same
  discipline — `activeTab` (chat|capture), `captureKind`
  (Omasnap's five modes), `captureDir` (string, "" =
  default).
- `Probe.qml`: convenience views for the three new settings,
  mirroring the existing ones.
- Manifest 0.2.0; dist zip rebuilt.

### Tests

Suite on final bytes: **44/44 OK** (was 36; +8). New
coverage, all against fake tools on PATH and a fake HOME:

- Omasnap route: capture writes the renamed file with the
  fixture's real dimensions (7×5 PNG) and exactly one mem
  record whose body carries surface/file/kind/dimensions;
  the `capture` kind is registered through mem-kind.
- Mem absent (verbs pointed at /nonexistent): the capture
  still lands, `recordId` is null, `recordNote` names the
  absence.
- Degradation: empty PATH — status reports the named reason;
  capture exits 1 with the same reason; no file appears.
- Grim fallback: fullscreen lands via grim; `windows` is
  refused naming the route's limit.
- List: two captures list newest-first with record ids
  linked; same-second captures get distinct names.
- State: `activeTab`/`captureKind`/`captureDir` round-trip;
  bogus values refused with exit 2.
- Panel: the tab shell's wiring and the vision-honesty line
  asserted in Panel.qml; the whole pre-existing suite
  (chat behavior, doors, mem context) unchanged and green —
  the Chat tab's behavior is proven unchanged by its own
  tests, not by inspection.

### Honest remainders

- **Vision constraint (restated): the model cannot see
  captures.** This build makes files and records only.
- **QML rendering UNVERIFIED**, as with every fleet panel:
  no QML runtime on this VM. Panel.qml / Probe.qml are
  delimiter-balanced (138/138 and 11/11 braces) and built on
  the panel's own proven patterns; the device render — tab
  switch, a real Omasnap capture from the tab — is the
  acceptance test.
- The Omasnap route is exercised here only through a fake
  `omarchy` at the documented seam (the wrapper's contract:
  save into `$OMASNAP_SCREENSHOT_DIR`). The real Omasnap
  binary has never run on this VM; its autosave-off
  configuration (`[output] autosave = false` in
  `~/.config/omasnap/omasnap.conf`) is handled as a named
  failure line when a run lands no file, not yet observed
  live.
- Local only: manifest is 0.2.0 in this tree; the
  omarchy-conversation repo carries the 0.1.1 push (a
  parallel round) — 0.2.0 lands there on the founder's tap.

## Decision seam (pointer, SOM-DOC-11029)

This panel is the named first consumer of the chat
contract's third seam: CHAT-CONTRACT.md §9 (SOM-DOC-11029,
design only) specifies decision classes — typed, receipted
choices a surface makes through a pluggable DecisionBackend
— with Jevie seated as a fleet surface whose adapter is the
backend itself (`bin/jevie-decide`, contract shaped on the
legacy-typesafe connector's documented semantics; the wrap
is Sam's to build). This panel's first class is worked end
to end there: `surface-route` (rule → typed → human,
safe default `conversation`), riding the §6a selector
conformance. Nothing in this tree implements it yet; the
open founder decisions are listed in §9.6 of the contract.

## v0.3.0 — Update button, State tab, Docs seat (SOM-DOC-11038)

Conformance wave 2 of the founder's panel rollout (tap
2026-12-02 17:59 PT): the deltas the Panel Standard
(SOM-DOC-11033) names for this panel — an in-panel Update
button (clauses C1–C4, per the fleet update contract
SOM-DOC-11016), a State tab (ST1–ST5), and a Docs seat
(DC1–DC4). Chat and Capture are unchanged; settings remain
panel controls. Lands as manifest 0.3.0, local only — the
repo landing stays separately gated.

### Placement (the standard's, stated)

The Updates group lives **inside the State tab**: ST1 puts
update state in the State tab's identity block, so the Check
button, the gloss-first readout and the Update button sit
with the identity they grade. The Docs seat is its own tab
(DC2). Final tab inventory: **Chat / Capture / State / Docs**.
The active-tab value gains `state` and `docs` in
`bin/conversation-state`; the panel reopens where it was
left, as before.

### Update mechanics

Two verbs, Python (the manager's lib precedent; a Python
verb is also safe for self-replacement — CPython compiles
the whole script at startup, where a shell script reads its
own file incrementally):

- `bin/conversation-update-check` prints the contract's one
  JSON object (the RYD shape: `plugin` + one `components[0]`
  entry). The installed version is read from the installed
  copy's manifest in the shell's plugins dir when one is
  present and verifiably this plugin, else from the tree the
  verb runs from (on the box the two are the same directory).
  Upstream is graded from BYTES: the raw-manifest fetch
  (`raw.githubusercontent.com/.../main/manifest.json`) is the
  primary claim, believed only when the clone's manifest —
  cloned or pulled into the state dir's `clones/` — agrees;
  a claim the clone contradicts grades `unknown` naming both
  numbers. When no clone can be had, the contract's fallback
  runs: `git ls-remote` + ancestry of the installed
  checkout's own remote. Versions compare as dotted-numeric
  versions, never strings. The check persists its JSON to
  the state dir's `update-check.json` for the State tab; its
  only writes are inside the plugin's own state dir.
- `bin/conversation-update` re-runs the check and acts only
  on `available`: refresh the clone → verify its manifest id
  and that its version is the check's graded upstream →
  snapshot the installed copy into the state dir's
  `backups/<YYYYMMDD-HHMMSS>` (never inside the plugins dir —
  a stray manifest there breaks `omarchy plugin add`, the
  2026-12-02 lesson) → replace the installed copy from the
  clone (`.git` excluded) → `omarchy-shell shell
  rescanPlugins` then `omarchy plugin enable <id>` → exactly
  one last line, `verdict: updated plugin <from> -> <to> —
  restart the shell to load it`. Every verdict (landed,
  already-current, refused) is appended to the state dir's
  `verdicts.jsonl` for ST5. A pidfile in the state dir
  refuses a concurrent apply.

### The ahead case, honestly

The repo serves 0.1.0 while this tree is 0.3.0. On the
founder's box the installed 0.1.0 against the repo's 0.1.0
reads **current** until the landing ships 0.3.0 — at which
point the same check reads **available** and the button
lights. An installed build newer than the published one
(this tree run against the live repo during the build graded
exactly this) reads **ahead**: a fact, never an offer.
`updateAvailable` is false, the panel's Update button stays
disabled (the binding tests `state === "available"`), and
the apply verb refuses with the versions named, touching
nothing and taking no snapshot. There is no downgrade path
anywhere in the state machine.

### State tab (ST1–ST5)

`bin/conversation-status` prints one JSON object, read per
render, never cached in the panel beyond the render: ST1
identity (id, own-manifest version, repo, branch) + the
persisted update check; ST2 serve health comes from the
existing probe in QML (the status verb does not re-measure
the serve); ST3 footprint — the state dir's total bytes and
per-entry sizes, walked recursively; ST4 records — the
shared thread's line count (per-line tolerant) and, when the
imbuuid-mem plugin's `mem-stats` resolves (env override →
sibling plugin dir → PATH, the capture verb's discovery
order), the store's totals and per-kind counts; its absence
is a stated note, never an error; ST5 the last five verdicts
from `verdicts.jsonl`, newest first.

### Docs seat (DC1–DC4)

`bin/conversation-docs` serves a fixed whitelist from this
tree: `readme` (README.md), `build` (this file), and
`chat-contract` (`docs/chat-contract-excerpts.md` — §§1, 2,
4 and 5 of CHAT-CONTRACT.md extracted verbatim, with a
provenance header stating the canonical file governs and a
pointer noting §9's surface-route is design, not wired in
this build). No panel-side copy exists (DC4): the tab
renders what the verb returns. Rendering is plain text
(DC3), stated on the tab's face: the source's own line
breaks carry the structure; diagrams appear as source text.

### Tests

63 tests green on final bytes (`python3 -m unittest
discover -s tests`): the prior 44 (with the manifest
assertion moved to 0.3.0) plus 19 in `tests/test_update.py` —
the check matrix against a local bare remote (current,
available, **ahead**, claim-vs-clone mismatch → unknown
naming both numbers, offline → unknown with reason,
unorderable version → unknown, persistence of the check),
the apply path with stubbed host verbs (happy path: the
single verdict line last, the snapshot asserted in the
state dir and absent from the plugins dir, enable order
rescan-before-enable, the verdict recorded for ST5; ahead
refusal touching nothing; already-current; claim-refusal),
the status verb (identity, footprint entries, thread count,
verdicts newest-first with a corrupt line skipped, mem
absence stated, mem counts via the real sibling plugin), the
docs verb (list, reads, unknown id refused), string-level
QML assertions for the seats and the Update gate, and the
state store's new tab values.

### Honest remainders

- **QML rendering UNVERIFIED** — no QML runtime on this VM.
  Delimiter balance verified (Panel.qml braces 230/230,
  parens 366/366, brackets 21/21); the seats are exercised
  at the verb layer and by string-level assertions only.
  The device render is the acceptance test.
- The live check was exercised from this tree against the
  real repo (graded `ahead`, correctly); the apply path has
  run only against the local bare remote in tests — its
  first device run is the landing of 0.3.0 itself.
- Local only: the omarchy-conversation repo still serves
  0.1.0; 0.3.0 lands there on the founder's tap, in the
  separately gated landing.
