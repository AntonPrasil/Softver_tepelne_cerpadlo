"""Výpočet COP tepelného čerpadla.

method: lorenz   – COP = η_L · T_h,lm / (T_h,lm − T_c,lm), kde T_lm sú logaritmické
                   stredné teploty na strane zdroja a spotrebiča (+/- teplotný rozdiel
                   výmenníka). η_L ≈ 0.45–0.6 pre veľké priemyselné TČ.
        coolprop – jednostupňový parný obeh so skutočným chladivom (CoolProp),
                   izoentropická účinnosť kompresora, prehriatie, podchladenie.
"""
from __future__ import annotations
import numpy as np

K = 273.15


def _lm(a, b):
    a, b = np.asarray(a, float) + K, np.asarray(b, float) + K
    d = a - b
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(np.abs(d) < 1e-6, a, d / np.log(a / b))
    return r


def cop_lorenz(t_src_in, t_src_out, t_sink_in, t_sink_out, hp: dict):
    ap_e, ap_c = hp.get("approach_evap_K", 3.0), hp.get("approach_cond_K", 3.0)
    tc = _lm(np.asarray(t_src_in) - ap_e, np.asarray(t_src_out) - ap_e)
    th = _lm(np.asarray(t_sink_in) + ap_c, np.asarray(t_sink_out) + ap_c)
    cop = hp.get("eta_lorenz", 0.50) * th / np.maximum(th - tc, 5.0)
    return np.clip(cop, 1.0, hp.get("cop_max", 9.0))


_cache: dict = {}


def cop_coolprop(t_src_in, t_src_out, t_sink_in, t_sink_out, hp: dict):
    from CoolProp.CoolProp import PropsSI
    fl = hp.get("refrigerant", "R717")
    eta = hp.get("eta_isentropic", 0.72)
    sh, sc = hp.get("superheat_K", 5.0), hp.get("subcool_K", 5.0)
    ap_e, ap_c = hp.get("approach_evap_K", 3.0), hp.get("approach_cond_K", 3.0)
    te = np.round((np.asarray(t_src_out) - ap_e - sh * 0) * 2) / 2   # vyparovanie pod výstupom zdroja
    # kondenzácia: nad strednou teplotou ohrevu (zjednodušene – kondenzátor + podchladzovač)
    tcd = np.round((0.5 * (np.asarray(t_sink_in) + np.asarray(t_sink_out)) + ap_c + 2) * 2) / 2
    tcd = np.maximum(tcd, np.asarray(t_sink_out) + ap_c - sc)
    out = np.empty_like(te, dtype=float)
    for i, (a, b) in enumerate(zip(te.ravel(), tcd.ravel())):
        key = (fl, a, b, eta, sh, sc)
        if key not in _cache:
            pe = PropsSI("P", "T", a + K, "Q", 1, fl)
            pc = PropsSI("P", "T", b + K, "Q", 0, fl)
            h1 = PropsSI("H", "T", a + K + sh, "P", pe, fl)
            s1 = PropsSI("S", "T", a + K + sh, "P", pe, fl)
            h2s = PropsSI("H", "S", s1, "P", pc, fl)
            h2 = h1 + (h2s - h1) / eta
            h3 = PropsSI("H", "T", b + K - sc, "P", pc, fl)
            _cache[key] = (h2 - h3) / (h2 - h1) * hp.get("eta_mech_el", 0.93)
        out.ravel()[i] = _cache[key]
    return np.clip(out, 1.0, hp.get("cop_max", 9.0))


def cop(t_src_in, t_src_out, t_sink_in, t_sink_out, hp: dict):
    if hp.get("method", "lorenz") == "coolprop":
        return cop_coolprop(t_src_in, t_src_out, t_sink_in, t_sink_out, hp)
    return cop_lorenz(t_src_in, t_src_out, t_sink_in, t_sink_out, hp)
