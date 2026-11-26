"""Mapa 2D/3D (MapLibre GL) v QWebEngineView.

Stránka sa načítava z lokálneho HTTP servera (127.0.0.1), nie zo súboru – stránka zo súboru
nesmie v QtWebEngine sťahovať mapové dlaždice z internetu (to bola chyba verzie 0.1 na Windows).
"""
from __future__ import annotations
import json, os, threading, functools
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

from PySide6.QtCore import QObject, Signal, Slot, QUrl, QFile, QIODevice, QUrlQuery
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PySide6.QtWebChannel import QWebChannel

from ..schema import OBJECT_TYPES

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
USER_AGENT = "TepelkoSim/0.2 (desktop heat pump planning tool)"
_server = None


def _qwebchannel_js() -> bytes:
    f = QFile(":/qtwebchannel/qwebchannel.js")
    if f.open(QIODevice.ReadOnly):
        return bytes(f.readAll())
    return b""


class _Handler(SimpleHTTPRequestHandler):
    qwc = b""

    def do_GET(self):
        if self.path.split("?")[0] == "/qwebchannel.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(self.qwc)))
            self.end_headers()
            self.wfile.write(self.qwc)
            return
        super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *a):
        pass


def local_server():
    """Spustí (raz) lokálny server pre web/ a vráti jeho adresu."""
    global _server
    if _server is None:
        _Handler.qwc = _qwebchannel_js()
        h = functools.partial(_Handler, directory=WEB_DIR)
        _server = ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=_server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_server.server_address[1]}"


class Bridge(QObject):
    sigReady = Signal()
    sigCreated = Signal(str, str, list, dict)       # typ, režim, súradnice, extra
    sigGeometry = Signal(str, list)
    sigSelected = Signal(str)
    sigContext = Signal(str, str, float, float)     # akcia, objekt, lon, lat
    sigSurroundings = Signal(str, dict)
    sigDrawCancelled = Signal()

    @Slot()
    def ready(self):
        self.sigReady.emit()

    @Slot(str, str, str, str)
    def created(self, otype, mode, coords, extra):
        self.sigCreated.emit(otype, mode, json.loads(coords), json.loads(extra or "{}"))

    @Slot(str, str)
    def geometryChanged(self, oid, coords):
        self.sigGeometry.emit(oid, json.loads(coords))

    @Slot(str)
    def selected(self, oid):
        self.sigSelected.emit(oid)

    @Slot(str, str, float, float)
    def contextAction(self, action, oid, lon, lat):
        self.sigContext.emit(action, oid, lon, lat)

    @Slot(str, str)
    def surroundings(self, oid, data):
        self.sigSurroundings.emit(oid, json.loads(data) if data and data != "null" else {})

    @Slot()
    def drawCancelled(self):
        self.sigDrawCancelled.emit()


class Page(QWebEnginePage):
    log = []

    def javaScriptConsoleMessage(self, level, msg, line, source):
        if len(self.log) < 200:
            self.log.append(f"{os.path.basename(source)}:{line} {msg}")
        if os.environ.get("TEPELKO_DEBUG"):
            print(f"js {os.path.basename(source)}:{line} {msg}", flush=True)


class MapView(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        QWebEngineProfile.defaultProfile().setHttpUserAgent(USER_AGENT)
        self.setPage(Page(self))
        self.bridge = Bridge()
        self.channel = QWebChannel(self.page())
        self.channel.registerObject("bridge", self.bridge)
        self.page().setWebChannel(self.channel)
        self.is_ready = False
        self._pending: list[str] = []
        self.bridge.sigReady.connect(self._on_ready)
        url = QUrl(local_server() + "/map.html")
        q = QUrlQuery()
        for env, key in (("TEPELKO_TILES", "tiles"), ("TEPELKO_VECTOR", "vector")):
            if os.environ.get(env):
                q.addQueryItem(key, os.environ[env])
        url.setQuery(q)
        self.load(url)

    def _on_ready(self):
        self.is_ready = True
        items = [[t, d["label"]] for t, d in OBJECT_TYPES.items() if t != "pipe"]
        self.page().runJavaScript(f"window.CTX_ITEMS = {json.dumps(items, ensure_ascii=False)};")
        for js in self._pending:
            self.page().runJavaScript(js)
        self._pending.clear()

    def js(self, code: str, callback=None):
        if self.is_ready:
            if callback:
                self.page().runJavaScript(code, 0, callback)
            else:
                self.page().runJavaScript(code)
        elif not callback:
            self._pending.append(code)

    # --- API ----------------------------------------------------------------
    def set_objects(self, project):
        out = []
        for o in project.objects.values():
            t = OBJECT_TYPES[o["type"]]
            p = o["params"]
            label = o["name"]
            if o["type"] == "pipe":
                label = f"{o['name']} – {project.pipe_length(o):.0f} m"
            out.append({"id": o["id"], "type": o["type"], "name": o["name"], "label": label,
                        "geom": o["geometry"]["type"], "color": t["color"], "icon": t["icon"],
                        "coords": o["geometry"]["coords"], "kind": p.get("kind", ""),
                        "height": float(p.get("height_m", 0) or 0)})
        self.js(f"setObjects({json.dumps(json.dumps(out, ensure_ascii=False))})")

    def select(self, oid, fly=True):
        self.js(f"select({json.dumps(oid or '')}, {'true' if fly else 'false'})")

    def start_draw(self, otype, mode, label=""):
        self.js(f"startDraw({json.dumps(otype)}, {json.dumps(mode)}, {json.dumps(label)})")

    def cancel_draw(self):
        self.js("cancelDraw(true)")

    def fly_to(self, lat, lon, zoom=15):
        self.js(f"flyTo({lon}, {lat}, {zoom})")

    def set_location(self, lat, lon):
        self.js(f"setLocationMarker({lon}, {lat})")

    def fit_all(self):
        self.js("fitAll()")

    def set_3d(self, on):
        self.js(f"setView3D({'true' if on else 'false'})")

    def analyze(self, oid, callback):
        self.js(f"JSON.stringify(analyzeSurroundings({json.dumps(oid)}))", callback)

    def status(self, callback):
        self.js("status()", callback)
