"""Klimatické dáta: hodinová teplota vzduchu, vietor a slnečné žiarenie pre rok simulácie.

Zdroje (podľa poradia v configu `climate.source`):
  open-meteo  – historický rok z ERA5 (archive-api.open-meteo.com), zadarmo, bez kľúča
  pvgis       – typický meteorologický rok (TMY) z PVGIS (EU JRC)
  csv         – vlastný súbor so stĺpcami time, t_air (napr. z SHMÚ)
  synthetic   – syntetický rok zo sínusovky (offline, na rýchle testy)
Stiahnuté dáta sa ukladajú do cache, aby sa nemuseli sťahovať znova.
"""
from __future__ import annotations
import os, json
import numpy as np
import pandas as pd

UA = {"User-Agent": "TepelkoSim/0.2 (desktop heat pump planning tool)"}


def _index(year: int) -> pd.DatetimeIndex:
    idx = pd.date_range(f"{year}-01-01 00:00", f"{year}-12-31 23:00", freq="h")
    return idx[~((idx.month == 2) & (idx.day == 29))]  # 8760 h


def synthetic(year: int, t_mean=9.5, t_amp=11.0, t_daily_amp=4.0, noise=2.5, seed=1) -> pd.Series:
    idx = _index(year)
    doy = np.arange(len(idx)) / 24.0
    rng = np.random.default_rng(seed)
    # pomaly sa meniace počasie (AR(1) na dennej báze) + denný chod
    days = len(idx) // 24
    w = np.zeros(days)
    for i in range(1, days):
        w[i] = 0.8 * w[i - 1] + rng.normal(0, noise)
    weather = np.repeat(w, 24)
    t = (t_mean - t_amp * np.cos(2 * np.pi * (doy - 15) / 365)
         - t_daily_amp * np.cos(2 * np.pi * (idx.hour.values - 3) / 24) + weather)
    return pd.Series(t, index=idx, name="t_air")


def fetch_open_meteo(lat, lon, year) -> pd.Series:
    import requests
    r = requests.get("https://archive-api.open-meteo.com/v1/archive", params=dict(
        latitude=lat, longitude=lon, start_date=f"{year}-01-01", end_date=f"{year}-12-31",
        hourly="temperature_2m", timezone="Europe/Bratislava"), headers=UA, timeout=60)
    r.raise_for_status()
    h = r.json()["hourly"]
    s = pd.Series(h["temperature_2m"], index=pd.to_datetime(h["time"]), name="t_air")
    return s.reindex(_index(year)).interpolate().bfill().ffill()


def fetch_pvgis_tmy(lat, lon, year) -> pd.Series:
    import requests
    r = requests.get("https://re.jrc.ec.europa.eu/api/v5_2/tmy", params=dict(
        lat=lat, lon=lon, outputformat="json"), headers=UA, timeout=60)
    r.raise_for_status()
    rows = r.json()["outputs"]["tmy_hourly"]
    t = np.array([row["T2m"] for row in rows])[:8760]
    return pd.Series(t, index=_index(year), name="t_air")


def load_csv(path, year) -> pd.Series:
    df = pd.read_csv(path)
    s = pd.Series(df["t_air"].values[:8760], index=_index(year), name="t_air")
    return s


def load_climate(cfg: dict, cache_dir: str = "cache") -> pd.Series:
    loc, c = cfg["location"], cfg.get("climate", {})
    year = int(loc.get("year", 2023))
    src = c.get("source", "open-meteo")
    if src == "synthetic":
        return synthetic(year, **c.get("synthetic", {}))
    if src == "csv":
        return load_csv(c["path"], year)
    os.makedirs(cache_dir, exist_ok=True)
    key = f"{src}_{loc['lat']:.3f}_{loc['lon']:.3f}_{year}.csv"
    path = os.path.join(cache_dir, key)
    if os.path.exists(path):
        return pd.read_csv(path, index_col=0, parse_dates=True)["t_air"]
    try:
        fn = fetch_open_meteo if src == "open-meteo" else fetch_pvgis_tmy
        s = fn(loc["lat"], loc["lon"], year)
        s.to_frame().to_csv(path)
        return s
    except Exception as e:  # offline → syntetický rok, ale jasne to povedz
        print(f"[klíma] Nepodarilo sa stiahnuť dáta ({src}): {e}\n"
              f"[klíma] Používam syntetický rok (parametre climate.synthetic).")
        return synthetic(year, **c.get("synthetic", {}))


# ---------------------------------------------------------------------------
#  Úplné počasie (teplota, vietor, smer vetra, globálne žiarenie) pre GUI
# ---------------------------------------------------------------------------
COLS = ["t_air", "wind_speed", "wind_dir", "ghi"]


def synthetic_full(year: int, lat: float = 48.7, seed=1) -> pd.DataFrame:
    t = synthetic(year, seed=seed)
    idx = t.index
    rng = np.random.default_rng(seed + 1)
    doy = idx.dayofyear.values
    hour = idx.hour.values + 0.5
    decl = np.radians(23.45) * np.sin(2 * np.pi * (284 + doy) / 365)
    ha = np.radians(15 * (hour - 12))
    la = np.radians(lat)
    sin_alt = np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(ha)
    clear = 1000 * np.clip(sin_alt, 0, None) ** 1.15
    cloud = np.repeat(np.clip(rng.beta(2, 2, len(idx) // 24) + 0.15, 0.1, 1), 24)
    ghi = clear * cloud
    ws = np.clip(rng.weibull(2.0, len(idx)) * 3.5, 0, None)
    wd = (rng.normal(290, 60, len(idx))) % 360  # prevládajúci SZ
    return pd.DataFrame({"t_air": t.values, "wind_speed": ws, "wind_dir": wd, "ghi": ghi}, index=idx)


def fetch_open_meteo_full(lat, lon, year) -> pd.DataFrame:
    import requests
    r = requests.get("https://archive-api.open-meteo.com/v1/archive", params=dict(
        latitude=lat, longitude=lon, start_date=f"{year}-01-01", end_date=f"{year}-12-31",
        hourly="temperature_2m,wind_speed_10m,wind_direction_10m,shortwave_radiation",
        wind_speed_unit="ms", timezone="Europe/Bratislava"), headers=UA, timeout=90)
    r.raise_for_status()
    h = r.json()["hourly"]
    df = pd.DataFrame({"t_air": h["temperature_2m"], "wind_speed": h["wind_speed_10m"],
                       "wind_dir": h["wind_direction_10m"], "ghi": h["shortwave_radiation"]},
                      index=pd.to_datetime(h["time"]))
    return df.reindex(_index(year)).interpolate().bfill().ffill()


def fetch_pvgis_full(lat, lon, year) -> pd.DataFrame:
    import requests
    r = requests.get("https://re.jrc.ec.europa.eu/api/v5_2/tmy", params=dict(
        lat=lat, lon=lon, outputformat="json"), headers=UA, timeout=90)
    r.raise_for_status()
    rows = r.json()["outputs"]["tmy_hourly"][:8760]
    return pd.DataFrame({"t_air": [x["T2m"] for x in rows], "wind_speed": [x["WS10m"] for x in rows],
                         "wind_dir": [x["WD10m"] for x in rows], "ghi": [x["G(h)"] for x in rows]},
                        index=_index(year))


def read_epw(path, year) -> pd.DataFrame:
    """EnergyPlus weather (EPW) – napr. z climate.onebuilding.org."""
    rows = []
    with open(path, encoding="latin-1") as f:
        for i, line in enumerate(f):
            if i < 8:
                continue
            c = line.split(",")
            rows.append((float(c[6]), float(c[21]), float(c[20]), float(c[13])))
    a = np.array(rows[:8760])
    return pd.DataFrame(a, columns=["t_air", "wind_speed", "wind_dir", "ghi"], index=_index(year))


def weather_from_settings(s: dict) -> pd.DataFrame:
    src, year = s.get("climate_source", "open-meteo"), int(s.get("climate_year", 2023))
    if src == "open-meteo":
        return fetch_open_meteo_full(s["lat"], s["lon"], year)
    if src == "pvgis":
        return fetch_pvgis_full(s["lat"], s["lon"], year)
    if src == "epw":
        return read_epw(s["epw_path"], year)
    return synthetic_full(year, s.get("lat", 48.7))


def weather_to_dict(df: pd.DataFrame) -> dict:
    d = {c: [round(float(x), 2) for x in df[c].values] for c in COLS}
    d["start"] = str(df.index[0])
    return d


def weather_from_dict(d: dict) -> pd.DataFrame:
    year = pd.Timestamp(d["start"]).year
    return pd.DataFrame({c: d[c] for c in COLS}, index=_index(year))
