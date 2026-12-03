import QtQuick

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
}
