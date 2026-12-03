import QtQuick
import Quickshell.Io

// Shared state probe for somacomarchy.conversation.
//
// Runs bin/conversation-probe on an interval and parses its single
// JSON status object: whether the Tessera server answers (and on
// what port, serving what model), this panel's own settings, and
// the conversation thread from the shared memory log. The QML
// never invents state — a field the probe could not read stays
// null and the surface says so.
//
// Path seam (UNVERIFIED in the real shell, same note as the
// Tessera probe): the script path is derived from this file's own
// URL via Qt.resolvedUrl, standard Quickshell behavior.
Item {
  id: root
  visible: false

  property int intervalSec: 15

  // Parsed probe output; null until the first probe lands.
  property var status: null
  // "unknown" | "down" | "serving"
  property string state: "unknown"
  property string error: ""

  readonly property string pluginDir: {
    var url = String(Qt.resolvedUrl("."))
    return url.replace(/^file:\/\//, "")
  }
  readonly property string probePath: pluginDir + "bin/conversation-probe"

  Process {
    id: probeProcess
    running: false
    command: [root.probePath]

    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: root.apply(text)
    }
  }

  Timer {
    interval: Math.max(5, root.intervalSec) * 1000
    running: true
    repeat: true
    onTriggered: root.refresh()
  }

  Component.onCompleted: refresh()

  function refresh() {
    if (!probeProcess.running) probeProcess.running = true
  }

  function apply(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (!parsed || typeof parsed !== "object") {
      root.error = "probe returned no readable status"
      root.state = "unknown"
      return
    }
    root.status = parsed
    root.error = parsed.error || ""
    root.state = parsed.server && parsed.server.up ? "serving" : "down"
  }

  // Convenience views over the raw status.
  readonly property var server: status && status.server ? status.server : null
  readonly property var models: server && server.models ? server.models : []
  readonly property string modelLabel: models.length > 0 ? String(models[0]) : ""
  readonly property int port: server && server.port ? Number(server.port) : 8080

  // This panel's settings, as persisted by bin/conversation-state
  // (defaults merged there). Null until the first probe lands; the
  // panel falls back to the documented defaults meanwhile.
  readonly property var settings: status && status.settings ? status.settings : null
  readonly property int maxTokens: settings && settings.maxTokens
    ? Number(settings.maxTokens) : 8192
  readonly property int historyDepth: settings && settings.historyDepth !== undefined
    && settings.historyDepth !== null ? Number(settings.historyDepth) : 8
  readonly property bool machineContext: !!(settings && settings.machineContext)
  readonly property bool expanded: !!(settings && settings.expanded)

  // Tab shell + Capture tab settings (v0.2.0, SOM-DOC-11031):
  // which tab the panel reopens on, the Capture tab's
  // preselected kind, and its folder override ("" = the
  // capture verb's computed default).
  readonly property string activeTab: settings && settings.activeTab
    ? String(settings.activeTab) : "chat"
  readonly property string captureKind: settings && settings.captureKind
    ? String(settings.captureKind) : "fullscreen"
  readonly property string captureDir: settings && settings.captureDir
    ? String(settings.captureDir) : ""

  // The thread: [{id, ts, prompt, reply, model, surface,
  // proposals}] from the shared memory log's ask records — it
  // persists across panel opens because the log does. Each
  // proposal carries its ran state from the thread's notes.
  readonly property var thread: status && Array.isArray(status.thread)
    ? status.thread : []
  readonly property int memCount: status ? Number(status.memCount || 0) : 0

  // Registered chat surfaces (§6a discovery, SOM-DOC-11042):
  // [{surface, displayName, modes, proposalKinds}] from the
  // probe's scan of the fleet's chat-surface.json files, plus
  // the selector's standing pick. The pick is the operator's
  // (persisted by bin/conversation-state as activeSurface);
  // `surfacePinned` is false until they have ever set it —
  // the distinction the decision seam's human decider reads.
  readonly property var surfaces: status && Array.isArray(status.surfaces)
    ? status.surfaces : []
  readonly property string activeSurface: status && status.surface
    && status.surface.active ? String(status.surface.active)
    : "conversation"
  readonly property bool surfacePinned: !!(status && status.surface
    && status.surface.pinned)

  // The Tessera lane's TALK verdict (forma 0.4.4's contract,
  // cached by bin/conversation-lane): "serving" only when a
  // real minimal exchange with the model returned an answer;
  // "unreachable-model" when health answers but the model
  // cannot be talked to; "down" with the reason; "unchecked"
  // until the first check runs. The probe's `state` above is
  // health-grade (the 15s poll); the lane verdict refreshes
  // on the operator's acts — panel open, Refresh, the Talk
  // check press — never on the poll timer, because the check
  // is a real model generation. Its age rides along.
  readonly property var lane: status && status.lane ? status.lane : null
  readonly property string laneState: lane && lane.state
    ? String(lane.state) : "unchecked"
  readonly property string laneModel: lane && lane.model
    ? String(lane.model) : ""
  readonly property string laneReason: lane && lane.reason
    ? String(lane.reason) : ""
  readonly property string laneRemedy: lane && lane.remedy
    ? String(lane.remedy) : ""
  readonly property var laneLog: lane && lane.log ? lane.log : null
  readonly property string laneLogLatest: laneLog && laneLog.latest
    ? String(laneLog.latest) : ""
  readonly property int laneLogErrors: laneLog
    ? Number(laneLog.errors || 0) : 0
  readonly property string laneCheckedAt: lane && lane.checkedAt
    ? String(lane.checkedAt) : ""
  readonly property var laneAgeSec: lane && lane.ageSec !== undefined
    ? lane.ageSec : null

  // The Witness channel standing (SOM-DOC-11064), from
  // bin/conversation-channel status via the probe: the file's
  // presence, the loop's state word, and the unanswered
  // WITNESS instruction ids the Sync press acts on.
  readonly property var channel: status && status.channel
    ? status.channel : null
  readonly property bool channelPresent: !!(channel && channel.present)
  readonly property string channelState: channel && channel.state
    ? String(channel.state) : "unknown"
  readonly property var channelPending: channel
    && Array.isArray(channel.pending) ? channel.pending : []
  readonly property string channelReason: channel && channel.reason
    ? String(channel.reason) : ""

  // The output browser's feed (v0.4.9): the most recent
  // browser session's acts, assembled by the probe from the
  // lane's own tool records in the shared log — the session
  // the Browser tab renders. `present` is false until a
  // session exists; the tab's empty state says so, in the
  // brief's words, and never dresses a demo as a session.
  readonly property var browserView: status && status.browserView
    ? status.browserView : null
  readonly property bool browserSessionPresent: !!(
    browserView && browserView.present)
  readonly property string browserSessionId: browserView
    && browserView.session ? String(browserView.session) : ""
  readonly property int browserSessionCount: browserView
    ? Number(browserView.sessions || 0) : 0
  readonly property bool browserWindowBounded: !!(
    browserView && browserView.windowBounded)
  readonly property var browserActs: browserView
    && Array.isArray(browserView.acts) ? browserView.acts : []

  // The crank's working state: the last sync's typed report
  // (bin/conversation-channel sync prints one JSON object)
  // and whether a sync or a lane check is in flight.
  property var channelSyncResult: null
  property bool channelSyncRunning: false
  property bool laneCheckRunning: false

  readonly property string lanePath: pluginDir + "bin/conversation-lane"
  readonly property string channelPath: pluginDir
    + "bin/conversation-channel"

  Process {
    id: laneProcess
    running: false
    command: [root.lanePath, "check"]

    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.laneCheckRunning = false
        root.refresh()
      }
    }
    onRunningChanged: if (!running && root.laneCheckRunning) {
      root.laneCheckRunning = false
      root.refresh()
    }
  }

  Process {
    id: channelSyncProcess
    running: false
    command: [root.channelPath, "sync"]

    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        root.channelSyncRunning = false
        var parsed = null
        try {
          parsed = JSON.parse(String(text || ""))
        } catch (e) {
          parsed = null
        }
        root.channelSyncResult = parsed
          || { "error": "the channel sync returned no readable report" }
        root.refresh()
      }
    }
    onRunningChanged: if (!running && root.channelSyncRunning) {
      root.channelSyncRunning = false
      root.refresh()
    }
  }

  // One talk check, on the operator's act. The verdict lands
  // in the lane cache; the refresh that follows shows it.
  function runLaneCheck() {
    if (!laneProcess.running) {
      laneCheckRunning = true
      laneProcess.running = true
    }
  }

  // One channel round, on the operator's press: inject the
  // oldest unanswered WITNESS turn, issue it to the host
  // agent, write the reply back as the TESSERA turn. The
  // same verb the preflight hand-off invokes — one loop,
  // two handles, never a fork of the state.
  function runChannelSync() {
    if (!channelSyncProcess.running) {
      channelSyncRunning = true
      channelSyncProcess.running = true
    }
  }
}
