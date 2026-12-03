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
  readonly property string statePath: pluginDir + "bin/conversation-state"

  // Working copies of the panel settings, loaded once from the
  // probe (which reads bin/conversation-state) and persisted on
  // every change. The ask script reads the persisted file itself,
  // so what the controls show is what the ask uses.
  property bool settingsLoaded: false
  property int maxTokens: 8192
  property int historyDepth: 8
  property bool machineContext: false
  property bool expanded: false

  // The in-flight ask: the question lands in the thread the moment
  // it is asked, with a live slot the streamed reply fills — never
  // "asked, heard nothing" again.
  property var pendingAsk: null
  property string liveReply: ""
  property int askElapsed: 0

  readonly property var threadModel: {
    var m = probe.thread.slice()
    if (pendingAsk) m.push({ prompt: pendingAsk.prompt,
                             reply: liveReply,
                             pending: true,
                             failed: pendingAsk.failed === true,
                             ts: "", model: "" })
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
    if (ev.event === "delta") {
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
    intervalSec: 15
    onStatusChanged: root.applySettings()
  }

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
              onClicked: probe.refresh()
            }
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
                    text: "you — " + String(modelData.prompt || "")
                    color: modelData.pending ? "#C9A227" : Color.accent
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
