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

## Landing — v0.3.0 in its repo (2026-12-02)

Pushed on the founder's confirmation (19:15 PT) via the landing clone:
SoMaCoSF/omarchy-conversation main @ `a6cb12b65f3b8b86c1407af268a0b19e4b49bdef`
(git ls-remote == local HEAD). The working tree was verified byte-identical
to the frozen dist zip before landing (no 0.4.0/11042 material present);
suite 63/63 run from the staged landed bytes. The two stray __pycache__
artifacts tracked in the initial publish were dropped in the same commit.

## v0.4.0 — chat-contract conformance, iteration 1 (SOM-DOC-11042)

Founder order 2026-12-02: "its time to start iterating the
conversation panel." The spec already existed — §6a of the
chat contract (SOM-DOC-11018) sized this panel's conformance
at MEDIUM (~250–400 lines), §9 (SOM-DOC-11029) designed the
decision seam with this panel as its first consumer, and
the Tessera×Jevie router record (SOM-DOC-11030) fixed which
classes this surface registers. This build implements that
spec; it does not redesign it. Local only — no push; the
repo serves 0.3.0 (landed above) and 0.4.0 lands on the
founder's tap like the rounds before it.

### What conformance means here

The panel stops being a chat that merely resembles the
contract and becomes an instance of it: it registers
itself, its context assembly is the contract's adapter as a
named seam, its asks are routed by the contract's decision
seam with receipted decisions, and its replies carry the
contract's typed proposals under the contract's tap
discipline.

```mermaid
flowchart LR
  OP["operator message"] --> ASK["bin/conversation-ask"]
  ASK --> DEC["bin/conversation-decide<br/>surface-route: rule → typed (stub) → human → safe default"]
  DEC -->|"receipt: note record + ST5 verdict"| LOG[("shared log<br/>mem.jsonl")]
  DEC -->|"choice + stripped prompt"| CTX["bin/conversation-context<br/>routed adapter > mem-context > history"]
  CTX --> ASK
  ASK --> SERVE["local serve<br/>/v1/chat/completions"]
  SERVE -->|"reply"| PROP["proposal extraction<br/>registered kinds, host-confined runVerb"]
  PROP -->|"ask record + done event"| LOG
  LOG --> PANEL["Panel.qml<br/>selector · thread · proposal cards"]
  PANEL -->|"Run tap (the person's act)"| RUN["bin/conversation-proposal<br/>re-derive · run once · note the result"]
  RUN --> LOG
```

### 1 · Surface registration — shipped

`chat-surface.json` at the tree root — the fleet's first
real registration file (§1). It declares surface
`conversation`, displayName, adapter
`bin/conversation-context`, modes `plain`/`machine`,
threadKey `conversation`, proposalKinds `[capture]`, and
the `surface-route` decision class (§9 below). A test
parses it against the contract's field list, decision-class
fields included. Discovery (in `bin/surfacelib.py`, the
shared conformance library): this tree's registration
first — it cannot be shadowed by a same-id file elsewhere —
then `$CONVERSATION_PLUGINS_DIR`, this plugin's parent dir,
and `~/.config/omarchy/plugins`, first valid registration
per surface id; invalid files are skipped silently (a
broken sibling never breaks the hub). The probe surfaces
the discovered set to the panel; the selector renders it.

One deliberate deviation from §6a item 2's letter, stated:
the selector lives at the head of the Chat tab, not in a
panel header — this panel's header is its tab bar, and the
selector is the first control of the tab it governs. The
state key is `activeSurface` exactly as §6a names it, with
one refinement: it is NOT in `bin/conversation-state`'s
defaults, so the key exists in `ui-state.json` only when
the operator has set it. That presence is the human
decider's signal (§9) — a defaulted key could not
distinguish "never chosen" from "chose conversation".

### 2 · The adapter as a named seam — shipped

`bin/conversation-context` is the panel's context assembly
refactored into the contract's separable adapter (§2,
§6a item 4: "the conversation surface registers with an
adapter = today's assembly" — the assembly is now a verb,
not a branch inside the ask). It emits ONE composed block
plus the turn's history and machine line, from the closed
emission list, in the precedence of SOM-DOC-11030 class (d)
context-compose:

1. `routed-adapter` — the routed surface's registered
   adapter verb (its block; for surfaces with proposal
   kinds, the seam appends the §3 proposal-form teaching,
   the forma discipline);
2. `mem-context` — the fleet memory block, unchanged (the
   mem panel's settings still own its budget);
3. `history` — the routed surface's own exchanges only
   (the surface is the thread key, §4), depth from this
   panel's setting;
4. `machine-context` — the machine line, this panel's own
   setting, unchanged.

An emission outside the list is refused by name (the seam's
`--only` is the testable surface of the closed list).
Truncation: a character budget over block + history +
machine line; history sheds its OLDEST exchanges first and
the shedding is counted in the output; blocks are never
dropped. `bin/conversation-ask` calls the seam as a
subprocess (env override `$CONVERSATION_CONTEXT`, the
fleet's set-but-invalid-means-absent discipline); when the
seam cannot run, the ask falls back to the pre-conformance
in-process assembly and the meta event carries
`contextFallback` — stated, never silent. The 63 prior
tests are the wire-equivalence proof: thread-aware asks,
streaming + one retry, and the mem-context meta shape are
byte-identical on the conversation surface.

### 3 · surface-route — registered, rule backend live

`bin/conversation-decide` runs the registered chain on
every ask (after the model check — a down serve writes no
receipts, exactly as before):

- **rule (LIVE).** One deterministic rule: an explicit
  address. A prompt of the form `<surface>: <text>` whose
  prefix is a registered surface routes to that surface,
  backend id `rule:explicit-address`, and the wire prompt
  is the stripped remainder (the thread record keeps the
  operator's own words). A prefix naming no registered
  surface is a stated no-hit — the words stay in the
  prompt, the miss is named in the chain. Nothing else is
  a rule: no keyword scoring, no heuristics.
- **typed (NAMED STUB).** The step probes for a backend
  verb (`$JEVIE_DECIDE`, a sibling `somacomarchy.jevie`
  tree, PATH) and ALWAYS reports `unavailable` with the
  reason on its face: the typed backend is
  `bin/jevie-decide` (SOM-DOC-11029 §9.3), the named next
  slice, gated on the founder's Jevie hold. A present-but-
  unwired verb is named as such. Per §9.1.1 the chain falls
  to the NEXT decider — never silently to the chat model;
  the model is not a decider in this chain at all (§9.5).
- **human.** The selector's persisted pick: `activeSurface`
  present in the state file and naming a registered
  surface decides, backend id `human`. Present-but-
  unregistered is stated and falls through; absent is
  stated and falls through.
- **safe default.** An exhausted chain lands on the
  class's `safeDefault`, `conversation`, decider id
  `safe-default` — a named outcome, not a silent one.

**Receipts (§9.2).** Every fresh decision appends one
imbuuid-mem-envelope note record to the shared log:
`{kind: "note", body: {surface: "conversation", decision:
{class: "surface-route", options: [ids], choice, backend,
cacheKey, contextDigest}}}` — and one line to this panel's
`verdicts.jsonl`, so the State tab's ST5 shows decisions
through the existing verdicts mechanism. The cache key is
§9.2's derivation over the class, the sorted option
(id, description) pairs, the context digest (sha256 of the
prompt — this surface's canonical context at this slice),
and the deciding backend id. A repeat ask with the same
key returns the receipted decision (`decider: "cache"`)
and writes NO second receipt — proven in the suite.
Fallthrough proof, from the suite's decide matrix: an
unregistered address falls rule → typed-unavailable →
human-absent → safe-default with every step's outcome and
reason in the returned chain; nothing in the chain ever
consults the chat model.

### 4 · Proposal vocabulary — shipped, scoped

Replies are scanned for the contract's fenced form
(``` ```chat-proposal ```, one JSON object per block — the
forma parser's discipline, mirrored in `surfacelib`):
shape-checked against `{kind, label, payload, runVerb,
risk}`, kind confined to the ACTIVE surface's registered
vocabulary, runVerb confined to an existing executable
inside THAT surface's tree (path escapes rejected), cap of
four per reply. Validated proposals ride the ask record
and the done event; the panel renders them as cards under
the reply (label, kind · risk · ran state, the run's note).

Execution is the tap: `bin/conversation-proposal run
<record-id> <index>` re-derives the proposal from the
thread record (never the panel's copy), re-validates it
against the live registration, refuses a second run,
executes, and returns the result to the thread as a note
record (`body.ranFor`) — the forma discipline, verbatim in
shape. In this build the runner executes this surface's
own `capture` kind (through `bin/conversation-capture`).

Two scopings, stated rather than half-built:

- **Routed surfaces' proposals render but do not run from
  here.** §6a item 3 wants card taps routed to the
  surface's run verb with the result appended to THAT
  surface's thread — but the fleet has no standardized
  run-by-record convention across surface chat bins (forma
  and RYD each carry their own), and this panel's thread
  IS the shared log while theirs are per-surface files.
  Inventing the convention inside this iteration would
  redesign the spec the founder ordered built, not built
  to. The cards render with Run disabled and the reason on
  the card. The convention — a surface chat bin accepting
  `run <record-id> <index>` against its own thread — is
  SMALL (~40 lines per surface bin plus the hub's routing
  branch) and is the named leftover.
- **Conversation-turn proposal teaching is not emitted.**
  The seam teaches the fenced form on routed turns (inside
  the adapter block); on conversation turns the model is
  not told the form, because any always-on extra system
  message changes the wire shape the prior suite pins.
  Extraction still runs on conversation turns (a model
  that produces the form unprompted gets validated cards).
  Teaching on conversation turns = one system message +
  re-baselining two wire assertions — named, sized, the
  panel owner's call.

Destructive proposals: extracted and rendered distinctly
(red, named), never tappable from this panel, refused by
the verb whatever the surface — §3's off-by-default, held.
Design proposals render as statements; nothing runs.

### Tests

84 total, all green on final bytes: the 63 prior (two
recorded edits — the manifest version assertion moves to
0.4.0, and the thread test selects the ask record from the
log instead of counting lines, because the log now also
carries decision receipts; no assertion was weakened) plus
21 conformance tests in `tests/test_conformance.py`:
registration against the contract's field list +
validation failures named; discovery (own registration
unshadowable, sibling found); the seam's closed list (an
unlisted emission refused by name), precedence (adapter
block before memory block in the composed block), and
history-first truncation with both blocks intact; the
decide matrix (rule hit + prefix strip, unregistered
address fallthrough, typed unavailable with its reason,
human selector, safe default, the §9 receipt's body shape,
the ST5 verdict line, the cache returning the second
identical decision with no second receipt); proposal
extraction/validation (unregistered kind, runVerb escape,
cap, design without runVerb); the tap verb end to end
against the faked capture route (runs once, second run
refused, result noted; a routed record refused by name);
an end-to-end routed ask against a fake serve (the adapter
block on the wire as the system message, the prefix
stripped from the wire prompt and kept in the record,
proposals riding the done event and the record); and
string-level QML assertions for the selector, the cards,
and the routed caption.

### Honest remainders

- **QML rendering UNVERIFIED** — no QML runtime on this
  VM. Delimiter balance on final bytes: Panel.qml braces
  262/262, parens 430/430, brackets 34/34; Probe.qml
  12/12, 35/35, 7/7. The selector, cards, and caption are
  exercised at the verb layer and by string-level
  assertions only; the first device open is the acceptance
  test, as with every round.
- **§6a leftovers, named:** the fleet run-by-record
  convention for routed card taps (above); conversation-
  turn proposal teaching (above); the typed backend —
  `bin/jevie-decide` in a `somacomarchy.jevie` tree
  (SOM-DOC-11029 §9.6 sizing, SMALL–MEDIUM ~150–250 lines)
  — is the named next slice, behind the founder's Jevie
  decisions (the wrap's home; whether `model` may sit in a
  decider chain; receipt visibility). §6(c)'s web-dashboard
  embed remains specified-not-built, as the contract left
  it.
- The decision receipt's `options` field carries the
  option ids (the §9.3 receipt bullet's minimum); the full
  (id, description) pairs live inside the cache key's
  derivation, reproducible from the registrations.
- Local only: nothing pushed. The repo serves 0.3.0; this
  tree is 0.4.0 and grades `ahead` against it by design.

## v0.4.1 — the update check inverted: the clone grades, the fetch advises

Device finding (founder screenshot, 2026-12-02 ~22:53 PT),
first seen on the preflight panel: the fleet's update check
believed the raw-manifest fetch only when the state-dir clone
agreed, and graded `unknown` on a disagreement. On the box
the fetch lagged (a CDN serving the old manifest) while the
freshly fetched clone read the true new version — so a real
update graded `unknown` and the panel's Update button greyed
out. The clone is the authoritative witness; the fetch is
advisory. This build applies that inversion here, the same
fix the preflight panel took as its v0.2.1:

- `bin/updatelib.py` `compute_check`: when the clone answers,
  the grade follows the clone's manifest. A fetch that
  disagrees is carried in the output as a `note` naming both
  numbers (plugin + component), never as a veto. When the
  fetch agrees it stays the named primary source; when it is
  absent the clone grades as the fallback; when both sources
  fail the state is `unknown` with the reason, unchanged.
  `ahead` remains a fact, never an offer.
- `bin/conversation-update`: its fetch-step guard is a
  different consistency check — the version about to be
  installed must be the version the check graded — and it
  stays; its wording now says what it means (the repo moving
  between the check and the apply stops the apply).
- Suite: the two tests that encoded the veto
  (`test_claim_clone_mismatch_is_unknown`,
  `test_apply_refuses_on_claim_disagreement`) are rewritten
  to the new behavior, and the brief's fixture is added —
  `test_stale_fetch_fresh_clone_is_available`: the fetch
  still serving the installed version while the clone reads
  the new one grades `available` with the disagreement
  noted. 85/85 on final bytes.

## Landing — v0.4.0 in its repo (2026-12-02)

Pushed under the founder's standing push-by-default rule
(2026-12-02 21:50 PT: new versions push; the box-side update
is the founder's choice point) via the landing clone:
SoMaCoSF/omarchy-conversation main @
`7165b208c40731f3eda8cadc25d91555052e9abd`
(git ls-remote == local HEAD). Before landing, the working
tree was verified byte-identical to the frozen dist zip
(27/27 files hash-identical, no tree file beyond the zip);
suite 84/84 run from the tree, from the staged landed
bytes, and again from a fresh clone of the pushed copy.
One blemish, corrected in the same act: the staged suite
run generated `__pycache__` artifacts that the landing
commit (5145486) swept in; the cleanup commit (7165b20,
the new head) dropped them — the same cleanup the v0.3.0
landing performed. The repo README's first screen was
rebuilt per the established construction (head block with
Version: 0.4.0 + this tree's README intact below it).
The fleet index (SoMaCoSF/somacomarchy-plugins) gained
the 0.4.0 row in the same act.

## Landing — v0.4.1 in its repo (2026-12-02)

Pushed the same evening, on the device finding recorded in
the v0.4.1 section above (the founder's box graded a real
preflight update `unknown` on a stale fetch; this panel's
check carried the same veto): SoMaCoSF/omarchy-conversation
main @ `84782b1873af65f94ad93e52db3332dc1f7cd04e`
(git ls-remote == local HEAD). The dist zip was rebuilt from
the final tree (116,569 B) and verified byte-identical per
file (27/27) before landing; suite 85/85 run from the tree,
from the staged landed bytes, and from a fresh clone of the
pushed copy. The landing commit carries exactly the eight
fix files; no `__pycache__` (cleaned before the add this
time). The repo README's first screen was rebuilt with
Version: 0.4.1 per the established construction. The fleet
index (SoMaCoSF/somacomarchy-plugins) gained the 0.4.1 row
in the same act, alongside the preflight row's move to
0.2.0.

## v0.4.2 — container migration (SOM-DOC-11056, 2026-12-02)

The conversation surface becomes containable under the panel
container (SOM-DOC-11054 §3/§9): by ADDITION only — the
standalone panel is byte-unchanged and keeps working as it
did.

- `chat-surface.json` gains a `container` section: content
  component `Content.qml`; capabilities [capture, detach,
  duplicate, artifacts, chat] (the CT13 closed set); artifact
  declarations (verdicts.jsonl from this surface's state dir;
  the captures folder's PNGs); a keys declaration with the
  one binding true in both seats (Enter sends the ask).
- `Content.qml` (new): the loadable component the container
  instantiates. It owns no window and no header; it renders
  this surface's context boxes from its own Probe and verbs —
  serve state and model, the thread's standing, the settings
  the ask path uses, this panel's identity — and its docs
  seat. The chat itself is not re-implemented: contained,
  the surface's chat is the container's docked conversation
  box (CT25), bound to the instance and sending through
  bin/conversation-ask. The component receives the instance
  context through its `containerContext` property.
- manifest version 0.4.1 → 0.4.2; the suite's version pin
  moved with it. Suite: 85/85 green on the migrated bytes
  (test_conformance 21, test_conversation 44, test_update
  20 — the 0.4.1 baseline, kept whole). One earlier run of
  the suite flaked once (a single failure in a background
  run, not reproduced); two full re-runs on the final bytes
  are green. QML rendering of Content.qml is UNVERIFIED
  until the box, the fleet's standing grade.

## v0.4.3 — the 11058 keymap adopted (SOM-DOC-11058, 2026-12-02)

The container registration's `keys` declaration is now this
surface's SOM-DOC-11058 panel map, verbatim from
`keybindings/somacomarchy.conversation.json` (the authored
source the container spec's §10 names): eight entries —
Alt+1..4 tab seats (Chat / Capture / State / Docs),
Ctrl+Return sends the ask under its Chat-tab context,
Ctrl+R refresh, and the fleet update pair Ctrl+U /
Ctrl+Shift+U on the State seat — each entry at the full KB2
shape ({key, action, gloss, scope: panel}, context where
the binding is tab-bound).

What it replaces: the single v0.4.2 declaration (Enter sends
the ask). The bare Enter binding is gone from the map —
Enter belongs to the chat input; the map's send chord is
Ctrl+Return under a declared context (KB8c). The container's
popup (v0.1.1) renders this map beneath the global map when
a conversation instance is displayed, contexts as qualifiers.

- manifest version 0.4.2 → 0.4.3; the suite's version pin
  moved with it. Suite: 85/85 green on the final bytes
  (test_conformance 21, test_conversation 44, test_update
  20 — the baseline kept whole). Nothing else in the tree
  changed; the standalone panel is untouched.

## v0.4.4 — a container widget declared (SOM-DOC-11054 §11, 2026-12-02)

The registration gains one line of surface: a `widgets`
array in its `container` section declaring the sessions
count — `{id: "sessions", type: "count", source:
"instances:conversation", gloss: "sessions open"}`. The
container's header strip (container v0.3.0) renders it
while this surface is displayed: the number of open
conversation instances in the container's instance store,
resolved by the container's probe through its existing
paths. Nothing else changes — the panel, the adapter,
the ask path and the suites are untouched, and the full
suite stays green (85).

## v0.4.5 — fresh-clone suite fix (2026-12-03)

The v0.4.4 entry's "suite stays green" was a super-tree
truth only. A fresh clone of the pushed repo failed
11 of 85 (test_conversation 3 failures + 7 errors,
test_update 1 failure), in two classes:

- Fixture coupling (10): the mem-integration tests
  hardcoded the dev super-tree sibling
  (`../imbuuid-mem/bin/memlib.py` and the mem verbs).
  Inside `~/workspace/omarchy-plugin/` that path resolves;
  in a standalone clone it does not, and the capture
  tests degraded silently (recordId None) while the
  context tests errored on the missing file. The bins
  themselves were never coupled — they locate mem by
  env, then the installed-plugins layout. Fix, tests
  only: a resolver ($IMBUUID_MEM_BIN, then the sibling)
  and the dependent tests skip, stated, when no mem
  checkout is present. In the super-tree layout the
  full integration still runs against the real plugin.
- Stale pin (1): the manifest version assertion still
  read "0.4.3" after the v0.4.4 bump. The pin now rides
  the bump ("0.4.5").

Verified on the final bytes: working tree (sibling
present, no skips) and a fresh clone of the pushed
repo (mem-integration tests skipped, stated) both
green.

## v0.4.6 — the browser lane: the Tessera harness's browser vector (2026-12-03)

Founder order, 2026-12-03 ~00:59 PT: build Chromium for
the Tessera harness as the agent for the capabilities
harvested from Aside — a Rust vector harness with Tessera
agentic conversation capability. The crate half already
existed (browser-host, SOM-DOC-11049). This release is
the wiring: the conversation panel gains the browser as
its agent tool lane. The vectored-harness doctrine, as
built: the harness hosts, the crate is the vector, Rust
all the way down. Aside is credited for the capability
pattern (closed source; pattern only — no Aside code,
no Aside runtime).

### The seam

```mermaid
flowchart LR
  ASK["bin/conversation-ask<br/>agent loop"] -->|"extract + validate"| BL["bin/browserlib.py<br/>lane library"]
  BL -->|"spawn / socket"| BRK["bin/conversation-browser-broker<br/>per-session daemon"]
  BRK -->|"stdio JSON-RPC<br/>tools/call"| TOOLS["browser-host-tools<br/>(the crate)"]
  TOOLS -->|"CDP"| CHR["Chromium<br/>operator's own, throwaway profile"]
  PROP["bin/conversation-proposal<br/>the tap"] -->|"issue token, then call"| BL
  BL -->|"kind: tool records"| MEM["shared mem.jsonl"]
```

Process boundary only — no compile coupling. The broker
owns one `browser-host-tools` process per conversation
session (keyed by `$CONVERSATION_SESSION_ID`, default
`default`), started on the first dispatched call, and
stopped by the lane verb (`conversation-browser stop`)
or reaped by an idle timeout
(`$CONVERSATION_BROWSER_IDLE_SEC`, default 900). Wiring
the panel's own session-end event to the stop verb is a
named remainder, not built here — the idle reap is the
bound on a leaked broker in this release.
The crate's state (approval tokens, Chromium profile)
lives under the conversation state dir
(`browser-host-state/`); the Chromium profile is the
crate's throwaway default — no real browser profile is
ever touched.

### The tool lane in the loop

A turn addressed to the `browser-host` surface (or routed
there) runs the lane: the model's reply is scanned for
`chat-proposal` fences naming one of the eight declared
tools. Extraction validates against the surface's
registration — the closed set and each tool's declared
argument shape, mirrored in `browserlib.TOOL_SPEC` from
the crate's own tool definitions and cross-checked
against the crate's `tools` listing and
`chat-surface.json` by the suite. The risk class comes
from the registration, never from the model's label: a
block claiming `act` for `submit` still cards. An
undeclared tool name is refused in the adapter, mirroring
the crate's own refusal, and the refusal is receipted.

Receipts are `tool` records in the shared log:
`{surface: "conversation", toolSurface: "browser-host",
parent, turn, via, tool, args, outcome}`. Dispatched
calls parent to the broker session's UUID (minted by the
broker, PROVISIONAL); a call refused before any dispatch
parents to the turn itself — no session existed, and the
record does not pretend one did. `via` is `loop`, `tap`,
`verb`, or `adapter`. Act-class calls dispatch in order
and their outcomes feed ONE feedback round back to the
model (at most two model rounds per ask; a failed second
round keeps the first reply). Outcomes are summarized
before they are recorded, displayed, or fed back — the
raw outcome never leaves `dispatch()`: screenshot bytes
become a capture file under `captures/` (the name rides
the record), page text is truncated with its true length
kept, token values are dropped by key name wherever they
nest, and URL query strings are scrubbed (a GET form
echoes its fields — credentials included — into the
landing URL the crate reports; scheme, host and path are
the evidence, the query is not recorded).

### The approval path — two locks

`submit` and `fill_credentials` never dispatch from the
loop. They become approval cards on the ask record
(proposals with the lane's run verb,
`bin/conversation-browser`). The tap
(`conversation-proposal run`) is lock 1: it re-validates
the card against the live registration and the declared
risk, issues a one-shot token through the crate's own
`approve` CLI, and dispatches with it. The crate's gate
is lock 2: it consumes the token before acting, and
refuses — with its receipt — when no token, a forged
token, or a spent token is presented. The lane verb
enforces the panel side directly too: `call submit`
without `--token` is refused at the panel gate (exit 2)
and receipted; with a token the crate still decides
(exit 3 on its refusal). A card runs once; a second tap
refuses as already-ran.

### Credentials — the seam stays honest

`fill_credentials` dispatches only against the crate's
fixture seam in this build: the crate's `FixtureFiller`
fills dummy values (`fixture-user` / `fixture-pass`),
and its report carries field selectors and statuses
only. No real credential source is invented, and no
credential value is ever recorded (the suite asserts the
fixture password appears nowhere in the log, including
via the submit outcome's landing URL). **The production
credential seam is the named next step, and it is the
operator's call**: a filler behind the crate's
`CredentialFiller` trait that resolves credentials
outside the model and outside this panel (the Aside
pattern: the vault autofills, the agent never sees a
value). Until that call is made, the lane's credential
capability is fixture-grade and says so.

### Distribution — stated, not faked

`bin/conversation-browser-install` follows forma's
engine-install shape: it builds the crate from source
and stages `browser-host` + `browser-host-tools` under
the conversation state dir's `browser-engine/bin/`, with
the crate's `chat-surface.json` staged beside them (its
adapter rewritten to the staged CLI), plus an
`install.json` receipt; the staged `tools` listing is
verified before the verb reports success. Where cargo
does not exist the verb refuses and names the remedy —
the rustup toolchain is the operator's install; this
plugin does not install toolchains (the operator's box
grades cargo MISSING in preflight today, so on the box
the lane is absent until the toolchain lands or the
engine is staged from a build machine). Binary
resolution order: `$BROWSER_HOST_TOOLS` (set-but-invalid
grades absent, no fallthrough) → the staged engine → a
source checkout's `target/` (release, then debug) → PATH.
When no binary resolves, the lane grades ABSENT with its
reason — the probe reports it, browser-addressed turns
state it in their meta event, and every proposed call is
refused in the adapter with the reason receipted. The
conversation never pretends the lane exists. A
prebuilt-binary route (release artifacts on the crate's
repo, fetched by the install verb) would remove the
cargo requirement on the box; it is recorded here as a
proposal, not built — the crate has no repo yet, and
creating one is the operator's call.

### Proof

`tests/test_browser_lane.py` (12 tests): validation and
extraction units (undeclared names, token smuggling,
mislabeled risk); the spec mirror cross-checked against
the crate's registration and live tool listing; the
broker against a fake tools server (receipts, the crate
gate's refusal riding the wire, the panel gate refusing
before the wire); the install verb's cargo-absent
refusal; and a real end-to-end run — the install verb
stages the engine from the crate tree, a scripted model
drives open → click → type in round one and read_text →
screenshot in the feedback round against a local fixture
page, the undeclared tool is refused in the adapter,
submit and fill_credentials card instead of running,
both gates refuse on their own side of the wire, the
taps then run fill + submit through both locks (the
fixture records the submission; the fixture password
appears nowhere in the log), a second tap refuses, and
the lane-absent case grades and refuses with its reason.
Full suite on the final bytes: 97 tests green (85
conversation + 12 lane); the crate's own suite stays
green (4). Model competence at tool-calling is graded
separately — this release proves the lane, not the
small local model's driving.

## v0.4.7 — the Witness channel: injection and write-back (SOM-DOC-11064, 2026-12-03)

This panel's half of the update loop (the design and the
file live with the preflight plugin, v0.4.2): `channel.md`
in the preflight repo is the mailbox between Witness and
the on-box Tessera host agent, and the operator's
preflight Update press is its only transport. When a sync
lands a new WITNESS instruction in the local channel.md,
this side puts it in front of the agent and carries the
answer back.

**`bin/conversation-channel status|sync`** (with
`bin/channellib.py`):

- *File resolution:* `$CONVERSATION_CHANNEL_FILE` wins
  outright (set-but-invalid means absent, stated); else
  the sibling preflight tree's `channel.md` (the installed
  layout); else absent, stated.
- *Injection:* the oldest unanswered WITNESS turn is
  appended to the shared thread log as a record of kind
  `channel` — the system-marked turn: visibly from the
  channel, carrying its id in `body.channelId`, the
  instruction text in `body.text`; never a fake user
  message. The probe's thread program carries channel
  records alongside ask exchanges, and the panel renders
  them under a gold `⬡ channel · W-NNN — instruction from
  Witness (channel.md)` header with the instruction as
  the body. (QML rendering UNVERIFIED until the box, the
  fleet's standing grade; the record and probe shapes are
  pinned by the tests below.)
- *Issue:* the instruction is then asked through
  `bin/conversation-ask` itself — no second ask path —
  framed as what it is ("[channel instruction W-001 —
  from Witness via channel.md … your reply is written
  back …]"). The ask leaves its own ordinary record in
  the thread; ordinary turns are untouched by all of
  this.
- *Write-back:* the done event's reply is appended to
  channel.md as `## TESSERA W-NNN <iso>` under the same
  id — append-only, the file's existing bytes never
  rewritten — in addition to appearing in the thread.
  The next preflight sync carries it home.
- *Discipline:* one live instruction at a time (a sync
  processes the oldest unanswered turn only); injection
  state is this panel's own `channel-state.json`
  (injected / answered id lists, the marker persisted
  before the ask runs), so a re-run never re-injects and
  never re-asks; a turn the file already answers is
  reconciled as answered whatever the state remembers.
  A model that is not answering leaves the turn injected
  and unanswered, the reason stated in the report — and
  no TESSERA turn is fabricated for it.

**Proof.** `tests/test_channel.py` (6): the full round
against a fake tesserax server (the channel record lands
in the log with its id and text; the ask is issued with
the channel frame on the wire; the reply is written back
as the TESSERA turn with the original bytes untouched), a
second sync as a no-op, one-live-instruction ordering,
and the model-down case (injected, unanswered, reason
stated, no fabricated turn, no re-injection on retry).
`tests/test_channel_roundtrip.py` (1, super-tree only,
stated skip in a standalone clone): the whole loop
against a scratch bare remote with both plugins' real
verbs — seed W-001 → preflight sync (the hand-off fires
this verb) → injection recorded → the scripted agent's
reply written back → preflight sync pushes → the remote's
channel.md carries both turns — then a second full turn
(W-002) the same way. A scripted run of the same round on
this VM, outside the suite, printed: crank 1
state=awaiting-witness, inject answered; thread log kinds
[channel, note, ask]; crank 2 push=pushed; the remote's
file carrying WITNESS W-001, TESSERA W-001 and the reply.
Full suite on the final bytes: 104 tests green (with
`~/.cargo/bin` on PATH for the browser lane's engine
build, as in v0.4.6).

### Honest remainders

- The channel record renders in the thread through the
  probe + delegate change above; its on-box appearance is
  UNVERIFIED until the box pass, like every QML claim in
  this tree.
- An instruction whose ask routes to another surface
  (the decide seam reads the framed prompt) still returns
  its reply here and is written back the same way — the
  channel does not pin the surface; it carries the text.

**Ship:** commit b2afc0c pushed to
SoMaCoSF/omarchy-conversation and verified by ls-remote
(`b2afc0c…` at refs/heads/main). Fresh-clone proof on the
pushed head, cloned beside a fresh preflight clone so the
round-trip test runs rather than skips: 104 ran, OK, 10
stated skips (the mem-integration tests — no imbuuid-mem
sibling in the clone parent; they run in the super-tree).
The fleet index row (somacomarchy-plugins) moves to
0.4.7 in the same act — WITNESS's act, not this build's.

## QML load gate — v0.4.8 (2026-12-03)

- **The gate (fleet law).** Founder order, 2026-12-03
  ~04:28 PT: every panel ships with a load gate, after
  somacomarchy.forma's panel failed to launch on the
  founder's box for a type-mismatched QML initializer no
  structural test could see (forma 0.4.3 proved the
  pattern). `tests/qml_load_gate.py` loads Panel.qml, Service.qml and Content.qml
  under a real Qt6 runtime — the fleet qml-rig's venv,
  stubs and registered types, the surfaces' own processes
  running against a fixture HOME — captures every Qt
  warning, and fails on any invalid-assignment warning
  or any surface that errors or fails to create.
  `tests/test_conversation_qml_gate.py` drives it from the suite (stated
  skip when no rig is reachable, the fleet discipline).
- **Result.** First run on the v0.4.7 bytes convicted
  Service.qml — `IpcHandler is not a type`, the service
  failed to create. Root cause was the RIG, not the
  panel: the real shell exports IpcHandler from the
  Quickshell module (the service imports Quickshell
  only), and the rig registered no IpcHandler at all.
  Fixed at the root in the rig: `rig_types.py` now
  registers an IpcHandler type (load surface: the type
  exists, `target` assigns; IPC dispatch is not
  modelled and stays the box's grade) under both
  Quickshell.Io and Quickshell. After the rig fix: PASS
  — all three surfaces created, zero errors, zero
  invalid assignments. One recorded warning, a rig
  artifact: Panel.qml reads the host-injected facade's
  `surface` while the facade is null in the rig.
  No plugin QML changed.
- **Suite note.** Two browser-lane end-to-end tests fail
  on this VM in setUp with `cargo not found on PATH`
  (the browser-host crate needs the Rust toolchain this
  VM does not carry) — pre-existing, environmental, and
  untouched by this build; every other test passes,
  the gate included.
- **Grades, honestly.** Suite tally in the ship record.
  The gate proves the surfaces INSTANTIATE under a real
  Qt runtime; layout, look and feel on the device remain
  the founder's box grade, as every wave before.

## v0.4.8 — the lane talk verdict + the channel crank in the panel (2026-12-03)

Founder order, 2026-12-03 ~04:28 PT: "focus tessera panel
for ryd, forma, all of it is not built properly yet" + "the
communication with tessera is supposed to be active so we
can loop to instruct it how to work on the box". The
conversation panel is the surface the operator sits in; the
lane it consumes and the loop it hosts both had to be LIVE
on its face.

### The lane talk verdict (bin/conversation-lane)

Forma 0.4.4's connection contract, carried in the same
words: health (GET /health, success = 200) gates
everything; the model is read (GET /v1/models) only after
health answers; then the TALK check — ONE bounded minimal
exchange through the lane's own chat path (POST
/v1/chat/completions, "Reply with one word: ready" at 32
tokens under a 10s timeout, forma's constants) — plus the
LOG check (serve.log's bounded tail: error lines counted,
the latest quoted). The lane grades `serving` ONLY when
the exchange returns an answer; `unreachable-model` when
health answers but the model cannot be talked to (no model
named, timeout, refusal, HTTP error, empty answer — each
reason in forma's template); `down` with the closed reason
set. Log errors ride beside a serving verdict; they never
override one.

The verdict is CACHED (lane-state.json in this panel's
state dir, with checkedAt + age): the probe polls every
15s for thread freshness, and a talk exchange is a real
model generation — it runs on the operator's acts (panel
open, Refresh, the Talk check press), never on the poll
timer. bin/conversation-probe embeds the cached block;
"unchecked" is a stated block, never a fabricated verdict.
The remedy field is this surface's own route (start it
from the Tessera panel — this panel starts nothing); the
state and reason words are forma's, verbatim.

On the face: the header line carries the talk word beside
the model and port; a "Model not answering" card names the
middle state with its reason, the log's latest error, and
the remedy; the State tab's Server seat carries the full
verdict (state, the exchange's evidence line, the serve-log
count + latest line, the checked stamp) and the Talk check
press; the contained seat (Content.qml) carries the talk
word on its serving line.

### The channel crank in the panel

The Witness update loop (SOM-DOC-11064) was crankable
only from Preflight's Update section. The Chat tab now
holds the crank: a Channel card showing the loop's
standing from bin/conversation-channel status (carried by
the probe) — the pending WITNESS instruction ids named
before injection, the state word (awaiting-agent /
awaiting-witness / absent with its reason) — and the Sync
channel press, which runs bin/conversation-channel sync:
the same verb, the same channel.md, the same
channel-state.json the preflight hand-off drives. One
loop, two handles, never a fork of the state. The outcome
line glosses the sync's typed report (answered W-id /
injected-but-unanswered with its reason / nothing to do).
Once injected, the instruction renders in the thread as
the gold channel record it already was; the reply path is
the sync's own write-back to channel.md as the TESSERA
turn.

### The premise on the face

The panel header now opens with its premise, gloss first:
"This panel is how instructions reach the agent on this
box: ask here, and Witness instructions arrive through
the channel in the Chat tab — the loop that teaches the
box agent its work."

### The QML load gate

The fleet gate (tests/qml_load_gate.py +
tests/test_conversation_qml_gate.py) reached this tree
from the fleet-gate crew ahead of this build and is
consumed as-is: Panel.qml, Service.qml and Content.qml
load under the qml-rig's Qt6 runtime and the suite fails
on any invalid-assignment warning or uncreated surface.
It ran in this build's suite against the edited surfaces
and passed. Probe.qml is covered transitively — the panel
instantiates it.

### Honest remainders

- All QML rendering remains UNVERIFIED until the founder's
  box pass; the gate proves instantiation, not look or feel.
- The talk verdict's freshness is act-driven by design: a
  lane that dies between checks still shows its last
  verdict, with its checked stamp beside it — the age is
  stated, never hidden.
- The channel round trip on the box (a real W-002 cranked
  from this panel) is unproven until the founder presses
  it; the suite proves the round against fixtures and the
  scripted run of v0.4.7.

**Ship:** feature commit 329ae9d pushed to
SoMaCoSF/omarchy-conversation and verified by ls-remote
(`329ae9d…` at refs/heads/main). Suite on the final bytes:
118 tests green in the tree (105 at v0.4.7 + 13 new lane
tests; the QML load gate ran, not skipped). Fresh-clone
proof on the pushed head, cloned beside the qml-rig so the
gate binds: 118 ran, OK, 11 stated skips (the
mem-integration tests and the sibling-dependent classes —
they run in the super-tree). The fleet index row
(somacomarchy-plugins) moves to 0.4.8 in the same act —
WITNESS's act, not this build's.

## v0.4.9 — the output browser: the model's browser work, made visible (2026-12-03)

The browser lane (v0.4.6) receipts every act into the shared
log as a `tool` record — and until this build those records
were the only place the work existed. The operator had no
surface where the model's browser work could be WATCHED:
pages opened, text read, screenshots taken lived only as
JSONL. Founder order (2026-12-03): "and we need the output
browser for them as well" — them being the models working
through the Tessera harness. This build is the watching
surface. The lane itself is untouched: no broker change, no
wire change, no new act. The view consumes records.

### The consumption shape

```mermaid
flowchart LR
  LOG["shared log mem.jsonl<br/>kind:tool records<br/>(toolSurface browser-host)"] --> PROBE["bin/conversation-probe<br/>browserView block"]
  PROBE --> QML["Probe.qml<br/>browserActs + session fields"]
  QML --> TAB["Panel.qml Browser tab<br/>acts in order, images inline"]
  CAP["state dir / captures/<br/>screenshot PNGs"] -. "the record names the file;<br/>the probe joins the path" .-> TAB
```

- **Session, from the records' own parenting.** A browser
  session is the broker session's UUID: every dispatched
  call parents to it (`body.parent`). A call refused in
  the adapter before any session existed parents to its
  TURN id (`via: "adapter"`) and belongs to no session —
  the view does not invent one for it. The probe's jq pass
  takes the parent of the NEWEST session-parented tool
  record as the current session and renders that session's
  acts in log order; `sessions` counts the distinct
  session parents in the window so an older session's
  existence is stated, not hidden.
- **The window is named.** The probe reads the log's last
  2,000 lines (the thread read's own discipline, bounded
  like it). When the log runs longer, the block carries
  `windowBounded: true` and the tab says the session is
  read from a bounded window of the log — a session whose
  early acts fell outside the window shows its in-window
  acts, and the bound is on the face.
- **Each act, as itself.** `tool` (the closed eight),
  `gated` (the TOOL_SPEC sensitive pair — submit and
  fill_credentials — marked GATED on the row), `verdict`
  (ok / refused at the approval gate / refused-adapter /
  error), and a one-line `headline` composed from the
  record's own outcome: the opened URL and title, the read
  text's true length, the click/type targets (fill text
  and credential values never cross the seam — the lane's
  records carry selectors only, and the view shows what
  the record carries), the gate's refusal reason, the
  adapter's refusal words, the error's words. Reasons are
  capped at 200 chars in the probe.
- **Screenshots are pictures.** A screenshot outcome's
  `capture` names the file the broker saved under the
  conversation state dir's `captures/`; the lane stripped
  the base64 from the record, so the file is the only
  image there is. The probe joins the path (the record's
  named file only — the panel constructs no path), and the
  tab shows it inline in the forma 0.4.5 discipline:
  `file://` source with a per-act cache-bust (`?act=<record
  id>`, cache off), an unloadable image falling back to a
  line naming the file. Read text shows as text with the
  record's own bound: the lane caps the stored text at
  2,000 chars and states the page's true length beside it
  (`textChars`); when the two differ the tab says how much
  of the whole it is showing.
- **Read-only by construction.** The tab's face states it,
  gloss first: what this surface is (the model's browser
  work, made visible) is its premise line, and watching is
  all it does — the section carries no button, no process,
  no click handler; a suite test pins that. Driving stays
  the model's gated acts through the harness, approved in
  the Chat tab.
- **No session, no dressing.** With no session-parented
  record in the window the tab shows the empty state in
  the brief's words: "no browser session yet — the lane
  stands when the model first drives it".

### Fixtures and proof

- `tests/test_browser_view.py` (12 tests): the probe's
  assembly over hand-built logs in the lane's grammar — a
  pre-session adapter refusal (belongs to no session), an
  older session, then the current session carrying an
  open, a bounded read_text, a screenshot, a gate-refused
  submit, an approved gated fill_credentials (selectors
  only), an in-session adapter refusal and an error: the
  session chosen is the newest, the acts stand in order,
  verdicts and headlines exact, the capture path joined by
  the probe; the empty blocks for a turn-only log and for
  no log at all; the face's structural pins (tab, read-only
  section, empty-state words, image discipline).
- `tests/qml_browser_view_check.py` +
  `tests/test_browser_view_qml.py`: the rig render — a
  fixture state whose screenshot PNG is painted by Qt
  itself, the REAL probe run against it, Panel.qml loaded
  under the fleet qml-rig, the probe's own output fed
  through the panel Probe's `apply()`, the Browser tab
  seated: the session line names the session, the acts
  repeater counts 4 in order, and the screenshot delegate's
  Image reaches **Ready** with the per-act cache-bust
  riding its source. A second pass over an empty log shows
  the empty state standing and zero acts. The check caught
  two real defects on its first runs: a component-lifetime
  bug in the check itself, and a binding in the tab that
  read a field off a null record (bindings evaluate while
  invisible) — fixed in the panel.
- The fleet QML load gate stays green over the edited
  surfaces.

### Where the records were insufficient (named)

- **Pre-session adapter refusals are invisible here.** A
  call the adapter refused before a session existed (bad
  args, no broker) parents to its turn, and the session
  view cannot show it without inventing a session. It
  remains visible where it belongs: the turn's own thread
  record. The view states sessions by count, so the
  operator knows other browser records exist in the log.
- **No per-act duration.** The records carry one timestamp
  per act and no elapsed time; the view shows the stamp
  and does not fabricate a duration.
- **A screenshot whose file was cleaned** shows the
  fallback line naming the file — the record outlives its
  capture by design of the log; the view says the file,
  never a placeholder image.

### Honest remainders

- Rendering on the founder's box remains the acceptance
  grade; the rig proves the view renders the records, the
  box proves it renders HIS sessions.
- The view rides the probe's existing poll (the panel's
  Refresh cadence): a session's acts appear as the probe
  re-reads the log, not the instant the broker receipts
  them. For a watching surface that is the honest grain;
  a push channel is a different build and was not ordered.

**Ship:** feature commit 37e59a2 pushed to
SoMaCoSF/omarchy-conversation and verified by ls-remote
(`37e59a2…` at refs/heads/main). Suite on the final bytes:
131 tests green in the tree (118 at v0.4.8 + 13 new: the
browser-view assembly/face tests and the rig render test;
the QML load gate ran, not skipped). Fresh-clone proof on
the pushed head, cloned beside the qml-rig so the gate and
the render check bind: 131 ran, OK, 11 stated skips (the
mem-integration tests and the sibling-dependent classes —
they run in the super-tree). Two environment notes, graded
plainly: the suite's browser-lane end-to-end class builds
the crate in its setUp and refuses when cargo is not on
PATH — the identical two failures reproduce on the pristine
v0.4.8 tree in a bare shell, and with the toolchain on PATH
the class passes; and under full-suite load on this VM one
end-to-end lane test flaked once in each of the tree and
clone runs, passing standalone and in the final full runs
in both places. Neither is a regression of this build; both
predate it. The fleet index row (somacomarchy-plugins)
moves to 0.4.9 in the same act — WITNESS's act, not this
build's.

## v0.4.10 — the window-aware ask + the Infomarchy token tie-in (2026-12-03)

Two halves, one ask verb. The first half is the window
arithmetic (landed in this tree's working state ahead of this
build, recorded here with the version it ships in): the panel
setting is the operator's ceiling, never a promise the lane
can keep, so `bin/conversation-ask` does forma-chat's window
arithmetic BEFORE the send — the model card's stated capacity
(the model's whole context window) minus the estimated prompt
the ask actually sends (context block + history exchanges per
the depth setting + the ask, by the chars-per-token estimator)
minus a margin bounds the effective completion budget; the
budget `{setting, effective, capacity, promptEstimate,
threadEstimate}` rides the meta / done events and the ask
record; an ask whose prompt alone leaves less than the
completion floor refuses pre-send with the numbers named (the
thread's share named when the re-sent thread is the cause) and
no POST made; a server refusal after a send surfaces the
server's own words from its error body, never a bare
"HTTP Error 400: Bad Request". Fixtures: the window lane
(TestWindowClamp / TestWindowRefusal /
TestServerWordsSurface — the founder's box configuration,
8,192 setting + depth 8 against a 4,096 window).

The second half is the founder's phase-4 direction
(2026-12-03): token budgets and window pressure are the
tracker's business. Infomarchy incorporation phase 4
(SOM-DOC-11071) gives this verb the projection writer, forma's
shape copied per tree: on every completed ask,
`record_infomarchy_usage(model, usage, budget, surface)` folds
the lane's usage into the surface's own slice of the
cumulative ledger (`usage-ledger.json` in the conversation
state dir, one ledger keyed by surface; day-roll into
`recentDays` capped at 31; one session per local day with at
least one completed ask, v1 grain) and rewrites that surface's
projection whole, atomically (tmp + replace), in the pin
collector's `normalizeUsage` shape (pin 13cc1f9: name, ready,
limits, today/total prompts, sessions and tokens,
todayTokensByModel, modelUsage with the cache fields at 0 —
the lane reports none — modelSessions, recentDays,
usageStatusText, updatedAt, plus schemaVersion + id). Cache
fields are the named seam forma carries: if the lane ever
reports cache tokens, the writer must learn the fields.

```mermaid
flowchart LR
  ASK["conversation-ask<br/>completed ask (model, usage,<br/>budget, surface)"] --> LED["usage-ledger.json<br/>keyed by surface"]
  LED --> P1["somacomarchy-conversation-c-8b34.json<br/>Conversation · conversation"]
  LED --> P2["somacomarchy-conversation-draw.json<br/>Conversation · draw"]
  P1 --> DIR["$XDG_STATE_HOME/omarchy/agents/usage/"]
  P2 --> DIR
  DIR --> COL["Infomarchy collector<br/>agentsUsage → normalizeUsage"]
  COL --> CARD["USAGE & LIMITS card"]
```

- **Per-surface files.** The verb serves many surfaces, so
  the file id is `somacomarchy-conversation-<surface>` and
  the row name `Conversation · <surface>`. The collector keys
  each row by filename stem, capped at 32 chars; the prefix
  is 26, leaving 6 for the surface. A surface id that fits —
  and is filename-safe — rides whole (`draw` →
  `somacomarchy-conversation-draw`). A longer or unsafe id is
  shortened to its first character + `-` + the first 4 hex of
  the id's sha256, landing exactly on the cap
  (`conversation` → `somacomarchy-conversation-c-8b34`): the
  full surface still names the row and keys the ledger, and
  two distinct surfaces never silently share one file the way
  the collector's own truncation would collide them
  (`conversation` and a hypothetical `converge-x` both
  truncate to `somacomarchy-conversation-conver`).
- **Presence gate.** The write happens only when the tracker
  is seated — `~/.config/omarchy/plugins/nixfred.infomarchy`
  or `$XDG_STATE_HOME/infomarchy` exists. Absent, the ask is
  unaffected and the skip receipts on the ask record and the
  done event as `{written: false, reason: "tracker absent"}`;
  a lane reporting no usage receipts `"lane reported no
  usage"` the same way; a failed write receipts its OS error
  and never fails the ask.
- **Window pressure, carried per surface.** When the ask's
  budget knows capacity and promptEstimate, the projection's
  `limits[]` is one entry — `{"label": "WINDOW · <model>",
  "percent": round(promptEstimate/capacity, 4), "resetsAt":
  ""}` (normalizeUsageLimit at the pin keeps only
  label/title/percent/resetsAt; the percent is the prompt's
  share of the window, a window meter, not a subscription
  limit) — and `usageStatusText` is `last ask prompt
  ~<promptEstimate> of <capacity> window · answer budget
  <effective> · local lane totals, not subscription limits`
  (comma-formatted; the budget clause omitted when effective
  is None). The receipt gains `"pressure": {promptEstimate,
  capacity, effective}`. No capacity: `limits: []` and the
  totals-only status text (`local session totals from the
  Tessera lane; not subscription limits`).
- **Fixtures** (tests/test_conversation.py, the tree's
  idiom): TestInfomarchyUsage — the id rule pinned (short
  rides whole, long lands exactly on the cap, no truncation
  collision); completed fixture asks on TWO surfaces (the
  conversation default and a `draw:`-addressed turn through
  the decide env seam — the fleet discovery cannot see a
  second surface from this tree's layout, so the seam is
  stubbed and stated in the test) write TWO projection files
  with separate ledgers (a second conversation ask moves only
  its own file); absent tracker → no files, asks complete,
  skips receipted on event and record; no-capacity lane →
  totals-only projection. TestInfomarchyCollector — the REAL
  collector from the pin worktree (bun, collector-offline
  preload, forma's invocation pattern) reads both projections
  back as desk rows (names, per-model lifetime/today 1000)
  AND the pressure as mapped on the conversation row:
  limits[0].label `WINDOW · fake-model-1`, percent ≈
  promptEstimate/4096, and the row's usageStatusText equal to
  the projection's own. The collector test skips, stated,
  when bun or the pin worktree is absent.

**Ship:** feature commit a01a639 pushed to
SoMaCoSF/omarchy-conversation and verified by ls-remote
(`a01a639…` at refs/heads/main). Suite on the final bytes:
139 tests green in the tree (134 at the v0.4.10 baseline +
5 new: the id rule, the two-surface projections, the absent
tracker, the totals-only lane, and the real-collector
readback with pressure). Fresh-clone proof on the pushed
head: 139 ran, OK, 13 stated skips (the mem-integration
tests and the sibling-dependent classes — they run in the
super-tree; the five new tests run in the clone too, the
collector readback included, against the pin worktree).
Environment note, graded plainly: this VM's /tmp is a 512 MB
tmpfs that filled during the baseline run (one failure,
`No space left on device`, in an unrelated class); the
suites above ran with TMPDIR on the home filesystem and the
failure did not recur — the pristine baseline re-ran 134 OK
the same way before any edit. The fleet index row
(somacomarchy-plugins) moves to 0.4.10 in the same act —
WITNESS's act, not this build's.

## v0.4.11 — the Infomarchy record, record-first (2026-12-03)

One correction, one verb. The founder's ruling (2026-12-03):
the record is kept BY MODEL, for this and all models, at the
Infomarchy level whether or not the tracker plugin is seated
— a record that only exists when the desk is enabled is not
a record. On the founder's box `nixfred.infomarchy` is
DISABLED, so v0.4.10's presence gate meant asks there
recorded nothing at all.

- **The gate is gone.** `record_infomarchy_usage` in
  `bin/conversation-ask` no longer calls
  `infomarchy_present()` (the helper is deleted; it had no
  other caller): on every completed ask it ALWAYS folds the
  lane usage into the surface's slice of the cumulative
  ledger and ALWAYS rewrites that surface's projection file
  under `$XDG_STATE_HOME/omarchy/agents/usage/` (the write
  path still creates the agents-usage dir). Seating controls
  only readership — whether anything on the desk reads the
  file — never whether the record exists. The writer's
  header comment now states the record-first posture.
- **By model, verified.** The model argument still comes
  from the lane's card — `fetch_model_card(port)` →
  `card["id"]` in `main()` — and the per-surface ledger keys
  by that model, so `todayTokensByModel` / `modelUsage`
  carry every model the surface has run, with separated
  totals.
- **Receipts unchanged otherwise.** A lane reporting no
  usage receipts `lane reported no usage` without writing; a
  failed write receipts its OS reason; neither ever fails
  the ask.
- **Fixtures** (tests/test_conversation.py): the
  absent-tracker fixture is inverted — with NO tracker
  seated, both surfaces' projections are written with
  correct totals and `written: true` receipts on the events
  and the ask records. NEW `TestInfomarchyTwoModels`: two
  completed asks on ONE surface under two model ids
  (`fake-model-1` 700/300, `fake-model-2` 100/50) produce
  both keys in the surface's `todayTokensByModel`
  ({fake-model-1: 1000, fake-model-2: 150}) and
  `modelUsage`, and the REAL collector at the pin
  (~/workspace/harvest/infomarchy/pin-13cc1f9, the existing
  readback pattern) reads the row back with both model rows
  at their separated today/lifetime totals. The
  two-surfaces-two-projections fixture stays green.
- **Tree sweep** (bin/, excluding *.bk-* and __pycache__):
  the only other POST to /v1/chat/completions is
  `bin/conversation-lane`'s talk check — a bounded probe
  ("Reply with one word: ready", max_tokens 32), NOT a user
  ask, and it records no usage. `bin/conversation-browser`
  POSTs nothing itself; the browser lane's follow-up rounds
  ride `conversation-ask`'s own turn inside
  `run_browser_lane` (their `_usage2` is not folded
  separately — the completed ask records the first round's
  usage, as before). `bin/conversation-channel` issues its
  instruction through `bin/conversation-ask` (via
  channellib), so channel asks record exactly like panel
  asks. `bin/conversation-decide` POSTs nothing.

**Ship:** feature commit 260fa2c pushed to
SoMaCoSF/omarchy-conversation and verified by ls-remote
(`260fa2c…` at refs/heads/main). Suite on the final bytes:
140 tests in the tree (139 at the v0.4.10 baseline + 1 new,
the two-model fixture; the absent-tracker fixture was
rewritten in place) — 139 pass, ONE failure:
`TestBrowserViewRender.test_browser_tab_renders_the_session`
(the qml-rig render check, `tabSwitched: false`), graded
plainly as NOT this build's regression: the identical test
fails standalone on the pristine v0.4.10 tree (d97f625) on
this VM today, this build touches no QML, and the same test
PASSED inside the fresh-clone full run below. Fresh-clone
proof on the pushed head (cloned beside the qml-rig): 140
ran, OK, 11 stated skips (the mem-integration tests and the
sibling-dependent classes — they run in the super-tree; the
Infomarchy fixtures, both real-collector readbacks
included, run in the clone too, against the pin worktree).
Environment note: this VM's /tmp is a 512 MB tmpfs at 97%
full, so all suites above ran with TMPDIR on the home
filesystem (~/tmp-tmpdir); no ENOSPC failure recurred. The
fleet index row (somacomarchy-plugins) moves to 0.4.11 in
the same act — WITNESS's act, not this build's.

## v0.4.12 — the browser-lane follow-up round folds in (2026-12-03)

The gap, found by the v0.4.11 record-first sweep: a
browser-lane turn's follow-up round POSTs again through
`ask_streaming` / `ask_whole` inside `run_browser_lane`,
and its usage (`_usage2`) was discarded — only the turn's
first ask folded into the surface's Infomarchy projection.
Browser-lane turns therefore undercounted. The founder's
rule: the token record is kept by model for the whole ask
surface; a turn's follow-up round is part of that turn's
spend.

- **Accumulation, in the lane's own shape.**
  `run_browser_lane` now takes the first ask's usage
  (`first_usage`) and returns the turn total as a fifth
  value. A new helper, `_accumulate_usage(total, extra)`,
  sums numeric token counts key by key across the rounds
  (prompt / completion / total, and any other count the
  lane reports, under the lane's own key spellings); a
  round that reports no usage — or no count for a key —
  contributes nothing for it, never an invented number.
  The follow-up round's usage folds in the moment the
  round returns, even when its reply is empty (the spend
  happened). `main()` replaces the turn's `usage` with the
  accumulated total before the single
  `record_infomarchy_usage(model, usage, budget, surface)`
  call, so the projection, the receipt, and the done
  event's usage all carry the turn total, keyed by the
  turn's card model — every round rides the same lane and
  card, so no second model key is minted. The fold still
  happens exactly once per turn (one prompt counted);
  no new record shape: the ask record keeps its existing
  fields (`laneReplies` already carries each round's
  reply), and the Infomarchy receipt keeps its existing
  fields with the summed counts.
- **Fixture** (tests/test_conversation.py):
  `TestInfomarchyBrowserFollowup` — a stub browser lane at
  the ask's own `browserlib` import seam (present, one
  act-class `open` dispatch receipted; the real lane's
  end-to-end stays graded in test_browser_lane.py) drives
  a browser-host turn whose scripted lane reports 700/300
  (total 1000) on the first ask and a distinct 200/100
  (total 300) on the follow-up round. The browser-host
  projection folds the SUM as one turn: receipt and done
  event at 900 input / 400 output, `todayTotalTokens`
  1300, `todayTokensByModel {fake-model-1: 1300}`,
  `modelUsage` 900/400, `totalPrompts` 1, and the ask
  record's receipt matching with both rounds in
  `laneReplies`. The decide stub gains the
  `browser-host:` address prefix, in the `draw:` pattern.
  The existing Infomarchy fixtures stay green: absent
  tracker still writes, two-model readback (both keys,
  separated totals, real pin collector), and two surfaces
  two projections — all re-run in tree and clone below.

**Ship:** feature commit da19ce0 pushed to
SoMaCoSF/omarchy-conversation and verified by ls-remote
(`da19ce0…` at refs/heads/main). Suite on the final
bytes: 141 tests in the tree (140 at the v0.4.11 baseline
+ 1 new, the follow-up fixture) — 140 pass, ONE failure:
`TestBrowserViewRender.test_browser_tab_renders_the_session`
(the qml-rig render check), the known rig flake, graded
plainly as NOT this build's regression: it fails
standalone on the pristine v0.4.10 tree (d97f625), it
failed standalone again on this tree today, and this
build touches no QML. (In the fresh-clone run below it
skips, stated — no qml-rig sibling in the standalone
layout — rather than passing or failing.) One environment note, stated: the first tree
attempt ran without cargo on PATH and the browser-lane
end-to-end class failed in setUp (`cargo not found`, the
install verb's named refusal); re-run with
`~/.cargo/bin` on PATH, that class passes and only the
rig flake remains. Fresh-clone proof on the pushed head
(standalone clone under ~/tmp-tmpdir/clone-v0412): 141
ran, OK, 13 stated skips (the mem-integration tests and
the sibling-dependent classes — they run in the
super-tree; the Infomarchy fixtures, the new follow-up
fixture and both real-collector readbacks included, run
in the clone too, against the pin worktree). Environment
note: all suites ran with TMPDIR on the home filesystem
(~/tmp-tmpdir), per the standing discipline. The fleet
index row (somacomarchy-plugins) moves to 0.4.12 in the
same act — WITNESS's act, not this build's.
