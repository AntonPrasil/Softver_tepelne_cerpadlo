"""Získanie vstupov o lokalite z otvorených dát.

- Geokódovanie obce: Nominatim (OpenStreetMap)
- Objekty v okolí: Overpass API (OSM) – ČOV (man_made=wastewater_plant),
  výhrevne/kotolne (rôzne tagy, OSM tu býva neúplné → treba overiť!), rieky
- Klíma: Open-Meteo / PVGIS (cez climate.py)
Výsledok: návrh konfigurácie YAML s doplnenými súradnicami a vzdialenosťami.
"""
from __future__ import annotations
import math
import requests

UA = {"User-Agent": "TepelkoSim/0.2 (desktop heat pump planning tool)"}


def geocode(name: str, country="sk"):
    r = requests.get("https://nominatim.openstreetmap.org/search", params=dict(
        q=name, countrycodes=country, format="json", limit=1), headers=UA, timeout=30)
    r.raise_for_status()
    j = r.json()
    if not j:
        raise ValueError(f"Obec '{name}' sa nenašla")
    return float(j[0]["lat"]), float(j[0]["lon"]), j[0]["display_name"]


def overpass_objects(lat, lon, radius_m=5000):
    q = f"""
    [out:json][timeout:60];
    (
      nwr(around:{radius_m},{lat},{lon})["man_made"="wastewater_plant"];
      nwr(around:{radius_m},{lat},{lon})["building"="boiler_house"];
      nwr(around:{radius_m},{lat},{lon})["power"="plant"]["plant:output:heat"];
      nwr(around:{radius_m},{lat},{lon})["power"="plant"]["plant:source"="gas"];
      nwr(around:{radius_m},{lat},{lon})["name"~"kotol|výhrev|tepl[áa]r|heating",i];
      way(around:{radius_m},{lat},{lon})["waterway"="river"];
    );
    out center tags;
    """
    r = requests.post("https://overpass-api.de/api/interpreter", data={"data": q}, headers=UA, timeout=90)
    r.raise_for_status()
    out = {"wwtp": [], "boiler": [], "river": []}
    for el in r.json()["elements"]:
        t = el.get("tags", {})
        c = el.get("center", el)
        item = {"name": t.get("name", "(bez názvu)"), "lat": c.get("lat"), "lon": c.get("lon"),
                "osm": f"{el['type']}/{el['id']}"}
        if t.get("man_made") == "wastewater_plant":
            out["wwtp"].append(item)
        elif t.get("waterway") == "river":
            out["river"].append(item)
        else:
            out["boiler"].append(item)
    return out


def haversine_m(a, b):
    R = 6371e3
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def survey(name: str, radius_m=5000, route_factor=1.3):
    lat, lon, full = geocode(name)
    objs = overpass_objects(lat, lon, radius_m)
    info = {"name": name, "full_name": full, "lat": lat, "lon": lon, **objs}
    if objs["wwtp"] and objs["boiler"]:
        w, b = objs["wwtp"][0], objs["boiler"][0]
        info["distance_wwtp_boiler_m"] = round(haversine_m((w["lat"], w["lon"]), (b["lat"], b["lon"])) * route_factor)
    return info


def search_places(q: str, only_sk=False, limit=10):
    """Vyhľadanie miest (Nominatim) – zoznam na výber používateľom."""
    params = dict(q=q, format="json", limit=limit, addressdetails=0, **{"accept-language": "sk"})
    if only_sk:
        params["countrycodes"] = "sk"
    r = requests.get("https://nominatim.openstreetmap.org/search", params=params, headers=UA, timeout=30)
    r.raise_for_status()
    out = []
    for j in r.json():
        out.append({"name": j.get("name") or j["display_name"].split(",")[0], "display": j["display_name"],
                    "lat": float(j["lat"]), "lon": float(j["lon"]), "type": j.get("type", ""),
                    "cls": j.get("class", ""), "bbox": [float(x) for x in j.get("boundingbox", [])]})
    return out
