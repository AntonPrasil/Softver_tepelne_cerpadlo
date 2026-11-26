"""Editor knižnice konštrukcií (vrstvy, U) a materiálov."""
from __future__ import annotations
import copy, re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QLabel,
                               QLineEdit, QComboBox, QTableWidget, QTableWidgetItem, QDoubleSpinBox, QTabWidget, QWidget,
                               QFormLayout, QHeaderView, QMessageBox, QAbstractSpinBox, QSplitter)

from ..constructions import u_value, areal_heat_capacity, TYPE_LABEL


class LibraryDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.lib = project.library
        self.setWindowTitle("Knižnica konštrukcií a materiálov")
        self.cur = None
        lay = QVBoxLayout(self)
        tabs = QTabWidget(); lay.addWidget(tabs, 1)

        # --- konštrukcie
        w = QWidget(); hl = QHBoxLayout(w)
        sp = QSplitter(); hl.addWidget(sp)
        left = QWidget(); ll = QVBoxLayout(left); ll.setContentsMargins(0, 0, 0, 0)
        self.filter = QComboBox(); self.filter.addItem("Všetky", "")
        for k, v in TYPE_LABEL.items():
            self.filter.addItem(v, k)
        self.filter.currentIndexChanged.connect(self.fill_list)
        ll.addWidget(self.filter)
        self.lst = QListWidget(); self.lst.currentItemChanged.connect(self.load_con); ll.addWidget(self.lst, 1)
        bl = QHBoxLayout()
        for text, fn in (("Nová", self.new_con), ("Duplikovať", self.dup_con), ("Odstrániť", self.del_con)):
            b = QPushButton(text); b.clicked.connect(fn); bl.addWidget(b)
        ll.addLayout(bl)
        sp.addWidget(left)
        right = QWidget(); rl = QVBoxLayout(right)
        f = QFormLayout()
        self.name = QLineEdit(); self.name.editingFinished.connect(self.save_name)
        self.ctype = QComboBox()
        for k, v in TYPE_LABEL.items():
            self.ctype.addItem(v, k)
        self.ctype.currentIndexChanged.connect(self.save_type)
        f.addRow("Názov:", self.name); f.addRow("Typ:", self.ctype)
        self.uw = self._spin(0.1, 6, 2); self.uw.valueChanged.connect(self.save_window)
        self.gw = self._spin(0.05, 0.95, 2); self.gw.valueChanged.connect(self.save_window)
        self.uw_lbl, self.gw_lbl = QLabel("U okna [W/m²K]:"), QLabel("g skla [-]:")
        f.addRow(self.uw_lbl, self.uw); f.addRow(self.gw_lbl, self.gw)
        rl.addLayout(f)
        self.layers_lbl = QLabel("<b>Vrstvy</b> (od interiéru k exteriéru):"); rl.addWidget(self.layers_lbl)
        self.tab = QTableWidget(0, 3)
        self.tab.setHorizontalHeaderLabels(["Materiál", "Hrúbka [mm]", "R [m²K/W]"])
        self.tab.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        rl.addWidget(self.tab, 1)
        bl = QHBoxLayout()
        self.b_add = QPushButton("Pridať vrstvu"); self.b_add.clicked.connect(self.add_layer)
        self.b_del = QPushButton("Odstrániť vrstvu"); self.b_del.clicked.connect(self.del_layer)
        self.b_up = QPushButton("▲"); self.b_up.clicked.connect(lambda: self.move_layer(-1))
        self.b_dn = QPushButton("▼"); self.b_dn.clicked.connect(lambda: self.move_layer(1))
        for b in (self.b_add, self.b_del, self.b_up, self.b_dn):
            bl.addWidget(b)
        bl.addStretch(1); rl.addLayout(bl)
        self.result = QLabel(); self.result.setStyleSheet("font-size:14px;padding:6px;background:#eef3f8;border:1px solid #cfd8dc")
        rl.addWidget(self.result)
        sp.addWidget(right); sp.setSizes([330, 520])
        tabs.addTab(w, "Konštrukcie")

        # --- materiály
        w2 = QWidget(); l2 = QVBoxLayout(w2)
        self.mt = QTableWidget(0, 4)
        self.mt.setHorizontalHeaderLabels(["Materiál", "λ [W/mK]", "ρ [kg/m³]", "c [J/kgK]"])
        self.mt.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        l2.addWidget(self.mt, 1)
        bl = QHBoxLayout()
        b = QPushButton("Pridať materiál"); b.clicked.connect(self.add_material); bl.addWidget(b)
        bl.addStretch(1); l2.addLayout(bl)
        tabs.addTab(w2, "Materiály")
        self.fill_materials()
        self.mt.itemChanged.connect(self.save_materials)

        bb = QHBoxLayout(); bb.addStretch(1)
        ok = QPushButton("Zavrieť"); ok.clicked.connect(self.accept); bb.addWidget(ok)
        lay.addLayout(bb)
        self.fill_list()
        self.resize(980, 600)

    def _spin(self, a, b, dec):
        s = QDoubleSpinBox(); s.setRange(a, b); s.setDecimals(dec); s.setSingleStep(0.05)
        s.setButtonSymbols(QAbstractSpinBox.NoButtons); s.setKeyboardTracking(False)
        return s

    # ---------------- konštrukcie
    def fill_list(self, select=None):
        t = self.filter.currentData()
        self.lst.blockSignals(True); self.lst.clear()
        for cid, c in self.lib["constructions"].items():
            if t and c.get("type") != t:
                continue
            it = QListWidgetItem(f"{c['name']}   (U {u_value(c, self.lib['materials']):.2f})")
            it.setData(Qt.UserRole, cid); self.lst.addItem(it)
            if cid == (select or self.cur):
                self.lst.setCurrentItem(it)
        self.lst.blockSignals(False)
        if self.lst.currentItem() is None and self.lst.count():
            self.lst.setCurrentRow(0)
        self.load_con(self.lst.currentItem())

    def con(self):
        return self.lib["constructions"].get(self.cur)

    def load_con(self, it, _prev=None):
        if not it:
            return
        self.cur = it.data(Qt.UserRole)
        c = self.con()
        self.name.setText(c["name"])
        self.ctype.blockSignals(True); self.ctype.setCurrentIndex(self.ctype.findData(c["type"])); self.ctype.blockSignals(False)
        win = c["type"] == "window"
        for wdg in (self.uw, self.gw, self.uw_lbl, self.gw_lbl):
            wdg.setVisible(win)
        for wdg in (self.tab, self.b_add, self.b_del, self.b_up, self.b_dn, self.layers_lbl):
            wdg.setVisible(not win)
        if win:
            self.uw.blockSignals(True); self.gw.blockSignals(True)
            self.uw.setValue(c.get("u", 1.2)); self.gw.setValue(c.get("g", 0.6))
            self.uw.blockSignals(False); self.gw.blockSignals(False)
        self.fill_layers()

    def fill_layers(self):
        c = self.con()
        mats = self.lib["materials"]
        self.tab.blockSignals(True)
        self.tab.setRowCount(0)
        for i, (m, d) in enumerate(c.get("layers", [])):
            self.tab.insertRow(i)
            cb = QComboBox(); cb.addItems(sorted(mats)); cb.setCurrentText(m)
            cb.currentTextChanged.connect(lambda t, i=i: self.set_layer(i, mat=t))
            self.tab.setCellWidget(i, 0, cb)
            sp = self._spin(1, 2000, 0); sp.setValue(d * 1000)
            sp.valueChanged.connect(lambda v, i=i: self.set_layer(i, d=v / 1000))
            self.tab.setCellWidget(i, 1, sp)
            lam = mats.get(m, [1])[0]
            r = QTableWidgetItem(f"{d / lam:.3f}" if lam else "–"); r.setFlags(Qt.ItemIsEnabled)
            self.tab.setItem(i, 2, r)
        self.tab.blockSignals(False)
        self.update_result()

    def update_result(self):
        c = self.con()
        if not c:
            return
        u = u_value(c, self.lib["materials"])
        if c["type"] == "window":
            self.result.setText(f"U = <b>{u:.2f} W/m²K</b>, g = {c.get('g', 0):.2f}")
        else:
            d = sum(x[1] for x in c.get("layers", [])) * 1000
            self.result.setText(f"U = <b>{u:.3f} W/m²K</b> &nbsp; R = {1 / u:.2f} m²K/W &nbsp; hrúbka {d:.0f} mm &nbsp; "
                                f"plošná kapacita {areal_heat_capacity(c, self.lib['materials']):.0f} kJ/m²K")
        it = self.lst.currentItem()
        if it:
            it.setText(f"{c['name']}   (U {u:.2f})")

    def set_layer(self, i, mat=None, d=None):
        L = self.con()["layers"][i]
        if mat is not None:
            L[0] = mat
        if d is not None:
            L[1] = d
        lam = self.lib["materials"].get(L[0], [1])[0]
        it = self.tab.item(i, 2)
        if it:
            it.setText(f"{L[1] / lam:.3f}")
        self.update_result()

    def add_layer(self):
        c = self.con(); c.setdefault("layers", []).append([sorted(self.lib["materials"])[0], 0.1]); self.fill_layers()

    def del_layer(self):
        r = self.tab.currentRow()
        if r >= 0:
            self.con()["layers"].pop(r); self.fill_layers()

    def move_layer(self, d):
        r = self.tab.currentRow(); L = self.con()["layers"]
        if 0 <= r < len(L) and 0 <= r + d < len(L):
            L[r], L[r + d] = L[r + d], L[r]; self.fill_layers(); self.tab.selectRow(r + d)

    def save_name(self):
        c = self.con()
        if c:
            c["name"] = self.name.text(); self.update_result()

    def save_type(self):
        c = self.con()
        if not c:
            return
        t = self.ctype.currentData(); c["type"] = t
        if t == "window":
            c.setdefault("u", 1.2); c.setdefault("g", 0.6)
        else:
            c.setdefault("layers", [])
        self.load_con(self.lst.currentItem())

    def save_window(self):
        c = self.con()
        if c:
            c["u"] = self.uw.value(); c["g"] = self.gw.value(); self.update_result()

    def _new_id(self, base):
        base = re.sub(r"[^a-z0-9_]", "_", base.lower())[:30] or "kon"
        i, cid = 1, base
        while cid in self.lib["constructions"]:
            i += 1; cid = f"{base}_{i}"
        return cid

    def new_con(self):
        t = self.filter.currentData() or "wall"
        cid = self._new_id("vlastna")
        self.lib["constructions"][cid] = ({"name": "Nové okno", "type": "window", "u": 1.0, "g": 0.55} if t == "window" else
                                         {"name": "Nová konštrukcia", "type": t, "layers": [["Železobetón", 0.2]]})
        self.fill_list(cid)

    def dup_con(self):
        if not self.cur:
            return
        cid = self._new_id(self.cur + "_kopia")
        c = copy.deepcopy(self.con()); c["name"] += " (kópia)"
        self.lib["constructions"][cid] = c
        self.fill_list(cid)

    def del_con(self):
        if not self.cur:
            return
        used = [o["name"] for o in self.project.by_type("building")
                if self.cur in (o["params"].get(k) for k in ("con_wall", "con_roof", "con_floor", "con_window"))]
        if used:
            QMessageBox.warning(self, "Knižnica", "Konštrukciu používajú budovy: " + ", ".join(used)); return
        self.lib["constructions"].pop(self.cur, None); self.cur = None
        self.fill_list()

    # ---------------- materiály
    def fill_materials(self):
        self.mt.blockSignals(True); self.mt.setRowCount(0)
        for i, (n, (lam, rho, c)) in enumerate(sorted(self.lib["materials"].items())):
            self.mt.insertRow(i)
            it = QTableWidgetItem(n); it.setData(Qt.UserRole, n); self.mt.setItem(i, 0, it)
            for j, v in enumerate((lam, rho, c)):
                self.mt.setItem(i, j + 1, QTableWidgetItem(f"{v:g}"))
        self.mt.blockSignals(False)

    def add_material(self):
        n = "Nový materiál"; k = 1
        while n in self.lib["materials"]:
            k += 1; n = f"Nový materiál {k}"
        self.lib["materials"][n] = [1.0, 1000, 1000]
        self.fill_materials()

    def save_materials(self, item):
        r = item.row()
        old = self.mt.item(r, 0).data(Qt.UserRole)
        try:
            new = self.mt.item(r, 0).text().strip()
            vals = [float(self.mt.item(r, j).text().replace(",", ".")) for j in (1, 2, 3)]
        except (ValueError, AttributeError):
            return
        if new != old:
            self.lib["materials"].pop(old, None)
            for c in self.lib["constructions"].values():
                for L in c.get("layers", []):
                    if L[0] == old:
                        L[0] = new
            self.mt.item(r, 0).setData(Qt.UserRole, new)
        self.lib["materials"][new] = vals
        self.load_con(self.lst.currentItem())
