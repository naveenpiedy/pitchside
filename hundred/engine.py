"""Open Pitchside's engine over db/hundred.duckdb only, plus Hundred-specific views.

open_engine() picks competitions from tournaments.toml, where The Hundred deliberately isn't.
Here its competition list and alias tables are swapped for the Hundred's while it opens.
Once open, the Engine holds everything it needs and the swap is undone.

h_bat / h_bowl are v_bat / v_bowl plus:
- set_no      the 5-ball set (1-20)
- entry_set   the set the batter walked in during (openers: 1)
- spell_set   1 = the bowler's first set in a row, 2 = the second of a 10-ball spell
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest import mock

from pitchside import engine as core
from pitchside.config import Tournament
from pitchside.engine import Engine

from hundred import HUNDRED
from hundred.build import aliases

SETS = """
CREATE OR REPLACE TEMP TABLE h_sets AS
WITH s AS (SELECT match_id, innings_no, over_no, any_value(bowler_id) AS bowler_id
           FROM v_balls GROUP BY ALL)
SELECT match_id, innings_no, over_no,
       CASE WHEN lag(bowler_id) OVER w = bowler_id AND lag(over_no) OVER w = over_no - 1 THEN 2 ELSE 1 END
           AS spell_set
FROM s WINDOW w AS (PARTITION BY match_id, innings_no ORDER BY over_no)
"""

EXTRA = """
CREATE OR REPLACE TEMP VIEW h_{role} AS
SELECT v.*, v.over_no + 1 AS set_no, v.entry_balls // 5 + 1 AS entry_set, coalesce(s.spell_set, 1) AS spell_set
FROM v_{role} v LEFT JOIN h_sets s USING (match_id, innings_no, over_no)
"""


@contextmanager
def open_hundred(t: Tournament = HUNDRED) -> Iterator[Engine]:
    if not t.db_path.exists():
        raise FileNotFoundError(f"{t.db_path} not built; run `uv run python -m hundred load`")
    with mock.patch.object(core, "load_tournaments", lambda: {t.key: t}), \
            mock.patch.object(core, "load_aliases", aliases):
        e = core.open_engine([t.key])
    try:
        e.con.execute(SETS)
        for role in ("bat", "bowl"):
            e.con.execute(EXTRA.format(role=role))
        yield e
    finally:
        e.close()
