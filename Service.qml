import QtQuick
import Quickshell

// somacomarchy.conversation service: the headless owner of the
// conversation probe.
//
// Mounted at startup (manifest keepLoaded: true). It keeps the
// probe warm so the panel opens on fresh state. It owns no server
// lifecycle: starting and stopping the Tessera server belongs to
// the Tessera panel (somacomarchy.tessera), by the founder's
// split — that panel installs and controls; this one talks.
Item {
  id: root
  visible: false

  property var settings: ({})

  readonly property int refreshIntervalSec: settings
    && settings.refreshIntervalSec ? Number(settings.refreshIntervalSec) : 15

  Probe {
    id: probe
    intervalSec: root.refreshIntervalSec
  }

  // State mirrors, for anything the host lets look this service up.
  readonly property var status: probe.status
  readonly property string state: probe.state
  readonly property var models: probe.models
  readonly property string modelLabel: probe.modelLabel
  readonly property int port: probe.port

  function refresh() {
    probe.refresh()
  }

  // The panel's own IPC target (SOM-DOC-11028): the target is
  // the plugin id, the first-party convention (omarchy.network),
  // so the panel answers
  //   omarchy-shell somacomarchy.conversation open
  // the same way a click on the bar widget does. The handler
  // lives here, not in the panel, because keepLoaded keeps this
  // service (and therefore the target) mounted between summons.
  //
  // The service owns no window — the panel entry point is
  // host-loaded — so each function delegates to the shell's own
  // summon/hide/toggle verbs for this plugin, the exact path the
  // bar widget's click takes. The seat plugin's Service.qml
  // (target "imbue-seat") is the estate precedent for a service
  // registering a target this way.
  IpcHandler {
    target: "somacomarchy.conversation"

    function open(): string {
      Quickshell.execDetached(["omarchy-shell", "shell", "summon",
                               "somacomarchy.conversation", "{}"])
      return "summoned"
    }

    function close(): string {
      Quickshell.execDetached(["omarchy-shell", "shell", "hide",
                               "somacomarchy.conversation"])
      return "hidden"
    }

    function toggle(): string {
      Quickshell.execDetached(["omarchy-shell", "shell", "toggle",
                               "somacomarchy.conversation", "{}"])
      return "toggled"
    }

    function show(): string { return open() }
    function hide(): string { return close() }
  }
}
