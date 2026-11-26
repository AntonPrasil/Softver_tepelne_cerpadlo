"""Nízkopotenciálne zdroje tepla.

Každý zdroj vracia hodinový DataFrame:
  t_in     – teplota média na vstupe do výparníka [°C]
  m_dot    – hmotnostný prietok média [kg/s] (np.inf pre vzduch)
  dt_max   – max. dovolené ochladenie média [K]
  defrost  – korekčný faktor COP (odmrazovanie pri vzduchu), inak 1
"""
from __future__ import annotations
import numpy as np
import pandas as pd

CP_W = 4.19  # kJ/kgK


def wastewater_temperature(t_air: pd.Series, p: dict) -> pd.Series:
    """Teplota odpadovej vody z kĺzavého priemeru teploty vzduchu.

    T_ww = a + b * T_air(kĺzavý priemer N dní), orezané na [t_min, t_max].
    Typicky SR: zima 9–12 °C, leto 18–21 °C. Ak máš merania z ČOV, zadaj
    `temperature_csv` alebo nakalibruj a, b.
    """
    if p.get("temperature_csv"):
        df = pd.read_csv(p["temperature_csv"], index_col=0, parse_dates=True)
        return df.iloc[:, 0].reindex(t_air.index, method="nearest")
    n = 24 * p.get("lag_days", 21)
    # kĺzavý priemer cyklicky cez koniec roka (aby január mal históriu)
    ext = pd.concat([t_air.iloc[-n:], t_air])
    roll = pd.Series(ext.rolling(n, min_periods=1).mean().values[n:], index=t_air.index)
    t = p.get("a", 11.0) + p.get("b", 0.42) * roll
    return t.clip(p.get("t_min", 8.0), p.get("t_max", 22.0)) + p.get("offset_K", 0.0)


def wastewater_flow(index: pd.DatetimeIndex, p: dict) -> pd.Series:
    """Prietok [m3/h]: denný priemer × mesačný koeficient × denný profil,
    alebo namerané hodnoty z CSV (stĺpce time, m3h)."""
    if p.get("flow_csv"):
        df = pd.read_csv(p["flow_csv"], index_col=0, parse_dates=True)
        s = df.iloc[:, 0]
        s.index = s.index.map(lambda t: t.replace(year=index[0].year))
        return s.reindex(index, method="nearest").astype(float)
    q_d = p["flow_m3_day"]
    h = index.hour.values
    if p.get("diurnal_profile"):
        prof = np.asarray(p["diurnal_profile"], float)
        prof = prof[h] / prof.mean()
    else:
        prof = 1 + p.get("diurnal_amp", 0.45) * np.sin(2 * np.pi * (h - 6) / 24) \
            + 0.1 * np.sin(4 * np.pi * (h - 4) / 24)
        prof = prof / prof.mean()
    mf = np.asarray(p.get("monthly_factors") or [1.0] * 12, float)
    return pd.Series(q_d / 24 * prof * mf[index.month.values - 1], index=index)


def boiler_room_balance(t_air: pd.Series, q_demand: pd.Series, p: dict) -> pd.DataFrame:
    """Tepelná bilancia kotolne: uvoľnené teplo vs. straty von (obálka, infiltrácia).
    Využiteľné teplo pre TČ = uvoľnené − straty pri udržaní nastavenej teploty v kotolni."""
    q_rel = p["room_heat_kw"] * q_demand / max(q_demand.max(), 1e-9)
    dT = (p["room_temp_C"] - t_air).clip(lower=0)
    q_env = p["room_envelope_UA"] * dT / 1000
    q_inf = 1.2 * 1.005 * p["room_infiltration_m3h"] / 3600 * dT
    q_av = (q_rel - q_env - q_inf).clip(lower=0)
    return pd.DataFrame({"q_released": q_rel, "q_envelope": q_env, "q_infiltration": q_inf,
                         "q_available": q_av})


def build_source(kind: str, p: dict, t_air: pd.Series, base_ww: dict, demand=None) -> pd.DataFrame:
    idx = t_air.index
    one = pd.Series(1.0, index=idx)
    if kind == "boiler_room":
        bal = boiler_room_balance(t_air, demand, p)
        # odvod vzduchu z kotolne cez výparník: ochladenie vzduchu ~10 K
        m = bal["q_available"] / (1.005 * 10.0)
        return pd.DataFrame({"t_in": p["room_temp_C"], "m_dot": m, "dt_max": 10.0, "defrost": one,
                             "cp": 1.005}, index=idx)
    if kind == "wastewater_effluent":
        # vyčistená voda na odtoku z ČOV: obmedzenie je len min. teplota vypúšťanej vody
        ww = {**base_ww, **p}
        t = wastewater_temperature(t_air, ww) + p.get("effluent_offset_K", -0.3)
        m = wastewater_flow(idx, ww) * p.get("usable_share", 1.0) * 1000 / 3600
        dt = np.minimum(p.get("dt_max", 5.0), (t - p.get("t_out_min", 4.0)).clip(lower=0))
        return pd.DataFrame({"t_in": t, "m_dot": m, "dt_max": dt, "defrost": one})
    if kind == "sewer_raw":
        # surová odpadová voda v stoke (napr. zberač pri kotolni): ochladenie obmedzuje
        # biologické čistenie na ČOV (nitrifikácia) → min. teplota na prítoku do ČOV
        ww = {**base_ww, **p}
        t = wastewater_temperature(t_air, ww) + p.get("sewer_offset_K", 0.5)
        share = p.get("flow_share", 0.6)  # aký podiel celkového prietoku tečie týmto zberačom
        m = wastewater_flow(idx, ww) * share * 1000 / 3600
        plant_in = wastewater_temperature(t_air, ww)
        # zmiešanie na ČOV: pokles = share * dT ≤ min(max_drop, plant_in - t_min_wwtp)
        allowed_drop = np.minimum(p.get("max_wwtp_drop_K", 1.0),
                                  (plant_in - p.get("t_wwtp_inflow_min", 10.0)).clip(lower=0))
        dt = np.minimum(p.get("dt_max", 4.0), allowed_drop / share)
        return pd.DataFrame({"t_in": t, "m_dot": m, "dt_max": dt, "defrost": one})
    if kind == "air":
        t = t_air.copy()
        # odmrazovanie: najhoršie okolo 0 °C pri vysokej vlhkosti
        defrost = 1 - p.get("defrost_penalty", 0.10) * np.exp(-((t - 1.0) / 4.0) ** 2)
        return pd.DataFrame({"t_in": t, "m_dot": np.inf, "dt_max": p.get("dt_air", 6.0),
                             "defrost": defrost})
    if kind == "river":
        roll = t_air.rolling(24 * p.get("lag_days", 10), min_periods=1).mean()
        t = (p.get("a", 4.0) + p.get("b", 0.75) * roll).clip(p.get("t_min", 0.5), p.get("t_max", 24))
        m = pd.Series(p["usable_flow_m3_s"] * 1000, index=idx)
        dt = np.minimum(p.get("dt_max", 3.0), (t - p.get("t_out_min", 0.5)).clip(lower=0))
        return pd.DataFrame({"t_in": t, "m_dot": m, "dt_max": dt, "defrost": one})
    if kind == "constant":  # napr. priemyselné odpadové teplo, geotermálny vrt
        return pd.DataFrame({"t_in": p["t_in"], "m_dot": p["flow_kg_s"], "dt_max": p["dt_max"],
                             "defrost": 1.0}, index=idx)
    raise ValueError(f"Neznámy typ zdroja: {kind}")
