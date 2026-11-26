"""Potreba tepla sídliska a teploty v sieti CZT (ekvitermická krivka)."""
from __future__ import annotations
import numpy as np
import pandas as pd


def heat_demand(t_air: pd.Series, d: dict) -> pd.DataFrame:
    """Hodinová potreba tepla na päte zdroja [kW].

    d: annual_heat_MWh (teplo dodané do siete za rok vrátane TV),
       dhw_share (podiel prípravy teplej vody), t_indoor, heating_limit_C
       (vykurovanie keď denný priemer < limit), network_loss_share.
    """
    t_day = t_air.resample("D").mean().reindex(t_air.index, method="ffill")
    heating_on = t_day < d.get("heating_limit_C", 13.0)
    dh = np.clip(d.get("t_indoor", 20.0) - t_air, 0, None) * heating_on
    # profil TV: ráno a večer špička
    hour = t_air.index.hour.values
    dhw_prof = 1 + 0.35 * np.cos(2 * np.pi * (hour - 19) / 24) + 0.15 * np.cos(4 * np.pi * (hour - 7) / 24)
    total = d["annual_heat_MWh"] * 1000.0  # kWh
    q_dhw = total * d.get("dhw_share", 0.25) * dhw_prof / dhw_prof.sum()
    q_sh = total * (1 - d.get("dhw_share", 0.25)) * dh / dh.sum()
    q = q_sh + q_dhw
    return pd.DataFrame({"q_space": q_sh, "q_dhw": q_dhw, "q_demand": q}, index=t_air.index)


def network_temps(t_air: pd.Series, n: dict) -> pd.DataFrame:
    """Ekvitermická krivka: lineárne medzi návrhovým bodom a hranicou vykurovania."""
    td, tl = n.get("t_design_C", -13.0), n.get("t_switch_C", 15.0)
    x = np.clip((tl - t_air) / (tl - td), 0, 1)
    t_sup = n["t_supply_min"] + x * (n["t_supply_design"] - n["t_supply_min"])
    t_ret = n["t_return_min"] + x * (n["t_return_design"] - n["t_return_min"])
    return pd.DataFrame({"t_supply": t_sup, "t_return": t_ret}, index=t_air.index)
