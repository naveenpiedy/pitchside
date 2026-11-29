"""Build and check db/hundred.duckdb with Pitchside's own loader, run inside a Hundred scope.

The scope swaps a few module-level settings for the duration of a call, so the shared code
sees The Hundred without being edited:
- runs_added.MAX_BALLS = 100: the run-production curve and "complete innings" use the
  100-ball allocation (at 120 no Hundred innings counts as complete)
- the alias tables come from hundred/aliases.toml
- attribute fetches see the Hundred's players next to the tracked competitions'
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import duckdb

from pitchside import config
from pitchside.config import Tournament, load_aliases
from pitchside.etl import attributes, quality
from pitchside.etl import load as loader
from pitchside.etl.download import download
from pitchside.etl.register import connect_registry, load_attributes
from pitchside.model import derive, runs_added

from hundred import ALIASES_TOML, FULL_BALLS, HUNDRED


def aliases() -> dict[str, dict[str, str]]:
    return load_aliases(ALIASES_TOML)


@contextmanager
def hundred_scope() -> Iterator[None]:
    with mock.patch.object(runs_added, "MAX_BALLS", FULL_BALLS), \
            mock.patch.object(derive, "load_aliases", aliases), \
            mock.patch.object(quality, "load_aliases", aliases):
        yield


def load(t: Tournament = HUNDRED, matches: Iterable[tuple[str, dict, str]] | None = None,
         fetch: bool = True, source: str | None = None) -> loader.LoadResult:
    """Download the Cricsheet zip (unless `matches` are given) and load new or revised matches."""
    if matches is None:
        if fetch or not t.zip_path.exists():
            download(t.zip_url, t.zip_path)
        matches, source = loader.iter_zip(t.zip_path), t.zip_path.name
    con = loader.connect(t.db_path)
    try:
        with hundred_scope():
            return loader.load_matches(con, t, matches, source=source or "matches")
    finally:
        con.close()


def rebuild(t: Tournament = HUNDRED) -> int:
    con = loader.connect(t.db_path)
    try:
        with hundred_scope():
            return loader.rebuild(con, t)
    finally:
        con.close()


def check(t: Tournament = HUNDRED) -> list[quality.Check]:
    con = duckdb.connect(str(t.db_path), read_only=True)
    try:
        registry = config.REGISTRY_DB.exists()
        if registry:
            con.execute(f"ATTACH '{config.REGISTRY_DB.as_posix()}' AS reg (READ_ONLY)")
        with hundred_scope():
            return quality.run_checks(con, registry_attached=registry)
    finally:
        con.close()


def fetch_attributes(t: Tournament = HUNDRED, log=print) -> dict[str, int]:
    """Batting hand / bowling style for Hundred players not yet in data/player_attributes.csv."""
    tracked = config.load_tournaments()
    with mock.patch.object(attributes, "load_tournaments", lambda: {**tracked, t.key: t}):
        stats = attributes.fetch_attributes(log=log)
    con = connect_registry()
    try:
        load_attributes(con)
    finally:
        con.close()
    return stats


def db_exists(t: Tournament = HUNDRED) -> bool:
    return Path(t.db_path).exists()
