import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gateway_watchdog as gw  # noqa: E402


def test_healthy_resets_failures():
    s = {"fails": 1, "restarts": []}
    assert gw.decide(s, True, 1000.0) == "ok"
    assert s["fails"] == 0


def test_single_failure_waits():
    s = {"fails": 0, "restarts": []}
    assert gw.decide(s, False, 1000.0) == "wait"
    assert s["fails"] == 1


def test_second_failure_restarts():
    s = {"fails": 1, "restarts": []}
    assert gw.decide(s, False, 1000.0) == "restart"
    assert s["fails"] == 0 and s["restarts"] == [1000.0]


def test_restart_cap_per_hour():
    now = 10_000.0
    s = {"fails": 1, "restarts": [now - 100, now - 200, now - 300]}
    assert gw.decide(s, False, now) == "capped"


def test_old_restarts_expire():
    now = 10_000.0
    s = {"fails": 1, "restarts": [now - 4000, now - 5000, now - 6000]}
    assert gw.decide(s, False, now) == "restart"
    assert s["restarts"] == [now]


def test_missing_state_file(tmp_path, monkeypatch):
    monkeypatch.setattr(gw, "STATE", tmp_path / "nope.json")
    assert gw.load_state() == {"fails": 0, "restarts": []}
