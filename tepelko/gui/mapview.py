"""Mapa (Leaflet + OpenStreetMap) v QWebEngineView s obojsmernou komunikáciou cez QWebChannel."""
from __future__ import annotations
import json, os
from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEngineSettings, QWebEnginePage
from PySide6.QtWebChannel import QWebChannel

from ..schema import OBJECT_TYPES

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


class Bridge(QObject):
    sigReady = Signal()
    sigCreated = Signal(str, list)
    sigMoved = Signal(str, list)
    sigSelected = Signal(str)
    sigAdopt = Signal(str, float, float, str)

    @Slot()
    def ready(self):
        self.sigReady.emit()

    @Slot(str, str)
    def created(self, otype, coords):
        self.sigCreated.emit(otype, json.loads(coords))

    @Slot(str, str)
    def moved(self, oid, coords):
        self.sigMoved.emit(oid, json.loads(coords))

    @Slot(str)
    def selected(self, oid):
        self.sigSelected.emit(oid)

    @Slot(str, float, float, str)
    def adopt(self, otype, lat, lon, name):
        self.sigAdopt.emit(otype, lat, lon, name)


class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, msg, line, source):
        if os.environ.get("TEPELKO_DEBUG"):
            print(f"js[{level}] {os.path.basename(source)}:{line} {msg}")


class MapView(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        QWebEngineProfile.defaultProfile().setHttpUserAgent("TepelkoSim/0.1 (desktop heat pump planning tool)")
        self.setPage(Page(self))
        self.bridge = Bridge()
        self.channel = QWebChannel(self.page())
        self.channel.registerObject("bridge", self.bridge)
        self.page().setWebChannel(self.channel)
        self.is_ready = False
        self.bridge.sigReady.connect(self._on_ready)
        self._pending: list[str] = []
        self.load(QUrl.fromLocalFile(os.path.join(WEB_DIR, "map.html")))

    def _on_ready(self):
        self.is_ready = True
        for js in self._pending:
            self.page().runJavaScript(js)
        self._pending.clear()

    def js(self, code: str):
        if self.is_ready:
            self.page().runJavaScript(code)
        else:
            self._pending.append(code)

    # --- API --------------------------------------------------------------
    def set_objects(self, project):
        out = []
        for o in project.objects.values():
            t = OBJECT_TYPES[o["type"]]
            out.append({"id": o["id"], "name": o["name"], "geom": t["geom"], "color": t["color"], "icon": t["icon"],
                        "coords": o["geometry"]["coords"], "kind": o["params"].get("kind", ""),
                        "length": round(project.pipe_length(o)) if o["type"] == "pipe" else 0})
        self.js(f"setObjects({json.dumps(json.dumps(out))})")

    def select(self, oid, project, pan=True):
        self.js(f"selected = {json.dumps(oid)};")
        self.set_objects(project)
        self.js(f"selectObject({json.dumps(oid)}, {'true' if pan else 'false'})")

    def start_draw(self, otype):
        self.js(f"startDraw({json.dumps(otype)}, {json.dumps(OBJECT_TYPES[otype]['geom'])})")

    def fly_to(self, lat, lon, zoom=15):
        self.js(f"flyTo({lat}, {lon}, {zoom})")

    def fit_all(self):
        self.js("fitAll()")

    def set_suggestions(self, items):
        self.js(f"setSuggestions({json.dumps(json.dumps(items, ensure_ascii=False))})")
