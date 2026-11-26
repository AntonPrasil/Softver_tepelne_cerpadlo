"""Poloha slnka a žiarenie na plochy (Erbs + izotropný model oblohy)."""
from __future__ import annotations
import numpy as np
import pandas as pd

I0 = 1367.0


def sun_position(index: pd.DatetimeIndex, lat: float, lon: float, tz_hours: float = 1.0):
    """Výška a azimut slnka [°] pre stred hodiny (azimut od severu v smere hodinových ručičiek)."""
    doy = index.dayofyear.values
    hour = index.hour.values + 0.5
    B = 2 * np.pi * (doy - 81) / 364
    eot = 9.87 * np.sin(2 * B) - 7.53 * np.cos(B) - 1.5 * np.sin(B)          # min
    solar_time = hour + (eot + 4 * (lon - 15 * tz_hours)) / 60
    ha = np.radians(15 * (solar_time - 12))
    decl = np.radians(23.45) * np.sin(2 * np.pi * (284 + doy) / 365)
    la = np.radians(lat)
    sin_alt = np.sin(la) * np.sin(decl) + np.cos(la) * np.cos(decl) * np.cos(ha)
    alt = np.arcsin(np.clip(sin_alt, -1, 1))
    cos_az = (np.sin(decl) - np.sin(alt) * np.sin(la)) / np.maximum(np.cos(alt) * np.cos(la), 1e-9)
    az = np.degrees(np.arccos(np.clip(cos_az, -1, 1)))
    az = np.where(ha > 0, 360 - az, az)
    return np.degrees(alt), az, doy


def decompose(ghi, alt_deg, doy):
    """Erbs: rozdelenie globálneho žiarenia na priame normálové (DNI) a difúzne (DHI)."""
    sin_alt = np.sin(np.radians(alt_deg))
    e0 = I0 * (1 + 0.033 * np.cos(2 * np.pi * doy / 365))
    up = sin_alt > 0.03
    kt = np.where(up, np.clip(ghi / np.maximum(e0 * sin_alt, 1e-9), 0, 1.2), 0)
    kd = np.where(kt <= 0.22, 1 - 0.09 * kt,
                  np.where(kt <= 0.8, 0.9511 - 0.1604 * kt + 4.388 * kt ** 2 - 16.638 * kt ** 3 + 12.336 * kt ** 4, 0.165))
    dhi = np.where(up, ghi * kd, ghi)
    dni = np.where(up, (ghi - dhi) / np.maximum(sin_alt, 0.03), 0)
    return np.clip(dni, 0, 1100), np.clip(dhi, 0, None)


class Sun:
    """Predpočítané slnečné údaje pre rok – zdieľané všetkými budovami."""

    def __init__(self, index, ghi, lat, lon):
        self.alt, self.az, doy = sun_position(index, lat, lon)
        self.ghi = np.asarray(ghi, float)
        self.dni, self.dhi = decompose(self.ghi, self.alt, doy)

    def vertical(self, azimuth_deg: float, horizon8=None, albedo=0.2):
        """Žiarenie na zvislú plochu s normálou azimuth_deg [W/m²] s tienením horizontom."""
        alt = np.radians(self.alt)
        cos_i = np.cos(alt) * np.cos(np.radians(self.az - azimuth_deg))
        beam = self.dni * np.clip(cos_i, 0, None) * (self.alt > 0)
        sky_view = 1.0
        if horizon8 is not None:
            h = np.asarray(horizon8, float)
            sector = (np.round(self.az / 45).astype(int)) % 8
            beam = beam * (self.alt > h[sector])
            # obloha viditeľná z fasády: priemer horizontu v polrovine pred fasádou
            facing = [(int(round(azimuth_deg / 45)) + k) % 8 for k in (-2, -1, 0, 1, 2)]
            sky_view = 1 - np.mean(np.sin(np.radians(h[facing])))
        return beam + 0.5 * self.dhi * sky_view + 0.5 * albedo * self.ghi

    def horizontal(self):
        return self.ghi
