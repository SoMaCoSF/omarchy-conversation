// Ghost Catalog: SOM-DOC-11005 | somacomarchy.conversation | SoMaCoSF
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons

// somacomarchy.conversation panel: the talk surface for the local
// Tessera model, split out of the Tessera installer/control panel
// (founder directive, 2026-12-02: "fix the conversation UX
// altogether and make it its own panel").
//
// The shell contract, mirrored from the estate's other panels: a
// panel entry point is an Item exposing open(payloadJson) and
// close(), and the Item must own its own FloatingWindow; a
// user-initiated window close is reported back through the
// injected `shell` facade so the host's open-state stays
// consistent.
//
// What this panel does differently from the control panel's
// Conversation section:
//   - Thread-aware asks: bin/conversation-ask sends the recent
//     exchanges from the shared memory log as prior messages, so
//     the model sees the conversation and "keep going" continues
//     it. The depth is a Settings control below, not a constant.
//   - Streamed replies: the ask streams (the endpoint documents
//     streaming; see BUILD.md), and the reply grows in the thread
//     as it is generated instead of landing all at once.
//   - Settings are panel controls (founder law, same directive):
//     max tokens, history depth, machine context — persisted by
//     bin/conversation-state, written by this panel. No file
//     editing, ever.
// This panel starts nothing: the server lifecycle belongs to the
// Tessera panel. When the server is down this panel says so and
// names the route to start it; it never fails silently.
//
// Tabs (v0.2.0, SOM-DOC-11031): the panel is a capability seat
// in the Imbue grammar — tabs carry capabilities, each tab
// declaring its own controls, its own records and its own
// state (see BUILD.md for the tab contract). Chat is the first
// tab; Capture is the second: screen captures through the
// stack's own Omasnap route into a captures folder, one
// imbuuid-mem record per capture. The loaded model is
// text-only — a capture is the human's artifact, never
// something the panel pretends the model can see.
//
// State and Docs (v0.3.0, SOM-DOC-11038; Panel Standard
// SOM-DOC-11033): the State tab renders this panel's own
// truth from its own verbs (bin/conversation-status; serve
// health from the probe) and hosts the Updates group — the
// in-panel Update button of the fleet update contract
// (SOM-DOC-11016): Check grades the build, Update lands it,
// one verdict line. The Docs tab reads the files this tree
// ships (bin/conversation-docs) — plain text, honestly: the
// source's own line breaks carry the structure.
//
// Surfaces and decisions (v0.4.0, SOM-DOC-11042): the Chat
// tab carries the surface selector (§6a of the chat
// contract): the registered surfaces discovered by the
// probe, the pick persisted as a panel control. Each ask is
// routed by bin/conversation-decide (the decision seam,
// §9 — rule, then the typed stub, then the selector's pick,
// then the safe default; every decision receipted into the
// thread and the State tab's verdicts) and assembled by
// bin/conversation-context (the adapter seam, §2). Replies
// may carry typed proposals (§3): they render as cards
// under the reply, and a card's Run tap — the person's act,
// never the model's — executes through
// bin/conversation-proposal for this surface's own kinds.
//
// The Browser tab (v0.4.9) is the output browser: the
// model's browser work, made visible. The browser lane
// (v0.4.6) receipts every act into the shared log as a
// tool record; until this tab those records were the only
// place the work existed. The probe assembles the most
// recent session's acts (its browserView block) and this
// tab renders them in order — screenshots as pictures,
// read text as text, gated acts marked, refusals and gate
// events as themselves. The tab is read-only by
// construction: it holds no control that sends a browser
// act. Driving stays the model's gated acts through the
// harness, approved in the Chat tab.
Item {
  id: root

  property var settings: ({})

  // Host-injected by the panel Loader (shell.pluginShellFor
  // facade): summon/hide/toggle scoped to this plugin.
  property var shell: null
  property bool closingFromHost: false

  readonly property bool opened: window.visible
  property string notice: ""

  readonly property string pluginDir: {
    var url = String(Qt.resolvedUrl("."))
    return url.replace(/^file:\/\//, "")
  }
  readonly property string askPath: pluginDir + "bin/conversation-ask"
  readonly property string proposalPath: pluginDir + "bin/conversation-proposal"
  readonly property string statePath: pluginDir + "bin/conversation-state"
  readonly property string capturePath: pluginDir + "bin/conversation-capture"
  readonly property string statusPath: pluginDir + "bin/conversation-status"
  readonly property string updateCheckPath: pluginDir + "bin/conversation-update-check"
  readonly property string updatePath: pluginDir + "bin/conversation-update"
  readonly property string docsPath: pluginDir + "bin/conversation-docs"

  // Working copies of the panel settings, loaded once from the
  // probe (which reads bin/conversation-state) and persisted on
  // every change. The ask script reads the persisted file itself,
  // so what the controls show is what the ask uses.
  property bool settingsLoaded: false
  property int maxTokens: 8192
  property int historyDepth: 8
  property bool machineContext: false
  property bool expanded: false

  // Tab shell state (v0.2.0): the active tab and the Capture
  // tab's working state. Both persist through the same state
  // verb as every other setting — the panel remembers how it
  // was left.
  property string activeTab: "chat"
  property string captureKindSel: "fullscreen"
  property var captureStatus: null
  property bool captureBusy: false
  property string captureNotice: ""
  property string captureDirField: ""
  property bool captureDirFieldLoaded: false

  readonly property var captureKinds: ["fullscreen", "region",
    "windows", "smart", "scroll"]
  readonly property var captureList: captureStatus
    && Array.isArray(captureStatus.captures)
    ? captureStatus.captures : []
  readonly property var captureTool: captureStatus
    && captureStatus.tool ? captureStatus.tool : null

  // State tab working state (v0.3.0): the status verb's JSON,
  // the last update check (the contract's typed object, from
  // the check verb or the copy the status verb read back), the
  // apply verdict line, and the Docs seat's list + open doc.
  property var stateStatus: null
  property var updateCheck: null
  property bool updateBusy: false
  property string updateVerdict: ""
  property var docsList: []
  property string docsCurrent: ""
  property string docsText: ""

  readonly property var stIdentity: stateStatus
    && stateStatus.identity ? stateStatus.identity : null
  readonly property var stFootprint: stateStatus
    && stateStatus.footprint ? stateStatus.footprint : null
  readonly property var stContents: stFootprint
    && Array.isArray(stFootprint.contents)
    ? stFootprint.contents : []
  readonly property var stRecords: stateStatus
    && stateStatus.records ? stateStatus.records : null
  readonly property var stThread: stRecords && stRecords.thread
    ? stRecords.thread : null
  readonly property var stMem: stRecords && stRecords.mem
    ? stRecords.mem : null
  readonly property var stKinds: stMem && Array.isArray(stMem.kinds)
    ? stMem.kinds : []
  readonly property var stVerdicts: stateStatus
    && Array.isArray(stateStatus.verdicts)
    ? stateStatus.verdicts : []

  // The update contract's state, from the freshest check this
  // panel holds. "" until a check has run or been read back.
  function updateState() {
    return root.updateCheck
      ? String(root.updateCheck.state || "unknown") : ""
  }

  function updateComponent() {
    if (root.updateCheck && Array.isArray(root.updateCheck.components)
        && root.updateCheck.components.length > 0)
      return root.updateCheck.components[0]
    return null
  }

  // The contract's gloss-first readout (SOM-DOC-11016 §4), one
  // line for the component this panel carries.
  function updateGloss() {
    var comp = root.updateComponent()
    if (!comp) return "Not checked yet — Check grades this build "
      + "against the published repo."
    var cur = comp.current && comp.current.version
      ? String(comp.current.version) : "?"
    var up = comp.upstream && comp.upstream.version
      ? String(comp.upstream.version) : null
    switch (root.updateState()) {
      case "current": return "Up to date (" + cur + ")"
      case "available": return "Update available: " + cur
        + " → " + (up || "?")
      case "ahead": return "This build (" + cur + ") is ahead of "
        + "the published " + (up || "?") + " — nothing to install"
      default: return "Could not check — "
        + String(comp.reason || "no reason was given")
    }
  }

  // The in-flight ask: the question lands in the thread the moment
  // it is asked, with a live slot the streamed reply fills — never
  // "asked, heard nothing" again.
  property var pendingAsk: null
  property string liveReply: ""
  property int askElapsed: 0

  // Surface routing (v0.4.0): the selector's working copy
  // (persisted through bin/conversation-state as
  // activeSurface), the last ask's route as the decide verb
  // reported it in the meta event (data, not prose — §9.5),
  // and the proposal tap's last outcome line.
  property string activeSurface: "conversation"
  property var routedInfo: null
  property string proposalNotice: ""

  readonly property var threadModel: {
    var m = probe.thread.slice()
    // Proposal cards need their record's id and surface at
    // tap time; both ride the item here, where the model is
    // assembled, rather than being re-derived in delegates.
    for (var i = 0; i < m.length; i++) {
      var item = m[i]
      var copy = {}
      for (var key in item) copy[key] = item[key]
      var props = []
      var raw = item.proposals || []
      for (var j = 0; j < raw.length; j++) {
        var p = {}
        for (var pk in raw[j]) p[pk] = raw[j][pk]
        p.recordId = item.id || ""
        p.recordSurface = item.surface || "conversation"
        props.push(p)
      }
      copy.proposals = props
      m[i] = copy
    }
    if (pendingAsk) m.push({ prompt: pendingAsk.prompt,
                             reply: liveReply,
                             pending: true,
                             failed: pendingAsk.failed === true,
                             ts: "", model: "", proposals: [] })
    return m
  }

  Timer {
    interval: 1000
    repeat: true
    running: root.pendingAsk !== null
    onTriggered: root.askElapsed = root.askElapsed + 1
  }

  function open(payloadJson) {
    window.visible = true
    probe.refresh()
    refreshCaptureStatus()
  }

  // Host-initiated close (`shell hide`): flip visibility without
  // notifying the host back; it already knows.
  function close() {
    closingFromHost = true
    window.visible = false
    closingFromHost = false
  }

  // User-initiated close (window chrome / Esc): tell the shell so
  // its open-state map stays consistent.
  function requestClose() {
    if (shell && typeof shell.hide === "function")
      shell.hide("somacomarchy.conversation")
    else window.visible = false
  }

  function applySettings() {
    if (settingsLoaded || !probe.settings) return
    settingsLoaded = true
    maxTokens = probe.maxTokens
    historyDepth = probe.historyDepth
    machineContext = probe.machineContext
    expanded = probe.expanded
    activeTab = probe.activeTab
    captureKindSel = probe.captureKind
    if (!captureDirFieldLoaded) {
      captureDirFieldLoaded = true
      captureDirField = probe.captureDir
    }
    activeSurface = probe.activeSurface
    // A panel left on the State or Docs tab reopens on it:
    // load that tab's surface once the settings land.
    if (activeTab === "state") root.refreshState()
    if (activeTab === "docs" && root.docsList.length === 0)
      root.loadDocs()
  }

  function selectTab(name) {
    if (root.activeTab === name) return
    root.activeTab = name
    root.saveSetting("activeTab", name)
    if (name === "capture") root.refreshCaptureStatus()
    if (name === "state") root.refreshState()
    if (name === "docs" && root.docsList.length === 0) root.loadDocs()
  }

  // The surface selector's pick is a panel control like
  // every other: persisted by the state verb, and it is the
  // decision seam's human decider — the decide verb reads
  // the persisted value (and its presence) at ask time.
  function selectSurface(id) {
    if (root.activeSurface === id) return
    root.activeSurface = id
    root.saveSetting("activeSurface", id)
  }

  // A proposal card's tap: the person's act, executed by
  // this panel's own proposal verb, which re-derives the
  // proposal from the thread record — the panel's copy of
  // the card is never what runs.
  function runProposal(recordId, index) {
    if (proposalProcess.running || !recordId) return
    root.proposalNotice = ""
    proposalProcess.command = [proposalPath, "run", recordId,
      String(index)]
    proposalProcess.running = true
  }

  function onProposalDone(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (!parsed)
      root.proposalNotice = "the proposal verb returned nothing readable"
    else if (parsed.ok)
      root.proposalNotice = String(parsed.note || "the proposal ran")
    else
      root.proposalNotice = String(parsed.reason
        || "the proposal was refused")
    probe.refresh()
  }

  function refreshState() {
    if (!statusProcess.running) statusProcess.running = true
  }

  function onStateStatus(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (!parsed || typeof parsed !== "object") return
    root.stateStatus = parsed
    // Adopt the persisted check until a fresher one runs, so
    // the identity block can state the update standing.
    if (!root.updateCheck && parsed.update)
      root.updateCheck = parsed.update
  }

  function runUpdateCheck() {
    if (!updateCheckProcess.running) updateCheckProcess.running = true
  }

  function onUpdateCheck(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (parsed && typeof parsed === "object")
      root.updateCheck = parsed
    root.refreshState()
  }

  function runUpdate() {
    // The contract's gate, enforced in the panel as well as
    // the verb: Update acts only on `available`.
    if (updateProcess.running
        || root.updateState() !== "available") return
    root.updateBusy = true
    root.updateVerdict = ""
    updateProcess.running = true
  }

  function onUpdateDone(output) {
    root.updateBusy = false
    var lines = String(output || "").split("\n")
    for (var i = lines.length - 1; i >= 0; i--) {
      if (lines[i].indexOf("verdict:") === 0) {
        root.updateVerdict = lines[i]
        break
      }
    }
    if (root.updateVerdict === "")
      root.updateVerdict = "the update verb returned no verdict"
    // The standing changed (or was refused): re-grade and
    // re-render from the verbs, never from the panel's guess.
    root.runUpdateCheck()
  }

  function loadDocs() {
    if (!docsListProcess.running) docsListProcess.running = true
  }

  function onDocsList(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (parsed && Array.isArray(parsed.docs))
      root.docsList = parsed.docs
  }

  function readDoc(id) {
    root.docsCurrent = id
    root.docsText = ""
    docsReadProcess.command = [docsPath, "read", id]
    docsReadProcess.running = true
  }

  function onDocRead(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (parsed && parsed.text !== undefined)
      root.docsText = String(parsed.text)
    else if (parsed && parsed.error)
      root.docsText = String(parsed.error)
  }

  function selectCaptureKind(kind) {
    root.captureKindSel = kind
    root.saveSetting("captureKind", kind)
  }

  function refreshCaptureStatus() {
    if (!captureStatusProcess.running)
      captureStatusProcess.running = true
  }

  function onCaptureStatus(output) {
    var parsed = null
    try {
      parsed = JSON.parse(String(output || ""))
    } catch (e) {
      parsed = null
    }
    if (parsed && typeof parsed === "object") root.captureStatus = parsed
  }

  function runCapture() {
    if (captureProcess.running) return
    root.captureBusy = true
    root.captureNotice = ""
    captureProcess.command = [capturePath, "capture", root.captureKindSel]
    captureProcess.running = true
  }

  function onCaptureDone(output) {
    root.captureBusy = false
    var result = null
    try {
      result = JSON.parse(String(output || ""))
    } catch (e) {
      result = null
    }
    if (!result) {
      root.captureNotice = "the capture verb returned nothing readable"
    } else if (result.ok && result.capture) {
      root.captureNotice = "saved " + String(result.capture.name || "")
        + (result.capture.recordId
           ? "  ·  record " + String(result.capture.recordId)
           : "  ·  " + String(result.recordNote
                              || "kept as a file only"))
    } else {
      root.captureNotice = String(result.reason || "the capture failed")
    }
    root.refreshCaptureStatus()
  }

  function saveSetting(key, value) {
    stateProcess.command = [statePath, "set", key, String(value)]
    stateProcess.running = true
  }

  function ask() {
    var prompt = promptField.text.trim()
    if (prompt === "" || askProcess.running) return
    if (probe.state !== "serving") {
      root.notice = "the server is not running — start it from the Tessera panel first"
      return
    }
    root.pendingAsk = { prompt: prompt, failed: false }
    root.liveReply = ""
    root.askElapsed = 0
    root.notice = ""
    root.routedInfo = null
    root.proposalNotice = ""
    promptField.text = ""
    askProcess.command = [askPath, prompt]
    askProcess.running = true
  }

  // One JSON-lines event from bin/conversation-ask (see its
  // header): meta, delta, done, error.
  function onAskEvent(line) {
    var ev = null
    try {
      ev = JSON.parse(String(line || ""))
    } catch (e) {
      ev = null
    }
    if (!ev || !ev.event) return
    if (ev.event === "meta") {
      // The route, as data (§9.5): the caption under the
      // composer renders it; the panel adds no prose of its
      // own about the decision.
      if (ev.route) root.routedInfo = ev.route
    } else if (ev.event === "delta") {
      root.liveReply = root.liveReply + String(ev.text || "")
    } else if (ev.event === "done") {
      root.liveReply = String(ev.reply || root.liveReply)
      root.pendingAsk = null
      probe.refresh()
    } else if (ev.event === "error") {
      // The failure stays in the thread, in the slot the reply
      // would have filled — visible, not silent, and honestly not
      // a log record (the thread reload would drop it, so the
      // pending slot is kept until the next ask).
      root.liveReply = String(ev.message || "the ask failed")
      if (root.pendingAsk) root.pendingAsk.failed = true
    }
  }

  Probe {
    id: probe
    objectName: "probe"
    intervalSec: 15
    onStatusChanged: root.applySettings()
  }

  // Opening the panel runs one talk check, so the lane
  // verdict the header carries is fresh from the operator's
  // own act (the check is a real model generation; it never
  // rides the probe's poll timer).
  Component.onCompleted: probe.runLaneCheck()

  Process {
    id: askProcess
    running: false
    stdout: SplitParser {
      onRead: function (line) { root.onAskEvent(line) }
    }
    onRunningChanged: {
      // A process that ends without a done/error event (killed,
      // crashed) must not leave a forever-pending slot.
      if (!running && root.pendingAsk && !root.pendingAsk.failed
          && root.liveReply === "") {
        root.liveReply = "the ask ended without an answer — see the Tessera panel's serve log"
        root.pendingAsk.failed = true
      }
    }
  }

  Process {
    id: stateProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: probe.refresh()
    }
  }

  Process {
    id: captureStatusProcess
    running: false
    command: [root.capturePath, "status"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onCaptureStatus(text) }
    }
  }

  Process {
    id: statusProcess
    running: false
    command: [root.statusPath]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onStateStatus(text) }
    }
  }

  Process {
    id: updateCheckProcess
    running: false
    command: [root.updateCheckPath]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onUpdateCheck(text) }
    }
  }

  Process {
    id: updateProcess
    running: false
    command: [root.updatePath]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onUpdateDone(text) }
    }
    onRunningChanged: {
      // A verb that dies without output must not leave the
      // Updates group busy forever.
      if (!running && root.updateBusy) {
        root.updateBusy = false
        if (root.updateVerdict === "")
          root.updateVerdict = "the update ended without a verdict"
      }
    }
  }

  Process {
    id: docsListProcess
    running: false
    command: [root.docsPath, "list"]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onDocsList(text) }
    }
  }

  Process {
    id: docsReadProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onDocRead(text) }
    }
  }

  Process {
    id: captureProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onCaptureDone(text) }
    }
    onRunningChanged: {
      // A capture process that dies without output must not
      // leave the tab busy forever.
      if (!running && root.captureBusy) {
        root.captureBusy = false
        if (root.captureNotice === "")
          root.captureNotice = "the capture ended without a result"
        root.refreshCaptureStatus()
      }
    }
  }

  // A proposal card's tap runs here (bin/conversation-
  // proposal). The verb prints one JSON object; the outcome
  // line lands under the composer and the thread refreshes,
  // so the card shows its ran state from the log's notes.
  Process {
    id: proposalProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) { root.onProposalDone(text) }
    }
  }

  FloatingWindow {
    id: window
    title: "Conversation"
    color: Color.popups.background
    implicitWidth: Math.min(root.expanded ? 860 : 620,
      Screen.width > 0 ? Screen.width - 40 : 620)
    implicitHeight: Math.min(root.expanded ? 900 : 700,
      Screen.height > 0 ? Screen.height - 60 : 700)
    visible: false

    onVisibleChanged: {
      if (!visible && !root.closingFromHost) root.requestClose()
    }

    Rectangle {
      anchors.fill: parent
      color: Color.popups.background
      radius: Style.cornerRadius
      focus: true
      Keys.onEscapePressed: root.requestClose()

      Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: Style.space(16)
        contentWidth: width
        contentHeight: panelCol.implicitHeight
        clip: true
        interactive: contentHeight > height
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
          id: panelCol
          width: flick.width
          spacing: Style.space(10)

          RowLayout {
            Layout.fillWidth: true
            spacing: Style.space(8)

            // The Imbue hex mark: gold means live/active in
            // estate grammar — here, the server answering.
            Canvas {
              id: hexMark
              width: 22
              height: 22
              property bool live: probe.state === "serving"
              onLiveChanged: requestPaint()
              onPaint: {
                var ctx = getContext("2d")
                ctx.reset()
                var w = width, h = height, cx = w / 2, cy = h / 2
                var r = Math.min(w, h) / 2 - 1
                ctx.beginPath()
                for (var i = 0; i < 6; i++) {
                  var a = Math.PI / 3 * i - Math.PI / 2
                  var x = cx + r * Math.cos(a), y = cy + r * Math.sin(a)
                  if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
                }
                ctx.closePath()
                ctx.fillStyle = live ? "#C9A227"
                  : Qt.darker(Color.foreground, 1.8)
                ctx.fill()
              }
            }

            Text {
              text: "Conversation"
              color: Color.foreground
              font.pixelSize: Style.font.title || Style.font.body
              font.bold: true
            }

            Text {
              Layout.fillWidth: true
              text: probe.state === "serving"
                ? (probe.modelLabel || "model") + "  ·  :" + probe.port
                  + "  ·  talk " + (probe.laneState === "serving"
                      ? "serving"
                      : probe.laneState === "unreachable-model"
                        ? "unreachable — the model does not answer"
                        : probe.laneState === "down" ? "down"
                        : "unchecked")
                : probe.state === "down" ? "server down" : "checking…"
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.caption
            }

            Button {
              text: root.expanded ? "Shrink" : "Expand"
              onClicked: {
                root.expanded = !root.expanded
                root.saveSetting("expanded", root.expanded)
              }
            }

            Button {
              text: "Refresh"
              onClicked: {
                probe.runLaneCheck()
                probe.refresh()
              }
            }
          }

          // The premise, gloss first: what this panel IS for.
          Text {
            Layout.fillWidth: true
            text: "This panel is how instructions reach the agent on this box: "
              + "ask here, and Witness instructions arrive through the channel "
              + "in the Chat tab — the loop that teaches the box agent its work."
            color: Color.foreground
            font.pixelSize: Style.font.caption
            wrapMode: Text.Wrap
          }

          Text {
            Layout.fillWidth: true
            text: "Open this panel: click the chat widget in the bar, "
              + "or run omarchy-shell somacomarchy.conversation open, "
              + "or omarchy-shell shell toggle somacomarchy.conversation"
            color: Qt.darker(Color.foreground, 1.6)
            font.pixelSize: Style.font.caption
            wrapMode: Text.Wrap
          }

          // The tab bar: tabs are capability seats (BUILD.md,
          // SOM-DOC-11031). The active tab persists, so the
          // panel reopens where it was left.
          RowLayout {
            Layout.fillWidth: true
            spacing: Style.space(6)

            Button {
              text: "Chat"
              font.bold: root.activeTab === "chat"
              onClicked: root.selectTab("chat")
            }

            Button {
              text: "Capture"
              font.bold: root.activeTab === "capture"
              onClicked: root.selectTab("capture")
            }

            Button {
              text: "Browser"
              font.bold: root.activeTab === "browser"
              onClicked: root.selectTab("browser")
            }

            Button {
              text: "State"
              font.bold: root.activeTab === "state"
              onClicked: root.selectTab("state")
            }

            Button {
              text: "Docs"
              font.bold: root.activeTab === "docs"
              onClicked: root.selectTab("docs")
            }

            Item { Layout.fillWidth: true }
          }

          // Server down: say so, and name the route. This panel
          // starts nothing — the lifecycle is the Tessera panel's.
          GroupBox {
            Layout.fillWidth: true
            title: "Server not running"
            visible: probe.state === "down"

            Text {
              anchors.fill: parent
              text: "The Tessera server is not running, so there is no model to talk to. "
                + "Start it from the Tessera panel (somacomarchy.tessera — Start server), "
                + "then Refresh here. This panel never starts the server itself."
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }
          }

          // Health answers but the model cannot be talked
          // to: the talk check's middle state, named with its
          // reason and the serve log's latest error when the
          // log carries one. Never dressed as serving.
          GroupBox {
            Layout.fillWidth: true
            title: "Model not answering"
            visible: probe.laneState === "unreachable-model"

            Text {
              anchors.fill: parent
              text: probe.laneReason
                + (probe.laneLogLatest
                    ? " Latest serve log error: " + probe.laneLogLatest
                    : "")
                + (probe.laneRemedy ? " Remedy: " + probe.laneRemedy + "." : "")
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }
          }

          // ---- Chat tab: the original panel, unchanged,
          // plus the surface selector above it. ----
          ColumnLayout {
            Layout.fillWidth: true
            visible: root.activeTab === "chat"
            spacing: Style.space(10)

          // The Witness channel crank (SOM-DOC-11064): the
          // update loop's standing from this panel, and the
          // Sync press that runs one round from here — the
          // same verb, the same channel.md, the same state
          // the preflight Update press drives. One loop, two
          // handles, never a fork. A pending WITNESS turn is
          // named here before it is injected; once injected
          // it renders in the thread below as a gold channel
          // record, and the agent's reply is written back to
          // channel.md as the TESSERA turn.
          GroupBox {
            id: channelBox
            Layout.fillWidth: true
            title: "Channel — the Witness update loop"

            function syncGloss() {
              var r = probe.channelSyncResult
              if (!r) return ""
              if (r.error) return String(r.error)
              var p = r.processed
              if (p && p.answered)
                return "answered " + String(p.id)
                  + " — the reply is written back to channel.md "
                  + "as the TESSERA turn"
              if (p && p.injected)
                return "injected " + String(p.id)
                  + ", unanswered — " + String(p.reason || "no reply")
              if (p && p.reason)
                return String(p.id) + " not answered — "
                  + String(p.reason)
              return "nothing to do — no unanswered instruction"
            }

            ColumnLayout {
              anchors.fill: parent
              spacing: Style.space(6)

              Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Color.foreground
                font.pixelSize: Style.font.body
                text: !probe.channelPresent
                  ? (probe.channelReason
                      || "no channel.md found — the preflight plugin's tree carries it")
                  : probe.channelPending.length > 0
                    ? "awaiting the agent — "
                      + probe.channelPending.length
                      + " unanswered instruction(s): "
                      + probe.channelPending.join(", ")
                      + ". The oldest is the live one."
                    : "awaiting Witness — no unanswered instruction. "
                      + "The next turn lands with a preflight Update press."
              }

              RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(6)

                Button {
                  text: probe.channelSyncRunning
                    ? "Syncing…" : "Sync channel"
                  enabled: probe.channelPresent
                    && !probe.channelSyncRunning
                  onClicked: probe.runChannelSync()
                }

                Text {
                  Layout.fillWidth: true
                  wrapMode: Text.Wrap
                  color: Qt.darker(Color.foreground, 1.4)
                  font.pixelSize: Style.font.caption
                  text: channelBox.syncGloss()
                }
              }

              Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Qt.darker(Color.foreground, 1.6)
                font.pixelSize: Style.font.caption
                text: "The preflight Update press carries channel.md between the repos; "
                  + "this press runs the same round from here. Instructions the loop "
                  + "widens no gate for: a box-changing instruction meets the same "
                  + "buttons and taps as any ask in this room."
              }
            }
          }

          // The surface selector (§6a of the chat contract,
          // SOM-DOC-11042): the registered surfaces the probe
          // discovered. The pick is a panel control; the
          // decision seam reads it as its human decider, and
          // an explicit address in a message decides per-ask
          // ahead of it. The caption states the routing rule
          // in the open — no hidden routing.
          GroupBox {
            Layout.fillWidth: true
            title: "Surface"
            visible: probe.surfaces.length > 0

            ColumnLayout {
              anchors.fill: parent
              spacing: Style.space(6)

              RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(6)

                Repeater {
                  model: probe.surfaces

                  Button {
                    required property var modelData
                    text: String(modelData.displayName
                      || modelData.surface)
                    font.bold: root.activeSurface
                      === String(modelData.surface)
                    onClicked: root.selectSurface(
                      String(modelData.surface))
                  }
                }

                Item { Layout.fillWidth: true }
              }

              Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Qt.darker(Color.foreground, 1.6)
                text: "Asks assemble through the selected surface's adapter. An explicit address in a message (forma: …) decides that ask. Every decision is receipted in the thread; the State tab's verdicts carry them."
              }
            }
          }

          GroupBox {
            Layout.fillWidth: true
            title: "Conversation"
            visible: probe.state === "serving"

            ColumnLayout {
              anchors.fill: parent
              spacing: Style.space(8)

              ListView {
                id: convoView
                Layout.fillWidth: true
                Layout.preferredHeight: root.expanded ? 460 : 300
                clip: true
                spacing: Style.space(10)
                model: root.threadModel
                onCountChanged: positionViewAtEnd()

                delegate: ColumnLayout {
                  width: ListView.view.width
                  spacing: Style.space(2)

                  Text {
                    Layout.fillWidth: true
                    text: modelData.channel
                      ? "⬡ channel · " + String(modelData.channel)
                        + " — instruction from Witness (channel.md)"
                      : "you — " + String(modelData.prompt || "")
                    color: modelData.channel || modelData.pending
                      ? "#C9A227" : Color.accent
                    font.pixelSize: Style.font.body
                    wrapMode: Text.Wrap
                  }

                  Text {
                    Layout.fillWidth: true
                    visible: !modelData.pending && !!modelData.ts
                    text: String(modelData.ts || "").substring(11, 16)
                      + (modelData.model ? "  ·  " + String(modelData.model) : "")
                    color: Qt.darker(Color.foreground, 1.6)
                    font.pixelSize: Style.font.caption
                  }

                  TextEdit {
                    Layout.fillWidth: true
                    text: modelData.pending && String(modelData.reply || "") === ""
                      ? "asking… " + root.askElapsed + "s — generation is the slow part on CPU; the hex is gold while it works"
                      : String(modelData.reply || "")
                    readOnly: true
                    selectByMouse: true
                    color: modelData.failed
                      ? "#c0392b"
                      : modelData.pending
                        ? Qt.darker(Color.foreground, 1.2)
                        : Color.foreground
                    font.pixelSize: Style.font.body
                    wrapMode: TextEdit.Wrap
                  }

                  // Proposal cards (§3): the reply's typed
                  // proposals, validated before they were
                  // recorded. A card is an offer, never an
                  // execution — Run is the person's tap, and
                  // only for this surface's own kinds; a
                  // routed surface's proposals run from that
                  // surface's panel, and a destructive card is
                  // rendered distinctly and never tappable
                  // here.
                  Repeater {
                    model: modelData.proposals || []

                    GroupBox {
                      required property var modelData
                      Layout.fillWidth: true
                      title: String(modelData.label
                        || modelData.kind || "proposal")

                      ColumnLayout {
                        anchors.fill: parent
                        spacing: Style.space(4)

                        RowLayout {
                          Layout.fillWidth: true
                          spacing: Style.space(8)

                          Text {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            color: modelData.risk === "destructive"
                              ? "#c0392b" : Color.foreground
                            font.pixelSize: Style.font.caption
                            text: String(modelData.kind || "")
                              + " · " + String(modelData.risk || "")
                              + (modelData.ran
                                ? " · ran"
                                  + (modelData.runExit !== null
                                    && modelData.runExit !== undefined
                                    ? " · exit " + modelData.runExit
                                    : "")
                                : "")
                          }

                          Button {
                            visible: modelData.risk !== "design"
                            text: modelData.ran ? "Ran" : "Run"
                            enabled: !modelData.ran
                              && modelData.recordSurface
                                === "conversation"
                              && modelData.risk !== "destructive"
                              && !proposalProcess.running
                            onClicked: root.runProposal(
                              modelData.recordId, modelData.index)
                          }
                        }

                        Text {
                          Layout.fillWidth: true
                          wrapMode: Text.Wrap
                          visible: !!modelData.runNote
                          color: Qt.darker(Color.foreground, 1.4)
                          font.pixelSize: Style.font.caption
                          text: String(modelData.runNote || "")
                        }

                        Text {
                          Layout.fillWidth: true
                          wrapMode: Text.Wrap
                          visible: modelData.recordSurface
                              !== "conversation" && !modelData.ran
                          color: Qt.darker(Color.foreground, 1.6)
                          font.pixelSize: Style.font.caption
                          text: "Runs from the "
                            + String(modelData.recordSurface)
                            + " panel — hub tap routing is a later slice."
                        }

                        Text {
                          Layout.fillWidth: true
                          wrapMode: Text.Wrap
                          visible: modelData.risk === "destructive"
                          color: "#c0392b"
                          font.pixelSize: Style.font.caption
                          text: "Destructive proposals are not tappable from this panel."
                        }

                        Text {
                          Layout.fillWidth: true
                          wrapMode: Text.Wrap
                          visible: modelData.risk === "design"
                          color: Qt.darker(Color.foreground, 1.6)
                          font.pixelSize: Style.font.caption
                          text: "Design proposal — the statement is the deliverable; nothing runs."
                        }
                      }
                    }
                  }
                }

                Text {
                  anchors.centerIn: parent
                  visible: convoView.count === 0
                  text: "No exchanges yet — ask below."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.body
                }
              }

              RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(8)

                // Composer (agent chat pane pattern): Enter
                // sends, Shift+Enter makes a newline.
                TextArea {
                  id: promptField
                  Layout.fillWidth: true
                  Layout.preferredHeight: 56
                  placeholderText: "ask the loaded model… (Enter sends, Shift+Enter newline)"
                  wrapMode: TextArea.Wrap
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  background: Rectangle {
                    color: Color.popups.background
                    radius: Style.cornerRadius
                    border.color: Qt.darker(Color.foreground, 1.8)
                  }
                  Keys.onPressed: function (event) {
                    if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter)
                        && !(event.modifiers & Qt.ShiftModifier)) {
                      event.accepted = true
                      root.ask()
                    }
                  }
                }

                Button {
                  text: askProcess.running ? "…" : "Ask"
                  enabled: !askProcess.running
                  onClicked: root.ask()
                }
              }

              Text {
                Layout.fillWidth: true
                visible: root.notice !== ""
                text: root.notice
                color: "#c0392b"
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              // The last ask's route, verbatim from the
              // decide verb's meta event (§9.5: data, not
              // prose). Shown only when the turn left this
              // surface — a conversation turn needs no label.
              Text {
                Layout.fillWidth: true
                visible: !!root.routedInfo
                  && String(root.routedInfo.surface || "conversation")
                    !== "conversation"
                text: "routed to "
                  + String(root.routedInfo.surface || "")
                  + " · " + String(root.routedInfo.backend || "")
                color: Qt.darker(Color.foreground, 1.6)
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                Layout.fillWidth: true
                visible: root.proposalNotice !== ""
                text: root.proposalNotice
                color: Qt.darker(Color.foreground, 1.4)
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }

              Text {
                Layout.fillWidth: true
                text: "Thread-aware: each ask sends the last " + root.historyDepth
                  + " exchanges with your message, so the model sees the conversation "
                  + "and “keep going” continues it. The thread is the shared memory log's "
                  + "ask records (" + probe.memCount + " records), shared with the Tessera panel."
                color: Qt.darker(Color.foreground, 1.5)
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }
          }

          GroupBox {
            Layout.fillWidth: true
            title: "Settings"

            ColumnLayout {
              anchors.fill: parent
              spacing: Style.space(6)

              RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(8)

                Text {
                  text: "Max tokens"
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  Layout.preferredWidth: 130
                }

                SpinBox {
                  id: maxTokensBox
                  from: 256
                  to: 32768
                  stepSize: 256
                  editable: true
                  value: root.maxTokens
                  onValueModified: {
                    root.maxTokens = value
                    root.saveSetting("maxTokens", value)
                  }
                }

                Text {
                  Layout.fillWidth: true
                  text: "generation budget per ask — reasoning spends from the same budget"
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }

              RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(8)

                Text {
                  text: "History depth"
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  Layout.preferredWidth: 130
                }

                SpinBox {
                  id: historyDepthBox
                  from: 0
                  to: 50
                  stepSize: 1
                  editable: true
                  value: root.historyDepth
                  onValueModified: {
                    root.historyDepth = value
                    root.saveSetting("historyDepth", value)
                  }
                }

                Text {
                  Layout.fillWidth: true
                  text: "prior exchanges sent with each ask (0 = the model sees only your new message)"
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }

              RowLayout {
                Layout.fillWidth: true
                spacing: Style.space(8)

                Text {
                  text: "Machine context"
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  Layout.preferredWidth: 130
                }

                CheckBox {
                  id: machineContextBox
                  checked: root.machineContext
                  onToggled: {
                    root.machineContext = checked
                    root.saveSetting("machineContext", checked)
                  }
                }

                Text {
                  Layout.fillWidth: true
                  text: "prepend this box's readings (GPU, CPU, RAM, disk) to your prompt"
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }

              Text {
                Layout.fillWidth: true
                text: "Settings are stored by the panel itself (bin/conversation-state) and apply to the next ask. No file editing."
                color: Qt.darker(Color.foreground, 1.5)
                font.pixelSize: Style.font.caption
                wrapMode: Text.Wrap
              }
            }
          }

          } // end Chat tab

          // ---- Capture tab (v0.2.0, SOM-DOC-11031). ----
          ColumnLayout {
            Layout.fillWidth: true
            visible: root.activeTab === "capture"
            spacing: Style.space(10)

            GroupBox {
              Layout.fillWidth: true
              title: "Capture"

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(8)

                Text {
                  Layout.fillWidth: true
                  text: "Captures are files for you, saved through the stack's own screenshot route. "
                    + "The loaded model is text-only and cannot see them — attaching a capture to an ask "
                    + "waits for a vision-capable serve."
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                // Degradation is a named line, never a dead tab.
                Text {
                  Layout.fillWidth: true
                  visible: !!root.captureTool && !!root.captureTool.degraded
                  text: root.captureTool ? String(root.captureTool.degraded) : ""
                  color: "#c0392b"
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  visible: !root.captureStatus
                  text: "checking the capture route…"
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                }

                RowLayout {
                  Layout.fillWidth: true
                  spacing: Style.space(6)

                  Repeater {
                    model: root.captureKinds

                    Button {
                      required property string modelData
                      text: modelData
                      font.bold: root.captureKindSel === modelData
                      enabled: !root.captureTool
                        || (root.captureTool.kinds || []).indexOf(modelData) >= 0
                      onClicked: root.selectCaptureKind(modelData)
                    }
                  }

                  Item { Layout.fillWidth: true }

                  Button {
                    text: root.captureBusy ? "Capturing…" : "Capture"
                    enabled: !root.captureBusy && !!root.captureTool
                      && !root.captureTool.degraded
                    onClicked: root.runCapture()
                  }
                }

                Text {
                  Layout.fillWidth: true
                  text: "Kinds the route on this box cannot take are greyed out. "
                    + "fullscreen is immediate; region, windows, smart and scroll open the screenshot tool's own picker. "
                    + "The selected kind is the tab's default and persists."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  visible: root.captureNotice !== ""
                  text: root.captureNotice
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  text: "Folder: " + (root.captureStatus
                    ? String(root.captureStatus.folder || "") : "…")
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "Captures"

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(6)

                ListView {
                  id: captureView
                  Layout.fillWidth: true
                  Layout.preferredHeight: 170
                  clip: true
                  spacing: Style.space(4)
                  model: root.captureList

                  delegate: ColumnLayout {
                    width: ListView.view.width
                    spacing: 0

                    Text {
                      Layout.fillWidth: true
                      text: String(modelData.name || "")
                      color: Color.foreground
                      font.pixelSize: Style.font.body
                    }

                    Text {
                      Layout.fillWidth: true
                      text: String(modelData.ts || "").replace("T", " ")
                        + (modelData.width
                           ? "  ·  " + modelData.width + "×" + modelData.height
                           : "")
                        + "  ·  " + Math.max(1, Math.round((modelData.bytes || 0) / 1024)) + " KB"
                        + (modelData.recordId
                           ? "  ·  record " + String(modelData.recordId)
                           : "  ·  file only (no memory record)")
                      color: Qt.darker(Color.foreground, 1.6)
                      font.pixelSize: Style.font.caption
                    }
                  }

                  Text {
                    anchors.centerIn: parent
                    visible: captureView.count === 0
                    text: "No captures yet — take one above."
                    color: Qt.darker(Color.foreground, 1.5)
                    font.pixelSize: Style.font.body
                  }
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "Capture settings"

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(6)

                RowLayout {
                  Layout.fillWidth: true
                  spacing: Style.space(8)

                  Text {
                    text: "Captures folder"
                    color: Color.foreground
                    font.pixelSize: Style.font.body
                    Layout.preferredWidth: 130
                  }

                  TextField {
                    id: captureDirEdit
                    Layout.fillWidth: true
                    text: root.captureDirField
                    placeholderText: "default: Pictures/Captures"
                    color: Color.foreground
                    font.pixelSize: Style.font.body
                    background: Rectangle {
                      color: Color.popups.background
                      radius: Style.cornerRadius
                      border.color: Qt.darker(Color.foreground, 1.8)
                    }
                    onTextEdited: root.captureDirField = text
                  }

                  Button {
                    text: "Apply"
                    onClicked: {
                      root.saveSetting("captureDir", root.captureDirField)
                      root.refreshCaptureStatus()
                    }
                  }
                }

                Text {
                  Layout.fillWidth: true
                  text: "The folder is a panel setting, stored by the panel itself (bin/conversation-state). "
                    + "Leave it empty for the default — the pictures folder's Captures subfolder, because captures "
                    + "are your artifacts, not plugin state."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }
          } // end Capture tab

          // ---- Browser tab (v0.4.9): the output browser. ----
          // The model's browser work, made visible: the most
          // recent browser session's acts, in order, from the
          // lane's own tool records (the probe's browserView
          // block). Read-only — no control in this section
          // sends a browser act; driving stays the model's
          // gated acts through the harness.
          ColumnLayout {
            Layout.fillWidth: true
            visible: root.activeTab === "browser"
            spacing: Style.space(10)

            // The premise, gloss first.
            Text {
              Layout.fillWidth: true
              text: "The model's browser work, made visible: every act the box agent "
                + "drove through the browser lane, in order, from the lane's own "
                + "records. Watching only — nothing here drives the browser; the "
                + "model's gated acts stay gated, approved in the Chat tab."
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }

            // The honest empty state: no session, no demo.
            Text {
              objectName: "browserEmptyState"
              Layout.fillWidth: true
              visible: !probe.browserSessionPresent
              text: "no browser session yet — the lane stands when the model first drives it"
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }

            // The session this view is watching.
            Text {
              objectName: "browserSessionLine"
              Layout.fillWidth: true
              visible: probe.browserSessionPresent
              text: "session " + probe.browserSessionId
                + " · " + probe.browserActs.length + " acts"
                + (probe.browserSessionCount > 1
                    ? " · most recent of " + probe.browserSessionCount
                      + " sessions"
                    : "")
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }

            Text {
              Layout.fillWidth: true
              visible: probe.browserSessionPresent
                && probe.browserWindowBounded
              text: "The read window is bounded — this session's earliest acts may precede it."
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            ColumnLayout {
              objectName: "browserActsList"
              Layout.fillWidth: true
              visible: probe.browserSessionPresent
              spacing: Style.space(10)

              Repeater {
                model: probe.browserActs

                delegate: ColumnLayout {
                  required property var modelData
                  required property int index
                  Layout.fillWidth: true
                  spacing: Style.space(4)

                  property bool shotError: false

                  function verdictWord() {
                    switch (String(modelData.verdict || "")) {
                      case "ok": return "ok"
                      case "refused": return "refused at the gate"
                      case "refused-adapter":
                        return "refused in the adapter"
                      default: return "error"
                    }
                  }

                  RowLayout {
                    Layout.fillWidth: true
                    spacing: Style.space(8)

                    Text {
                      text: (index + 1) + "."
                      color: Qt.darker(Color.foreground, 1.6)
                      font.pixelSize: Style.font.caption
                    }

                    Text {
                      text: String(modelData.tool || "?")
                      color: Color.foreground
                      font.pixelSize: Style.font.body
                      font.bold: true
                    }

                    // The gate mark: the closed sensitive
                    // pair (submit, fill_credentials) — the
                    // acts that ride the approval gate.
                    Rectangle {
                      visible: !!modelData.gated
                      color: "transparent"
                      border.color: "#d08770"
                      border.width: 1
                      radius: 3
                      implicitWidth: gatedLabel.implicitWidth + 8
                      implicitHeight: gatedLabel.implicitHeight + 2

                      Text {
                        id: gatedLabel
                        anchors.centerIn: parent
                        text: "GATED"
                        color: "#d08770"
                        font.pixelSize: Style.font.caption
                        font.bold: true
                      }
                    }

                    Text {
                      text: verdictWord()
                      color: String(modelData.verdict || "") === "ok"
                        ? Qt.darker(Color.foreground, 1.5) : "#c0392b"
                      font.pixelSize: Style.font.caption
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                      text: String(modelData.ts || "")
                      color: Qt.darker(Color.foreground, 1.6)
                      font.pixelSize: Style.font.caption
                    }
                  }

                  // The act's outcome, in one line.
                  Text {
                    Layout.fillWidth: true
                    text: String(modelData.headline || "")
                    color: Color.foreground
                    font.pixelSize: Style.font.body
                    wrapMode: Text.Wrap
                  }

                  // Read text, as text: the record's own
                  // summarized text, with the surface's
                  // bound stated when the record's true
                  // length runs past what it carries.
                  ColumnLayout {
                    Layout.fillWidth: true
                    visible: !!modelData.text
                    spacing: Style.space(4)

                    Rectangle {
                      Layout.fillWidth: true
                      Layout.preferredHeight: 132
                      color: "transparent"
                      border.color: Qt.darker(Color.foreground, 2.2)
                      border.width: 1
                      radius: 3

                      TextEdit {
                        anchors.fill: parent
                        anchors.margins: 8
                        text: modelData.text
                          ? String(modelData.text.text || "") : ""
                        readOnly: true
                        selectByMouse: true
                        color: Color.foreground
                        font.pixelSize: Style.font.body
                        wrapMode: TextEdit.Wrap
                      }
                    }

                    Text {
                      Layout.fillWidth: true
                      visible: !!modelData.text
                        && Number(modelData.text.textChars || 0)
                           > Number(modelData.text.shownChars || 0)
                      text: modelData.text
                        ? "showing the first "
                          + Number(modelData.text.shownChars || 0)
                          + " of " + Number(modelData.text.textChars || 0)
                          + " chars — the record's own bound"
                        : ""
                      color: Qt.darker(Color.foreground, 1.5)
                      font.pixelSize: Style.font.caption
                      wrapMode: Text.Wrap
                    }
                  }

                  // A screenshot, as a picture: the file the
                  // record names (the probe joined it to its
                  // path), cache-busted per act by the
                  // record's own id, so a new screenshot can
                  // never show the previous one. A file that
                  // will not load falls back to naming it.
                  ColumnLayout {
                    Layout.fillWidth: true
                    visible: !!modelData.capture
                    spacing: Style.space(4)

                    Rectangle {
                      Layout.fillWidth: true
                      Layout.preferredHeight: 320
                      color: "#0b0e0d"
                      radius: 3
                      visible: !shotError

                      Image {
                        objectName: "browserShotImage"
                        anchors.fill: parent
                        anchors.margins: 8
                        source: modelData.capture
                          ? "file://" + String(modelData.capture.path)
                            + "?act=" + String(modelData.id)
                          : ""
                        fillMode: Image.PreserveAspectFit
                        cache: false
                        asynchronous: true
                        onStatusChanged: {
                          if (status === Image.Error)
                            shotError = true
                        }
                      }
                    }

                    Text {
                      Layout.fillWidth: true
                      visible: !shotError
                      text: modelData.capture
                        ? String(modelData.capture.name) : ""
                      color: Qt.darker(Color.foreground, 1.5)
                      font.pixelSize: Style.font.caption
                      font.family: "monospace"
                    }

                    Text {
                      Layout.fillWidth: true
                      visible: shotError
                      text: "the screenshot file could not be loaded — "
                        + (modelData.capture
                            ? String(modelData.capture.path) : "")
                      color: "#c0392b"
                      font.pixelSize: Style.font.caption
                      wrapMode: Text.Wrap
                    }
                  }
                }
              }
            }
          } // end Browser tab

          // ---- State tab (v0.3.0, SOM-DOC-11038; ST1–ST5). ----
          ColumnLayout {
            Layout.fillWidth: true
            visible: root.activeTab === "state"
            spacing: Style.space(10)

            Text {
              Layout.fillWidth: true
              visible: !root.stateStatus
              text: "reading this panel's state…"
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.caption
            }

            GroupBox {
              Layout.fillWidth: true
              title: "This panel"
              visible: !!root.stateStatus

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(6)

                Text {
                  Layout.fillWidth: true
                  text: root.stIdentity
                    ? String(root.stIdentity.id) + "  ·  v"
                      + String(root.stIdentity.version || "?")
                    : ""
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  text: root.stIdentity
                    ? "Update source: " + String(root.stIdentity.repo || "")
                      + " (branch " + String(root.stIdentity.branch || "")
                      + ") — graded from the repo's own manifest bytes"
                    : ""
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  text: root.updateGloss()
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  visible: !!root.updateComponent()
                    && !!root.updateComponent().upstream
                    && !!root.updateComponent().upstream.source
                  text: root.updateComponent()
                    ? "graded from the " + String(root.updateComponent().upstream.source)
                      + " source · " + String(root.updateCheck.checkedAt || "").substring(0, 19).replace("T", " ")
                    : ""
                  color: Qt.darker(Color.foreground, 1.6)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "Updates"
              visible: !!root.stateStatus

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(8)

                RowLayout {
                  Layout.fillWidth: true
                  spacing: Style.space(8)

                  Button {
                    text: updateCheckProcess.running ? "Checking…" : "Check"
                    enabled: !updateCheckProcess.running && !root.updateBusy
                    onClicked: root.runUpdateCheck()
                  }

                  Button {
                    // The contract's gate: enabled ONLY on
                    // `available` — never on ahead or unknown.
                    text: root.updateBusy ? "Updating…" : "Update"
                    enabled: root.updateState() === "available"
                      && !root.updateBusy
                    onClicked: root.runUpdate()
                  }

                  Item { Layout.fillWidth: true }
                }

                Text {
                  Layout.fillWidth: true
                  visible: root.updateVerdict !== ""
                  text: root.updateVerdict
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  text: "Check grades this build against the published repo; Update snapshots "
                    + "the installed copy into this panel's state backups, installs the repo copy, "
                    + "and re-enables the plugin. A build ahead of the published one is never "
                    + "overwritten."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "Server"

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(6)

                Text {
                  Layout.fillWidth: true
                  text: probe.state === "serving"
                    ? "serving — " + (probe.modelLabel || "model")
                      + " on :" + probe.port
                    : probe.state === "down"
                      ? "down — start it from the Tessera panel"
                      : "checking…"
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  text: "The serve health this panel depends on, from its probe. The lifecycle "
                    + "belongs to the Tessera panel; this panel starts nothing."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                // The talk verdict (forma 0.4.4's contract,
                // bin/conversation-lane): health answering is
                // not the model answering — this row is the
                // exchange's own evidence, with its age.
                Text {
                  Layout.fillWidth: true
                  text: "talk check: " + probe.laneState
                    + (probe.laneState === "serving"
                        ? " — a minimal exchange with "
                          + (probe.laneModel || "the model") + " answered"
                        : probe.laneReason
                          ? " — " + probe.laneReason : "")
                    + (probe.laneCheckedAt
                        ? "  ·  checked " + probe.laneCheckedAt : "")
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  visible: !!probe.laneLog
                  text: probe.laneLog
                    ? "serve log: " + probe.laneLogErrors
                      + " error line(s) in the last 200"
                      + (probe.laneLogLatest
                          ? " — latest: " + probe.laneLogLatest : "")
                    : ""
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }

                RowLayout {
                  Layout.fillWidth: true
                  spacing: Style.space(6)

                  Button {
                    text: probe.laneCheckRunning
                      ? "Checking…" : "Talk check"
                    enabled: !probe.laneCheckRunning
                    onClicked: probe.runLaneCheck()
                  }

                  Text {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    color: Qt.darker(Color.foreground, 1.6)
                    font.pixelSize: Style.font.caption
                    text: "One bounded exchange through the lane's own chat path. "
                      + "It runs on this press, on panel open, and on Refresh — "
                      + "never on the probe's timer."
                  }
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "State footprint"
              visible: !!root.stFootprint

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(4)

                Text {
                  Layout.fillWidth: true
                  text: root.stFootprint
                    ? String(root.stFootprint.stateDir || "") : ""
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  text: root.stFootprint
                    ? (Math.max(1, Math.round((root.stFootprint.bytes || 0) / 1024))) + " KB total"
                    : ""
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                }

                Repeater {
                  model: root.stContents

                  Text {
                    required property var modelData
                    Layout.fillWidth: true
                    text: String(modelData.name || "")
                      + "  ·  " + Math.max(1, Math.round((modelData.bytes || 0) / 1024)) + " KB"
                    color: Qt.darker(Color.foreground, 1.3)
                    font.pixelSize: Style.font.caption
                  }
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "Records"
              visible: !!root.stRecords

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(4)

                Text {
                  Layout.fillWidth: true
                  visible: !!root.stThread
                  text: root.stThread
                    ? "Shared thread: " + Number(root.stThread.count || 0)
                      + " records — " + String(root.stThread.file || "")
                    : ""
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Text {
                  Layout.fillWidth: true
                  visible: !!root.stMem && !!root.stMem.present
                  text: root.stMem
                    ? "Memory store: " + Number(root.stMem.records || 0)
                      + " records · " + Number(root.stMem.live || 0)
                      + " live · " + Number(root.stMem.superseded || 0)
                      + " superseded"
                    : ""
                  color: Color.foreground
                  font.pixelSize: Style.font.body
                  wrapMode: Text.Wrap
                }

                Repeater {
                  model: root.stKinds

                  Text {
                    required property var modelData
                    Layout.fillWidth: true
                    text: "kind " + String(modelData.name || "")
                      + "  ·  " + Number(modelData.count || 0)
                    color: Qt.darker(Color.foreground, 1.3)
                    font.pixelSize: Style.font.caption
                  }
                }

                Text {
                  Layout.fillWidth: true
                  visible: !!root.stMem && !root.stMem.present
                  text: root.stMem ? String(root.stMem.note || "") : ""
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                  wrapMode: Text.Wrap
                }
              }
            }

            GroupBox {
              Layout.fillWidth: true
              title: "Last verdicts"

              ColumnLayout {
                anchors.fill: parent
                spacing: Style.space(4)

                Repeater {
                  model: root.stVerdicts

                  Text {
                    required property var modelData
                    Layout.fillWidth: true
                    text: String(modelData.ts || "").substring(0, 19).replace("T", " ")
                      + "  ·  " + String(modelData.line || "")
                    color: Color.foreground
                    font.pixelSize: Style.font.caption
                    wrapMode: Text.Wrap
                  }
                }

                Text {
                  Layout.fillWidth: true
                  visible: root.stVerdicts.length === 0
                  text: "No verdicts yet — update verdicts land here."
                  color: Qt.darker(Color.foreground, 1.5)
                  font.pixelSize: Style.font.caption
                }
              }
            }
          } // end State tab

          // ---- Docs tab (v0.3.0, SOM-DOC-11038; DC1–DC4). ----
          ColumnLayout {
            Layout.fillWidth: true
            visible: root.activeTab === "docs"
            spacing: Style.space(10)

            Text {
              Layout.fillWidth: true
              text: "The docs this panel ships, read from the shipped files — there is no second "
                + "copy. Rendering is plain text: the source's own line breaks carry the "
                + "structure, and diagrams appear as their source text."
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.caption
              wrapMode: Text.Wrap
            }

            RowLayout {
              Layout.fillWidth: true
              spacing: Style.space(6)

              Repeater {
                model: root.docsList

                Button {
                  required property var modelData
                  text: String(modelData.id || "")
                  font.bold: root.docsCurrent === modelData.id
                  enabled: modelData.present !== false
                  onClicked: root.readDoc(String(modelData.id))
                }
              }

              Item { Layout.fillWidth: true }

              Button {
                text: "Reload list"
                onClicked: root.loadDocs()
              }
            }

            Text {
              Layout.fillWidth: true
              visible: root.docsCurrent !== ""
              text: {
                for (var i = 0; i < root.docsList.length; i++)
                  if (root.docsList[i].id === root.docsCurrent)
                    return String(root.docsList[i].title || "")
                return ""
              }
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: Text.Wrap
            }

            TextEdit {
              Layout.fillWidth: true
              Layout.preferredHeight: 430
              visible: root.docsCurrent !== ""
              text: root.docsText
              readOnly: true
              selectByMouse: true
              color: Color.foreground
              font.pixelSize: Style.font.body
              wrapMode: TextEdit.Wrap
            }

            Text {
              Layout.fillWidth: true
              visible: root.docsCurrent === ""
              text: root.docsList.length === 0
                ? "reading the shipped docs list…"
                : "Pick a doc above to read it here."
              color: Qt.darker(Color.foreground, 1.5)
              font.pixelSize: Style.font.body
            }
          } // end Docs tab

          Text {
            Layout.fillWidth: true
            text: "Bridge only: this panel drives the external tesserax binary's local HTTP API through the Tessera serve guard's port file. Loopback only; the server is never exposed on the network."
            color: Qt.darker(Color.foreground, 1.6)
            font.pixelSize: Style.font.caption
            wrapMode: Text.Wrap
          }
        }
      }
    }
  }
}
