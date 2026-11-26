"""Formuláre parametrov generované zo schémy (tepelko.schema)."""
from __future__ import annotations
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QGroupBox, QLineEdit, QDoubleSpinBox,
                               QSpinBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QFileDialog, QListWidget,
                               QListWidgetItem, QDialog, QTableWidget, QTableWidgetItem, QDialogButtonBox,
                               QScrollArea, QFrame, QAbstractSpinBox)

from ..schema import OBJECT_TYPES, SOURCE_AIR, SOURCE_BOILER_ROOM

PSEUDO = {SOURCE_AIR: "Vonkajší vzduch", SOURCE_BOILER_ROOM: "Odpadové teplo kotolne (vzduch v kotolni)"}


class ListDialog(QDialog):
    def __init__(self, title, values, headers, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        self.tab = QTableWidget(len(values), 1)
        self.tab.setHorizontalHeaderLabels(["Hodnota"])
        self.tab.setVerticalHeaderLabels(headers)
        for i, v in enumerate(values):
            self.tab.setItem(i, 0, QTableWidgetItem(f"{v:g}"))
        lay.addWidget(self.tab)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.resize(260, 520)

    def values(self):
        out = []
        for i in range(self.tab.rowCount()):
            out.append(float(self.tab.item(i, 0).text().replace(",", ".")))
        return out


MONTHS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


class ParamForm(QScrollArea):
    changed = Signal(str)        # kľúč parametra
    nameChanged = Signal(str)

    def __init__(self, project, title, groups, params, name=None, info=None, parent=None):
        super().__init__(parent)
        self.project, self.params = project, params
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget(); lay = QVBoxLayout(body)
        hdr = QLabel(f"<b style='font-size:13px'>{title}</b>")
        lay.addWidget(hdr)
        if name is not None:
            f = QFormLayout()
            self.name_edit = QLineEdit(name)
            self.name_edit.editingFinished.connect(lambda: self.nameChanged.emit(self.name_edit.text()))
            f.addRow("Názov:", self.name_edit)
            lay.addLayout(f)
        if info:
            self.info = QLabel(info); self.info.setStyleSheet("color:#555"); self.info.setWordWrap(True)
            lay.addWidget(self.info)
        for g, items in groups.items():
            box = QGroupBox(g); fl = QFormLayout(box)
            fl.setLabelAlignment(Qt.AlignRight)
            for key, label, unit, typ, default, helptext in items:
                w = self._widget(key, typ, params.get(key, default))
                row = QWidget(); hl = QHBoxLayout(row); hl.setContentsMargins(0, 0, 0, 0)
                hl.addWidget(w, 1)
                if unit:
                    u = QLabel(unit); u.setMinimumWidth(48); hl.addWidget(u)
                lbl = QLabel(label + ":")
                if helptext:
                    lbl.setToolTip(helptext); w.setToolTip(helptext)
                fl.addRow(lbl, row)
            lay.addWidget(box)
        lay.addStretch(1)
        self.setWidget(body)

    def _set(self, key, val):
        self.params[key] = val
        self.changed.emit(key)

    def _widget(self, key, typ, val):
        if typ == "float":
            w = QDoubleSpinBox(); w.setRange(-1e9, 1e9)
            w.setDecimals(3 if abs(val) < 10 else 1)
            w.setButtonSymbols(QAbstractSpinBox.NoButtons); w.setKeyboardTracking(False)
            w.setValue(float(val)); w.valueChanged.connect(lambda v, k=key: self._set(k, float(v)))
            return w
        if typ == "int":
            w = QSpinBox(); w.setRange(-10**9, 10**9); w.setValue(int(val))
            w.valueChanged.connect(lambda v, k=key: self._set(k, int(v)))
            return w
        if typ == "str":
            w = QLineEdit(str(val)); w.editingFinished.connect(lambda k=key, w=w: self._set(k, w.text()))
            return w
        if typ.startswith("choice:"):
            w = QComboBox(); opts = typ[7:].split("|"); w.addItems(opts)
            w.setCurrentIndex(max(opts.index(val) if val in opts else 0, 0))
            w.currentTextChanged.connect(lambda t, k=key: self._set(k, t))
            return w
        if typ in ("list12", "list24"):
            w = QWidget(); hl = QHBoxLayout(w); hl.setContentsMargins(0, 0, 0, 0)
            le = QLineEdit("; ".join(f"{x:g}" for x in val)); le.setReadOnly(True)
            b = QPushButton("Upraviť…")
            headers = MONTHS if typ == "list12" else [f"{h}:00" for h in range(24)]

            def edit(_=False, k=key, le=le, headers=headers):
                d = ListDialog(k, self.params[k], headers, self)
                if d.exec():
                    try:
                        v = d.values()
                    except ValueError:
                        return
                    le.setText("; ".join(f"{x:g}" for x in v)); self._set(k, v)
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
        if typ.startswith("ref:"):
            types = typ[4:].split("|")
            w = QComboBox(); w.addItem("(nezvolené)", "")
            for t in types:
                if t in PSEUDO:
                    w.addItem(PSEUDO[t], t)
                else:
                    for o in self.project.by_type(t):
                        w.addItem(f"{o['name']}  [{OBJECT_TYPES[t]['label']}]", o["id"])
            i = w.findData(val); w.setCurrentIndex(max(i, 0))
            w.currentIndexChanged.connect(lambda _i, k=key, w=w: self._set(k, w.currentData()))
            return w
        if typ.startswith("refs:"):
            types = typ[5:].split("|")
            w = QListWidget(); w.setMaximumHeight(130)
            for t in types:
                for o in self.project.by_type(t):
                    kind = o["params"].get("kind", "")
                    it = QListWidgetItem(f"{o['name']} ({'teplovod' if kind == 'hot' else 'studené'}, "
                                         f"{self.project.pipe_length(o):.0f} m)")
                    it.setData(Qt.UserRole, o["id"])
                    it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                    it.setCheckState(Qt.Checked if o["id"] in (val or []) else Qt.Unchecked)
                    w.addItem(it)

            def upd(_it, k=key, w=w):
                self._set(k, [w.item(i).data(Qt.UserRole) for i in range(w.count())
                              if w.item(i).checkState() == Qt.Checked])
            w.itemChanged.connect(upd)
            return w
        return QLabel(str(val))
