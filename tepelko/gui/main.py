"""Hlavné okno aplikácie Tepelko – simulácia umiestnenia tepelných čerpadiel."""
from __future__ import annotations
import os, sys, json, traceback
from PySide6.QtCore import Qt, QThread, Signal, Slot, QObject, QSize
from PySide6.QtGui import QAction, QKeySequence, QIcon, QColor, QPixmap, QPainter, QFont
from PySide6.QtWidgets import (QApplication, QMainWindow, QTreeWidget, QTreeWidgetItem, QDockWidget, QTabWidget,
                               QFileDialog, QMessageBox, QLineEdit, QToolBar, QLabel, QProgressBar, QMenu,
                               QWidget, QVBoxLayout, QInputDialog, QStyle, QSplitter)

from .. import __version__
from ..model import Project, example_project, FILE_EXT
from ..schema import OBJECT_TYPES, VARIANT_SCHEMA, PROJECT_SCHEMA
from ..engine import climate as clim
from ..engine.simulate import run_project, boiler_room_report
from .mapview import MapView
from .forms import ParamForm
from .charts import ResultsView, ClimateView

APP = "Tepelko"
GROUPS = [("boiler", "Kotolne / zdroje CZT"), ("wwtp", "Čistiarne odpadových vôd"), ("sewer", "Kanalizačné zberače"),
          ("river", "Rieky"), ("source", "Iné zdroje tepla"), ("hp_site", "Miesta TČ"), ("pipe", "Potrubia")]


def color_icon(color, text=""):
    pm = QPixmap(16, 16); pm.fill(Qt.transparent)
    p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color)); p.setPen(Qt.NoPen); p.drawEllipse(1, 1, 14, 14)
    if text:
        p.setPen(Qt.white); f = QFont(); f.setPointSize(6); f.setBold(True); p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, text[:2])
    p.end()
    return QIcon(pm)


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
            self.failed.emit(f"{e}\n\n{traceback.format_exc(limit=3)}")


class Job(QObject):
    """Prijíma signály z vlákna v hlavnom vlákne (bezpečné volanie GUI)."""
    def __init__(self, win, on_done):
        super().__init__(win); self.win, self.on_done = win, on_done

    @Slot(object)
    def ok(self, r):
        self.win.progress.hide(); self.on_done(r)

    @Slot(str)
    def fail(self, e):
        self.win.progress.hide(); self.win.status.setText("Chyba.")
        QMessageBox.warning(self.win, APP, e)

    @Slot(int, int, str)
    def prog(self, i, n, t):
        self.win.progress.setRange(0, n); self.win.progress.setValue(i); self.win.status.setText(f"Počítam: {t}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project()
        self.wx = None
        self._threads = []
        self.resize(1400, 860)
        self._build_ui()
        self.set_project(example_project())

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        st = self.style()
        # menu
        mb = self.menuBar()
        m = mb.addMenu("&Súbor")
        self.act(m, "Nový projekt", self.new_project, QKeySequence.New, st.standardIcon(QStyle.SP_FileIcon))
        self.act(m, "Vzorový projekt", lambda: self.set_project(example_project()))
        self.act(m, "Otvoriť…", self.open_project, QKeySequence.Open, st.standardIcon(QStyle.SP_DialogOpenButton))
        self.act(m, "Uložiť", self.save_project, QKeySequence.Save, st.standardIcon(QStyle.SP_DialogSaveButton))
        self.act(m, "Uložiť ako…", lambda: self.save_project(True), QKeySequence.SaveAs)
        m.addSeparator(); self.act(m, "Koniec", self.close, QKeySequence.Quit)
        m = mb.addMenu("&Objekty")
        for t, _ in GROUPS:
            self.act(m, f"Zakresliť: {OBJECT_TYPES[t]['label']}", lambda _=False, t=t: self.start_draw(t),
                     icon=color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"]))
        m.addSeparator()
        self.act(m, "Nový variant", self.add_variant)
        self.act(m, "Odstrániť vybraný", self.delete_selected, QKeySequence.Delete)
        m = mb.addMenu("&Lokalita")
        self.act(m, "Nájsť objekty v okolí (OpenStreetMap)", self.osm_survey)
        self.act(m, "Zobraziť všetky objekty", lambda: self.map.fit_all())
        m = mb.addMenu("&Výpočet")
        self.act(m, "Načítať klimatické dáta", self.load_climate)
        self.act(m, "Spustiť simuláciu všetkých variantov", self.run_sim, QKeySequence("F5"),
                 st.standardIcon(QStyle.SP_MediaPlay))
        m = mb.addMenu("&Pomoc")
        self.act(m, "O programe", self.about)

        # toolbar
        tb = QToolBar("Nástroje"); tb.setIconSize(QSize(18, 18)); self.addToolBar(tb)
        tb.addAction(st.standardIcon(QStyle.SP_FileIcon), "Nový", self.new_project)
        tb.addAction(st.standardIcon(QStyle.SP_DialogOpenButton), "Otvoriť", self.open_project)
        tb.addAction(st.standardIcon(QStyle.SP_DialogSaveButton), "Uložiť", self.save_project)
        tb.addSeparator()
        for t, _ in GROUPS:
            a = tb.addAction(color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"] or "—"),
                             OBJECT_TYPES[t]["label"].split(" (")[0], lambda t=t: self.start_draw(t))
            a.setToolTip(f"Zakresliť na mape: {OBJECT_TYPES[t]['label']}")
        tb.addSeparator()
        self.search = QLineEdit(); self.search.setPlaceholderText("Hľadať obec / adresu…"); self.search.setMaximumWidth(260)
        self.search.returnPressed.connect(self.geocode)
        tb.addWidget(self.search)
        tb.addSeparator()
        run = tb.addAction(st.standardIcon(QStyle.SP_MediaPlay), "Spustiť výpočet (F5)", self.run_sim)
        tb.widgetForAction(run).setToolButtonStyle(Qt.ToolButtonTextBesideIcon)

        # strom vľavo
        self.tree = QTreeWidget(); self.tree.setHeaderLabel("Projekt"); self.tree.setMinimumWidth(250)
        self.tree.itemSelectionChanged.connect(self.on_tree_select)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.tree_menu)
        d = QDockWidget("Projekt", self); d.setWidget(self.tree); d.setObjectName("dock_tree")
        d.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.addDockWidget(Qt.LeftDockWidgetArea, d)

        # vlastnosti vpravo
        self.props = QDockWidget("Vlastnosti", self); self.props.setObjectName("dock_props")
        self.props.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.props.setMinimumWidth(400)
        self.addDockWidget(Qt.RightDockWidgetArea, self.props)

        # stred: karty
        self.tabs = QTabWidget()
        self.map = MapView(); self.tabs.addTab(self.map, "Mapa a geometria")
        self.climate_view = ClimateView(); self.tabs.addTab(self.climate_view, "Klíma lokality")
        self.results = ResultsView(); self.tabs.addTab(self.results, "Výsledky")
        self.setCentralWidget(self.tabs)
        self.map.bridge.sigCreated.connect(self.on_map_created)
        self.map.bridge.sigMoved.connect(self.on_map_moved)
        self.map.bridge.sigSelected.connect(self.select_id)
        self.map.bridge.sigAdopt.connect(self.on_adopt)
        self.map.bridge.sigReady.connect(lambda: (self.map.set_objects(self.project), self.map.fit_all()))

        self.status = QLabel(); self.progress = QProgressBar(); self.progress.setMaximumWidth(200); self.progress.hide()
        self.statusBar().addWidget(self.status, 1); self.statusBar().addPermanentWidget(self.progress)

    def act(self, menu, text, fn, shortcut=None, icon=None):
        a = QAction(text, self)
        if icon: a.setIcon(icon)
        if shortcut: a.setShortcut(shortcut)
        a.triggered.connect(fn); menu.addAction(a)
        return a

    # --------------------------------------------------------- projekt
    def set_project(self, p: Project):
        self.project = p
        self.wx = clim.weather_from_dict(p.climate) if p.climate else None
        self.climate_view.show(self.wx, self.climate_label())
        self.rebuild_tree()
        self.map.set_objects(p)
        self.map.fly_to(p.settings["lat"], p.settings["lon"], 14)
        self.map.fit_all()
        self.update_title()
        self.show_form(("settings", None))

    def climate_label(self):
        s = self.project.settings
        return f"<b>{s.get('name')}</b> ({self.project.climate.get('source_label', '') if self.project.climate else ''})"

    def update_title(self):
        name = os.path.basename(self.project.path) if self.project.path else "bez názvu"
        self.setWindowTitle(f"{APP} {__version__} – {name}{' *' if self.project.dirty else ''}")

    def mark_dirty(self):
        self.project.dirty = True; self.update_title()

    def confirm_discard(self):
        if not self.project.dirty:
            return True
        r = QMessageBox.question(self, APP, "Projekt má neuložené zmeny. Uložiť?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def new_project(self):
        if self.confirm_discard():
            p = Project(); self.set_project(p)
            self.status.setText("Nový projekt: vyhľadaj obec a zakresli kotolňu, ČOV, zdroje a potrubia.")

    def open_project(self, path=None):
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Otvoriť projekt", "", f"Projekt Tepelko (*{FILE_EXT})")
        if path:
            try:
                self.set_project(Project.load(path))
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
        self.project.save(path); self.update_title()
        self.status.setText(f"Uložené: {path}")
        return True

    def closeEvent(self, e):
        if self.confirm_discard():
            e.accept()
        else:
            e.ignore()

    # ------------------------------------------------------------- strom
    def rebuild_tree(self, select=None):
        self.tree.blockSignals(True); self.tree.clear()
        root = QTreeWidgetItem(self.tree, [self.project.settings["name"]])
        root.setData(0, Qt.UserRole, ("settings", None)); root.setIcon(0, self.style().standardIcon(QStyle.SP_DirHomeIcon))
        for t, label in GROUPS:
            objs = self.project.by_type(t)
            g = QTreeWidgetItem(root, [f"{label} ({len(objs)})"]); g.setData(0, Qt.UserRole, ("group", t))
            g.setIcon(0, color_icon(OBJECT_TYPES[t]["color"], OBJECT_TYPES[t]["icon"]))
            for o in objs:
                txt = o["name"] + (f"  [{self.project.pipe_length(o):.0f} m, {'teplovod' if o['params']['kind'] == 'hot' else 'studené'}]"
                                   if t == "pipe" else "")
                it = QTreeWidgetItem(g, [txt]); it.setData(0, Qt.UserRole, ("obj", o["id"]))
        g = QTreeWidgetItem(root, [f"Varianty ({len(self.project.variants)})"]); g.setData(0, Qt.UserRole, ("group", "variant"))
        g.setIcon(0, self.style().standardIcon(QStyle.SP_FileDialogDetailedView))
        for v in self.project.variants.values():
            it = QTreeWidgetItem(g, [v["name"]]); it.setData(0, Qt.UserRole, ("var", v["id"]))
        self.tree.expandAll(); self.tree.blockSignals(False)
        if select:
            self._select_tree(select)
        self.update_title()

    def _select_tree(self, key):
        it_ = self.tree.invisibleRootItem()
        stack = [it_]
        while stack:
            n = stack.pop()
            for i in range(n.childCount()):
                c = n.child(i)
                if c.data(0, Qt.UserRole) == key:
                    self.tree.setCurrentItem(c); return
                stack.append(c)

    def on_tree_select(self):
        it = self.tree.currentItem()
        if not it:
            return
        key = it.data(0, Qt.UserRole)
        self.show_form(key)
        if key and key[0] == "obj":
            self.map.select(key[1], self.project)

    def select_id(self, oid):
        self._select_tree(("obj", oid))
        self.tabs.setCurrentWidget(self.map)

    def tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        if not it:
            return
        kind, ref = it.data(0, Qt.UserRole)
        m = QMenu(self)
        if kind == "group" and ref == "variant":
            m.addAction("Nový variant", self.add_variant)
        elif kind == "group":
            m.addAction(f"Zakresliť nový: {OBJECT_TYPES[ref]['label']}", lambda: self.start_draw(ref))
        elif kind in ("obj", "var"):
            if kind == "var":
                m.addAction("Duplikovať variant", lambda: self.dup_variant(ref))
            m.addAction("Odstrániť", self.delete_selected)
        m.exec(self.tree.viewport().mapToGlobal(pos))

    # --------------------------------------------------------- formuláre
    def show_form(self, key):
        kind, ref = key if key else (None, None)
        p = self.project
        if kind == "settings":
            f = ParamForm(p, "Projekt – lokalita, klíma, ekonomika", PROJECT_SCHEMA, p.settings)
            f.changed.connect(self.on_settings_changed)
        elif kind == "obj" and ref in p.objects:
            o = p.objects[ref]; t = OBJECT_TYPES[o["type"]]
            info = None
            if o["type"] == "pipe":
                info = f"Dĺžka podľa trasy na mape: {p.pipe_length({**o, 'params': {**o['params'], 'length_override_m': 0}}):.0f} m. " \
                       f"Body trasy posúvaš ťahaním na mape, keď je potrubie vybrané."
            else:
                c = o["geometry"]["coords"][0]
                info = f"Poloha: {c[0]:.5f}, {c[1]:.5f} (presuň ťahaním na mape)"
            f = ParamForm(p, t["label"], t["groups"], o["params"], name=o["name"], info=info)
            f.changed.connect(lambda k: self.on_obj_changed(ref, k))
            f.nameChanged.connect(lambda n: self.rename(("obj", ref), n))
        elif kind == "var" and ref in p.variants:
            v = p.variants[ref]
            f = ParamForm(p, "Variant riešenia", VARIANT_SCHEMA, v["params"], name=v["name"],
                          info="Variant = kombinácia siete (kotolne), nízkopotenciálneho zdroja, miesta TČ a potrubí.")
            f.changed.connect(lambda k: self.mark_dirty())
            f.nameChanged.connect(lambda n: self.rename(("var", ref), n))
        elif kind == "group":
            lbl = "Varianty" if ref == "variant" else OBJECT_TYPES[ref]["label"]
            f = QLabel(f"<h3>{lbl}</h3><p>Vyber objekt v strome alebo na mape.<br>Nový pridáš cez pravé tlačidlo myši "
                       f"alebo panel nástrojov.</p>"); f.setAlignment(Qt.AlignTop); f.setWordWrap(True)
        else:
            f = QLabel("")
        self.props.setWidget(f)

    def on_settings_changed(self, key):
        self.mark_dirty()
        if key in ("lat", "lon"):
            self.map.fly_to(self.project.settings["lat"], self.project.settings["lon"], 14)
        if key in ("climate_source", "climate_year", "epw_path", "lat", "lon"):
            self.project.climate = None; self.wx = None
        if key == "name":
            self.tree.topLevelItem(0).setText(0, self.project.settings["name"])

    def on_obj_changed(self, oid, key):
        self.mark_dirty()
        if self.project.objects[oid]["type"] == "pipe":
            self.map.set_objects(self.project)
            self.rebuild_tree(("obj", oid))

    def rename(self, key, name):
        kind, ref = key
        (self.project.objects if kind == "obj" else self.project.variants)[ref]["name"] = name
        self.mark_dirty(); self.rebuild_tree(key); self.map.set_objects(self.project)

    # ------------------------------------------------------------ mapa
    def start_draw(self, otype):
        self.tabs.setCurrentWidget(self.map)
        geom = OBJECT_TYPES[otype]["geom"]
        self.status.setText(f"Kreslenie: {OBJECT_TYPES[otype]['label']} – "
                            + ("klikni na miesto na mape." if geom == "point"
                               else "klikaj body trasy, ukonči kliknutím na posledný bod (Esc zruší)."))
        self.map.start_draw(otype)

    def _snap(self, pt, max_m=60):
        from ..model import geo_length_m
        best, bd = None, max_m
        for o in self.project.objects.values():
            if o["type"] == "pipe":
                continue
            c = o["geometry"]["coords"][0]
            d = geo_length_m([pt, c])
            if d < bd:
                best, bd = c, d
        return list(best) if best else pt

    def on_map_created(self, otype, coords):
        params = None
        if otype == "pipe":
            coords = [self._snap(coords[0])] + coords[1:-1] + [self._snap(coords[-1])] if len(coords) > 1 else coords
            kinds = ["Teplovod (z TČ do siete)", "Studené potrubie (zdroj → TČ)"]
            k, ok = QInputDialog.getItem(self, "Druh potrubia", "Druh:", kinds, 0, False)
            if not ok:
                self.map.set_objects(self.project); return
            params = {"kind": "hot" if k == kinds[0] else "cold"}
        o = self.project.add_object(otype, {"type": OBJECT_TYPES[otype]["geom"], "coords": coords}, params=params)
        if otype == "sewer":
            w = self.project.by_type("wwtp")
            if w:
                o["params"]["wwtp"] = w[0]["id"]
        self.rebuild_tree(("obj", o["id"])); self.map.select(o["id"], self.project, pan=False)
        self.status.setText(f"Pridané: {o['name']}. Parametre zadaj v paneli Vlastnosti.")

    def on_map_moved(self, oid, coords):
        if oid in self.project.objects:
            self.project.objects[oid]["geometry"]["coords"] = coords
            self.mark_dirty()
            if self.project.objects[oid]["type"] == "pipe":
                self.rebuild_tree(("obj", oid))
            self.map.set_objects(self.project)

    def on_adopt(self, otype, lat, lon, name):
        o = self.project.add_object(otype, {"type": "point", "coords": [[lat, lon]]}, name=name or None)
        self.rebuild_tree(("obj", o["id"])); self.map.set_objects(self.project)

    def delete_selected(self):
        it = self.tree.currentItem()
        if not it:
            return
        kind, ref = it.data(0, Qt.UserRole)
        if kind == "obj":
            self.project.remove_object(ref)
        elif kind == "var":
            self.project.variants.pop(ref, None)
        else:
            return
        self.mark_dirty(); self.rebuild_tree(); self.map.set_objects(self.project)

    def add_variant(self):
        b = self.project.by_type("boiler")
        v = self.project.add_variant(params={"boiler": b[0]["id"] if b else ""})
        self.rebuild_tree(("var", v["id"]))

    def dup_variant(self, vid):
        import copy
        src = self.project.variants[vid]
        v = self.project.add_variant(src["name"] + " (kópia)", copy.deepcopy(src["params"]))
        self.rebuild_tree(("var", v["id"]))

    # ---------------------------------------------------- vlákna / online
    def background(self, fn, on_done, msg):
        th = QThread(self); w = Worker(fn); w.moveToThread(th); job = Job(self, on_done)
        th.started.connect(w.run)
        w.done.connect(job.ok); w.failed.connect(job.fail); w.progress.connect(job.prog)
        w.done.connect(th.quit); w.failed.connect(th.quit)
        entry = (th, w, job)
        self._threads.append(entry)
        th.finished.connect(lambda: self._threads.remove(entry) if entry in self._threads else None)
        self.progress.setRange(0, 0); self.progress.show(); self.status.setText(msg)
        th.start()

    def geocode(self):
        q = self.search.text().strip()
        if not q:
            return
        from ..engine.location import geocode

        def done(r):
            lat, lon, full = r
            self.project.settings.update(lat=round(lat, 5), lon=round(lon, 5))
            if self.project.settings["name"] in ("Nová lokalita", ""):
                self.project.settings["name"] = q
                self.rebuild_tree()
            self.project.climate = None; self.wx = None
            self.map.fly_to(lat, lon, 14); self.mark_dirty()
            self.status.setText(f"Nájdené: {full}")
        self.background(lambda w: geocode(q), done, f"Hľadám „{q}“…")

    def osm_survey(self):
        from ..engine.location import overpass_objects
        s = self.project.settings
        labels = {"wwtp": "ČOV", "boiler": "Kotolňa / výhrevňa", "river": "Rieka"}

        def done(objs):
            items = []
            for k, lst in objs.items():
                for o in lst:
                    if o.get("lat") is None:
                        continue
                    opts = {"wwtp": [["wwtp", "ČOV"]], "boiler": [["boiler", "Kotolňa"], ["source", "Iný zdroj"]],
                            "river": [["river", "Rieka"]]}[k]
                    items.append({**o, "kind_label": labels[k], "options": opts})
            self.map.set_suggestions(items)
            self.status.setText(f"OSM: nájdených {len(items)} návrhov (sivé značky). Klikni na značku a pridaj ju do projektu. "
                                "Pozor: kotolne bývajú v OSM neúplné.")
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
        self.mark_dirty()
        self.climate_view.show(wx, self.climate_label())

    def load_climate(self):
        def done(r):
            self._set_weather(r); self.tabs.setCurrentWidget(self.climate_view)
        self.background(lambda w: self._fetch_weather(), done, "Sťahujem klimatické dáta…")

    def run_sim(self):
        if not self.project.variants:
            QMessageBox.information(self, APP, "Projekt nemá žiadny variant."); return
        need_wx = self.wx is None

        def job(w):
            r = self._fetch_weather() if need_wx else None
            wx = r[0] if r else self.wx
            summ, series, errs = run_project(self.project, wx, progress=lambda i, n, t: w.progress.emit(i, n, t))
            return r, summ, series, errs, boiler_room_report(self.project, wx)

        def done(res):
            r, summ, series, errs, room = res
            if r:
                self._set_weather(r)
            self.results.show_results(summ, series, room)
            self.tabs.setCurrentWidget(self.results)
            self.status.setText(f"Výpočet hotový: {len(series)} variantov.")
            if errs:
                QMessageBox.warning(self, APP, "Niektoré varianty sa nevypočítali:\n\n" + "\n".join(errs))
        self.background(job, done, "Počítam…")

    def about(self):
        QMessageBox.about(self, APP, f"<h3>{APP} {__version__}</h3><p>Simulácia umiestnenia veľkých tepelných čerpadiel "
                          "v sústavách CZT: ČOV, kanalizácia, rieky, vzduch, odpadové teplo.</p>"
                          "<p>Mapové podklady © prispievatelia OpenStreetMap. Klíma: Open-Meteo (ERA5), PVGIS (EU JRC).</p>"
                          "<p>Výsledky sú orientačné a treba ich overiť projektantom.</p>")


STYLE = """
QMainWindow, QDockWidget { background: #eef1f5; }
QDockWidget::title { background: #3b5b7d; color: white; padding: 4px; font-weight: bold; }
QTreeWidget { background: white; border: 1px solid #b8c2cc; }
QTreeWidget::item:selected { background: #3b5b7d; color: white; }
QGroupBox { border: 1px solid #b8c2cc; border-radius: 3px; margin-top: 10px; background: #f9fafb; font-weight: bold; }
QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 3px; color: #2c4a6b; }
QTabBar::tab { padding: 6px 14px; background: #dde3ea; border: 1px solid #b8c2cc; border-bottom: none; }
QTabBar::tab:selected { background: white; font-weight: bold; }
QToolBar { background: #e3e8ee; border-bottom: 1px solid #b8c2cc; spacing: 3px; }
QStatusBar { background: #e3e8ee; }
"""


def main():
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-logging")
    app = QApplication(sys.argv)
    app.setApplicationName(APP); app.setOrganizationName(APP)
    app.setStyle("Fusion"); app.setStyleSheet(STYLE)
    w = MainWindow(); w.show()
    if len(sys.argv) > 1 and sys.argv[1].endswith(FILE_EXT):
        w.open_project(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
