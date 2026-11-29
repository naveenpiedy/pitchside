"""uv run python -m hundred <command> (see hundred/__init__.py)."""

from __future__ import annotations

import typer

from pitchside.engine import NameNotFound, PlayerNotFound
from pitchside.etl.quality import summarize
from pitchside.stats.filters import FilterError, parse_cli_filters
from pitchside.stats.table import Table

from hundred import analysis, build
from hundred.engine import open_hundred

app = typer.Typer(add_completion=False, no_args_is_help=True,
                  help="The Hundred, analysed apart from the Pitchside engine.")
FILTER_OPT = typer.Option(None, "--filter", "-f", help="key=value, e.g. season=2025+, set=16-20, spell_set=2")
BY_OPT = typer.Option(None, "--by", help="comma-separated dimensions, e.g. season,phase or spell_set")


def _show(tables: Table | list[Table]) -> None:
    for t in tables if isinstance(tables, list) else [tables]:
        typer.echo(t.render() + "\n")


def _by(value: str | None) -> list[str]:
    return [d.strip() for d in value.split(",") if d.strip()] if value else []


def _run(fn):
    try:
        fn()
    except (FilterError, PlayerNotFound, NameNotFound, FileNotFoundError) as err:
        typer.echo(f"error: {err}", err=True)
        raise typer.Exit(1) from err


@app.command()
def load(fetch: bool = typer.Option(True, help="Download the latest Cricsheet zip first"),
         attributes: bool = typer.Option(True, help="Fetch batting hand / bowling style for new players")) -> None:
    """Download hnd_male_json.zip and build db/hundred.duckdb (idempotent)."""
    r = build.load(fetch=fetch)
    typer.echo(f"hundred: {r.added} added, {r.updated} updated, {r.skipped} skipped (data_version {r.data_version})")
    if attributes and r.added:
        build.fetch_attributes(log=typer.echo)
    typer.echo(summarize(build.check()))


@app.command()
def rebuild() -> None:
    """Recompute derived tables and baselines without new data."""
    typer.echo(f"hundred: rebuilt (data_version {build.rebuild()})")


@app.command()
def check() -> None:
    """Data-quality checks (Pitchside's, with the Hundred's aliases)."""
    typer.echo(summarize(build.check()))


@app.command()
def profile(player: str, filters: list[str] = FILTER_OPT) -> None:
    """Batting and bowling with net stats, by season, phase, matchup, position, entry and spell."""
    def go():
        with open_hundred() as e:
            _show(analysis.profile(e, player, parse_cli_filters(filters)))
    _run(go)


@app.command()
def splits(player: str = typer.Argument(None, help="omit for the whole league"), by: str = BY_OPT,
           role: str = typer.Option("batting", help="batting | bowling"), filters: list[str] = FILTER_OPT,
           metrics: str = typer.Option(None, help="comma-separated metric names")) -> None:
    """Any split: Pitchside's dimensions plus set, entry_set, entry, spell_set."""
    def go():
        with open_hundred() as e:
            _show(analysis.splits(e, player, role, _by(by), parse_cli_filters(filters), _by(metrics) or None))
    _run(go)


@app.command()
def innings(player: str) -> None:
    """Every Hundred innings of a batter."""
    def go():
        with open_hundred() as e:
            _show(analysis.innings(e, player))
    _run(go)


@app.command()
def combined(player: str, by: str = typer.Option("competition", help="competition, season, both or none")) -> None:
    """Batting across Pitchside's competitions plus The Hundred, with combined net stats."""
    dims = {"both": ["competition", "season"], "none": []}.get(by, _by(by))
    _run(lambda: _show(analysis.combined(player, dims)))


if __name__ == "__main__":
    app()
