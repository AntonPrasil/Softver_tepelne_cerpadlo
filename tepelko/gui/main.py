"""Hlavné okno aplikácie Tepelko – simulácia umiestnenia tepelných čerpadiel v sústavách CZT."""
from __future__ import annotations
import os, sys, json, time, traceback, copy
from PySide6.QtCore import Qt, QThread, Signal, Slot, QObject, QSize, QTimer
from PySide6.QtGui import QAction, QKeySequence, QIcon, QColor, QPixmap, QPainter, QFont
from PySide6.QtWidgets import (QApplication, QMainWindow, QTreeWidget, QTreeWidgetItem, QDockWidget, QTabWidget,
                               QFileDialog, QMessageBox, QLineEdit, QToolBar, QLabel, QProgressBar, QMenu, QWidget,
                               QVBoxLayout, QHBoxLayout, QStyle, QSplitter, QToolButton, QDialog, QListWidget,
                               QListWidgetItem, QPushButton, QCheckBox, QDialogButtonBox, QGridLayout, QFrame)

from .. import __version__
from ..model import Project, example_project, FILE_EXT, geo_length_m, centroid
from ..schema import OBJECT_TYPES, VARIANT_SCHEMA, PROJECT_SCHEMA, DIR8
from ..engine import climate as clim
from ..engine.simulate import run_project, connected
from ..engine.building import building_summary
from .mapview import MapView
from .forms import ParamForm
from .charts import ResultsView, ClimateView

APP = "Tepelko"
GROUPS = [("building", "Budovy"), ("boiler", "Kotolne / zdroje CZT"), ("wwtp", "Čistiarne odpadových vôd"),
          ("sewer", "Kanalizačné zberače"), ("river", "Rieky"), ("source", "Iné zdroje tepla"),
          ("hp_site", "Strojovne TČ"), ("pipe", "Potrubia")]
MODES = [("rect", "Obdĺžnik (3 kliky)"), ("polygon", "Mnohouholník (body)"), ("pick", "Prevziať budovu z mapy (OSM)"),
         ("point", "Štandardný rozmer – klik do mapy")]


def color_icon(color, text="", size=24):
    pm = QPixmap(size, size); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color)); p.setPen(Qt.NoPen); p.drawRoundedRect(1, 1, size - 2, size - 2, 5, 5)
    if text:
        p.setPen(Qt.white); f = QFont(); f.setPixelSize(int(size * (0.5 if len(text) < 2 else 0.4))); f.setBold(True)
        p.setFont(f); p.drawText(pm.rect(), Qt.AlignCenter, text)
    p.end()
    return QIcon(pm)


def pipe_icon(kind):
    pm = QPixmap(24, 24); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    pen = p.pen(); pen.setWidth(4); pen.setColor(QColor("#d9480f" if kind == "hot" else "#1c7ed6"))
    if kind != "hot":
        pen.setStyle(Qt.DashLine)
    p.setPen(pen); p.drawLine(3, 20, 21, 4); p.end()
    return QIcon(pm)


# ----------------------------------------------------------------------- vlákna
class Worker(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int, str)

    def __init__(self, fn):
        super().__init__(); self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self))
        except Exception as e:
            self.failed.emit(f"{e}\n\n{traceback.format_exc(limit=4)}")


class Job(QObject):
    def __init__(self, win, on_done, on_fail=None):
        super().__init__(win); self.win, self.on_done, self.on_fail = win, on_done, on_fail

    @Slot(object)
    def ok(self, r):
        self.win.progress.hide(); self.on_done(r)

    @Slot(str)
    def fail(self, e):
        self.win.progress.hide(); self.win.status.setText("Chyba.")
        if self.on_fail:
            self.on_fail(e)
        else:
            QMessageBox.warning(self.win, APP, e)

    @Slot(int, int, str)
    def prog(self, i, n, t):
        self.win.progress.setRange(0, max(n, 1)); self.win.progress.setValue(i); self.win.status.setText(f"Počítam: {t}")


# ----------------------------------------------------------------------- dialógy
class LocationDialog(QDialog):
    """Výber lokality: vyhľadanie podľa názvu so zoznamom výsledkov alebo kliknutím do mapy."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Výber lokality projektu")
        self.result_place = None
        self.pick_on_map = False
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>Napíš obec, mestskú časť, ulicu alebo adresu</b> a stlač Enter. "
                             "Potom vyber správne miesto zo zoznamu."))
        hl = QHBoxLayout()
        self.q = QLineEdit(); self.q.setPlaceholderText("napr. Moldava nad Bodvou, Sídlisko Ťahanovce Košice, …")
        self.q.returnPressed.connect(self.search)
        b = QPushButton("Hľadať"); b.clicked.connect(self.search)
        self.sk = QCheckBox("len Slovensko"); self.sk.setChecked(True)
        hl.addWidget(self.q, 1); hl.addWidget(self.sk); hl.addWidget(b)
        lay.addLayout(hl)
        self.lst = QListWidget(); self.lst.itemDoubleClicked.connect(lambda *_: self.accept_sel())
        self.lst.currentItemChanged.connect(self.preview)
        lay.addWidget(self.lst, 1)
        self.msg = QLabel(""); self.msg.setStyleSheet("color:#555"); lay.addWidget(self.msg)
        hl = QHBoxLayout()
        bm = QPushButton("Vybrať kliknutím v mape…"); bm.clicked.connect(self.on_map)
        hl.addWidget(bm); hl.addStretch(1)
        self.ok = QPushButton("Použiť vybrané miesto"); self.ok.setDefault(False); self.ok.clicked.connect(self.accept_sel)
        self.ok.setEnabled(False)
        cancel = QPushButton("Zrušiť"); cancel.clicked.connect(self.reject)
        hl.addWidget(self.ok); hl.addWidget(cancel)
        lay.addLayout(hl)
        self.resize(720, 440)

    def search(self):
        q = self.q.text().strip()
        if not q:
            return
        from ..engine.location import search_places
        self.msg.setText("Hľadám…"); self.lst.clear()

        def done(res):
            self.lst.clear()
            for r in res:
                it = QListWidgetItem(f"{r['name']}  —  {r['display']}")
                it.setData(Qt.UserRole, r); self.lst.addItem(it)
            self.msg.setText(f"Nájdených {len(res)} miest. Vyber jedno (mapa sa naň presunie)." if res else
                             "Nič sa nenašlo. Skús iný názov, vypni „len Slovensko“ alebo vyber miesto kliknutím v mape.")
            if res:
                self.lst.setCurrentRow(0)

        def fail(e):
            self.msg.setText("Vyhľadávanie zlyhalo (internet?): " + e.split("\n")[0][:150])
        self.win.background(lambda w: search_places(q, self.sk.isChecked()), done, "Hľadám miesto…", fail)

    def preview(self, it, _prev=None):
        if not it:
            return
        r = it.data(Qt.UserRole)
        self.ok.setEnabled(True)
        self.win.map.fly_to(r["lat"], r["lon"], 15)
        self.win.map.set_location(r["lat"], r["lon"])

    def accept_sel(self):
        it = self.lst.currentItem()
        if it:
            self.result_place = it.data(Qt.UserRole)
            self.accept()

    def on_map(self):
        self.pick_on_map = True
        self.accept()


class OsmDialog(QDialog):
    def __init__(self, win, objs):
        super().__init__(win)
        self.setWindowTitle("Objekty v okolí z OpenStreetMap")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Zaškrtni objekty, ktoré chceš pridať do projektu. Kotolne bývajú v OSM neúplné – over ich."))
        self.lst = QListWidget(); lay.addWidget(self.lst, 1)
        labels = {"wwtp": ("wwtp", "ČOV"), "boiler": ("boiler", "Kotolňa / výhrevňa"), "river": ("river", "Rieka")}
        for k, items in objs.items():
            for o in items:
                if o.get("lat") is None:
                    continue
                t, lab = labels[k]
                it = QListWidgetItem(f"{lab}: {o['name']}  ({o['lat']:.5f}, {o['lon']:.5f})")
                it.setData(Qt.UserRole, (t, o)); it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Unchecked); self.lst.addItem(it)
        if not self.lst.count():
            self.lst.addItem("Nič sa nenašlo v okruhu 5 km.")
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Pridať vybrané")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject); lay.addWidget(bb)
        self.resize(640, 420)

    def chosen(self):
        return [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count())
                if self.lst.item(i).data(Qt.UserRole) and self.lst.item(i).checkState() == Qt.Checked]


# ----------------------------------------------------------------------- sprievodca
class GuidePanel(QFrame):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setObjectName("guide")
        self.grid = QGridLayout(self); self.grid.setContentsMargins(6, 6, 6, 6); self.grid.setVerticalSpacing(3)
        self.rows = []
        steps = [
            ("Lokalita", [("Vybrať…", win.choose_location)]),
            ("Klíma lokality", [("Načítať", win.load_climate)]),
            ("Kotolňa (zdroj CZT)", [("Nakresliť", lambda: win.start_draw("boiler", "rect"))]),
            ("Budovy napojené na sieť", [("Nakresliť", lambda: win.start_draw("building", "rect")),
                                         ("Z mapy", lambda: win.start_draw("building", "pick"))]),
            ("Nízkopotenciálne zdroje", [("Pridať…", self.sources_menu)]),
            ("Potrubia (trasy)", [("Teplovod", lambda: win.start_draw("pipe", "line", kind="hot")),
                                  ("Studené", lambda: win.start_draw("pipe", "line", kind="cold"))]),
            ("Varianty riešenia", [("Nový", win.add_variant)]),
            ("Výpočet a výsledky", [("Spustiť", win.run_sim)]),
        ]
        for i, (label, btns) in enumerate(steps):
            lab = QLabel(); self.grid.addWidget(lab, i, 0)
            col = 1
            for text, fn in btns:
                b = QPushButton(text); b.setObjectName("guidebtn"); b.clicked.connect(fn)
                self.grid.addWidget(b, i, col); col += 1
            self.rows.append((label, lab))
        self.grid.setColumnStretch(0, 1)

    def sources_menu(self):
        m = QMenu(self)
        for t in ("wwtp", "sewer", "river", "source", "hp_site"):
            mode = "rect" if OBJECT_TYPES[t]["geom"] == "polygon" else "point"
            m.addAction(color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"]), OBJECT_TYPES[t]["label"],
                        lambda t=t, mode=mode: self.win.start_draw(t, mode))
        m.exec(self.cursor().pos())

    def refresh(self):
        p = self.win.project
        done = [p.settings.get("location_set", False), p.climate is not None, bool(p.by_type("boiler")),
                bool(p.by_type("building")), bool(p.by_type("wwtp", "sewer", "river", "source")),
                bool(p.by_type("pipe")), bool(p.variants), self.win.last_results is not None]
        counts = ["", "", len(p.by_type("boiler")), len(p.by_type("building")),
                  len(p.by_type("wwtp", "sewer", "river", "source")), len(p.by_type("pipe")), len(p.variants), ""]
        first_open = done.index(False) if False in done else -1
        for i, ((label, lab), d, c) in enumerate(zip(self.rows, done, counts)):
            mark = "<span style='color:#2e7d32'>✔</span>" if d else ("<span style='color:#e65100'>➜</span>"
                                                                       if i == first_open else "<span style='color:#90a4ae'>○</span>")
            cnt = f" <span style='color:#607d8b'>({c})</span>" if c not in ("", 0) else ""
            bold = "font-weight:bold;" if i == first_open else ""
            lab.setText(f"{mark} <span style='{bold}'>{i + 1}. {label}</span>{cnt}")


# ----------------------------------------------------------------------- hlavné okno
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project()
        self.wx = None
        self.last_results = None
        self._threads = []
        self.undo_stack, self.redo_stack = [], []
        self._current_snap = None
        self._last_edit = (None, 0.0)
        self.form = None
        self.current_key = None
        self.pending_kind = "hot"
        self._build_ui()
        scr = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1500, scr.width() - 20), min(920, scr.height() - 50))
        self.resizeDocks([self.props], [min(470, max(340, scr.width() // 4))], Qt.Horizontal)
        if scr.width() < 1300:
            self.findChild(QToolBar, "tb").setToolButtonStyle(Qt.ToolButtonIconOnly)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        st = self.style()
        mb = self.menuBar()
        m = mb.addMenu("&Súbor")
        self.act(m, "Nový projekt…", self.new_project, QKeySequence.New, st.standardIcon(QStyle.SP_FileIcon))
        self.act(m, "Otvoriť vzorový projekt", lambda: self.confirm_discard() and self.set_project(example_project()))
        self.act(m, "Otvoriť…", self.open_project, QKeySequence.Open, st.standardIcon(QStyle.SP_DialogOpenButton))
        self.act(m, "Uložiť", self.save_project, QKeySequence.Save, st.standardIcon(QStyle.SP_DialogSaveButton))
        self.act(m, "Uložiť ako…", lambda: self.save_project(True), QKeySequence.SaveAs)
        m.addSeparator(); self.act(m, "Koniec", self.close, QKeySequence.Quit)
        m = mb.addMenu("Úpr&avy")
        self.a_undo = self.act(m, "Späť", self.undo, QKeySequence.Undo)
        self.a_redo = self.act(m, "Znova", self.redo, QKeySequence.Redo)
        m.addSeparator()
        self.act(m, "Odstrániť vybraný objekt", self.delete_selected, QKeySequence.Delete)
        self.act(m, "Duplikovať vybraný objekt / variant", self.duplicate_selected, QKeySequence("Ctrl+D"))
        m = mb.addMenu("&Lokalita")
        self.act(m, "Vybrať lokalitu…", self.choose_location, QKeySequence("Ctrl+L"))
        self.act(m, "Nájsť ČOV, kotolne a rieky v okolí (OpenStreetMap)…", self.osm_survey)
        self.act(m, "Načítať klimatické dáta", self.load_climate)
        m = mb.addMenu("&Objekty")
        for t, _ in GROUPS:
            if t == "pipe":
                self.act(m, "Potrubie – teplovod", lambda: self.start_draw("pipe", "line", kind="hot"), icon=pipe_icon("hot"))
                self.act(m, "Potrubie – studené (zdroj → TČ)", lambda: self.start_draw("pipe", "line", kind="cold"),
                         icon=pipe_icon("cold"))
            elif OBJECT_TYPES[t]["geom"] == "polygon":
                sub = m.addMenu(color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"]), OBJECT_TYPES[t]["label"])
                for mode, lab in MODES:
                    if mode == "pick" and t not in ("building", "boiler", "hp_site"):
                        continue
                    self.act(sub, lab, lambda _=False, t=t, mode=mode: self.start_draw(t, mode))
            else:
                self.act(m, OBJECT_TYPES[t]["label"], lambda _=False, t=t: self.start_draw(t, "point"),
                         icon=color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"]))
        m.addSeparator(); self.act(m, "Nový variant riešenia", self.add_variant)
        self.act(m, "Knižnica konštrukcií a materiálov…", self.edit_library)
        m = mb.addMenu("&Zobraziť")
        self.act(m, "Mapa 2D", lambda: self.map.set_3d(False), QKeySequence("F2"))
        self.act(m, "Mapa 3D", lambda: self.map.set_3d(True), QKeySequence("F3"))
        self.act(m, "Celý projekt", lambda: self.map.fit_all(), QKeySequence("F4"))
        m = mb.addMenu("&Výpočet")
        self.act(m, "Spustiť simuláciu (budovy + varianty)", self.run_sim, QKeySequence("F5"),
                 st.standardIcon(QStyle.SP_MediaPlay))
        m = mb.addMenu("&Pomoc")
        self.act(m, "Ako začať", self.help)
        self.act(m, "O programe", self.about)

        tb = QToolBar("Nástroje"); tb.setObjectName("tb"); tb.setIconSize(QSize(24, 24))
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon); self.addToolBar(tb)
        tb.addAction(st.standardIcon(QStyle.SP_FileIcon), "Nový", self.new_project)
        tb.addAction(st.standardIcon(QStyle.SP_DialogOpenButton), "Otvoriť", self.open_project)
        tb.addAction(st.standardIcon(QStyle.SP_DialogSaveButton), "Uložiť", self.save_project)
        tb.addAction(st.standardIcon(QStyle.SP_ArrowBack), "Späť", self.undo)
        tb.addSeparator()
        tb.addAction(color_icon("#d32f2f", "⌖"), "Lokalita", self.choose_location)
        tb.addSeparator()
        for t, _ in GROUPS:
            d = OBJECT_TYPES[t]
            if t == "pipe":
                btn = QToolButton(); btn.setText("Potrubie"); btn.setIcon(pipe_icon("hot"))
                btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon); btn.setPopupMode(QToolButton.MenuButtonPopup)
                menu = QMenu(btn)
                menu.addAction(pipe_icon("hot"), "Teplovod (TČ → sieť)", lambda: self.start_draw("pipe", "line", kind="hot"))
                menu.addAction(pipe_icon("cold"), "Studené potrubie (zdroj → TČ)",
                               lambda: self.start_draw("pipe", "line", kind="cold"))
                btn.setMenu(menu); btn.clicked.connect(lambda: self.start_draw("pipe", "line", kind="hot"))
                tb.addWidget(btn)
                continue
            btn = QToolButton(); btn.setText(d["short"]); btn.setIcon(color_icon(d["color"], d["icon"]))
            btn.setToolTip(f"Pridať: {d['label']}"); btn.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            if d["geom"] == "polygon":
                btn.setPopupMode(QToolButton.MenuButtonPopup)
                menu = QMenu(btn)
                for mode, lab in MODES:
                    if mode == "pick" and t not in ("building", "boiler", "hp_site"):
                        continue
                    menu.addAction(lab, lambda t=t, mode=mode: self.start_draw(t, mode))
                btn.setMenu(menu)
                btn.clicked.connect(lambda _=False, t=t: self.start_draw(t, "rect"))
            else:
                btn.clicked.connect(lambda _=False, t=t: self.start_draw(t, "point"))
            tb.addWidget(btn)
        tb.addSeparator()
        tb.addAction(color_icon("#455a64", "2D"), "2D", lambda: self.map.set_3d(False))
        tb.addAction(color_icon("#455a64", "3D"), "3D", lambda: self.map.set_3d(True))
        tb.addSeparator()
        tb.addAction(color_icon("#0277bd", "☀"), "Klíma", self.load_climate)
        a = tb.addAction(color_icon("#2e7d32", "▶"), "Výpočet (F5)", self.run_sim)

        # ľavý panel: sprievodca + strom
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0, 0, 0, 0); ll.setSpacing(0)
        cap = QLabel("  Postup práce"); cap.setObjectName("cap"); ll.addWidget(cap)
        self.guide = GuidePanel(self); ll.addWidget(self.guide)
        cap = QLabel("  Projekt"); cap.setObjectName("cap"); ll.addWidget(cap)
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True); self.tree.setIconSize(QSize(16, 16))
        self.tree.itemSelectionChanged.connect(self.on_tree_select)
        self.tree.itemDoubleClicked.connect(self.on_tree_double)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        ll.addWidget(self.tree, 1)
        d = QDockWidget("Projekt", self); d.setWidget(left); d.setObjectName("dock_tree")
        d.setTitleBarWidget(QWidget()); d.setFeatures(QDockWidget.NoDockWidgetFeatures)
        d.setMinimumWidth(250)
        self.addDockWidget(Qt.LeftDockWidgetArea, d)

        self.props = QDockWidget("Vlastnosti", self); self.props.setObjectName("dock_props")
        self.props.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.props.setMinimumWidth(340)
        self.addDockWidget(Qt.RightDockWidgetArea, self.props)

        self.tabs = QTabWidget()
        self.map = MapView(); self.tabs.addTab(self.map, "Mapa a geometria (2D / 3D)")
        self.climate_view = ClimateView(); self.tabs.addTab(self.climate_view, "Klíma lokality")
        self.results = ResultsView(); self.tabs.addTab(self.results, "Výsledky")
        self.setCentralWidget(self.tabs)
        br = self.map.bridge
        br.sigCreated.connect(self.on_map_created)
        br.sigGeometry.connect(self.on_map_geometry)
        br.sigSelected.connect(self.on_map_selected)
        br.sigContext.connect(self.on_map_context)
        br.sigSurroundings.connect(self.on_surroundings)
        br.sigDrawCancelled.connect(lambda: self.status.setText("Kreslenie zrušené."))
        br.sigReady.connect(self.on_map_ready)

        self.status = QLabel(); self.progress = QProgressBar(); self.progress.setMaximumWidth(220); self.progress.hide()
        self.statusBar().addWidget(self.status, 1); self.statusBar().addPermanentWidget(self.progress)

    def act(self, menu, text, fn, shortcut=None, icon=None):
        a = QAction(text, self)
        if icon:
            a.setIcon(icon)
        if shortcut:
            a.setShortcut(shortcut)
        a.triggered.connect(fn); menu.addAction(a)
        return a

    # --------------------------------------------------------- projekt
    def set_project(self, p: Project, fit=True):
        self.project = p
        self.wx = clim.weather_from_dict(p.climate) if p.climate else None
        self.last_results = None
        self.climate_view.show_climate(self.wx, self.climate_label())
        self.undo_stack, self.redo_stack = [], []
        self._current_snap = p.snapshot()
        self.refresh_all(("settings", None))
        s = p.settings
        if s.get("location_set") or p.objects:
            self.map.set_location(s["lat"], s["lon"])
        if fit and p.objects:
            self.map.fit_all()
        elif s.get("location_set"):
            self.map.fly_to(s["lat"], s["lon"], 15)
        self.update_title()

    def refresh_all(self, select=None):
        self.rebuild_tree(select)
        self.map.set_objects(self.project)
        self.guide.refresh()
        self.update_undo_actions()

    def on_map_ready(self):
        self.map.set_objects(self.project)
        s = self.project.settings
        if self.project.objects:
            self.map.fit_all()
        if s.get("location_set") or self.project.objects:
            self.map.set_location(s["lat"], s["lon"])
            if not self.project.objects:
                self.map.fly_to(s["lat"], s["lon"], 15)

    def climate_label(self):
        c = self.project.climate
        return f"<b>{self.project.settings.get('name')}</b> ({c.get('source_label', '') if c else ''})"

    def update_title(self):
        name = os.path.basename(self.project.path) if self.project.path else "nový projekt"
        self.setWindowTitle(f"{APP} {__version__} – {self.project.settings.get('name')} [{name}]"
                            f"{' *' if self.project.dirty else ''}")

    # --- späť / znova ---
    def commit(self, coalesce_key=None):
        """Volať po každej zmene projektu. Uloží predchádzajúci stav do zásobníka „Späť“."""
        now = time.time()
        if coalesce_key and self._last_edit[0] == coalesce_key and now - self._last_edit[1] < 2.0:
            self._current_snap = self.project.snapshot()
        else:
            if self._current_snap is not None:
                self.undo_stack.append(self._current_snap)
                del self.undo_stack[:-100]
            self._current_snap = self.project.snapshot()
            self.redo_stack.clear()
        self._last_edit = (coalesce_key, now)
        self.project.dirty = True
        self.update_title(); self.update_undo_actions(); self.guide.refresh()

    def update_undo_actions(self):
        self.a_undo.setEnabled(bool(self.undo_stack)); self.a_redo.setEnabled(bool(self.redo_stack))

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self._current_snap)
        self._current_snap = self.undo_stack.pop()
        self.project.restore(self._current_snap); self.project.dirty = True
        self._last_edit = (None, 0)
        self.refresh_all(self.current_key); self.update_title()
        self.status.setText("Vrátená posledná zmena.")

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self._current_snap)
        self._current_snap = self.redo_stack.pop()
        self.project.restore(self._current_snap); self.project.dirty = True
        self._last_edit = (None, 0)
        self.refresh_all(self.current_key); self.update_title()

    def confirm_discard(self):
        if not self.project.dirty:
            return True
        r = QMessageBox.question(self, APP, "Projekt má neuložené zmeny. Uložiť?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def new_project(self):
        if not self.confirm_discard():
            return
        self.set_project(Project())
        self.choose_location()

    def open_project(self, path=None):
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Otvoriť projekt", "", f"Projekt Tepelko (*{FILE_EXT})")
        if path:
            try:
                self.set_project(Project.load(path))
                self.status.setText(f"Otvorené: {path}")
            except Exception as e:
                QMessageBox.critical(self, APP, f"Projekt sa nepodarilo otvoriť:\n{e}")

    def save_project(self, as_new=False):
        path = self.project.path
        if as_new or not path:
            path, _ = QFileDialog.getSaveFileName(self, "Uložiť projekt", f"{self.project.settings['name']}{FILE_EXT}",
                                                  f"Projekt Tepelko (*{FILE_EXT})")
            if not path:
                return False
            if not path.endswith(FILE_EXT):
                path += FILE_EXT
        try:
            self.project.save(path)
        except Exception as e:
            QMessageBox.critical(self, APP, f"Uloženie zlyhalo:\n{e}")
            return False
        self.update_title(); self.status.setText(f"Uložené: {path}")
        return True

    def closeEvent(self, e):
        e.accept() if self.confirm_discard() else e.ignore()

    # --------------------------------------------------------- lokalita
    def choose_location(self):
        d = LocationDialog(self)
        if not d.exec():
            return
        if d.pick_on_map:
            self.tabs.setCurrentWidget(self.map)
            self.map.start_draw("__location__", "location", "Lokalita")
            self.status.setText("Klikni do mapy na miesto lokality.")
            return
        r = d.result_place
        if r:
            self.set_location(r["lat"], r["lon"], r["name"])

    def set_location(self, lat, lon, name=None):
        s = self.project.settings
        s.update(lat=round(lat, 6), lon=round(lon, 6), location_set=True)
        if name and (s.get("name") in ("Nová lokalita", "") or not self.project.objects):
            s["name"] = name
        self.project.climate = None; self.wx = None
        self.map.set_location(lat, lon)
        if not self.project.objects:
            self.map.fly_to(lat, lon, 15)
        self.commit()
        self.rebuild_tree(self.current_key)
        if self.current_key and self.current_key[0] == "settings":
            self.show_form(self.current_key)
        self.status.setText(f"Lokalita nastavená: {s['name']} ({lat:.5f}, {lon:.5f}). "
                            "Ďalší krok: nakresli kotolňu a budovy (panel nástrojov hore).")

    # ------------------------------------------------------------- strom
    def rebuild_tree(self, select=None):
        self.tree.blockSignals(True); self.tree.clear()
        p = self.project
        root = QTreeWidgetItem(self.tree, [f"{p.settings['name']}  (lokalita, klíma, ekonomika)"])
        root.setData(0, Qt.UserRole, ("settings", None)); root.setIcon(0, color_icon("#d32f2f", "⌖", 16))
        f = QFont(); f.setBold(True); root.setFont(0, f)
        for t, label in GROUPS:
            objs = p.by_type(t)
            g = QTreeWidgetItem(root, [f"{label} ({len(objs)})"]); g.setData(0, Qt.UserRole, ("group", t))
            g.setIcon(0, color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"], 16) if t != "pipe" else pipe_icon("hot"))
            for o in objs:
                txt = o["name"]
                if t == "pipe":
                    txt += f"  [{p.pipe_length(o):.0f} m, {'teplovod' if o['params']['kind'] == 'hot' else 'studené'}]"
                elif t == "building":
                    bo = p.objects.get(o["params"].get("boiler"))
                    txt += f"  [{o['params'].get('floors')} NP" + (f", → {bo['name']}]" if bo else ", nenapojená]")
                it = QTreeWidgetItem(g, [txt]); it.setData(0, Qt.UserRole, ("obj", o["id"]))
                if t == "pipe":
                    it.setIcon(0, pipe_icon(o["params"]["kind"]))
        g = QTreeWidgetItem(root, [f"Varianty riešenia ({len(p.variants)})"]); g.setData(0, Qt.UserRole, ("group", "variant"))
        g.setIcon(0, color_icon("#546e7a", "V", 16))
        for v in p.variants.values():
            it = QTreeWidgetItem(g, [v["name"]]); it.setData(0, Qt.UserRole, ("var", v["id"]))
        lib = QTreeWidgetItem(root, [f"Knižnica konštrukcií ({len(p.library['constructions'])})"])
        lib.setData(0, Qt.UserRole, ("library", None)); lib.setIcon(0, color_icon("#795548", "▤", 16))
        self.tree.expandAll(); self.tree.blockSignals(False)
        if select:
            self._select_tree(select)
        self.update_title()

    def _select_tree(self, key):
        stack = [self.tree.invisibleRootItem()]
        while stack:
            n = stack.pop()
            for i in range(n.childCount()):
                c = n.child(i)
                if c.data(0, Qt.UserRole) == tuple(key):
                    self.tree.setCurrentItem(c); self.tree.scrollToItem(c)
                    self.show_form(tuple(key))
                    return
                stack.append(c)

    def on_tree_select(self):
        it = self.tree.currentItem()
        if not it:
            return
        key = it.data(0, Qt.UserRole)
        if key and key[0] == "library":
            self.edit_library(); return
        self.show_form(key)
        if key and key[0] == "obj":
            self.map.select(key[1], fly=True)
        else:
            self.map.select("", fly=False)

    def on_tree_double(self, it, _col):
        key = it.data(0, Qt.UserRole)
        if key and key[0] == "obj":
            self.tabs.setCurrentWidget(self.map)
            self.map.select(key[1], fly=True)

    def on_map_selected(self, oid):
        if oid:
            self._select_tree(("obj", oid))
        else:
            self.tree.clearSelection()

    def tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it:
            return
        kind, ref = it.data(0, Qt.UserRole)
        m = QMenu(self)
        if kind == "group" and ref == "variant":
            m.addAction("Nový variant", self.add_variant)
        elif kind == "group":
            d = OBJECT_TYPES[ref]
            if ref == "pipe":
                m.addAction("Nakresliť teplovod", lambda: self.start_draw("pipe", "line", kind="hot"))
                m.addAction("Nakresliť studené potrubie", lambda: self.start_draw("pipe", "line", kind="cold"))
            elif d["geom"] == "polygon":
                for mode, lab in MODES:
                    if mode == "pick" and ref not in ("building", "boiler", "hp_site"):
                        continue
                    m.addAction(f"Pridať – {lab}", lambda mode=mode: self.start_draw(ref, mode))
            else:
                m.addAction(f"Pridať: {d['label']}", lambda: self.start_draw(ref, "point"))
        elif kind in ("obj", "var"):
            if kind == "obj":
                m.addAction("Ukázať v mape", lambda: (self.tabs.setCurrentWidget(self.map), self.map.select(ref, True)))
                if self.project.objects[ref]["type"] == "building":
                    m.addAction("Analyzovať okolie (tienenie, vietor)", lambda: self.analyze_surroundings(ref))
            m.addAction("Duplikovať", self.duplicate_selected)
            m.addAction("Odstrániť", self.delete_selected)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # --------------------------------------------------------- formuláre
    def show_form(self, key):
        key = tuple(key) if key else (None, None)
        self.current_key = key
        kind, ref = key
        p = self.project
        f = None
        if kind == "settings":
            s = p.settings
            info = (f"Lokalita: <b>{s['lat']:.5f}, {s['lon']:.5f}</b>" if s.get("location_set")
                    else "<b style='color:#c62828'>Lokalita ešte nie je zvolená.</b>")
            info += f"<br>Klíma: {'načítaná' if p.climate else 'nenačítaná (načíta sa pri výpočte)'}"
            f = ParamForm(p, "Projekt – lokalita, klíma, ekonomika", PROJECT_SCHEMA, s, info=info,
                          buttons=[("Vybrať lokalitu…", self.choose_location), ("Načítať klímu", self.load_climate)])
            f.changed.connect(self.on_settings_changed)
        elif kind == "obj" and ref in p.objects:
            o = p.objects[ref]; t = OBJECT_TYPES[o["type"]]
            buttons = [("Ukázať v mape", lambda: (self.tabs.setCurrentWidget(self.map), self.map.select(ref, True)))]
            if o["type"] == "building":
                buttons.append(("Analyzovať okolie z mapy", lambda: self.analyze_surroundings(ref)))
            if o["type"] == "boiler":
                buttons.append(("Napojiť všetky budovy", lambda: self.connect_all(ref)))
            f = ParamForm(p, t["label"], t["groups"], o["params"], name=o["name"], info=self.object_info(o),
                          buttons=buttons)
            f.changed.connect(lambda k: self.on_obj_changed(ref, k))
            f.nameChanged.connect(lambda n: self.rename(("obj", ref), n))
        elif kind == "var" and ref in p.variants:
            v = p.variants[ref]
            f = ParamForm(p, "Variant riešenia", VARIANT_SCHEMA, v["params"], name=v["name"],
                          info="Variant = sieť (kotolňa) + nízkopotenciálny zdroj + miesto TČ + použité potrubia. "
                               "Varianty sa porovnajú vo výsledkoch.")
            f.changed.connect(lambda k: self.commit(("var", ref, k)))
            f.nameChanged.connect(lambda n: self.rename(("var", ref), n))
        elif kind == "group":
            lbl = "Varianty riešenia" if ref == "variant" else OBJECT_TYPES[ref]["label"]
            w = QLabel(f"<h3>{lbl}</h3><p>Vyber objekt v strome alebo kliknutím v mape.</p>"
                       "<p>Nový objekt pridáš tlačidlom na paneli nástrojov hore, pravým tlačidlom myši v strome "
                       "alebo pravým tlačidlom priamo v mape.</p>")
            w.setWordWrap(True); w.setAlignment(Qt.AlignTop); w.setMargin(10)
            self.props.setWidget(w); self.form = None
            return
        if f is None:
            self.props.setWidget(QLabel("")); self.form = None
            return
        self.form = f
        self.props.setWidget(f)

    def object_info(self, o):
        p = self.project
        if o["type"] == "pipe":
            ov = o["params"].get("length_override_m", 0)
            return (f"Dĺžka podľa trasy: <b>{geo_length_m(o['geometry']['coords']):.0f} m</b>"
                    + (f", použitá zadaná: {ov:.0f} m" if ov else "") +
                    ". Body trasy ťaháš v mape, klik na stred úseku pridá bod, pravé tlačidlo na bode ho zmaže.")
        if o["geometry"]["type"] == "point":
            c = o["geometry"]["coords"][0]
            return f"Poloha: {c[1]:.5f}, {c[0]:.5f} – presuň ťahaním značky v mape."
        if o["type"] == "building":
            s = building_summary(o, p.library)
            U = s["U"]
            return (f"Pôdorys <b>{s['A_footprint']:.0f} m²</b>, obvod {s['perimeter']:.0f} m, "
                    f"podlahová plocha <b>{s['A_floor']:.0f} m²</b>, objem {s['V']:.0f} m³, A/V {s['shape_factor']:.2f}<br>"
                    f"U: stena {U['con_wall']:.2f}, strecha {U['con_roof']:.2f}, podlaha {U['con_floor']:.2f}, "
                    f"okno {U['con_window']:.2f} W/m²K; okná {s['A_win']:.0f} m²; priem. U obálky "
                    f"<b>{s['H_tr_spec']:.2f} W/m²K</b><br>"
                    "<i>Pôdorys upravíš ťahaním bodov v mape, výšku tu v karte Všeobecné.</i>")
        from ..engine.building import footprint_geometry
        A, per, _ = footprint_geometry(o["geometry"]["coords"])
        extra = ""
        if o["type"] == "boiler":
            n = connected(p, o["id"])
            extra = f"<br>Napojené budovy: <b>{len(n)}</b>" + ("" if n else " – potreba sa berie z ročnej hodnoty")
        return f"Pôdorys {A:.0f} m², obvod {per:.0f} m. Tvar upravíš ťahaním bodov v mape.{extra}"

    def on_settings_changed(self, key):
        self.commit(("settings", key))
        s = self.project.settings
        if key in ("lat", "lon"):
            s["location_set"] = True
            self.map.set_location(s["lat"], s["lon"]); self.map.fly_to(s["lat"], s["lon"], 15)
        if key in ("climate_source", "climate_year", "epw_path", "lat", "lon"):
            self.project.climate = None; self.wx = None
        if key == "name":
            self.tree.topLevelItem(0).setText(0, f"{s['name']}  (lokalita, klíma, ekonomika)")

    def on_obj_changed(self, oid, key):
        o = self.project.objects[oid]
        if key == "height_m" and o["type"] == "building":
            o["params"]["floors"] = max(1, int(round(o["params"]["height_m"] / 3.0)))
            if self.form and "floors" in self.form.widgets:
                w = self.form.widgets["floors"]; w.blockSignals(True); w.setValue(o["params"]["floors"]); w.blockSignals(False)
        self.commit(("obj", oid, key))
        if key in ("height_m", "kind", "length_override_m"):
            self.map.set_objects(self.project)
        if key in ("kind", "boiler", "floors", "height_m", "length_override_m"):
            self.rebuild_tree_keep()
        if self.form:
            self.form.set_info(self.object_info(o))

    def rebuild_tree_keep(self):
        self.rebuild_tree(None)
        if self.current_key:
            stack = [self.tree.invisibleRootItem()]
            self.tree.blockSignals(True)
            while stack:
                n = stack.pop()
                for i in range(n.childCount()):
                    c = n.child(i)
                    if c.data(0, Qt.UserRole) == self.current_key:
                        self.tree.setCurrentItem(c)
                    stack.append(c)
            self.tree.blockSignals(False)

    def rename(self, key, name):
        kind, ref = key
        (self.project.objects if kind == "obj" else self.project.variants)[ref]["name"] = name
        self.commit(); self.rebuild_tree_keep(); self.map.set_objects(self.project)

    def connect_all(self, boiler_id):
        for b in self.project.by_type("building"):
            b["params"]["boiler"] = boiler_id
        self.commit(); self.rebuild_tree_keep()
        self.status.setText("Všetky budovy napojené na zvolenú kotolňu.")
        if self.form:
            self.form.set_info(self.object_info(self.project.objects[boiler_id]))

    # ------------------------------------------------------------ mapa
    def start_draw(self, otype, mode, kind="hot"):
        if otype == "pipe":
            self.pending_kind = kind
        self.tabs.setCurrentWidget(self.map)
        label = OBJECT_TYPES[otype]["short"] if otype in OBJECT_TYPES else otype
        if otype == "pipe":
            label = "Teplovod" if kind == "hot" else "Studené potrubie"
        self.map.start_draw(otype, mode, label)
        self.status.setText(f"Kreslenie: {label}. Pokyny sú v modrom pruhu nad mapou. Esc = zrušiť.")

    def _snap(self, pt, max_m=40):
        best, bd = None, max_m
        for o in self.project.objects.values():
            if o["type"] == "pipe":
                continue
            c = self.project.anchor(o)
            d = geo_length_m([pt, c])
            if d < bd:
                best, bd = c, d
        return [round(best[0], 7), round(best[1], 7)] if best else pt

    def on_map_created(self, otype, mode, coords, extra):
        if otype == "__location__":
            self.set_location(coords[0][1], coords[0][0]); return
        params = {}
        if otype == "pipe":
            if len(coords) < 2:
                return
            coords = [self._snap(coords[0])] + coords[1:-1] + [self._snap(coords[-1])]
            params["kind"] = self.pending_kind
            if self.pending_kind == "cold":
                params.update(u_w_mk=1.5, r_pa_m=150.0, cost_eur_m=420.0)
        if mode == "pick":
            h = extra.get("height")
            if h:
                params["height_m"] = round(float(h), 1)
                if otype == "building":
                    params["floors"] = max(1, int(round(float(h) / 3.0)))
        o = self.project.add_object(otype, coords, params=params)
        self.commit()
        self.rebuild_tree(None)
        self.map.set_objects(self.project)
        self._select_tree(("obj", o["id"]))
        self.map.select(o["id"], fly=False)
        hint = {"building": "Zadaj výšku, konštrukcie a zisky vpravo. Budova je napojená na kotolňu.",
                "boiler": "Zadaj teploty siete vpravo. Ďalší krok: budovy.",
                "pipe": "Potrubie použiješ vo variante riešenia."}.get(otype, "Zadaj parametre vpravo.")
        self.status.setText(f"Pridané: {o['name']}. {hint}")

    def on_map_geometry(self, oid, coords):
        o = self.project.objects.get(oid)
        if not o:
            return
        o["geometry"]["coords"] = coords
        self.commit(("geom", oid))
        if o["type"] == "pipe":
            self.rebuild_tree_keep()
        self.map.set_objects(self.project)
        if self.form and self.current_key == ("obj", oid):
            self.form.set_info(self.object_info(o))

    def on_map_context(self, action, oid, lon, lat):
        if action == "location":
            self.set_location(lat, lon)
        elif action == "select" and oid:
            self._select_tree(("obj", oid))
        elif action == "delete" and oid:
            self._select_tree(("obj", oid)); self.delete_selected()
        elif action.startswith("add:"):
            t = action[4:]
            o = self.project.add_object(t, [[lon, lat]])
            self.commit(); self.rebuild_tree(None); self.map.set_objects(self.project)
            self._select_tree(("obj", o["id"])); self.map.select(o["id"], fly=False)
            self.status.setText(f"Pridané: {o['name']}. " + ("Tvar uprav ťahaním bodov v mape." if OBJECT_TYPES[t]["geom"] == "polygon" else "Polohu zmeníš ťahaním značky."))

    def analyze_surroundings(self, oid):
        self.tabs.setCurrentWidget(self.map)
        self.map.select(oid, fly=True)
        QTimer.singleShot(1500, lambda: self.map.analyze(oid, lambda r: self.on_surroundings(oid, json.loads(r) if r else {})))

    def on_surroundings(self, oid, r):
        o = self.project.objects.get(oid)
        if not o or not r:
            return
        if not r.get("loaded"):
            QMessageBox.information(self, APP, "Okolitá zástavba z OpenStreetMap nie je načítaná. Priblíž mapu k budove "
                                               "(zoom ≥ 15, zapnuté tlačidlo „Zástavba“) a skús znova.")
            return
        o["params"]["horizon_deg"] = [round(max(x, 0), 1) for x in r["horizon"]]
        o["params"]["wind_shelter"] = r["shelter"]
        self.commit()
        if self.form and self.current_key == ("obj", oid):
            self.form.set_value("horizon_deg", o["params"]["horizon_deg"])
            self.form.set_value("wind_shelter", o["params"]["wind_shelter"])
        txt = ", ".join(f"{d} {h:.0f}°" for d, h in zip(DIR8, o["params"]["horizon_deg"]))
        self.status.setText(f"Okolie {o['name']}: {r['buildings']} budov v okruhu 200 m. Horizont: {txt}")

    def delete_selected(self):
        it = self.tree.currentItem()
        if not it:
            return
        kind, ref = it.data(0, Qt.UserRole)
        if kind == "obj":
            name = self.project.objects[ref]["name"]
            self.project.remove_object(ref)
        elif kind == "var":
            name = self.project.variants[ref]["name"]
            self.project.variants.pop(ref, None)
        else:
            return
        self.commit(); self.current_key = None
        self.rebuild_tree(None); self.map.set_objects(self.project); self.show_form(("settings", None))
        self.status.setText(f"Odstránené: {name} (Ctrl+Z vráti).")

    def duplicate_selected(self):
        it = self.tree.currentItem()
        if not it:
            return
        kind, ref = it.data(0, Qt.UserRole)
        if kind == "var":
            src = self.project.variants[ref]
            v = self.project.add_variant(src["name"] + " (kópia)", copy.deepcopy(src["params"]))
            self.commit(); self.rebuild_tree(("var", v["id"]))
        elif kind == "obj":
            src = self.project.objects[ref]
            coords = [[c[0] + 0.0003, c[1] - 0.0002] for c in src["geometry"]["coords"]]
            o = self.project.add_object(src["type"], coords, src["name"] + " (kópia)", copy.deepcopy(src["params"]))
            self.commit(); self.rebuild_tree(None); self.map.set_objects(self.project); self._select_tree(("obj", o["id"]))

    def add_variant(self):
        b = self.project.by_type("boiler")
        v = self.project.add_variant(params={"boiler": b[0]["id"] if b else ""})
        self.commit(); self.rebuild_tree(("var", v["id"]))
        self.status.setText("Nový variant: vyber zdroj, miesto TČ a potrubia vpravo.")

    def edit_library(self):
        from .library import LibraryDialog
        snap = json.dumps(self.project.library)
        d = LibraryDialog(self.project, self)
        d.exec()
        if json.dumps(self.project.library) != snap:
            self.commit(); self.rebuild_tree_keep()
            if self.current_key:
                self.show_form(self.current_key)

    # ---------------------------------------------------- vlákna / online
    def background(self, fn, on_done, msg, on_fail=None):
        th = QThread(self); w = Worker(fn); w.moveToThread(th); job = Job(self, on_done, on_fail)
        th.started.connect(w.run)
        w.done.connect(job.ok); w.failed.connect(job.fail); w.progress.connect(job.prog)
        w.done.connect(th.quit); w.failed.connect(th.quit)
        entry = (th, w, job)
        self._threads.append(entry)
        th.finished.connect(lambda: self._threads.remove(entry) if entry in self._threads else None)
        self.progress.setRange(0, 0); self.progress.show(); self.status.setText(msg)
        th.start()

    def osm_survey(self):
        from ..engine.location import overpass_objects
        s = self.project.settings

        def done(objs):
            d = OsmDialog(self, objs)
            if d.exec():
                for t, o in d.chosen():
                    self.project.add_object(t, [[o["lon"], o["lat"]]], name=o["name"] if o["name"] != "(bez názvu)" else None)
                self.commit(); self.rebuild_tree(None); self.map.set_objects(self.project)
            self.status.setText("Hotovo.")
        self.background(lambda w: overpass_objects(s["lat"], s["lon"], 5000), done, "Hľadám objekty v OpenStreetMap…")

    def _fetch_weather(self):
        s = self.project.settings
        try:
            wx = clim.weather_from_settings(s); label = s["climate_source"]
        except Exception as e:
            if s["climate_source"] == "synthetic":
                raise
            wx = clim.synthetic_full(int(s.get("climate_year", 2023)), s["lat"])
            label = f"SYNTETICKÝ rok – stiahnutie zlyhalo: {str(e)[:80]}"
        return wx, label

    def _set_weather(self, r):
        wx, label = r
        self.wx = wx
        self.project.climate = {**clim.weather_to_dict(wx), "source_label": label}
        self.project.dirty = True; self.update_title(); self.guide.refresh()
        self.climate_view.show_climate(wx, self.climate_label())
        if label.startswith("SYNTETICKÝ"):
            self.status.setText("Pozor: klimatické dáta sa nepodarilo stiahnuť, použitý syntetický rok.")

    def load_climate(self):
        if not self.project.settings.get("location_set") and not self.project.objects:
            QMessageBox.information(self, APP, "Najprv vyber lokalitu."); self.choose_location(); return

        def done(r):
            self._set_weather(r); self.tabs.setCurrentWidget(self.climate_view)
        self.background(lambda w: self._fetch_weather(), done, "Sťahujem klimatické dáta…")

    def run_sim(self, blocking=False):
        p = self.project
        if not p.variants and not p.by_type("building"):
            QMessageBox.information(self, APP, "Projekt nemá budovy ani varianty – nie je čo počítať."); return
        need_wx = self.wx is None
        proj = Project(); proj.restore(p.snapshot()); proj.settings = dict(p.settings)

        def job(w):
            r = self._fetch_weather() if need_wx else None
            wx = r[0] if r else self.wx
            res = run_project(proj, wx, progress=(lambda i, n, t: w.progress.emit(i, n, t)) if w else None)
            return r, res

        def done(out):
            r, res = out
            if r:
                self._set_weather(r)
            self.last_results = res
            self.results.show_all(res)
            self.tabs.setCurrentWidget(self.results)
            self.guide.refresh()
            self.status.setText(f"Výpočet hotový: {len(res['series'])} variantov, {len(res['bseries'])} budov.")
            if res["errors"]:
                QMessageBox.warning(self, APP, "Niektoré varianty sa nevypočítali:\n\n" + "\n".join(res["errors"]))
        if blocking:
            done(job(None))
        else:
            self.background(job, done, "Počítam…")

    def help(self):
        QMessageBox.information(self, APP, (
            "<h3>Ako začať</h3><ol>"
            "<li><b>Lokalita</b> – tlačidlo ⌖ Lokalita: napíš obec, vyber zo zoznamu.</li>"
            "<li><b>Kotolňa</b> – tlačidlo Kotolňa: 3 kliky v mape (roh, druhý roh, šírka). Šípka pri tlačidle "
            "ponúkne aj mnohouholník alebo prevzatie budovy z mapy.</li>"
            "<li><b>Budovy</b> – nakresli alebo prevezmi z mapy (sivé budovy z OSM). Vpravo zadaj výšku, "
            "konštrukcie, okná, vetranie a zisky.</li>"
            "<li><b>Zdroje</b> – ČOV, zberač, rieka, iný zdroj.</li>"
            "<li><b>Potrubia</b> – klikaj body trasy, dokonči dvojklikom.</li>"
            "<li><b>Varianty</b> – kombinácia zdroja, miesta TČ a potrubí.</li>"
            "<li><b>Výpočet F5</b> – výsledky budov aj variantov.</li></ol>"
            "<p>Vybraný objekt: body pôdorysu ťaháš, oranžový stred posúva celý objekt, klik na malý bod v strede "
            "hrany pridá bod, pravé tlačidlo na bode ho zmaže. Pravé tlačidlo v mape = rýchle menu. "
            "Ctrl+Z = späť. 3D: tlačidlo 3D, otáčanie pravým tlačidlom myši + ťahaním.</p>"))

    def about(self):
        QMessageBox.about(self, APP, f"<h3>{APP} {__version__}</h3><p>Simulácia umiestnenia veľkých tepelných čerpadiel "
                          "v sústavách CZT: budovy, ČOV, kanalizácia, rieky, vzduch, odpadové teplo.</p>"
                          "<p>Budovy: hodinový model 5R1C (STN EN ISO 13790).<br>"
                          "Mapové podklady © prispievatelia OpenStreetMap, 3D zástavba © OpenFreeMap / OpenMapTiles. "
                          "Klíma: Open-Meteo (ERA5), PVGIS (EU JRC). Mapa: MapLibre GL.</p>"
                          "<p>Výsledky sú orientačné a treba ich overiť projektantom.</p>")


STYLE = """
QMainWindow { background: #eef1f5; }
QLabel#cap { background: #1f3b57; color: white; padding: 5px; font-weight: bold; }
QFrame#guide { background: #f7f9fb; border-bottom: 1px solid #b8c2cc; }
QPushButton#guidebtn { padding: 2px 8px; }
QDockWidget::title { background: #1f3b57; color: white; padding: 5px; font-weight: bold; }
QTreeWidget { background: white; border: 1px solid #b8c2cc; font-size: 12px; }
QTreeWidget::item { padding: 2px; }
QTreeWidget::item:selected { background: #1f6fb2; color: white; }
QTabBar::tab { padding: 6px 14px; background: #dde3ea; border: 1px solid #b8c2cc; border-bottom: none; }
QTabBar::tab:selected { background: white; font-weight: bold; }
QToolBar#tb { background: #e3e8ee; border-bottom: 1px solid #b8c2cc; spacing: 2px; padding: 2px; }
QToolBar#tb QToolButton { padding: 2px 6px; min-width: 52px; }
QStatusBar { background: #1f3b57; color: white; }
QStatusBar QLabel { color: white; }
"""


def run_selftest(w: MainWindow, app, out_dir):
    """Automatický test (CI na Windows): mapa, 3D, výpočet – snímky obrazovky a JSON so stavom."""
    os.makedirs(out_dir, exist_ok=True)
    w.set_project(example_project())
    result = {"version": __version__}

    def shot(name):
        scr = w.screen() or app.primaryScreen()
        g = w.frameGeometry()
        scr.grabWindow(0, g.x(), g.y(), g.width(), g.height()).save(os.path.join(out_dir, name))

    def step1():
        w.map.status(lambda s: result.update(map2d=json.loads(s) if s else None))
        QTimer.singleShot(1500, step1b)

    def step1b():
        shot("1_mapa_2d.png")
        bid = w.project.by_type("building")[0]["id"]
        w._select_tree(("obj", bid)); w.map.select(bid, fly=True)
        QTimer.singleShot(2500, lambda: (w.map.set_3d(True), QTimer.singleShot(7000, step2)))

    def step2():
        shot("2_mapa_3d.png")
        w.map.status(lambda s: result.update(map3d=json.loads(s) if s else None))
        QTimer.singleShot(500, step3)

    def step3():
        shot("3_budova.png")
        try:
            w.run_sim(blocking=True)
            result["sim_ok"] = True
            result["variants"] = len(w.last_results["series"])
        except Exception as e:
            result["sim_ok"] = False; result["sim_error"] = str(e)
        QTimer.singleShot(2500, step4)

    def step4():
        shot("4_vysledky.png")
        result["js_log"] = w.map.page().log[-40:]
        m = result.get("map2d") or {}
        result["pass"] = bool(m.get("webgl") and m.get("raster", 0) > 0 and result.get("sim_ok"))
        with open(os.path.join(out_dir, "selftest.json"), "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
        w.project.dirty = False
        app.exit(0 if result["pass"] else 3)

    QTimer.singleShot(int(os.environ.get("TEPELKO_SELFTEST_WAIT", "20000")), step1)


def main():
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--ignore-gpu-blocklist" not in flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " --ignore-gpu-blocklist --enable-unsafe-swiftshader").strip()
    app = QApplication(sys.argv)
    app.setApplicationName(APP); app.setOrganizationName(APP)
    app.setStyle("Fusion"); app.setStyleSheet(STYLE)
    w = MainWindow(); w.show()
    args = sys.argv[1:]
    if "--selftest" in args:
        out = args[args.index("--selftest") + 1] if len(args) > args.index("--selftest") + 1 else "selftest"
        run_selftest(w, app, out)
    elif args and args[0].endswith(FILE_EXT):
        w.open_project(args[0])
    else:
        QTimer.singleShot(600, lambda: welcome(w))
    sys.exit(app.exec())


def welcome(w: MainWindow):
    m = QMessageBox(w)
    m.setWindowTitle(APP)
    m.setText("<h3>Vitaj v programe Tepelko</h3>Čo chceš urobiť?")
    b_new = m.addButton("Nový projekt (vybrať lokalitu)", QMessageBox.AcceptRole)
    b_ex = m.addButton("Otvoriť vzorový projekt", QMessageBox.ActionRole)
    b_open = m.addButton("Otvoriť súbor…", QMessageBox.ActionRole)
    m.addButton("Zavrieť", QMessageBox.RejectRole)
    m.exec()
    c = m.clickedButton()
    if c == b_new:
        w.choose_location()
    elif c == b_ex:
        w.set_project(example_project())
    elif c == b_open:
        w.open_project()


if __name__ == "__main__":
    main()
