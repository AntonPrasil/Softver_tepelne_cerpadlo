"""Grafy výsledkov a klímy (matplotlib v Qt)."""
from __future__ import annotations
import numpy as np
import pandas as pd
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
import matplotlib as mpl
import matplotlib.dates as mdates
mpl.rcParams.update({"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8, "legend.fontsize": 7,
                     "xtick.labelsize": 7, "ytick.labelsize": 7})
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QTabWidget, QTableWidget, QTableWidgetItem, QHeaderView,
                               QHBoxLayout, QComboBox, QLabel, QPushButton, QFileDialog, QMessageBox)
from PySide6.QtCore import Qt

COLORS = ["#2a6f97", "#e07a1f", "#3c9d5d", "#b23a48", "#7b5ea7", "#8a6d3b", "#17a2b8", "#555555"]
MONTHS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


class Plot(QWidget):
    def __init__(self, parent=None, rows=1, cols=1):
        super().__init__(parent)
        self.fig = Figure(figsize=(8, 5), dpi=90, tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.fig)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(NavigationToolbar2QT(self.canvas, self)); lay.addWidget(self.canvas)

    def clear(self):
        self.fig.clear()

    def draw(self):
        self.canvas.draw_idle()


def fill_table(tab: QTableWidget, df: pd.DataFrame, transpose=True):
    d = df.T if transpose else df
    tab.clear()
    tab.setRowCount(len(d.index)); tab.setColumnCount(len(d.columns))
    tab.setHorizontalHeaderLabels([str(c) for c in d.columns])
    tab.setVerticalHeaderLabels([str(i) for i in d.index])
    for i, r in enumerate(d.index):
        for j, c in enumerate(d.columns):
            v = d.loc[r, c]
            if isinstance(v, (float, np.floating)):
                s = "∞" if np.isinf(v) else (f"{v:,.2f}" if abs(v) < 100 else f"{v:,.0f}").replace(",", " ")
            else:
                s = str(v)
            it = QTableWidgetItem(s)
            it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            tab.setItem(i, j, it)
    tab.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)


class ResultsView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.summary, self.series, self.extra = None, {}, None
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.info = QLabel("Výsledky zatiaľ nie sú. Spusť výpočet (F5).")
        self.info.setWordWrap(True)
        top.addWidget(self.info, 1)
        self.btn_export = QPushButton("Export do Excelu / CSV…"); self.btn_export.clicked.connect(self.export)
        top.addWidget(self.btn_export)
        lay.addLayout(top)
        self.tabs = QTabWidget(); lay.addWidget(self.tabs)
        self.table = QTableWidget(); self.tabs.addTab(self.table, "Súhrn variantov")
        self.p_cmp = Plot(); self.tabs.addTab(self.p_cmp, "Porovnanie")
        self.p_month = Plot(); self.tabs.addTab(self.p_month, "Mesačné COP a zisky")
        self.p_dur = Plot(); self.tabs.addTab(self.p_dur, "Krivka trvania")
        w = QWidget(); wl = QVBoxLayout(w)
        hl = QHBoxLayout(); hl.addWidget(QLabel("Variant:")); self.cb_var = QComboBox(); hl.addWidget(self.cb_var, 1)
        hl.addWidget(QLabel("Veličina:")); self.cb_col = QComboBox(); hl.addWidget(self.cb_col, 1)
        wl.addLayout(hl); self.p_hour = Plot(); wl.addWidget(self.p_hour)
        self.cb_var.currentIndexChanged.connect(self.plot_hourly); self.cb_col.currentIndexChanged.connect(self.plot_hourly)
        self.tabs.addTab(w, "Hodinové priebehy")
        self.table_room = QTableWidget(); self.tabs.addTab(self.table_room, "Bilancia kotolne")
        self.table_bld = QTableWidget(); self.tabs.addTab(self.table_bld, "Budovy – tabuľka")
        self.p_bld = Plot(); self.tabs.addTab(self.p_bld, "Budovy – grafy")
        self.buildings, self.bseries = None, {}

    COLS = {"cop": "COP TČ [-]", "q_hp": "Výkon TČ [kW]", "q_source": "Odber zo zdroja [kW]",
            "t_src_in": "Teplota zdroja [°C]", "t_supply": "Prívod siete [°C]", "t_return": "Spiatočka [°C]",
            "q_demand": "Potreba tepla [kW]", "q_boiler": "Dohrev kotlom [kW]", "loss_pipe": "Straty potrubia [kW]",
            "t_air": "Vonkajšia teplota [°C]"}

    def show_all(self, r: dict):
        self.buildings, self.bseries = r.get("buildings"), r.get("bseries", {})
        self.show_buildings()
        self.show_results(r["summary"], r["series"], r.get("room"))

    def show_buildings(self):
        b = self.buildings
        f = self.p_bld.fig; f.clear()
        if b is None or b.empty:
            self.table_bld.clear(); self.table_bld.setRowCount(0); self.p_bld.draw()
            return
        fill_table(self.table_bld, b)
        a1, a2 = f.add_subplot(121), f.add_subplot(122)
        bottom = np.zeros(12)
        for i, (k, ts) in enumerate(self.bseries.items()):
            m = ts["q_heat_W"].groupby(ts.index.month).sum().reindex(range(1, 13), fill_value=0).values / 1e6
            a1.bar(range(1, 13), m, bottom=bottom, color=COLORS[i % len(COLORS)], label=k)
            bottom += m
        a1.set(title="Potreba tepla na vykurovanie [MWh]", xticks=range(1, 13), xticklabels=MONTHS)
        a1.grid(alpha=.3, axis="y"); a1.legend(fontsize=7)
        spec = b["Merná potreba [kWh/m²·r]"]
        a2.barh(range(len(spec)), spec.values, color=[COLORS[i % len(COLORS)] for i in range(len(spec))])
        a2.set_yticks(range(len(spec)), spec.index)
        a2.set(title="Merná potreba tepla [kWh/m²·r]"); a2.grid(alpha=.3, axis="x"); a2.invert_yaxis()
        self.p_bld.draw()

    def show_results(self, summary, series, room=None):
        self.summary, self.series, self.extra = summary, series, room
        if summary is None or summary.empty:
            self.info.setText("Žiadny variant sa nepodarilo vypočítať.")
            return
        rel = summary[summary["Pokrytie [%]"] >= 2.0]
        best = (rel if len(rel) else summary)["SPF systému [-]"].idxmax()
        most = summary["Nízkopot. teplo [MWh]"].idxmax()
        self.info.setText(f"<b>Najvyššia účinnosť systému (SPF, pokrytie ≥ 2 %):</b> {best} &nbsp;&nbsp; "
                          f"<b>Najviac nízkopotenciálneho tepla:</b> {most}")
        fill_table(self.table, summary)
        if room is not None and len(room):
            fill_table(self.table_room, room.set_index("Kotolňa"))
        ids = list(series)
        col = {k: COLORS[i % len(COLORS)] for i, k in enumerate(ids)}
        # porovnanie
        f = self.p_cmp.fig; f.clear()
        ax1, ax2, ax3 = f.add_subplot(131), f.add_subplot(132), f.add_subplot(133)
        x = np.arange(len(summary)); c = [col[k] for k in summary.index]
        short = [k.split(" –")[0][:12] for k in summary.index]
        ax1.bar(x, summary["SPF systému [-]"], color=c); ax1.set_title("SPF systému"); ax1.set_xticks(x, short)
        ax2.bar(x, summary["Nízkopot. teplo [MWh]"], color=c); ax2.set_title("Nízkopot. teplo [MWh/r]"); ax2.set_xticks(x, short)
        ax3.bar(x, summary["Pokrytie [%]"], color=c); ax3.set_title("Pokrytie potreby [%]"); ax3.set_xticks(x, short)
        for a in (ax1, ax2, ax3):
            a.grid(alpha=.3, axis="y")
        f.legend([__import__("matplotlib").patches.Patch(color=col[k]) for k in ids], ids, loc="lower center",
                 ncol=min(3, len(ids)), fontsize=8)
        f.subplots_adjust(bottom=0.25); self.p_cmp.draw()
        # mesačne
        f = self.p_month.fig; f.clear()
        a1, a2 = f.add_subplot(121), f.add_subplot(122)
        w = 0.8 / max(len(ids), 1)
        for i, (k, ts) in enumerate(series.items()):
            g = ts.groupby(ts.index.month)
            copm = g["q_hp"].sum() / g["w_hp"].sum().clip(lower=1e-9)
            a1.plot(copm.index, copm.values, marker="o", color=col[k], label=k)
            q = g["q_source"].sum() / 1000
            a2.bar(q.index + (i - len(ids) / 2) * w + w / 2, q.values, w, color=col[k], label=k)
        a1.set(title="Mesačné COP", xticks=range(1, 13), xticklabels=MONTHS); a1.grid(alpha=.3); a1.legend(fontsize=7)
        a2.set(title="Teplo odobraté zo zdroja [MWh]", xticks=range(1, 13), xticklabels=MONTHS); a2.grid(alpha=.3, axis="y")
        self.p_month.draw()
        # krivka trvania
        f = self.p_dur.fig; f.clear(); a = f.add_subplot(111)
        for k, ts in series.items():
            a.plot(np.sort(ts["q_net"].values)[::-1] / 1000, color=col[k], label=k)
        ts0 = next(iter(series.values()))
        a.plot(np.sort(ts0["q_demand"].values)[::-1] / 1000, "k--", lw=1, label="Potreba tepla")
        a.set(title="Krivka trvania – teplo z TČ do siete", xlabel="hodiny", ylabel="MW"); a.grid(alpha=.3); a.legend(fontsize=8)
        self.p_dur.draw()
        # hodinové
        self.cb_var.blockSignals(True); self.cb_col.blockSignals(True)
        self.cb_var.clear(); self.cb_var.addItems(ids)
        self.cb_col.clear()
        for k, v in self.COLS.items():
            self.cb_col.addItem(v, k)
        self.cb_var.blockSignals(False); self.cb_col.blockSignals(False)
        self.plot_hourly()

    def plot_hourly(self):
        k = self.cb_var.currentText(); c = self.cb_col.currentData()
        if not k or k not in self.series or not c:
            return
        s = self.series[k][c]
        f = self.p_hour.fig; f.clear(); a = f.add_subplot(111)
        a.plot(s.index, s.values, lw=0.6, color="#2a6f97")
        a.plot(s.rolling(24 * 7, center=True, min_periods=1).mean(), lw=1.5, color="#b23a48", label="týždenný priemer")
        a.set(title=f"{k}: {self.COLS[c]}"); a.grid(alpha=.3); a.legend(fontsize=8)
        a.xaxis.set_major_locator(mdates.MonthLocator()); a.xaxis.set_major_formatter(mdates.DateFormatter("%m/%Y"))
        self.p_hour.draw()

    def export(self):
        if self.summary is None or self.summary.empty:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export výsledkov", "vysledky.xlsx", "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        try:
            if path.lower().endswith(".xlsx"):
                with pd.ExcelWriter(path) as xw:
                    self.summary.to_excel(xw, sheet_name="Súhrn")
                    if self.extra is not None:
                        self.extra.to_excel(xw, sheet_name="Kotolňa", index=False)
                    if self.buildings is not None and not self.buildings.empty:
                        self.buildings.to_excel(xw, sheet_name="Budovy")
                    for i, (k, ts) in enumerate(self.series.items()):
                        ts.to_excel(xw, sheet_name=f"V{i + 1} {k[:24]}".replace("/", "-").replace(":", ""))
            else:
                self.summary.to_csv(path, encoding="utf-8-sig", sep=";", decimal=",")
            QMessageBox.information(self, "Export", f"Uložené: {path}")
        except Exception as e:
            QMessageBox.critical(self, "Export", str(e))


class ClimateView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        self.info = QLabel("Klimatické dáta nie sú načítané. Použi tlačidlo Klíma alebo Lokalita → Načítať klimatické dáta.")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.plot = Plot(); lay.addWidget(self.plot)

    def show_climate(self, wx: pd.DataFrame | None, label=""):
        if wx is None:
            return
        self.info.setText(f"{label} &nbsp; Priemer {wx.t_air.mean():.1f} °C, min {wx.t_air.min():.1f} °C, "
                          f"max {wx.t_air.max():.1f} °C, globálne žiarenie {wx.ghi.sum() / 1000:.0f} kWh/m²·r, "
                          f"priem. vietor {wx.wind_speed.mean():.1f} m/s")
        f = self.plot.fig; f.clear()
        a1 = f.add_subplot(221)
        a1.plot(wx.index, wx.t_air, lw=.5, color="#2a6f97")
        a1.plot(wx.t_air.rolling(24, center=True).mean(), lw=1, color="#b23a48")
        a1.set_title("Teplota vzduchu [°C]"); a1.grid(alpha=.3)
        a1.xaxis.set_major_locator(mdates.MonthLocator()); a1.xaxis.set_major_formatter(mdates.DateFormatter("%m"))
        a2 = f.add_subplot(222)
        m = wx.ghi.groupby(wx.index.month).sum() / 1000
        a2.bar(m.index, m.values, color="#e0a21f"); a2.set(title="Globálne žiarenie [kWh/m²]", xticks=range(1, 13),
                                                             xticklabels=MONTHS); a2.grid(alpha=.3, axis="y")
        a3 = f.add_subplot(223, projection="polar")
        bins = np.arange(0, 361, 22.5)
        h, _ = np.histogram(wx.wind_dir % 360, bins=bins, weights=wx.wind_speed)
        th = np.radians(bins[:-1] + 11.25)
        a3.bar(th, h / h.sum() * 100, width=np.radians(22.5), color="#3c9d5d", alpha=.8)
        a3.set_theta_zero_location("N"); a3.set_theta_direction(-1); a3.set_title("Veterná ružica [%]")
        a4 = f.add_subplot(224)
        a4.plot(np.sort(wx.t_air.values), np.arange(len(wx)), color="#7b5ea7")
        a4.set(title="Krivka trvania teplôt", xlabel="°C", ylabel="hodín ≤ T"); a4.grid(alpha=.3)
        self.plot.draw()
