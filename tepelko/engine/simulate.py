"""Hodinová simulácia variantov projektu (8760 h)."""
from __future__ import annotations
import numpy as np
import pandas as pd

from .demand import heat_demand, network_temps
from .building import simulate_buildings
from .sources import build_source, boiler_room_balance
from .heatpump import cop
from .pipes import soil_temperature, hot_pipe, cold_pipe
from ..schema import SOURCE_AIR, SOURCE_BOILER_ROOM

CP_W = 4.19


class SimError(Exception):
    pass


def boiler_demand(t_air, bp: dict, bld=None) -> pd.DataFrame:
    """Potreba tepla siete [kW] a teploty. bld = (budovy napojené na kotolňu, hodinové výsledky budov)."""
    net = network_temps(t_air, bp)
    if bld and bld[0] and bp.get("demand_mode", "z napojených budov") == "z napojených budov":
        ids, series = bld
        sh = sum(series[i]["q_heat_W"] for i in ids) / 1000.0
        dhw = sum(series[i]["q_dhw_W"] for i in ids) / 1000.0
        f = 1.0 / max(1 - float(bp.get("network_loss_share", 0.1)), 0.05)
        dem = pd.DataFrame({"q_space": sh * f, "q_dhw": dhw * f}, index=t_air.index)
        dem["q_demand"] = dem["q_space"] + dem["q_dhw"]
        dem.attrs["from_buildings"] = len(ids)
    else:
        dem = heat_demand(t_air, bp)
        dem.attrs["from_buildings"] = 0
    return pd.concat([dem, net], axis=1)


def connected(project, boiler_id):
    return [o["id"] for o in project.by_type("building") if o["params"].get("boiler") == boiler_id]


def _source(project, v, wx, dem):
    sid = v["source"]
    t_air = wx["t_air"]
    if sid == SOURCE_AIR:
        src = build_source("air", {}, t_air, {})
        if float(v.get("air_solar_K", 0) or 0) > 0 and "ghi" in wx:
            src["t_in"] = src["t_in"] + float(v["air_solar_K"]) * wx["ghi"] / 1000.0
        return "Vonkajší vzduch", src
    if sid == SOURCE_BOILER_ROOM:
        bp = project.objects[v["boiler"]]["params"]
        return "Odpadové teplo kotolne", build_source("boiler_room", bp, t_air, {}, demand=dem["q_demand"])
    o = project.objects.get(sid)
    if not o:
        raise SimError("Variant nemá zvolený nízkopotenciálny zdroj")
    p = o["params"]
    if o["type"] == "wwtp":
        return o["name"], build_source("wastewater_effluent", p, t_air, p)
    if o["type"] == "sewer":
        w = project.objects.get(p.get("wwtp"))
        if not w:
            raise SimError(f"Zberač '{o['name']}' nemá priradenú ČOV")
        return o["name"], build_source("sewer_raw", {**w["params"], **p, "dt_max": p["dt_max"]}, t_air, w["params"])
    if o["type"] == "river":
        return o["name"], build_source("river", p, t_air, {})
    if o["type"] == "source":
        return o["name"], build_source("constant", p, t_air, {})
    raise SimError(f"Objekt '{o['name']}' nie je zdroj tepla")


def run_variant(project, variant, wx: pd.DataFrame, bseries=None):
    v = variant["params"]
    boiler = project.objects.get(v.get("boiler"))
    if not boiler:
        raise SimError(f"{variant['name']}: nie je zvolená sieť/kotolňa")
    s = project.settings
    dem = boiler_demand(wx["t_air"], boiler["params"], (connected(project, boiler["id"]), bseries or {}))
    soil = soil_temperature(wx.index, s.get("soil_t_mean", 9.5), s.get("soil_amp", 6.0))
    src_name, src = _source(project, v, wx, dem)
    cp_src = float(src["cp"].iloc[0]) if "cp" in src else CP_W
    hp = v
    t_sup, t_ret, q_dem = dem["t_supply"], dem["t_return"], dem["q_demand"]
    m = src["m_dot"].astype(float)
    is_air = np.isinf(m).all()

    cap = float(v.get("capacity_kw") or 0)
    if cap <= 0:
        cap = v.get("max_share_of_peak", 0.35) * q_dem.max()
        if not is_air:
            winter = src.index.month.isin([12, 1, 2])
            cap = min(cap, float((m * cp_src * src["dt_max"])[winter].mean()) * 1.45)
        cap = max(float(np.floor(cap / 10) * 10), 10.0)

    pipes = [project.objects[p] for p in v.get("pipes", []) if p in project.objects]
    hot = [p for p in pipes if p["params"]["kind"] == "hot"]
    cold = [p for p in pipes if p["params"]["kind"] == "cold"]
    L_hot = sum(project.pipe_length(p) for p in hot)
    L_cold = sum(project.pipe_length(p) for p in cold)

    t_in = src["t_in"].astype(float)
    pump_cold = pd.Series(0.0, index=wx.index)
    for p in cold:
        if is_air:
            break
        dT_c, pc = cold_pipe(project.pipe_length(p), t_in, m, soil, p["params"])
        t_in, pump_cold = t_in + dT_c, pump_cold + pc

    cap_s = pd.Series(cap, index=wx.index)
    loss_h = pd.Series(0.0, index=wx.index); pump_h = loss_h.copy(); dT_h = loss_h.copy()
    for p in hot:
        l, pu, dt = hot_pipe(project.pipe_length(p), t_sup, t_ret, cap_s, soil, p["params"])
        loss_h, pump_h, dT_h = loss_h + l, pump_h + pu, dT_h + dt

    t_out = np.minimum(t_sup + dT_h, hp.get("t_out_max", 85.0))
    share_t = ((t_out - dT_h - t_ret) / (t_sup - t_ret).clip(lower=1)).clip(0, 1)
    need = q_dem * share_t
    running = need > hp.get("min_load", 0.15) * cap
    need = need * running
    loss_h = loss_h * running
    pump_h = pump_h * running * np.minimum(need / cap, 1)

    dt = src["dt_max"].astype(float).copy()
    for _ in range(3):
        c = cop(t_in, t_in - dt, t_ret, t_out, hp) * src["defrost"]
        q_src_lim = pd.Series(np.inf, index=wx.index) if is_air else m * cp_src * src["dt_max"] * c / (c - 1)
        q_hp = np.minimum(np.minimum(need + loss_h, cap), q_src_lim)
        q_evap = q_hp * (1 - 1 / c)
        if not is_air:
            dt = (q_evap / (m * cp_src).clip(lower=1e-6)).clip(0.3, None)
    q_hp = q_hp.where(q_hp > 1e-6, 0.0)
    q_net = (q_hp - loss_h).clip(lower=0)
    w_hp = q_hp / c
    aux = hp.get("aux_share_of_evap", 0.015) * q_evap + pump_h + pump_cold * (q_hp > 0)
    w_tot = w_hp + aux

    ts = pd.DataFrame({
        "t_air": wx["t_air"], "t_src_in": t_in, "t_supply": t_sup, "t_return": t_ret, "t_hp_out": t_out,
        "q_demand": q_dem, "q_hp": q_hp, "q_net": q_net, "q_source": q_evap, "loss_pipe": loss_h,
        "cop": c.where(q_hp > 0), "w_hp": w_hp, "w_aux": aux, "q_boiler": q_dem - q_net})

    s_ = s
    MWh = lambda x: float(np.sum(x)) / 1000.0
    Q_dem, Q_hp, Q_net, W = MWh(q_dem), MWh(q_hp), MWh(q_net), MWh(w_tot)
    gas_saved = Q_net / s_.get("boiler_eff", 0.92)
    opex = gas_saved * s_.get("gas_price_eur_mwh", 55) - W * s_.get("el_price_eur_mwh", 140) \
        - Q_hp * s_.get("hp_om_eur_mwh", 3)
    capex = cap * v.get("hp_capex_eur_kw", 900) + sum(project.pipe_length(p) * p["params"]["cost_eur_m"] for p in pipes) \
        + v.get("capex_extra_eur", 0)
    co2 = gas_saved * s_.get("co2_gas_t_mwh", 0.202) - W * s_.get("co2_el_t_mwh", 0.12)
    res = {
        "Variant": variant["name"], "Zdroj": src_name, "Výkon TČ [kW]": cap,
        "Teplovod [m]": L_hot, "Studené potrubie [m]": L_cold,
        "Potreba tepla [MWh]": Q_dem, "Teplo z TČ [MWh]": Q_hp, "Dodané do siete [MWh]": Q_net,
        "Pokrytie [%]": 100 * Q_net / Q_dem, "Nízkopot. teplo [MWh]": MWh(q_evap),
        "Straty potrubia [MWh]": MWh(loss_h), "Elektrina [MWh]": W,
        "SCOP TČ [-]": Q_hp / max(MWh(w_hp), 1e-9), "SPF systému [-]": Q_net / max(W, 1e-9),
        "Plné prev. hodiny [h]": 1000 * Q_hp / cap, "Úspora nákladov [€/r]": opex,
        "Investícia [€]": capex, "Návratnosť [r]": capex / opex if opex > 0 else float("inf"),
        "Úspora CO2 [t/r]": co2,
    }
    return ts, res


def boiler_room_report(project, wx, bseries=None):
    rows = []
    for b in project.by_type("boiler"):
        dem = boiler_demand(wx["t_air"], b["params"], (connected(project, b["id"]), bseries or {}))
        bal = boiler_room_balance(wx["t_air"], dem["q_demand"], b["params"]) .sum() / 1000
        nb = len(connected(project, b["id"])) if b["params"].get("demand_mode", "z napojených budov") == "z napojených budov" else 0
        rows.append({"Kotolňa": b["name"], "Napojené budovy": nb,
                     "Potreba tepla siete [MWh]": float(dem["q_demand"].sum()) / 1000,
                     "Špičkový výkon siete [kW]": float(dem["q_demand"].max()),
                     "Uvoľnené teplo [MWh]": bal["q_released"],
                     "Straty obálkou [MWh]": bal["q_envelope"], "Straty infiltráciou [MWh]": bal["q_infiltration"],
                     "Využiteľné pre TČ [MWh]": bal["q_available"]})
    return pd.DataFrame(rows)


def run_project(project, wx, variant_ids=None, progress=None):
    """Vráti dict: summary, series, errors, buildings (súhrn), bseries (hodinové), room."""
    errors = []
    blds = project.by_type("building")
    if progress:
        progress(0, 1, f"budovy ({len(blds)})")
    bseries, bsumm = simulate_buildings(blds, project.library, wx, project.settings["lat"], project.settings["lon"])
    series, rows = {}, []
    vs = [v for v in project.variants.values() if not variant_ids or v["id"] in variant_ids]
    for i, v in enumerate(vs):
        if progress:
            progress(i, len(vs), v["name"])
        try:
            ts, r = run_variant(project, v, wx, bseries)
            series[v["name"]] = ts
            rows.append(r)
        except SimError as e:
            errors.append(str(e))
    summary = pd.DataFrame(rows).set_index("Variant") if rows else pd.DataFrame()
    bdf = pd.DataFrame(list(bsumm.values())).set_index("Budova") if bsumm else pd.DataFrame()
    return {"summary": summary, "series": series, "errors": errors, "buildings": bdf,
            "bseries": {project.objects[k]["name"]: v for k, v in bseries.items()},
            "room": boiler_room_report(project, wx, bseries)}
