"""Hodinový model budov – 5R1C podľa STN EN ISO 13790 (zjednodušená hodinová metóda, základ ISO 52016).

Pre všetky budovy naraz (vektorovo cez budovy), krok 1 h, 8760 h.
Zahŕňa: prechod tepla (steny, strecha, podlaha, okná, tepelné mosty), infiltráciu závislú od vetra,
smeru vetra, tienenia okolím a teplotného rozdielu, vetranie s rekuperáciou, slnečné zisky okien
podľa orientácie fasád s tienením horizontom, solárne zisky a sálanie nepriesvitných konštrukcií,
vnútorné zisky s časovým profilom, útlm, vykurovacie obdobie, max. výkon, prípravu TV.
"""
from __future__ import annotations
import math
import numpy as np
import pandas as pd

from ..constructions import u_value
from .solar import Sun

MASS = {"ľahká": (2.5, 80e3), "stredná": (2.5, 165e3), "ťažká": (3.0, 260e3), "veľmi ťažká": (3.5, 370e3)}
SHIELD_E = {"nechránená": 0.10, "stredne chránená": 0.07, "veľmi chránená": 0.04}
TERRAIN = {"otvorený": 1.0, "predmestie": 0.8, "mesto": 0.6}


# ------------------------------------------------------------------ geometria
def to_local(coords):
    lon0 = sum(c[0] for c in coords) / len(coords)
    lat0 = sum(c[1] for c in coords) / len(coords)
    k = 111320 * math.cos(math.radians(lat0))
    return [((c[0] - lon0) * k, (c[1] - lat0) * 110540) for c in coords]


def footprint_geometry(coords):
    """Plocha [m²], obvod [m] a fasády [(azimut normály °, dĺžka m)] pôdorysu [[lon, lat], ...]."""
    pts = to_local(coords)
    if len(pts) > 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    n = len(pts)
    if n < 3:
        return 0.0, 0.0, []
    a2 = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    sgn = 1 if a2 > 0 else -1          # >0 = proti smeru hodinových ručičiek
    facades, per = [], 0.0
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 0.05:
            continue
        nx, ny = dy * sgn, -dx * sgn        # vonkajšia normála
        az = (math.degrees(math.atan2(nx, ny)) + 360) % 360
        facades.append((az, L))
        per += L
    return abs(a2) / 2, per, facades


def dir4(az):
    return int(round(az / 90)) % 4        # 0 S(ever), 1 V, 2 J, 3 Z


def building_summary(obj, library):
    """Geometria a tepelnotechnické ukazovatele jednej budovy (aj pre zobrazenie v GUI)."""
    p = obj["params"]
    mats, cons = library["materials"], library["constructions"]
    A_fp, per, facades = footprint_geometry(obj["geometry"]["coords"])
    H = max(float(p.get("height_m", 10)), 2.5)
    floors = max(int(p.get("floors", 1)), 1)
    A_f = A_fp * floors * float(p.get("net_area_factor", 0.85))
    c = {k: cons.get(p.get(k), {}) for k in ("con_wall", "con_roof", "con_floor", "con_window")}
    U = {k: (u_value(v, mats) if v else 1.0) for k, v in c.items()}
    g = float(c["con_window"].get("g", 0.6)) if c["con_window"] else 0.6
    wwr = list(p.get("wwr", [0.25] * 4)) + [0.25] * 4
    fac = []
    for az, L in facades:
        gross = L * H
        win = min(max(wwr[dir4(az)], 0), 0.95) * gross
        fac.append({"az": az, "L": L, "gross": gross, "win": win, "opaque": gross - win})
    A_win = sum(f["win"] for f in fac)
    A_opq = sum(f["opaque"] for f in fac)
    b = float(p.get("floor_b", 0.5))
    dU = float(p.get("thermal_bridges_dU", 0.1))
    H_op = U["con_wall"] * A_opq + U["con_roof"] * A_fp + b * U["con_floor"] * A_fp \
        + dU * (A_opq + A_win + 2 * A_fp)
    H_w = U["con_window"] * A_win
    A_env = A_opq + A_win + 2 * A_fp
    V = A_fp * H
    return {"A_footprint": A_fp, "perimeter": per, "A_floor": A_f, "V": V, "facades": fac,
            "A_win": A_win, "A_opaque": A_opq, "A_env": A_env, "U": U, "g": g, "H_op": H_op, "H_w": H_w,
            "H_tr_spec": (H_op + H_w) / max(A_env, 1e-9), "shape_factor": A_env / max(V, 1e-9), "H": H}


# ------------------------------------------------------------------ profily
def gains_profile(index: pd.DatetimeIndex, kind: str) -> np.ndarray:
    h = index.hour.values
    wd = index.dayofweek.values < 5
    if kind == "kancelária":
        p = np.where(wd & (h >= 7) & (h < 18), 1.0, 0.12)
    elif kind == "škola":
        p = np.where(wd & (h >= 7) & (h < 16) & ~index.month.isin([7, 8]), 1.0, 0.1)
    elif kind == "nepretržite":
        p = np.ones(len(index))
    else:  # bývanie
        day = np.array([.6, .6, .6, .6, .6, .6, .9, 1.2, 1.0, .7, .6, .6, .7, .7, .6, .6, .8, 1.1, 1.4, 1.5, 1.4, 1.2, .9, .7])
        p = day[h]
    return p / p.mean()


def dhw_profile(index: pd.DatetimeIndex) -> np.ndarray:
    hour = index.hour.values
    p = 1 + 0.35 * np.cos(2 * np.pi * (hour - 19) / 24) + 0.15 * np.cos(4 * np.pi * (hour - 7) / 24)
    return p / p.sum()


# ------------------------------------------------------------------ simulácia
def simulate_buildings(buildings: list, library: dict, wx: pd.DataFrame, lat: float, lon: float):
    """buildings: zoznam objektov typu 'building'. Vráti (hodinové DataFrame podľa id, súhrny podľa id)."""
    if not buildings:
        return {}, {}
    idx = wx.index
    nT, nb = len(idx), len(buildings)
    te = wx["t_air"].values.astype(float)
    ws = wx["wind_speed"].values.astype(float) if "wind_speed" in wx else np.full(nT, 3.0)
    wd = wx["wind_dir"].values.astype(float) if "wind_dir" in wx else np.full(nT, 270.0)
    ghi = wx["ghi"].values.astype(float) if "ghi" in wx else np.zeros(nT)
    sun = Sun(idx, ghi, lat, lon)
    t_day = pd.Series(te, index=idx).resample("D").mean().reindex(idx, method="ffill").values
    hours = idx.hour.values
    wsector = (np.round(wd / 45).astype(int)) % 8

    S = [building_summary(b, library) for b in buildings]
    Af = np.array([max(s["A_floor"], 1.0) for s in S])
    Hop = np.array([s["H_op"] for s in S])
    Hw = np.array([s["H_w"] for s in S])
    Am = np.zeros(nb); Cm = np.zeros(nb)
    Hve = np.zeros((nb, nT)); Phi_int = np.zeros((nb, nT)); Phi_sol = np.zeros((nb, nT))
    t_set = np.zeros((nb, nT)); heat_on = np.zeros((nb, nT), bool); Pmax = np.zeros(nb)
    q_dhw = np.zeros((nb, nT))
    for i, (b, s) in enumerate(zip(buildings, S)):
        p = b["params"]
        am, cm = MASS.get(p.get("thermal_mass", "stredná"), MASS["stredná"])
        Am[i], Cm[i] = am * Af[i], cm * Af[i]
        # infiltrácia: n50 · e · f(vietor, ΔT); vietor znížený terénom a tienením zo smeru vetra
        shelter = np.asarray((list(p.get("wind_shelter", [0] * 8)) + [0] * 8)[:8], float)
        v_loc = ws * TERRAIN.get(p.get("terrain", "predmestie"), 0.8) * (1 - 0.7 * np.clip(shelter[wsector], 0, 1))
        dT = np.clip(p.get("t_set", 20.0) - te, 0, None)
        f = np.maximum(0.35 * dT / 20 + 0.65 * v_loc / 4, 0.15) ** 0.67
        n_inf = float(p.get("n50", 4.0)) * SHIELD_E.get(p.get("shielding", "stredne chránená"), 0.07) * f
        V_air = 0.8 * s["V"]
        Hve[i] = 0.34 * V_air * (n_inf + float(p.get("vent_ach", 0.3)) * (1 - float(p.get("hr_eff", 0.0))))
        # vnútorné zisky
        Phi_int[i] = float(p.get("gains_wm2", 4.0)) * Af[i] * gains_profile(idx, p.get("gains_profile", "bývanie")) \
            + float(p.get("gains_extra_w", 0.0))
        # slnečné zisky okien + nepriesvitných konštrukcií − sálanie na oblohu
        hor = np.asarray((list(p.get("horizon_deg", [0] * 8)) + [0] * 8)[:8], float)
        win_factor = s["g"] * (1 - float(p.get("frame_fraction", 0.25))) * float(p.get("shading_fc", 1.0)) * 0.9
        cache = {}
        sol = np.zeros(nT)
        for fa in s["facades"]:
            key = round(fa["az"] / 5) * 5
            if key not in cache:
                cache[key] = sun.vertical(key, hor)
            I = cache[key]
            sol += fa["win"] * win_factor * I + 0.6 * 0.04 * s["U"]["con_wall"] * fa["opaque"] * I
        sol += 0.6 * 0.04 * s["U"]["con_roof"] * s["A_footprint"] * ghi
        sky = 0.04 * (s["U"]["con_wall"] * s["A_opaque"] * 0.5 + s["U"]["con_roof"] * s["A_footprint"]) * 4.5 * 11
        Phi_sol[i] = sol - sky
        night = (hours >= 22) | (hours < 6)
        t_set[i] = np.where(night, p.get("t_setback", 20.0), p.get("t_set", 20.0))
        heat_on[i] = t_day < float(p.get("heating_limit_C", 13.0))
        Pmax[i] = float(p.get("p_max_wm2", 120.0)) * Af[i]
        q_dhw[i] = float(p.get("dhw_kwh_m2a", 25.0)) * Af[i] * 1000 * dhw_profile(idx)

    At = 4.5 * Af
    His = 3.45 * At
    Hms = 9.1 * Am
    Hem = 1 / np.maximum(1 / np.maximum(Hop, 1e-6) - 1 / Hms, 1e-9)
    c1 = Cm / 3600
    q_heat = np.zeros((nb, nT)); t_air = np.zeros((nb, nT)); t_mass = np.zeros((nb, nT))
    theta_m = np.full(nb, 20.0)
    order = list(range(nT - 24 * 14, nT)) + list(range(nT))     # 2 týždne zábehu
    for k, t in enumerate(order):
        th_e = te[t]
        H_ve = Hve[:, t]
        H1 = 1 / (1 / H_ve + 1 / His)
        H2 = H1 + Hw
        H3 = 1 / (1 / H2 + 1 / Hms)
        base = 0.5 * Phi_int[:, t] + Phi_sol[:, t]
        Phi_ia = 0.5 * Phi_int[:, t]
        Phi_m = Am / At * base
        Phi_st = (1 - Am / At - Hw / (9.1 * At)) * base
        den = c1 + 0.5 * (H3 + Hem)

        def temps(phi):
            mtot = Phi_m + Hem * th_e + H3 * (Phi_st + Hw * th_e + H1 * ((Phi_ia + phi) / H_ve + th_e)) / H2
            m_t = (theta_m * (c1 - 0.5 * (H3 + Hem)) + mtot) / den
            m = 0.5 * (m_t + theta_m)
            s_ = (Hms * m + Phi_st + Hw * th_e + H1 * (th_e + (Phi_ia + phi) / H_ve)) / (Hms + Hw + H1)
            a = (His * s_ + H_ve * th_e + Phi_ia + phi) / (His + H_ve)
            return a, m_t

        a0, m0 = temps(0.0)
        p10 = 10.0 * Af
        a10, m10 = temps(p10)
        need = heat_on[:, t] & (a0 < t_set[:, t])
        phi = np.where(need, p10 * (t_set[:, t] - a0) / np.maximum(a10 - a0, 1e-9), 0.0)
        phi = np.clip(phi, 0, Pmax)
        frac = phi / p10
        a = a0 + (a10 - a0) * frac
        theta_m = m0 + (m10 - m0) * frac
        if k >= 24 * 14:
            q_heat[:, t] = phi
            t_air[:, t] = a
            t_mass[:, t] = theta_m

    series, summ = {}, {}
    for i, (b, s) in enumerate(zip(buildings, S)):
        df = pd.DataFrame({"q_heat_W": q_heat[i], "q_dhw_W": q_dhw[i], "t_air": t_air[i],
                           "phi_sol_W": Phi_sol[i], "phi_int_W": Phi_int[i]}, index=idx)
        series[b["id"]] = df
        dT = np.clip(t_air[i] - te, 0, None)
        kWh = lambda x: float(np.sum(x)) / 1000
        summ[b["id"]] = {
            "Budova": b["name"], "Podlahová plocha [m²]": s["A_floor"], "Objem [m³]": s["V"],
            "Faktor tvaru A/V [1/m]": s["shape_factor"], "Plocha okien [m²]": s["A_win"],
            "U stena [W/m²K]": s["U"]["con_wall"], "U okno [W/m²K]": s["U"]["con_window"],
            "Priem. U obálky [W/m²K]": s["H_tr_spec"],
            "Potreba tepla na vykurovanie [MWh/r]": kWh(q_heat[i]) / 1000,
            "Merná potreba [kWh/m²·r]": kWh(q_heat[i]) / max(s["A_floor"], 1),
            "Príprava TV [MWh/r]": kWh(q_dhw[i]) / 1000,
            "Max. výkon [kW]": float(q_heat[i].max()) / 1000,
            "Straty prechodom [MWh/r]": kWh((Hop[i] + Hw[i]) * dT) / 1000,
            "Straty vetraním a infiltráciou [MWh/r]": kWh(Hve[i] * dT) / 1000,
            "Slnečné zisky [MWh/r]": kWh(np.clip(Phi_sol[i], 0, None)) / 1000,
            "Vnútorné zisky [MWh/r]": kWh(Phi_int[i]) / 1000,
            "Min. teplota vzduchu vo vyk. období [°C]": float(np.min(np.where(heat_on[i], t_air[i], 99))),
        }
    return series, summ
