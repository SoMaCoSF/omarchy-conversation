<!-- SOM-DOC-11038 | named excerpts of SOM-DOC-11018 for the
     Docs seat of somacomarchy.conversation | SoMaCoSF -->

# The chat contract — sections this panel implements

Named excerpts from the native chat call contract
(SOM-DOC-11018, canonical at
`~/workspace/omarchy-plugin/CHAT-CONTRACT.md`), shipped in
this tree for the panel's Docs seat (Panel Standard
SOM-DOC-11033, DC1). The excerpts are verbatim. Where an
excerpt and the canonical file differ, the canonical file
governs; this file is re-excerpted when the contract sections
below change, and says so on its face rather than pretending
to be the contract.

This panel's standing under the contract: it is the
standalone embedding (§6(a) of the canonical) — the talk surface
itself. Its context assembly is bin/conversation-ask (recent
thread exchanges + the imbuuid-mem context block, §2's adapter
law applied to the fleet memory), its thread is the shared
log (§4's envelope over the Tessera harness log), and its
serving is §5 unchanged.

## 1 · Surface registration

A host plugin that offers a chat declares, in a
`chat-surface.json` at its plugin root (and, until that file
exists, in its build record — forma's registration is in
`bin/forma-chat`'s header and the SOM-DOC-11018 section of
its BUILD.md):

```json
{
  "surface": "forma",
  "displayName": "Forma",
  "adapter": "bin/forma-chat context",
  "modes": ["surface"],
  "threadKey": "forma",
  "proposalKinds": ["pipe-script", "run", "geometry"]
}
```

Fields: `surface` (the id, a slug, unique in the fleet),
`displayName`, `adapter` (the host bin verb that emits the
context block), `modes` (the host's context modes, §2),
`threadKey` (the value written to `body.surface` on every
thread record), `proposalKinds` (the host's vocabulary, §3).
Registration is a declaration, not a negotiation: a surface
that is not registered does not get spoken into.

---

## 2 · The context adapter

Interface: given `{mode, thread tail, host state}`, emit ONE
context block (text) that turn assembly places in the messages
as a system message, after the surface system prompt and
before the thread history. The adapter is a separable piece of
the host's chat bin (forma: `build_context()` in
`bin/forma-chat`, also runnable standalone as
`forma-chat context`); it is the ONLY component that decides
what the model learns about the surface.

Rules:

- **The host's privacy law governs the adapter.** An adapter
  may emit LESS than its surface knows, never more than its
  rules allow. The adapter is where that law is enforced, and
  a host with a restrictive law tests it (RYD's counts-only
  assertion is the precedent).
- **Emissions are a closed list**, stated in the host's build
  record. Anything not on the list does not cross, even if the
  state dir happens to hold it.
- **Modes are the host's to define** (minimum one). A mode is
  a named context posture, selectable in the embedding as a
  panel control.
- Receipts over recollection: where the surface produces
  measured artifacts (run envelopes, probe counts), the
  adapter emits those, reduced to verdict lines — never a
  summary the host invented.

Worked examples:

- **RYD, mode `ask` (the restrictive pole).** Context = the
  system prompt + the probe's COUNTS + the person's current
  message. No thread history is sent, ever, even
  mid-conversation: a prior turn's words cannot carry a name,
  a broker, or an identifier into a counts-only context
  because they are not in it. Mode `drive` adds the engine's
  recap + thread history (local data, local model, loopback).
- **Forma, mode `surface` (the closed-list pole).** Context =
  the installed engine's version + pin standing, the panel's
  current script (editor content passed by the panel, else
  the latest run's script), and the latest three run receipts
  from `state/runs/` reduced to verdict lines (subcommand,
  ok/exit, ms, outputs, and the measured lines forma's
  `--json` carries: watertight / non-manifold / genus /
  volume / bbox). The adapter reads no settings file, no
  other plugin's state, no memory store.

---

## 4 · Thread persistence

Threads are keyed by surface and persisted per surface as an
append-only JSONL file in the host's state dir (forma:
`chat-thread.jsonl`; RYD: the same name in its state dir).
Records are the **imbuuid-mem envelope** — `{id, idStatus:
"PROVISIONAL", ts, kind, summary, body}` — with:

- `kind: "conversation"` for exchanges; `body` carries
  `{surface: <threadKey>, mode, model, prompt, reply,
  proposals}`.
- `kind: "note"` for system notes (run results, applied
  markers); `body` carries `{surface, text, ranFor/appliedFor,
  index, exit}`.
- IDs are PROVISIONAL IMBUUID-shaped, minted locally from
  os.urandom — they key the local log only and claim no
  substrate authority (the fleet's standing posture).

Reads are per-line tolerant (one corrupt line never blanks a
thread — the v0.10.0 lesson). Because the shape is the
imbuuid-mem record shape and `body.surface` names the source,
a surface's thread imports into the fleet memory store
through imbuuid-mem's existing `mem-import` (kind
`conversation` and `note` are seed kinds; source resolves from
`body.surface`) — that is the "persisted via the imbuuid-mem
kinds" path: the store is the fleet's memory, the thread file
is the surface's own log, and import is the bridge, run when
the operator (or a future cadence) chooses.

---

## 5 · The serving contract (shared, unchanged)

Every instance speaks to the same local endpoint the fleet
already uses: the port file in the tessera state dir
(`$TESSERA_STATE_DIR/port`, 8080 when absent), the model from
`GET /v1/models` (never invented), `POST /v1/chat/completions`
streamed (SSE) with one non-streaming retry, reply = content
falling back to reasoning_content. Turn output to the
embedding is the conversation harness's JSON-lines events:
`meta / delta / done / error`. Settings (max tokens, history
depth, mode) are panel controls persisted by the host panel —
panel law, no file editing.

---

## 9 · The decision seam — this panel's part (pointer)

The contract's §9 (addendum, SOM-DOC-11029) names this panel
as the decision seam's first consumer, with `surface-route`
as its first decision class, worked end to end in §9.4 of the
canonical: option set = the registered surfaces, decider
order rule -> typed -> human, safeDefault `conversation`,
every decision receipted into the thread. That class is
DESIGN today — no decider is wired in this build — and the
worked example lives in the canonical §9.4 and in this tree's
BUILD.md pointer (SOM-DOC-11029 section). It is named here so
the Docs seat does not present the contract as smaller than
it is.

