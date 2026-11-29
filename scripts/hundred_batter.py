"""One batter's record in The Hundred, read straight from Cricsheet's hnd_male zip.

The Hundred is deliberately not a Pitchside competition (100-ball format, 5-ball sets), so this
script stands apart from the engine: raw numbers only, no net stats. Phases go by legal balls
before the delivery: powerplay 1-25, middle 26-75, death 76-100. The league strike rate is every
batter's runs per ball faced in the same season, as rough context.

usage: uv run python scripts/hundred_batter.py <player id or Cricsheet name, e.g. "D Brevis">
           [--season 2026] [--zip PATH]
"""

from __future__ import annotations

import argparse
import json
import zipfile
from collections import defaultdict
from pathlib import Path

import duckdb

from pitchside.config import CRICSHEET_BASE, RAW_DIR, REGISTRY_DB
from pitchside.etl.download import download

ZIP = RAW_DIR / "hundred" / "hnd_male_json.zip"
NOT_OUT = {"retired hurt", "retired not out"}


def phase(legal_before: int) -> str:
    return "powerplay" if legal_before < 25 else "middle" if legal_before < 75 else "death"


def matches(zip_path: Path):
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():
            if name.endswith(".json"):
                yield json.loads(z.read(name))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("player", help="Cricsheet registry id or name as Cricsheet spells it")
    ap.add_argument("--season", help="only this season, e.g. 2026")
    ap.add_argument("--zip", type=Path, default=ZIP, help=f"Cricsheet zip (default {ZIP}, downloaded if missing)")
    args = ap.parse_args()

    if not args.zip.exists():
        download(f"{CRICSHEET_BASE}/downloads/hnd_male_json.zip", args.zip)
    bowl_type: dict[str, str] = {}
    if REGISTRY_DB.exists():
        with duckdb.connect(str(REGISTRY_DB), read_only=True) as reg:
            bowl_type = dict(reg.execute("SELECT player_id, bowl_type FROM player_attributes").fetchall())

    innings, splits = [], defaultdict(lambda: [0, 0, 0])   # (kind, value) -> runs, balls, outs
    league = defaultdict(lambda: [0, 0])                    # season -> runs, balls faced
    for d in matches(args.zip):
        info = d["info"]
        season = str(info["season"])
        if args.season and season != args.season:
            continue
        people = info["registry"]["people"]
        is_me = lambda name: args.player in (name, people.get(name))  # noqa: E731
        for inn_no, inn in enumerate(d["innings"], start=1):
            if inn.get("super_over"):
                continue
            legal, order, me = 0, [], None
            for over in inn["overs"]:
                for dl in over["deliveries"]:
                    for p in (dl["batter"], dl["non_striker"]):
                        if p not in order:
                            order.append(p)
                    extras = dl.get("extras", {})
                    faced = "wides" not in extras
                    runs = dl["runs"]["batter"]
                    if faced:
                        league[season][0] += runs
                        league[season][1] += 1
                    bowler_type = bowl_type.get(people.get(dl["bowler"])) or "unknown"
                    out_here = [w for w in dl.get("wickets", []) if is_me(w["player_out"]) and w["kind"] not in NOT_OUT]
                    if me is None and (is_me(dl["batter"]) or out_here):
                        mine = dl["batter"] if is_me(dl["batter"]) else out_here[0]["player_out"]
                        me = dict(date=info["dates"][0], season=season, team=inn["team"],
                                  opp=next(t for t in info["teams"] if t != inn["team"]), venue=info["venue"],
                                  inn=inn_no, pos=order.index(mine) + 1, entry_ball=legal,
                                  runs=0, balls=0, fours=0, sixes=0, how="not out", bowler="")
                    if is_me(dl["batter"]) and faced:
                        boundary = not dl["runs"].get("non_boundary", False)
                        me["runs"] += runs
                        me["balls"] += 1
                        me["fours"] += boundary and runs == 4
                        me["sixes"] += boundary and runs == 6
                        for key in (("phase", phase(legal)), ("bowl_type", bowler_type)):
                            splits[key][0] += runs
                            splits[key][1] += 1
                    if out_here:
                        me["how"], me["bowler"] = out_here[0]["kind"], dl["bowler"]
                        for key in (("phase", phase(legal)), ("bowl_type", bowler_type)):
                            splits[key][2] += 1
                    if faced and "noballs" not in extras:
                        legal += 1
            if me:
                innings.append(me)

    if not innings:
        raise SystemExit(f"No Hundred innings for {args.player!r}")
    innings.sort(key=lambda x: x["date"])
    cols = ["date", "season", "team", "opp", "venue", "inn", "pos", "entry_ball", "runs", "balls", "fours", "sixes", "how", "bowler"]
    print("|".join(cols))
    for x in innings:
        print("|".join(str(int(x[c]) if isinstance(x[c], bool) else x[c]) for c in cols))

    by_season = defaultdict(lambda: [0, 0, 0, 0])
    for x in innings:
        s = by_season[x["season"]]
        s[0] += 1
        s[1] += x["runs"]
        s[2] += x["balls"]
        s[3] += x["how"] != "not out"
    print("\nseason|inns|runs|balls|outs|average|strike_rate|league_strike_rate")
    for season, (n, r, b, o) in sorted(by_season.items()):
        lr, lb = league[season]
        avg = f"{r / o:.1f}" if o else "-"
        print(f"{season}|{n}|{r}|{b}|{o}|{avg}|{100 * r / b:.1f}|{100 * lr / lb:.1f}")

    print("\nsplit|runs|balls|outs|strike_rate")
    for (kind, value), (r, b, o) in sorted(splits.items()):
        print(f"{kind}={value}|{r}|{b}|{o}|{100 * r / b if b else 0:.1f}")


if __name__ == "__main__":
    main()
