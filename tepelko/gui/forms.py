"""Formuláre parametrov generované zo schémy – skupiny ako karty (záložky)."""
from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox,
                               QHBoxLayout, QLabel, QPushButton, QFileDialog, QListWidget, QListWidgetItem, QDialog,
                               QTableWidget, QTableWidgetItem, QDialogButtonBox, QScrollArea, QFrame, QAbstractSpinBox,
                               QTabWidget, QHeaderView)

from ..schema import OBJECT_TYPES, SOURCE_AIR, SOURCE_BOILER_ROOM, DIR4, DIR8
from ..constructions import u_value, TYPE_LABEL

PSEUDO = {SOURCE_AIR: "Vonkajší vzduch", SOURCE_BOILER_ROOM: "Odpadové teplo kotolne (vzduch v kotolni)"}
MONTHS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]
HEADERS = {"list4": DIR4, "list8": DIR8, "list12": MONTHS, "list24": [f"{h}:00" for h in range(24)]}


class ListDialog(QDialog):
    def __init__(self, title, values, headers, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        self.tab = QTableWidget(1, len(values))
        self.tab.setHorizontalHeaderLabels(headers)
        self.tab.setVerticalHeaderLabels(["Hodnota"])
        for i, v in enumerate(values):
            self.tab.setItem(0, i, QTableWidgetItem(f"{v:g}"))
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch if len(values) <= 12 else QHeaderView.ResizeToContents)
        self.tab.setMaximumHeight(80)
        lay.addWidget(self.tab)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(min(60 * len(values) + 80, 1100), 150)

    def values(self):
        return [float(self.tab.item(0, i).text().replace(",", ".")) for i in range(self.tab.columnCount())]


def fmt_list(v):
    return "; ".join(f"{x:g}" for x in v)


class ParamForm(QWidget):
    changed = Signal(str)        # kľúč parametra
    nameChanged = Signal(str)

    def __init__(self, project, title, groups, params, name=None, info=None, buttons=None, parent=None):
        super().__init__(parent)
        self.project, self.params = project, params
        self.widgets = {}
        lay = QVBoxLayout(self); lay.setContentsMargins(6, 6, 6, 6)
        hdr = QLabel(f"<span style='font-size:14px;font-weight:bold;color:#1f3b57'>{title}</span>")
        lay.addWidget(hdr)
        if name is not None:
            f = QFormLayout()
            self.name_edit = QLineEdit(name)
            self.name_edit.editingFinished.connect(lambda: self.nameChanged.emit(self.name_edit.text()))
            f.addRow("Názov:", self.name_edit)
            lay.addLayout(f)
        self.info = QLabel(info or ""); self.info.setWordWrap(True); self.info.setTextFormat(Qt.RichText)
        self.info.setStyleSheet("color:#37474f;background:#eef3f8;border:1px solid #cfd8dc;padding:5px;border-radius:3px")
        self.info.setVisible(bool(info))
        lay.addWidget(self.info)
        if buttons:
            hl = QHBoxLayout()
            for text, fn in buttons:
                b = QPushButton(text); b.clicked.connect(fn); hl.addWidget(b)
            hl.addStretch(1)
            lay.addLayout(hl)
        tabs = QTabWidget(); tabs.setDocumentMode(True)
        for g, items in groups.items():
            page = QWidget(); fl = QFormLayout(page)
            fl.setLabelAlignment(Qt.AlignRight); fl.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
            for key, label, unit, typ, default, helptext in items:
                w = self._widget(key, typ, params.get(key, default))
                self.widgets[key] = w
                row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
                hl.addWidget(w, 1)
                u = QLabel(unit); u.setMinimumWidth(52); u.setStyleSheet("color:#607d8b"); hl.addWidget(u)
                lbl = QLabel(label + ":")
                if helptext:
                    lbl.setToolTip(helptext); w.setToolTip(helptext)
                    lbl.setText(label + ": <span style='color:#90a4ae'>ⓘ</span>")
                fl.addRow(lbl, row)
            sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame); sc.setWidget(page)
            tabs.addTab(sc, g)
        lay.addWidget(tabs, 1)

    def set_info(self, html):
        self.info.setText(html); self.info.setVisible(bool(html))

    def _set(self, key, val):
        self.params[key] = val
        self.changed.emit(key)

    def set_value(self, key, val):
        """Zmena hodnoty zvonka (napr. po analýze okolia) bez znovuvytvorenia formulára."""
        self.params[key] = val
        w = self.widgets.get(key)
        if isinstance(w, QWidget) and hasattr(w, "_le"):
            w._le.setText(fmt_list(val))
        elif isinstance(w, QDoubleSpinBox):
            w.blockSignals(True); w.setValue(float(val)); w.blockSignals(False)

    def _widget(self, key, typ, val):
        if typ == "float":
            w = QDoubleSpinBox(); w.setRange(-1e9, 1e9)
            w.setDecimals(6 if key in ("lat", "lon") else (3 if abs(val) < 10 else 1))
            w.setButtonSymbols(QAbstractSpinBox.NoButtons); w.setKeyboardTracking(False)
            w.setValue(float(val)); w.valueChanged.connect(lambda v, k=key: self._set(k, float(v)))
            return w
        if typ == "int":
            w = QSpinBox(); w.setRange(-10 ** 9, 10 ** 9); w.setValue(int(val)); w.setKeyboardTracking(False)
            w.valueChanged.connect(lambda v, k=key: self._set(k, int(v)))
            return w
        if typ == "str":
            w = QLineEdit(str(val)); w.editingFinished.connect(lambda k=key, w=w: self._set(k, w.text()))
            return w
        if typ.startswith("choice:"):
            w = QComboBox(); opts = typ[7:].split("|"); w.addItems(opts)
            w.setCurrentIndex(opts.index(val) if val in opts else 0)
            w.currentTextChanged.connect(lambda t, k=key: self._set(k, t))
            return w
        if typ in HEADERS:
            w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0)
            le = QLineEdit(fmt_list(val)); le.setReadOnly(True); w._le = le
            b = QPushButton("Upraviť…")
            headers = HEADERS[typ]

            def edit(_=False, k=key, le=le, headers=headers):
                d = ListDialog(k, self.params[k], headers, self)
                if d.exec():
                    try:
                        v = d.values()
                    except (ValueError, AttributeError):
                        return
                    le.setText(fmt_list(v)); self._set(k, v)
            b.clicked.connect(edit); hl.addWidget(le, 1); hl.addWidget(b)
            return w
        if typ == "file":
            w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0)
            le = QLineEdit(str(val)); b = QPushButton("…"); b.setFixedWidth(28)
            le.editingFinished.connect(lambda k=key, le=le: self._set(k, le.text()))

            def pick(_=False, k=key, le=le):
                f, _ = QFileDialog.getOpenFileName(self, "Vyber súbor", "", "Dáta (*.csv *.epw *.txt);;Všetko (*)")
                if f:
                    le.setText(f); self._set(k, f)
            b.clicked.connect(pick); hl.addWidget(le, 1); hl.addWidget(b)
            return w
        if typ.startswith("con:"):
            ctype = typ[4:]
            lib = self.project.library
            w = QComboBox()
            for cid, c in lib["constructions"].items():
                if c.get("type") == ctype:
                    extra = f", g = {c.get('g', 0):.2f}" if ctype == "window" else ""
                    w.addItem(f"{c['name']}  (U = {u_value(c, lib['materials']):.2f}{extra})", cid)
            i = w.findData(val); w.setCurrentIndex(max(i, 0))
            if i < 0 and w.count():
                self.params[key] = w.itemData(0)
            w.currentIndexChanged.connect(lambda _i, k=key, w=w: self._set(k, w.currentData()))
            return w
        if typ.startswith("ref:"):
            types = typ[4:].split("|")
            w = QComboBox(); w.addItem("(nezvolené)", "")
            for t in types:
                if t in PSEUDO:
                    w.addItem(PSEUDO[t], t)
                else:
                    for o in self.project.by_type(t):
                        w.addItem(f"{o['name']}  [{OBJECT_TYPES[t]['short']}]", o["id"])
            i = w.findData(val); w.setCurrentIndex(max(i, 0))
            w.currentIndexChanged.connect(lambda _i, k=key, w=w: self._set(k, w.currentData()))
            return w
        if typ.startswith("refs:"):
            types = typ[5:].split("|")
            w = QListWidget(); w.setMinimumHeight(110)
            for t in types:
                for o in self.project.by_type(t):
                    kind = o["params"].get("kind", "")
                    it = QListWidgetItem(f"{o['name']} ({'teplovod' if kind == 'hot' else 'studené'}, "
                                         f"{self.project.pipe_length(o):.0f} m)")
                    it.setData(Qt.UserRole, o["id"])
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Checked if o["id"] in (val or []) else Qt.Unchecked)
                    w.addItem(it)
            if not w.count():
                w.addItem("(v projekte nie sú potrubia – nakresli ich v mape)")

            def upd(_it, k=key, w=w):
                self._set(k, [w.item(i).data(Qt.UserRole) for i in range(w.count())
                              if w.item(i).data(Qt.UserRole) and w.item(i).checkState() == Qt.Checked])
            w.itemChanged.connect(upd)
            return w
        return QLabel(str(val))
