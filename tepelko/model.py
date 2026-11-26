"""Projektový model: lokalita, objekty na mape, potrubia, varianty. Ukladá sa ako JSON (*.tcp)."""
from __future__ import annotations
import json, math, uuid, copy
from .schema import OBJECT_TYPES, VARIANT_SCHEMA, PROJECT_SCHEMA, defaults

FILE_EXT = ".tcp"
FORMAT_VERSION = 1


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def geo_length_m(coords):
    """Dĺžka lomenej čiary [m]; coords = [[lat, lon], ...]."""
    R = 6371e3
    L = 0.0
    for (a1, o1), (a2, o2) in zip(coords, coords[1:]):
        p1, p2 = math.radians(a1), math.radians(a2)
        h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(o2 - o1) / 2) ** 2
        L += 2 * R * math.asin(math.sqrt(h))
    return L


class Project:
    def __init__(self):
        self.settings = defaults(PROJECT_SCHEMA)
        self.objects: dict[str, dict] = {}   # id -> {id,type,name,geometry,params}
        self.variants: dict[str, dict] = {}  # id -> {id,name,params}
        self.climate: dict | None = None     # {"time":[...], "t_air":[...], "wind_speed":..., ...}
        self.path: str | None = None
        self.dirty = False

    # --- objekty ---------------------------------------------------------
    def add_object(self, otype, geometry, name=None, params=None):
        oid = new_id(otype)
        n = sum(1 for o in self.objects.values() if o["type"] == otype) + 1
        obj = {"id": oid, "type": otype, "name": name or f"{OBJECT_TYPES[otype]['label'].split(' (')[0]} {n}",
               "geometry": geometry, "params": defaults(OBJECT_TYPES[otype]["groups"])}
        if params:
            obj["params"].update(params)
        if otype == "pipe" and obj["params"].get("kind") == "cold":
            obj["params"].update(u_w_mk=1.5, r_pa_m=150.0, cost_eur_m=420.0)
        self.objects[oid] = obj
        self.dirty = True
        return obj

    def remove_object(self, oid):
        self.objects.pop(oid, None)
        for v in self.variants.values():
            p = v["params"]
            for k in ("boiler", "source", "hp_site"):
                if p.get(k) == oid:
                    p[k] = ""
            p["pipes"] = [x for x in p.get("pipes", []) if x != oid]
        self.dirty = True

    def by_type(self, *types):
        return [o for o in self.objects.values() if o["type"] in types]

    def pipe_length(self, pipe):
        ov = pipe["params"].get("length_override_m", 0) or 0
        if ov > 0:
            return float(ov)
        return geo_length_m(pipe["geometry"].get("coords", []))

    # --- varianty --------------------------------------------------------
    def add_variant(self, name=None, params=None):
        vid = new_id("var")
        p = {}
        for g in VARIANT_SCHEMA.values():
            for it in g:
                p[it[0]] = copy.deepcopy(it[4])
        if params:
            p.update(params)
        v = {"id": vid, "name": name or f"Variant {len(self.variants) + 1}", "params": p}
        self.variants[vid] = v
        self.dirty = True
        return v

    # --- súbor -----------------------------------------------------------
    def to_dict(self):
        return {"format": "tepelko-project", "version": FORMAT_VERSION, "settings": self.settings,
                "objects": list(self.objects.values()), "variants": list(self.variants.values()),
                "climate": self.climate}

    def save(self, path=None):
        path = path or self.path
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=1)
        self.path, self.dirty = path, False

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("format") != "tepelko-project":
            raise ValueError("Súbor nie je projekt Tepelko")
        p = cls()
        p.settings.update(d.get("settings", {}))
        for o in d.get("objects", []):
            base = defaults(OBJECT_TYPES[o["type"]]["groups"])
            base.update(o.get("params", {}))
            o["params"] = base
            p.objects[o["id"]] = o
        for v in d.get("variants", []):
            p.variants[v["id"]] = v
        p.climate = d.get("climate")
        p.path, p.dirty = path, False
        return p


def example_project():
    """Vzorový projekt – rovnaký ako prototyp (fiktívne mestečko)."""
    p = Project()
    p.settings.update(name="Vzorové mestečko", lat=48.720, lon=21.258, climate_source="synthetic")
    b = p.add_object("boiler", {"type": "point", "coords": [[48.7215, 21.2575]]}, "Kotolňa K1")
    w = p.add_object("wwtp", {"type": "point", "coords": [[48.7085, 21.2720]]}, "ČOV")
    s = p.add_object("sewer", {"type": "point", "coords": [[48.7205, 21.2590]]}, "Zberač pri K1", {"wwtp": w["id"]})
    r = p.add_object("river", {"type": "point", "coords": [[48.7160, 21.2480]]}, "Rieka")
    route = [[48.7085, 21.2720], [48.7120, 21.2690], [48.7170, 21.2640], [48.7215, 21.2575]]
    hot = p.add_object("pipe", {"type": "line", "coords": route}, "Teplovod ČOV–K1", {"kind": "hot"})
    cold = p.add_object("pipe", {"type": "line", "coords": route}, "Studené potrubie ČOV–K1", {"kind": "cold"})
    rp = p.add_object("pipe", {"type": "line", "coords": [[48.7160, 21.2480], [48.7190, 21.2530], [48.7215, 21.2575]]},
                      "Teplovod rieka–K1", {"kind": "hot"})
    sp = p.add_object("pipe", {"type": "line", "coords": [[48.7205, 21.2590], [48.7215, 21.2575]]},
                      "Prípojka zberač–K1", {"kind": "cold"})
    p.add_variant("A – TČ pri ČOV + teplovod", {"boiler": b["id"], "source": w["id"], "hp_site": w["id"], "pipes": [hot["id"]]})
    p.add_variant("B – TČ v kotolni, studené potrubie", {"boiler": b["id"], "source": w["id"], "hp_site": b["id"], "pipes": [cold["id"]]})
    p.add_variant("C – TČ v kotolni, surová OV", {"boiler": b["id"], "source": s["id"], "hp_site": b["id"], "pipes": [sp["id"]],
                                                    "capex_extra_eur": 250000.0})
    p.add_variant("D – TČ v kotolni, vzduch", {"boiler": b["id"], "source": "__air__", "hp_site": b["id"], "capacity_kw": 1000.0,
                                                 "capex_extra_eur": 50000.0})
    p.add_variant("E – TČ pri rieke + teplovod", {"boiler": b["id"], "source": r["id"], "hp_site": r["id"], "pipes": [rp["id"]],
                                                   "capex_extra_eur": 200000.0})
    p.add_variant("F – odpadové teplo kotolne", {"boiler": b["id"], "source": "__boiler_room__", "hp_site": b["id"],
                                                  "capex_extra_eur": 30000.0})
    p.dirty = False
    return p
