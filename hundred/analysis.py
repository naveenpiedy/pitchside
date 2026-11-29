"""Hundred analyses over h_bat / h_bowl, with Pitchside's metric definitions and filter grammar.

Pitchside's dimensions are reused except the ones built on 6-ball overs (entry_phase, entry_bucket,
entry_over) and on win probability (leverage); the Hundred adds set, entry_set, entry and spell_set.
"""

from __future__ import annotations

from pitchside.engine import Engine, open_engine
from pitchside.stats.filters import FilterError, _int_condition, compile_filters
from pitchside.stats.splits import DIMENSIONS, LOW_SAMPLE, SMALL_SAMPLE, role_metrics
from pitchside.stats.table import Table

from hundred.engine import open_hundred

CORE_ONLY = {"entry_phase", "entry_bucket", "entry_over", "leverage"}
DIMS = {k: v for k, v in DIMENSIONS.items() if k not in CORE_ONLY} | {
    "set": "set_no",
    "entry_set": "entry_set",
    "entry": ("CASE WHEN entry_balls = 0 THEN '0 opener' WHEN entry_set <= 5 THEN '1 powerplay (sets 1-5)' "
              "WHEN entry_set <= 10 THEN '2 sets 6-10' WHEN entry_set <= 15 THEN '3 sets 11-15' "
              "ELSE '4 sets 16-20' END"),
    "spell_set": "CASE spell_set WHEN 1 THEN '1st set' ELSE '2nd set in a row' END",
}
# Filters on the Hundred's own columns; everything else goes through Pitchside's grammar.
HUNDRED_FILTERS = {"set": "set_no", "entry_set": "entry_set", "spell_set": "spell_set"}
CORE_ONLY_FILTERS = {"entry_phase", "entry_over"}
NOT_VALIDATED = {"wpa", "wpa_per_match", "avg_leverage", "lev_runs_added"}

METRICS = {
    "batting": ["innings", "runs", "balls", "outs", "average", "exp_avg", "net_avg",
                "strike_rate", "exp_sr", "net_sr", "dot_pct", "boundary_pct", "sixes", "runs_added_per_100"],
    "bowling": ["innings", "balls", "runs", "wickets", "economy", "exp_economy", "net_economy",
                "average", "exp_avg", "net_avg", "dot_pct", "runs_added_per_100"],
}
SOURCE = {"batting": "h_bat", "bowling": "h_bowl"}

PROFILE = {
    "batting": [["season"], ["phase"], ["bowl_type"], ["bowling_arm", "bowl_type"], ["position"],
                ["entry"], ["spell_set"], ["setting_chasing"], ["ball_bucket"]],
    "bowling": [["season"], ["phase"], ["spell_set"], ["batting_hand"]],
}
MIN_ROLE_BALLS = 30


def _where(e: Engine, filters: dict | None) -> tuple[str, list]:
    filters = dict(filters or {})
    blocked = CORE_ONLY_FILTERS & filters.keys()
    if blocked:
        raise FilterError(f"{', '.join(sorted(blocked))} count 6-ball overs; use entry_set (5-ball sets) instead")
    clauses, params = [], []
    for key, col in HUNDRED_FILTERS.items():
        if key in filters:
            clauses.append(_int_condition(col, filters.pop(key), params))
    core_sql, core_params = compile_filters(filters, e.resolve_player, e.resolve_team)
    return " AND ".join([*clauses, core_sql]), params + core_params


def splits(e: Engine, player: str | None, role: str = "batting", by: list[str] | None = None,
           filters: dict | None = None, metrics: list[str] | None = None, title: str = "") -> Table:
    """One player's (or, with player=None, the whole league's) record split by `by`."""
    by = list(by or [])
    catalogue = role_metrics(role)
    metrics = list(metrics or METRICS[role])
    for m in metrics:
        if m in NOT_VALIDATED:
            raise FilterError(f"{m} uses win probability, which isn't checked for 100-ball innings")
        if m not in catalogue:
            raise FilterError(f"Unknown {role} metric {m!r}; choose from {', '.join(c for c in catalogue if c not in NOT_VALIDATED)}")
    for d in by:
        if d not in DIMS:
            hint = " (6-ball overs: use entry or entry_set)" if d in CORE_ONLY else ""
            raise FilterError(f"Unknown dimension {d!r}{hint}; choose from {', '.join(DIMS)}")
    where, params = _where(e, filters)
    name = "league"
    if player:
        pid = e.resolve_player(player)
        name = e.name(pid)
        where += " AND player_id = ?"
        params.append(pid)
    select = [f"{DIMS[d]} AS {d}" for d in by] + [f"{catalogue[m][0]} AS {m}" for m in metrics]
    balls = catalogue["balls"][0]
    select.append(f"CASE WHEN {balls} < {LOW_SAMPLE} THEN 'low' WHEN {balls} < {SMALL_SAMPLE} THEN 'small' END AS sample")
    sql = f"SELECT {', '.join(select)} FROM {SOURCE[role]} WHERE {where}"
    if by:
        sql += " GROUP BY ALL ORDER BY " + ", ".join(str(i + 1) for i in range(len(by)))
    cur = e.con.execute(sql, params)
    columns = [c[0] for c in cur.description]
    rows = [list(r) for r in cur.fetchall()]
    if rows and "balls" in columns and all(r[columns.index("balls")] in (None, 0) for r in rows):
        rows = []
    if "sample" in columns and not any(r[-1] for r in rows):
        columns, rows = columns[:-1], [r[:-1] for r in rows]
    label = f" by {', '.join(by)}" if by else " overall"
    return Table(columns, rows, title=title or f"{name}: Hundred {role}{label}",
                 notes=["net stats vs an average Hundred player in the same situation (season, set, wickets, "
                        "settle, chase, ground)", "sample: low < 30 balls, small < 120 balls"] if rows else
                 ["no balls for these filters"])


def innings(e: Engine, player: str) -> Table:
    pid = e.resolve_player(player)
    cur = e.con.execute("""
        SELECT b.match_date AS date, b.season_year AS season, r.team, r.opposition, m.venue, b.innings_no AS inn,
               b.position AS pos, b.entry_legal_balls AS entry_ball, b.runs, b.balls, b.fours, b.sixes,
               coalesce(b.dismissal, 'not out') AS how, p.name AS bowler
        FROM hundred.batting_innings b
        JOIN v_matches m USING (match_id)
        JOIN v_results r ON r.match_id = b.match_id AND r.innings_no = b.innings_no
        LEFT JOIN v_players p ON p.player_id = b.dismissed_by
        WHERE b.player_id = ? ORDER BY b.match_date""", [pid])
    return Table([c[0] for c in cur.description], [list(r) for r in cur.fetchall()],
                 title=f"{e.name(pid)}: Hundred innings")


def profile(e: Engine, player: str, filters: dict | None = None) -> list[Table]:
    tables = []
    for role in ("batting", "bowling"):
        overall = splits(e, player, role, filters=filters)
        balls = overall.records()[0]["balls"] if overall.rows else 0
        if not balls:
            continue
        tables.append(overall)
        if balls < MIN_ROLE_BALLS:
            overall.notes.append(f"breakdowns skipped below {MIN_ROLE_BALLS} balls")
            continue
        tables += [splits(e, player, role, by=by, filters=filters) for by in PROFILE[role]]
        if role == "batting":
            tables.append(innings(e, player))
    return tables


SUMS = """SELECT {keys} count(DISTINCT match_id || ':' || innings_no), sum(runs), sum(faced), sum(out),
                 sum(exp_runs), sum(exp_out)
          FROM v_bat WHERE player_id = ? {group}"""
DIM_SQL = {"competition": "competition", "season": "season_year"}


def combined(player: str, by: list[str] | None = None) -> Table:
    """Batting across Pitchside's competitions and The Hundred. Each ball is compared with its own
    league's average, so net runs and net dismissals add up across leagues."""
    by = list(by or [])
    for d in by:
        if d not in DIM_SQL:
            raise FilterError(f"combined splits by {', '.join(DIM_SQL)} only, got {d!r}")
    keys = "".join(f"{DIM_SQL[d]}, " for d in by)
    group = ("GROUP BY " + ", ".join(DIM_SQL[d] for d in by)) if by else ""
    with open_hundred() as h:
        pid = h.resolve_player(player)
        name = h.name(pid)
        rows = h.con.execute(SUMS.format(keys=keys, group=group), [pid]).fetchall()
    with open_engine() as e:
        rows += e.con.execute(SUMS.format(keys=keys, group=group), [pid]).fetchall()
    acc: dict[tuple, list[float]] = {}
    for r in rows:
        k, v = tuple(r[:len(by)]), r[len(by):]
        if v[2]:
            a = acc.setdefault(k, [0.0] * 6)
            for i, x in enumerate(v):
                a[i] += x or 0
    out = []
    for k in sorted(acc, key=lambda k: tuple(str(x) for x in k)):
        inns, runs, balls, outs, er, eo = acc[k]
        avg = runs / outs if outs else None
        exp_avg = er / eo if eo else None
        out.append([*k, int(inns), int(runs), int(balls), int(outs),
                    round(avg, 2) if avg is not None else None, round(exp_avg, 2) if exp_avg else None,
                    round(avg - exp_avg, 2) if avg is not None and exp_avg else None,
                    round(100 * runs / balls, 2), round(100 * er / balls, 2), round(100 * (runs - er) / balls, 2),
                    "low" if balls < LOW_SAMPLE else "small" if balls < SMALL_SAMPLE else None])
    columns = [*by, "innings", "runs", "balls", "outs", "average", "exp_avg", "net_avg",
               "strike_rate", "exp_sr", "net_sr", "sample"]
    if not any(r[-1] for r in out):
        columns, out = columns[:-1], [r[:-1] for r in out]
    return Table(columns, out, title=f"{name}: batting, Pitchside competitions + The Hundred",
                 notes=["each ball vs an average player in its own league; T20I expectations include associate cricket"])
