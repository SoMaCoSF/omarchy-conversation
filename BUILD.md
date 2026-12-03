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
- Not pushed, not published, no device touched. The dist zip is
  a local package for Sam's install call.
