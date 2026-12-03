// Ghost Catalog: SOM-DOC-11028 | somacomarchy.conversation | SoMaCoSF
import QtQuick
import Quickshell
import qs.Commons
import qs.Ui

// somacomarchy.conversation bar widget: one glanceable line of
// conversation state, from the same probe the panel reads.
//
//   serving  -> gold dot + the loaded model's id
//   down     -> "chat" dimmed (no server answering; the panel
//               itself names the route to start it)
//   unknown  -> "chat …" (not probed yet)
//
// Gold appears only in the serving state (estate rule: gold
// means live/active; here the active thing is the model
// answering on loopback).
//
// Left click summons/hides the panel through the shell's
// documented IPC (omarchy-shell shell toggle <id>). Right click
// re-probes immediately.
//
// The widget runs its own Probe rather than depending on a
// service lookup: the same bridge pattern somacomarchy.tessera
// and somacomarchy.removeyourdata use. See README "Pieces".
BarWidget {
  id: root
  moduleName: "somacomarchy.conversation"

  readonly property int refreshIntervalSec: Number(setting("refreshIntervalSec", 15))

  Probe {
    id: probe
    intervalSec: Math.max(root.refreshIntervalSec, 20)
  }

  readonly property bool serving: probe.state === "serving"
  readonly property string label: {
    if (probe.state === "serving")
      return probe.modelLabel !== "" ? probe.modelLabel : "chat"
    if (probe.state === "unknown") return "chat …"
    return "chat"
  }

  visible: true
  implicitWidth: row.implicitWidth + Style.space(14)
  implicitHeight: barSize

  Row {
    id: row
    anchors.centerIn: parent
    spacing: Style.space(6)

    Text {
      anchors.verticalCenter: parent.verticalCenter
      text: root.serving ? "●" : "○"
      color: root.serving ? Color.accent : Qt.darker(root.bar.barForeground, 1.6)
      font.family: root.bar.fontFamily
      font.pixelSize: Style.font.caption
    }

    Text {
      anchors.verticalCenter: parent.verticalCenter
      text: root.label
      color: root.serving ? root.bar.barForeground
        : Qt.darker(root.bar.barForeground, 1.45)
      font.family: root.bar.fontFamily
      font.pixelSize: Style.font.body
    }
  }

  MouseArea {
    anchors.fill: parent
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    onClicked: function (mouse) {
      if (mouse.button === Qt.RightButton) {
        probe.refresh()
      } else {
        Quickshell.execDetached(["omarchy-shell", "shell", "toggle",
                                 "somacomarchy.conversation", "{}"])
      }
    }
  }
}
