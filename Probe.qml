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
}
