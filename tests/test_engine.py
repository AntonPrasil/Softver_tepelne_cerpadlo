import os, sys, math, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tepelko.model import example_project, Project, rect_at
from tepelko.engine.climate import synthetic_full
from tepelko.engine.simulate import run_project
from tepelko.engine.heatpump import cop_lorenz
from tepelko.engine.building import footprint_geometry, simulate_buildings
from tepelko.constructions import default_library, u_value


def test_cop_reasonable():
    c = cop_lorenz(12, 7, 50, 80, {"eta_lorenz": 0.52})
    assert 2.5 < float(c) < 4.5


def test_u_values():
    lib = default_library()
    u = u_value(lib["constructions"]["stena_panel_eps100"], lib["materials"])
    assert 0.25 < u < 0.4


def test_footprint_orientation():
    A, per, fac = footprint_geometry(rect_at(21.0, 48.7, 40, 10, 0))
    assert abs(A - 400) < 2 and abs(per - 100) < 1
    az = sorted(round(f[0]) % 360 for f in fac)
    assert az == [0, 90, 180, 270]


def test_insulation_reduces_demand():
    p = Project()
    wx = synthetic_full(2023)
    a = p.add_object("building", rect_at(21, 48.7, 40, 12), params={"con_wall": "stena_panel_povodna"})
    b = p.add_object("building", rect_at(21.01, 48.7, 40, 12), params={"con_wall": "stena_panel_eps160"})
    _, s = simulate_buildings([a, b], p.library, wx, 48.7, 21)
    assert s[a["id"]]["Merná potreba [kWh/m²·r]"] > 1.3 * s[b["id"]]["Merná potreba [kWh/m²·r]"]


def test_example_runs(tmp_path):
    p = example_project()
    wx = synthetic_full(2023)
    r = run_project(p, wx)
    s = r["summary"]
    assert not r["errors"] and len(s) == len(p.variants)
    assert (s["SCOP TČ [-]"] > 1.5).all() and (s["SCOP TČ [-]"] < 6).all()
    for ts in r["series"].values():
        assert math.isclose(ts.q_hp.sum(), ts.q_source.sum() + ts.w_hp.sum(), rel_tol=1e-6)
    assert len(r["buildings"]) == 6
    assert r["room"]["Napojené budovy"].iloc[0] == 6
    f = tmp_path / "t.tcp"
    p.save(str(f))
    q = Project.load(str(f))
    assert len(q.objects) == len(p.objects) and len(q.variants) == len(p.variants)


def test_v1_migration(tmp_path):
    d = {"format": "tepelko-project", "version": 1, "settings": {"name": "x", "lat": 48.7, "lon": 21.2},
         "objects": [{"id": "boiler_1", "type": "boiler", "name": "K", "geometry": {"type": "point", "coords": [[48.7, 21.2]]},
                      "params": {}}], "variants": []}
    f = tmp_path / "old.tcp"; f.write_text(json.dumps(d))
    p = Project.load(str(f))
    c = p.objects["boiler_1"]["geometry"]["coords"]
    assert len(c) == 4 and abs(c[0][0] - 21.2) < 0.01
