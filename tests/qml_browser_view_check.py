#!/usr/bin/env python3
# The output-browser render check for somacomarchy.conversation
# (v0.4.9).
#
# The QML load gate proves Panel.qml instantiates; this
# check proves the Browser tab actually SHOWS a session.
# It builds a fixture state (a shared log carrying one
# browser session's tool records in the lane's grammar,
# and the screenshot PNG the record names, painted by Qt
# itself), runs the tree's REAL bin/conversation-probe
# against it, loads Panel.qml under the fleet qml-rig
# (real Qt6, same discipline as tests/qml_load_gate.py),
# feeds the probe's own output to the panel's Probe
# through its apply(), sits on the Browser tab, and
# asserts the end state: the session line names the
# session, the acts stand in order, the screenshot Image
# reaches Ready with the per-act cache-bust riding its
# source, and the empty state is hidden. A second pass
# with an empty log asserts the empty state stands alone.
#
# Run under the RIG's venv python (PySide6 lives there):
#
#   <rig>/venv/bin/python tests/qml_browser_view_check.py
#
# Prints one JSON object; exit 0 = the view rendered.

import json
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_BACKEND", "software")
os.environ.setdefault("QSG_RHI_BACKEND", "software")

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
PROBE_VERB = os.path.join(PLUGIN, "bin", "conversation-probe")

SESSION = "11111111-2222-8333-8444-555555555555"
SHOT_NAME = "browser-fixture.png"
IMAGE_READY = 1  # QQuickImage::Ready


def find_rig():
    env = os.environ.get("CONVERSATION_QML_RIG")
    candidates = []
    if env:
        candidates.append(env)
    candidates.append(os.path.join(os.path.dirname(PLUGIN),
                                   "qml-rig"))
    for path in candidates:
        if os.path.isfile(os.path.join(path, "render.py")):
            return path
    return None


def record(idx, tool, parent, turn, via, outcome, args=None):
    return {
        "id": "rec-%02d" % idx, "idStatus": "PROVISIONAL",
        "ts": "2026-12-03T05:%02d:00-08:00" % idx,
        "kind": "tool", "summary": "browser %s" % tool,
        "body": {"surface": "conversation",
                 "toolSurface": "browser-host",
                 "parent": parent, "turn": turn, "via": via,
                 "tool": tool, "args": args or {},
                 "outcome": outcome},
    }


def fixture_records():
    return [
        record(2, "open", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"url": "https://example.org/page",
                           "title": "Fixture Page"}},
               {"url": "https://example.org/page"}),
        record(3, "read_text", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"text": "fixture fox reads 42 tokens",
                           "textChars": 5000}}),
        record(7, "screenshot", SESSION, "turn-2", "loop",
               {"ok": True,
                "result": {"format": "png", "byte_len": 1234},
                "capture": SHOT_NAME}),
        record(8, "submit", SESSION, "turn-2", "tap",
               {"ok": False, "refused": True,
                "receipt": {"action": "submit", "approved": False,
                            "reason": "no approval token"}},
               {"selector": "#go"}),
    ]


def build_fixture(with_records):
    tmp = tempfile.mkdtemp(prefix="browser-view-rig-")
    tessera = os.path.join(tmp, "tessera")
    conv = os.path.join(tmp, "conversation")
    os.makedirs(os.path.join(conv, "captures"))
    os.makedirs(tessera)
    if with_records:
        with open(os.path.join(tessera, "mem.jsonl"), "w") as fh:
            for row in fixture_records():
                fh.write(json.dumps(row) + "\n")
    return tmp, tessera, conv


def run_probe(tessera, conv, home):
    env = dict(os.environ)
    env["TESSERA_STATE_DIR"] = tessera
    env["CONVERSATION_STATE_DIR"] = conv
    env["HOME"] = home
    out = subprocess.run([PROBE_VERB], env=env,
                         capture_output=True, text=True, timeout=60)
    return out.stdout


def main(argv):
    rig = find_rig()
    if rig is None:
        print(json.dumps({
            "check": "qml-browser-view", "ok": False,
            "error": "no qml-rig reachable (CONVERSATION_QML_RIG "
                     "unset and no ../qml-rig sibling)"}))
        return 2
    sys.path.insert(0, rig)

    from PySide6.QtCore import (QUrl, QMetaObject, Q_ARG,
                                QObject, Qt, qInstallMessageHandler,
                                QtMsgType)
    from PySide6.QtGui import QGuiApplication, QImage, QColor
    from PySide6.QtQml import (QQmlEngine, QQmlComponent,
                               QQmlExpression)
    try:
        import PySide6.QtQuickControls2  # noqa: F401
    except Exception:
        pass
    import rig_types

    messages = []

    def handler(mode, _ctx, text):
        if mode in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg,
                    QtMsgType.QtFatalMsg):
            messages.append(text)

    qInstallMessageHandler(handler)
    app = QGuiApplication([argv[0]])
    rig_types.register_types()

    engine = QQmlEngine()
    engine.addImportPath(os.path.join(rig, "stubs"))

    result = {"check": "qml-browser-view", "file": "Panel.qml"}

    def settle(seconds):
        end = time.time() + seconds
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)

    def load_panel():
        # The component must outlive its root: a collected
        # component takes the created object with it.
        component = QQmlComponent(
            engine, QUrl.fromLocalFile(
                os.path.join(PLUGIN, "Panel.qml")))
        if component.isError():
            return None, None, [e.toString()
                                for e in component.errors()]
        root = component.create()
        if root is None:
            return None, None, [e.toString()
                                for e in component.errors()]
        return component, root, []

    def apply_probe(root, output):
        probe = root.findChild(QObject, "probe")
        if probe is None:
            return False
        return bool(QMetaObject.invokeMethod(
            probe, "apply", Qt.ConnectionType.DirectConnection,
            Q_ARG("QVariant", output)))

    def prop(obj, name):
        return obj.property(name) if obj is not None else None

    def find_acts_repeater(root):
        # The Repeater under the browser acts list. Its
        # delegates are layout-parented, not QObject
        # children — they are reached through itemAt(), the
        # way the check below reads the screenshot delegate.
        acts_list = root.findChild(QObject, "browserActsList")
        if acts_list is None:
            return None
        stack = list(acts_list.children())
        while stack:
            obj = stack.pop()
            cls = ""
            try:
                cls = obj.metaObject().className()
            except Exception:
                pass
            if "Repeater" in cls:
                return obj
            stack.extend(obj.children())
        return None

    def repeater_item(rep, index):
        value, _undefined = QQmlExpression(
            engine.rootContext(), rep,
            "itemAt(%d)" % index).evaluate()
        return value

    def expr_value(obj, expr):
        value, _undefined = QQmlExpression(
            engine.rootContext(), obj, expr).evaluate()
        return value

    # ---- Pass 1: a session stands. ----
    tmp, tessera, conv = build_fixture(True)
    os.environ["TESSERA_STATE_DIR"] = tessera
    os.environ["CONVERSATION_STATE_DIR"] = conv
    os.environ["HOME"] = tmp

    png_path = os.path.join(conv, "captures", SHOT_NAME)
    fixture = QImage(32, 24, QImage.Format.Format_RGB32)
    fixture.fill(QColor(120, 110, 60))
    if not fixture.save(png_path, "PNG"):
        result.update({"ok": False,
                       "error": "fixture PNG could not be written"})
        print(json.dumps(result))
        return 1

    probe_out = run_probe(tessera, conv, tmp)
    view = json.loads(probe_out).get("browserView") or {}
    result["probeSession"] = view.get("session")
    result["probeActs"] = len(view.get("acts") or [])

    _comp1, root, errors = load_panel()
    if root is None:
        result.update({"ok": False, "created": False,
                       "errors": errors})
        print(json.dumps(result))
        return 1
    result["created"] = True
    settle(0.6)

    result["applied"] = apply_probe(root, probe_out)
    probe = root.findChild(QObject, "probe")
    result["sessionPresent"] = bool(prop(probe, "browserSessionPresent"))
    raw_acts = prop(probe, "browserActs")
    if raw_acts is not None and hasattr(raw_acts, "toVariant"):
        raw_acts = raw_acts.toVariant()
    acts = raw_acts or []
    result["panelActs"] = len(acts)
    result["panelTools"] = [a.get("tool") for a in acts]

    root.setProperty("activeTab", "browser")
    settle(0.4)
    result["tabSwitched"] = root.property("activeTab") == "browser"

    empty = root.findChild(QObject, "browserEmptyState")
    line = root.findChild(QObject, "browserSessionLine")
    result["emptyHiddenWithSession"] = (
        empty is not None and not bool(prop(empty, "visible")))
    result["sessionLineNamesSession"] = (
        line is not None and SESSION in str(prop(line, "text") or ""))

    rep = find_acts_repeater(root)
    result["repeaterCount"] = (int(prop(rep, "count"))
                               if rep is not None else None)
    shot_item = repeater_item(rep, 2) if rep is not None else None
    image = (shot_item.findChild(QObject, "browserShotImage")
             if shot_item is not None else None)

    def image_status():
        return expr_value(image, "status") if image else None

    status = image_status()
    end = time.time() + 5.0
    while status != IMAGE_READY and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
        status = image_status()
    source = prop(image, "source") if image else None
    source_text = source.toString() if source is not None else ""
    result["imageFound"] = image is not None
    result["imageStatus"] = status
    result["imageSource"] = source_text
    result["sourceBustsCache"] = ("?act=rec-07" in source_text
                                  and png_path in source_text)

    # ---- Pass 2: no session — the empty state stands. ----
    tmp2, tessera2, conv2 = build_fixture(False)
    os.environ["TESSERA_STATE_DIR"] = tessera2
    os.environ["CONVERSATION_STATE_DIR"] = conv2
    os.environ["HOME"] = tmp2
    probe_out2 = run_probe(tessera2, conv2, tmp2)
    _comp2, root2, errors2 = load_panel()
    if root2 is None:
        result.update({"ok": False, "createdEmpty": False,
                       "errors": errors2})
        print(json.dumps(result))
        return 1
    settle(0.6)
    result["appliedEmpty"] = apply_probe(root2, probe_out2)
    probe2 = root2.findChild(QObject, "probe")
    result["emptySessionAbsent"] = not bool(
        prop(probe2, "browserSessionPresent"))
    root2.setProperty("activeTab", "browser")
    settle(0.4)
    empty2 = root2.findChild(QObject, "browserEmptyState")
    result["emptyStateVisible"] = (
        empty2 is not None and bool(prop(empty2, "visible")))
    rep2 = find_acts_repeater(root2)
    result["noActsWhenEmpty"] = (
        rep2 is not None and int(prop(rep2, "count")) == 0)

    result["warnings"] = messages
    result["ok"] = bool(
        result["created"]
        and result["probeSession"] == SESSION
        and result["probeActs"] == 4
        and result["applied"] and result["sessionPresent"]
        and result["panelActs"] == 4
        and result["panelTools"] == ["open", "read_text",
                                     "screenshot", "submit"]
        and result["tabSwitched"]
        and result["emptyHiddenWithSession"]
        and result["sessionLineNamesSession"]
        and result["repeaterCount"] == 4
        and result["imageFound"]
        and result["imageStatus"] == IMAGE_READY
        and result["sourceBustsCache"]
        and result["appliedEmpty"] and result["emptySessionAbsent"]
        and result["emptyStateVisible"]
        and result["noActsWhenEmpty"])
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
