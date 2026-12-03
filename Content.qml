// Ghost Catalog: SOM-DOC-11056 | somacomarchy.conversation | SoMaCoSF
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Quickshell.Io
import qs.Commons

// somacomarchy.conversation as CONTAINER CONTENT (SOM-DOC-11054
// §3, SOM-DOC-11056): the component the panel container loads
// when a conversation instance is displayed. It owns no window
// and no header — the container's chrome carries those — and
// it renders this surface's pattern context boxes from its own
// probe and verbs, exactly as the standalone panel does.
//
// The chat itself is NOT re-implemented here: in the container,
// the conversation surface's chat is the container's docked
// conversation box (CT25), bound to this instance and sending
// through bin/conversation-ask. What this component carries is
// the surface's context: serve state, the loaded model, the
// thread's standing, the settings the ask path will use, this
// panel's own state (identity, update standing), and its docs.
//
// The container hands the instance context in through the
// `containerContext` property ({surface, panelId, instanceId,
// sessionUuid, pluginRoot, capabilities}) after loading; the
// component renders it (selectable, CT7) and otherwise behaves
// identically whether contained or not — it is never loaded by
// the standalone panel.
//
// Every text element is a read-only TextEdit with
// selectByMouse (CT7). QML rendering is UNVERIFIED until the
// box, the fleet's standing grade.
Item {
  id: root

  property var containerContext: null

  readonly property string pluginDir: {
    var url = String(Qt.resolvedUrl("."))
    return url.replace(/^file:\/\//, "")
  }
  readonly property string statusPath: pluginDir + "bin/conversation-status"
  readonly property string docsPath: pluginDir + "bin/conversation-docs"

  property var stateStatus: null
  property var docsList: []
  property string docsCurrent: ""
  property string docsText: ""

  Probe {
    id: probe
    intervalSec: 15
  }

  Component.onCompleted: {
    statusProcess.running = true
    docsProcess.command = [docsPath]
    docsProcess.running = true
  }

  Process {
    id: statusProcess
    running: false
    command: [root.statusPath]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) {
        var out = null
        try { out = JSON.parse(String(text || "")) }
        catch (e) { out = null }
        root.stateStatus = out
      }
    }
  }

  Process {
    id: docsProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) {
        var out = null
        try { out = JSON.parse(String(text || "")) }
        catch (e) { out = null }
        root.docsList = out && Array.isArray(out.docs)
          ? out.docs : []
      }
    }
  }

  Process {
    id: docReadProcess
    running: false
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: function (text) {
        var out = null
        try { out = JSON.parse(String(text || "")) }
        catch (e) { out = null }
        root.docsText = out && out.text ? String(out.text) : ""
      }
    }
  }

  function openDoc(name) {
    docsCurrent = name
    docReadProcess.command = [docsPath, name]
    docReadProcess.running = true
  }

  readonly property var stIdentity: stateStatus
    && stateStatus.identity ? stateStatus.identity : null
  readonly property var stRecords: stateStatus
    && stateStatus.records ? stateStatus.records : null
  readonly property var stThread: stRecords && stRecords.thread
    ? stRecords.thread : null

  Flickable {
    anchors.fill: parent
    contentWidth: width
    contentHeight: col.implicitHeight
    clip: true
    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

    ColumnLayout {
      id: col
      width: parent.width
      spacing: Style.space(8)

      TextEdit {
        Layout.fillWidth: true
        text: "Conversation — the talk surface for the local "
          + "Tessera model. In the container, its chat is the "
          + "docked conversation box below, bound to this "
          + "instance; this content carries the surface's "
          + "context."
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.body
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        visible: root.containerContext !== null
        text: root.containerContext
          ? "instance " + String(root.containerContext.instanceId)
            + " · session "
            + String(root.containerContext.sessionUuid)
            + " · panel " + String(root.containerContext.panelId)
          : ""
        readOnly: true
        selectByMouse: true
        color: Color.accent
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        text: probe.state === "serving"
          ? "Serving — " + probe.modelLabel + " on port "
            + probe.port
            + " · talk " + (probe.laneState === "serving"
                ? "serving"
                : probe.laneState === "unreachable-model"
                  ? "unreachable — the model does not answer"
                  : probe.laneState)
          : probe.state === "down"
            ? "The Tessera server is not answering — start it "
              + "from the Tessera panel; this surface starts "
              + "nothing."
            : "Serve state not probed yet."
        readOnly: true
        selectByMouse: true
        color: probe.state === "serving" ? "#C9A227"
          : Color.foreground
        font.pixelSize: Style.font.body
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        text: "Thread — " + probe.thread.length
          + " exchanges in the shared memory log"
          + (stThread
             ? " · " + String(stThread.count || 0)
               + " records in the log file" : "")
          + " · settings the ask path uses: max tokens "
          + probe.maxTokens + ", history depth "
          + probe.historyDepth + ", machine context "
          + (probe.machineContext ? "on" : "off")
          + ". Settings are changed in the standalone panel's "
          + "own controls (the panel-editing law: every setting "
          + "is a panel control, persisted by the panel)."
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.body
        wrapMode: TextEdit.Wrap
      }

      TextEdit {
        Layout.fillWidth: true
        visible: stIdentity !== null
        text: stIdentity
          ? "This panel — " + String(stIdentity.id || "")
            + " " + String(stIdentity.version || "")
            + " · " + String(stIdentity.repo || "")
          : ""
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }

      RowLayout {
        spacing: Style.space(8)
        Button {
          text: "Refresh state"
          onClicked: statusProcess.running = true
        }
        Repeater {
          model: root.docsList
          delegate: Button {
            text: String(modelData.name || "")
            onClicked: root.openDoc(String(modelData.name))
          }
        }
      }

      TextEdit {
        Layout.fillWidth: true
        visible: root.docsText !== ""
        text: root.docsText
        readOnly: true
        selectByMouse: true
        color: Color.foreground
        font.pixelSize: Style.font.caption
        wrapMode: TextEdit.Wrap
      }
    }
  }
}
