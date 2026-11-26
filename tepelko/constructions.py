"""Knižnica materiálov a konštrukcií, výpočet súčiniteľa prechodu tepla U (STN EN ISO 6946)."""
from __future__ import annotations
import copy

# Odpory pri povrchu Rsi, Rse [m²K/W] podľa typu konštrukcie
SURFACE_R = {"wall": (0.13, 0.04), "roof": (0.10, 0.04), "floor": (0.17, 0.17)}
TYPE_LABEL = {"wall": "Stena", "roof": "Strecha", "floor": "Podlaha", "window": "Okno"}

DEFAULT_MATERIALS = {
    # názov: lambda [W/mK], hustota [kg/m3], merná tepelná kapacita [J/kgK]
    "Vápennocementová omietka": (0.88, 1800, 840),
    "Silikátová/tenkovrstvová omietka": (0.70, 1700, 840),
    "Železobetón": (1.58, 2400, 1020),
    "Ľahčený betón (panel T06B)": (0.52, 1300, 840),
    "Plná pálená tehla": (0.80, 1800, 900),
    "Keramická tvárnica (Porotherm 44)": (0.12, 700, 1000),
    "Pórobetón P2-400": (0.11, 400, 1000),
    "EPS 70F (fasádny polystyrén)": (0.039, 15, 1270),
    "Grafitový EPS": (0.031, 15, 1270),
    "Minerálna vlna fasádna": (0.040, 110, 840),
    "Minerálna vlna strešná": (0.038, 150, 840),
    "XPS": (0.035, 30, 2060),
    "Škvarobetón / spádová vrstva": (0.58, 1400, 840),
    "Asfaltová hydroizolácia": (0.21, 1100, 1460),
    "Cementový poter": (1.16, 2000, 840),
    "Keramická dlažba": (1.01, 2000, 840),
    "Drevo (smrek)": (0.18, 500, 2510),
}

DEFAULT_CONSTRUCTIONS = {
    "stena_panel_povodna": {"name": "Stena – panelový dom pôvodný (T06B)", "type": "wall",
                            "layers": [["Vápennocementová omietka", 0.015], ["Ľahčený betón (panel T06B)", 0.27],
                                       ["Vápennocementová omietka", 0.01]]},
    "stena_panel_eps100": {"name": "Stena – panelový dom zateplený EPS 100 mm", "type": "wall",
                           "layers": [["Vápennocementová omietka", 0.015], ["Ľahčený betón (panel T06B)", 0.27],
                                      ["EPS 70F (fasádny polystyrén)", 0.10], ["Silikátová/tenkovrstvová omietka", 0.005]]},
    "stena_panel_eps160": {"name": "Stena – panelový dom zateplený grafitový EPS 160 mm", "type": "wall",
                           "layers": [["Vápennocementová omietka", 0.015], ["Ľahčený betón (panel T06B)", 0.27],
                                      ["Grafitový EPS", 0.16], ["Silikátová/tenkovrstvová omietka", 0.005]]},
    "stena_tehla450": {"name": "Stena – plná tehla 450 mm, nezateplená", "type": "wall",
                       "layers": [["Vápennocementová omietka", 0.015], ["Plná pálená tehla", 0.45],
                                  ["Vápennocementová omietka", 0.02]]},
    "stena_porotherm44": {"name": "Stena – keramická tvárnica 440 mm", "type": "wall",
                          "layers": [["Vápennocementová omietka", 0.015], ["Keramická tvárnica (Porotherm 44)", 0.44],
                                     ["Vápennocementová omietka", 0.02]]},
    "strecha_plocha_povodna": {"name": "Strecha plochá – pôvodná", "type": "roof",
                               "layers": [["Železobetón", 0.15], ["Škvarobetón / spádová vrstva", 0.12],
                                          ["Asfaltová hydroizolácia", 0.01]]},
    "strecha_plocha_mw200": {"name": "Strecha plochá – zateplená MW 200 mm", "type": "roof",
                             "layers": [["Železobetón", 0.15], ["Škvarobetón / spádová vrstva", 0.08],
                                        ["Minerálna vlna strešná", 0.20], ["Asfaltová hydroizolácia", 0.01]]},
    "podlaha_suteren": {"name": "Strop nad suterénom – nezateplený", "type": "floor",
                        "layers": [["Keramická dlažba", 0.01], ["Cementový poter", 0.05], ["Železobetón", 0.15]]},
    "podlaha_suteren_xps80": {"name": "Strop nad suterénom – zateplený 80 mm", "type": "floor",
                              "layers": [["Keramická dlažba", 0.01], ["Cementový poter", 0.05], ["Železobetón", 0.15],
                                         ["XPS", 0.08]]},
    "okno_povodne": {"name": "Okno pôvodné drevené zdvojené", "type": "window", "u": 2.7, "g": 0.75},
    "okno_dvojsklo": {"name": "Okno plastové, izolačné dvojsklo", "type": "window", "u": 1.2, "g": 0.60},
    "okno_trojsklo": {"name": "Okno plastové, izolačné trojsklo", "type": "window", "u": 0.8, "g": 0.50},
}


def default_library():
    return {"materials": {k: list(v) for k, v in DEFAULT_MATERIALS.items()},
            "constructions": copy.deepcopy(DEFAULT_CONSTRUCTIONS)}


def u_value(con: dict, materials: dict) -> float:
    if con.get("type") == "window":
        return float(con.get("u", 1.2))
    rsi, rse = SURFACE_R.get(con.get("type", "wall"), (0.13, 0.04))
    r = rsi + rse
    for name, d in con.get("layers", []):
        m = materials.get(name)
        if m and m[0] > 0:
            r += float(d) / float(m[0])
    return 1.0 / r


def areal_heat_capacity(con: dict, materials: dict) -> float:
    """Plošná tepelná kapacita [kJ/m²K] – informatívne."""
    return sum(materials[n][1] * materials[n][2] * d for n, d in con.get("layers", []) if n in materials) / 1000.0
