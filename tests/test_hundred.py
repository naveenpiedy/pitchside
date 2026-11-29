"""The Hundred package: built with Pitchside's own loader, kept out of the engine's competitions."""

import pytest

from pitchside import config
from pitchside import engine as core
from pitchside.model import runs_added
from pitchside.stats.filters import FilterError

from hundred import HUNDRED, analysis, build
from hundred.engine import open_hundred


@pytest.fixture
def hundred_match(mini_match):
    # 5-ball sets, a 100-ball chase, and B1 bowling sets 1 and 2 back to back.
    info = mini_match["info"]
    info["balls_per_over"] = 5
    info["event"] = {"name": HUNDRED.event}
    del mini_match["innings"][1]["target"]["overs"]
    for d in mini_match["innings"][0]["overs"][1]["deliveries"]:
        d["bowler"] = "B1"
    return mini_match


@pytest.fixture
def built(tmp_path, monkeypatch, hundred_match):
    monkeypatch.setattr(config, "DB_DIR", tmp_path)
    monkeypatch.setattr(config, "REGISTRY_DB", tmp_path / "registry.duckdb")
    monkeypatch.setattr(core, "REGISTRY_DB", tmp_path / "registry.duckdb")
    build.load(matches=[("1", hundred_match, "1.json")], source="test")
    return HUNDRED


def test_not_a_pitchside_competition():
    assert HUNDRED.key not in config.load_tournaments()


def test_runs_added_uses_100_balls_and_core_is_untouched(built):
    import duckdb
    con = duckdb.connect(str(built.db_path), read_only=True)
    assert con.execute("SELECT max(balls_left) FROM run_production").fetchone()[0] == 100
    assert con.execute("SELECT count(*) FROM expected WHERE wkt_value IS NULL").fetchone()[0] == 0
    assert runs_added.MAX_BALLS == 120


def test_hundred_columns_and_splits(built):
    with open_hundred() as e:
        q = e.con.execute
        assert q("SELECT max(balls_remaining) FROM v_balls WHERE innings_no = 1").fetchone()[0] == 100
        assert q("SELECT DISTINCT spell_set FROM h_bat WHERE innings_no = 1 AND set_no = 2").fetchall() == [(2,)]
        assert q("SELECT DISTINCT entry_set FROM h_bat WHERE player_id = 'a4'").fetchone()[0] == 2

        t = analysis.splits(e, "A3", by=["spell_set"])
        assert {"net_sr", "net_avg", "exp_sr"} <= set(t.columns)
        league = analysis.splits(e, None, filters={"set": "2"})
        assert league.records()[0]["balls"] == 2
        with pytest.raises(FilterError):
            analysis.splits(e, "A3", by=["entry_over"])
        with pytest.raises(FilterError):
            analysis.splits(e, "A3", metrics=["wpa"])
        with pytest.raises(FilterError):
            analysis.splits(e, "A3", filters={"entry_phase": "middle"})
        assert analysis.innings(e, "A1").records()[0]["how"] == "run out"


def test_checks_use_hundred_aliases(built):
    checks = {c.name: c for c in build.check()}
    assert checks["innings_totals"].status == "ok"
