"""The Hundred, kept apart from the Pitchside engine.

The Hundred is a 100-ball format (Cricsheet files it as 20 "overs" of 5 balls), so it isn't a
Pitchside competition: it is not in tournaments.toml, the engine never opens it by default, and
nothing in src/pitchside knows about it. This package reuses Pitchside's loader, net-stat
baselines, metric definitions and filter grammar unchanged, and adds what is specific to the format:

- runs added fitted on 100-ball innings (the core model's curve stops at 120 balls)
- entry point in 5-ball sets, the set number, and whether a ball is the first or second set of a
  bowler's spell (a bowler bowls 5 or 10 in a row)
- its own team / ground names (aliases.toml here), including the 2026 renames

Win probability is built by the shared derive step but has not been checked against 100-ball
innings, so the analyses here leave WPA out.

    uv run python -m hundred load
    uv run python -m hundred profile "D Brevis"
"""

from __future__ import annotations

from pathlib import Path

from pitchside.config import Tournament

HERE = Path(__file__).resolve().parent
ALIASES_TOML = HERE / "aliases.toml"
FULL_BALLS = 100

HUNDRED = Tournament(
    key="hundred",
    name="The Hundred",
    cricsheet="hnd_male",
    event="The Hundred Men's Competition",
    format="T20",  # Cricsheet's match_type for Hundred games; the loader filters on it
    status="ongoing",
)
