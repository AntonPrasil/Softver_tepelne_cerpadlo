"""Prepojovacie potrubie medzi miestom TČ a sieťou CZT / zdrojom.

hot  – teplovod (predizolované potrubie, prívod + spiatočka) z TČ do kotolne/siete:
       tepelné straty do zeme + čerpacia práca.
cold – „studené" potrubie, ktoré privádza nízkopotenciálne médium (vyčistenú vodu
       alebo medziokruh voda/glykol) k TČ: bez izolácie, malé zisky/straty zo zeme,
       čerpacia práca pre veľký prietok.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

CP = 4.19


def soil_temperature(index: pd.DatetimeIndex, t_mean=9.5, amp=6.0, phase_day=35):
    doy = index.dayofyear.values
    return pd.Series(t_mean - amp * np.cos(2 * np.pi * (doy - 15 - phase_day) / 365), index=index)


def hot_pipe(length_m, t_sup, t_ret, q_kw, t_soil, p: dict):
    """Vracia (strata kW, elektrina čerpadiel kW, pokles teploty prívodu K)."""
    if length_m <= 0:
        z = q_kw * 0
        return z, z, z
    u = p.get("u_w_mk", 0.30)  # W/mK na jedno potrubie (DN150–200, izolačná rada 2)
    loss = u * length_m * ((t_sup - t_soil) + (t_ret - t_soil)) / 1000.0  # kW
    loss = loss * (q_kw > 0)  # potrubie počítame teplé len keď TČ beží
    m = q_kw / (CP * np.maximum(t_sup - t_ret, 5.0))  # kg/s
    dp = p.get("r_pa_m", 120.0) * 2 * length_m + p.get("dp_local_pa", 50e3)
    pump = m / 1000.0 * dp / p.get("eta_pump", 0.65) / 1000.0  # kW
    dT = loss / 2 / np.maximum(m * CP, 1e-9)
    return loss, pump, dT


def cold_pipe(length_m, t_fluid, m_kg_s, t_soil, p: dict):
    """Vracia (zmena teploty média na konci K, elektrina čerpadiel kW)."""
    if length_m <= 0:
        z = m_kg_s * 0
        return z, z
    u = p.get("u_w_mk", 1.5)
    m = np.maximum(m_kg_s, 1e-6)
    # exponenciálne priblíženie teplote zeminy
    k = u * length_m / (m * CP * 1000.0)
    t_end = t_soil + (t_fluid - t_soil) * np.exp(-k)
    dp = p.get("r_pa_m", 150.0) * 2 * length_m + p.get("dp_local_pa", 80e3)  # tam aj späť
    pump = m_kg_s / 1000.0 * dp / p.get("eta_pump", 0.65) / 1000.0
    return t_end - t_fluid, pump
