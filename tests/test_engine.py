import os, sys, math
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tepelko.model import example_project, Project
from tepelko.engine.climate import synthetic_full
from tepelko.engine.simulate import run_project, boiler_room_report
from tepelko.engine.heatpump import cop_lorenz


def test_cop_reasonable():
    c = cop_lorenz(12, 7, 50, 80, {"eta_lorenz": 0.52})
    assert 2.5 < float(c) < 4.5


def test_example_runs(tmp_path):
    p = example_project()
    wx = synthetic_full(2023)
    s, series, errs = run_project(p, wx)
    assert not errs and len(s) == len(p.variants)
    assert (s["SCOP TČ [-]"] > 1.5).all() and (s["SCOP TČ [-]"] < 6).all()
    # energetická bilancia TČ: Q_cond = Q_evap + W
    for ts in series.values():
        assert math.isclose(ts.q_hp.sum(), ts.q_source.sum() + ts.w_hp.sum(), rel_tol=1e-6)
    assert len(boiler_room_report(p, wx)) == 1
    f = tmp_path / "t.tcp"
    p.save(str(f))
    q = Project.load(str(f))
    assert len(q.objects) == len(p.objects) and len(q.variants) == len(p.variants)
