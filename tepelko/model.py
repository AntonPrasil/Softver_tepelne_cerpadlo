"""Projektový model: lokalita, objekty v mape (pôdorysy, body, trasy), knižnica konštrukcií, varianty.

Ukladá sa ako JSON (*.tcp). Súradnice sú vo formáte GeoJSON [lon, lat].
"""
from __future__ import annotations
import json, math, uuid, copy
from .schema import OBJECT_TYPES, VARIANT_SCHEMA, PROJECT_SCHEMA, defaults
from .constructions import default_library

FILE_EXT = ".tcp"
FORMAT_VERSION = 2


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def geo_length_m(coords):
    """Dĺžka lomenej čiary [m]; coords = [[lon, lat], ...]."""
    R = 6371e3
    L = 0.0
    for (o1, a1), (o2, a2) in zip(coords, coords[1:]):
        p1, p2 = math.radians(a1), math.radians(a2)
        h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(o2 - o1) / 2) ** 2
        L += 2 * R * math.asin(math.sqrt(min(h, 1.0)))
    return L


def rect_at(lon, lat, length, width, angle_deg=0.0):
    """Obdĺžnik length × width [m] so stredom v bode, otočený o angle_deg (od východu proti smeru hod. ručičiek)."""
    k = 111320 * math.cos(math.radians(lat))
    a = math.radians(angle_deg)
    ux, uy, vx, vy = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x = sx * length / 2 * ux + sy * width / 2 * vx
        y = sx * length / 2 * uy + sy * width / 2 * vy
        pts.append([round(lon + x / k, 7), round(lat + y / 110540, 7)])
    return pts


def centroid(coords):
    n = len(coords)
    return [sum(c[0] for c in coords) / n, sum(c[1] for c in coords) / n]


class Project:
    def __init__(self):
        self.settings = defaults(PROJECT_SCHEMA)
        self.objects: dict[str, dict] = {}
        self.variants: dict[str, dict] = {}
        self.library = default_library()
        self.climate: dict | None = None
        self.path: str | None = None
        self.dirty = False

    # --- objekty -------------------------------------------------------------
    def add_object(self, otype, coords, name=None, params=None):
        t = OBJECT_TYPES[otype]
        if t["geom"] == "polygon" and len(coords) == 1:
            L, W = t.get("size", (20, 12))
            coords = rect_at(coords[0][0], coords[0][1], L, W)
        oid = new_id(otype)
        n = sum(1 for o in self.objects.values() if o["type"] == otype) + 1
        obj = {"id": oid, "type": otype, "name": name or f"{t['short']} {n}",
               "geometry": {"type": t["geom"], "coords": [list(map(float, c)) for c in coords]},
               "params": defaults(t["groups"])}
        if otype == "pipe" and (params or {}).get("kind") == "cold":
            obj["params"].update(u_w_mk=1.5, r_pa_m=150.0, cost_eur_m=420.0)
        if params:
            obj["params"].update(params)
        if otype == "building" and not obj["params"].get("boiler"):
            b = self.by_type("boiler")
            if b:
                obj["params"]["boiler"] = b[0]["id"]
        if otype == "sewer" and not obj["params"].get("wwtp"):
            w = self.by_type("wwtp")
            if w:
                obj["params"]["wwtp"] = w[0]["id"]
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
        for o in self.objects.values():
            for k in ("boiler", "wwtp"):
                if o["params"].get(k) == oid:
                    o["params"][k] = ""
        self.dirty = True

    def by_type(self, *types):
        return [o for o in self.objects.values() if o["type"] in types]

    def pipe_length(self, pipe):
        ov = pipe["params"].get("length_override_m", 0) or 0
        if ov > 0:
            return float(ov)
        return geo_length_m(pipe["geometry"].get("coords", []))

    def anchor(self, obj):
        """Bod objektu (stred pôdorysu / bod)."""
        c = obj["geometry"]["coords"]
        return centroid(c) if obj["geometry"]["type"] == "polygon" else c[0]

    # --- varianty ------------------------------------------------------------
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

    # --- súbor ---------------------------------------------------------------
    def to_dict(self, with_climate=True):
        return {"format": "tepelko-project", "version": FORMAT_VERSION, "settings": self.settings,
                "objects": list(self.objects.values()), "variants": list(self.variants.values()),
                "library": self.library, "climate": self.climate if with_climate else None}

    def snapshot(self):
        return json.dumps(self.to_dict(with_climate=False), ensure_ascii=False)

    def restore(self, snap: str):
        d = json.loads(snap)
        self._from_dict(d, keep_climate=True)

    def save(self, path=None):
        path = path or self.path
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False)
        self.path, self.dirty = path, False

    def _from_dict(self, d, keep_climate=False):
        self.settings = {**defaults(PROJECT_SCHEMA), **d.get("settings", {})}
        self.objects = {}
        v1 = d.get("version", 1) < 2
        for o in d.get("objects", []):
            t = OBJECT_TYPES.get(o["type"])
            if not t:
                continue
            base = defaults(t["groups"])
            base.update(o.get("params", {}))
            o["params"] = base
            g = o.get("geometry", {})
            coords = g.get("coords", [])
            if v1:  # verzia 0.1: [lat, lon] a kotolne/ČOV ako body
                coords = [[c[1], c[0]] for c in coords]
                if t["geom"] == "polygon" and len(coords) == 1:
                    L, W = t.get("size", (20, 12))
                    coords = rect_at(coords[0][0], coords[0][1], L, W)
            o["geometry"] = {"type": t["geom"], "coords": coords}
            self.objects[o["id"]] = o
        self.variants = {}
        for v in d.get("variants", []):
            p = {}
            for g in VARIANT_SCHEMA.values():
                for it in g:
                    p[it[0]] = copy.deepcopy(it[4])
            p.update(v.get("params", {}))
            v["params"] = p
            self.variants[v["id"]] = v
        lib = d.get("library") or default_library()
        base = default_library()
        base["materials"].update(lib.get("materials", {}))
        base["constructions"].update(lib.get("constructions", {}))
        self.library = base
        if not keep_climate:
            self.climate = d.get("climate")

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("format") != "tepelko-project":
            raise ValueError("Súbor nie je projekt Tepelko")
        p = cls()
        p._from_dict(d)
        p.path, p.dirty = path, False
        return p


def example_project():
    """Vzorový projekt: sídlisko so 6 panelovými domami, kotolňa, ČOV, zberač, rieka, varianty TČ."""
    p = Project()
    lon0, lat0 = 21.2575, 48.7215
    p.settings.update(name="Vzorové sídlisko", lat=lat0, lon=lon0, climate_source="synthetic", location_set=True)
    b = p.add_object("boiler", rect_at(lon0, lat0, 24, 16, 10), "Kotolňa K1")
    blocks = [(-120, 60, 0, "povodna"), (-120, 0, 0, "eps100"), (-120, -60, 0, "eps100"),
              (60, 80, 90, "povodna"), (130, 80, 90, "eps100"), (60, -70, 0, "eps160")]
    k = 111320 * math.cos(math.radians(lat0))
    for i, (dx, dy, ang, ins) in enumerate(blocks):
        c = (lon0 + dx / k, lat0 + dy / 110540)
        par = {"boiler": b["id"], "floors": 8, "height_m": 24.0, "con_wall": f"stena_panel_{ins}",
               "con_roof": "strecha_plocha_povodna" if ins == "povodna" else "strecha_plocha_mw200",
               "con_window": "okno_povodne" if ins == "povodna" else "okno_dvojsklo",
               "n50": 6.0 if ins == "povodna" else 3.0}
        p.add_object("building", rect_at(c[0], c[1], 60 if i % 2 == 0 else 45, 12, ang), f"Bytový dom {i + 1}", par)
    w = p.add_object("wwtp", rect_at(21.2720, 48.7085, 90, 55, -20), "ČOV")
    s = p.add_object("sewer", [[21.2590, 48.7205]], "Zberač pri K1", {"wwtp": w["id"]})
    r = p.add_object("river", [[21.2480, 48.7160]], "Rieka – odber")
    route = [[21.2720, 48.7085], [21.2690, 48.7120], [21.2640, 48.7170], [21.2575, 48.7215]]
    hot = p.add_object("pipe", route, "Teplovod ČOV–K1", {"kind": "hot"})
    cold = p.add_object("pipe", route, "Studené potrubie ČOV–K1", {"kind": "cold"})
    rp = p.add_object("pipe", [[21.2480, 48.7160], [21.2530, 48.7190], [21.2575, 48.7215]], "Teplovod rieka–K1",
                      {"kind": "hot"})
    sp = p.add_object("pipe", [[21.2590, 48.7205], [21.2575, 48.7215]], "Prípojka zberač–K1", {"kind": "cold"})
    p.add_variant("A – TČ pri ČOV + teplovod", {"boiler": b["id"], "source": w["id"], "hp_site": w["id"], "pipes": [hot["id"]]})
    p.add_variant("B – TČ v kotolni, studené potrubie", {"boiler": b["id"], "source": w["id"], "hp_site": b["id"],
                                                         "pipes": [cold["id"]]})
    p.add_variant("C – TČ v kotolni, surová OV", {"boiler": b["id"], "source": s["id"], "hp_site": b["id"],
                                                  "pipes": [sp["id"]], "capex_extra_eur": 250000.0})
    p.add_variant("D – TČ v kotolni, vzduch", {"boiler": b["id"], "source": "__air__", "hp_site": b["id"],
                                               "capacity_kw": 400.0, "capex_extra_eur": 50000.0})
    p.add_variant("E – TČ pri rieke + teplovod", {"boiler": b["id"], "source": r["id"], "hp_site": r["id"],
                                                  "pipes": [rp["id"]], "capex_extra_eur": 200000.0})
    p.add_variant("F – odpadové teplo kotolne", {"boiler": b["id"], "source": "__boiler_room__", "hp_site": b["id"],
                                                 "capex_extra_eur": 30000.0})
    p.dirty = False
    return p
