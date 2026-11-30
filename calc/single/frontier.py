# SP frontier for Pokémon Champions: the best spread at every total SP added (across HP + DEFENSIVE_STAT), so you can see where survival kicks in
# and how much each SP past that point is still worth. Reads the same config
# as calc.py, ignoring BUDGET/TUNER. Console shows the key rows; the full
# frontier goes to outputs/outputs.txt.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.shared import (
    OUTPUTS_FILE,
    ROOT_DIR,
    frontier_key,
    iter_spreads,
    report_frontier,
)

from calc import evaluate, parse_config, resolve_defender_natures


def frontier(parsed: dict, nature: str) -> list[tuple[int, dict]]:
    """[(total, row)]: the best spread (frontier_key) at every total SP added.
    iter_spreads enforces the caps, so totals past them simply yield nothing."""
    def_stat = parsed["defensive_stat"]
    existing = {"hp": parsed["existing_hp"], def_stat: parsed["existing_def"]}
    fixed = sum(parsed["fixed_sp"].values())
    points = []
    for total in range(0, 65):
        rows = [
            evaluate(parsed, nature, spread, deltas)
            for spread, deltas in iter_spreads(existing, [def_stat], total, fixed)
        ]
        if rows:
            points.append(
                (total, min(rows, key=frontier_key(lambda r: r["damage_dealt"])))
            )
    return points


if __name__ == "__main__":
    parsed = parse_config()
    def_stat = parsed["defensive_stat"]
    # only the primary nature (explicit, or the auto-picked one)
    nature, label, _ = resolve_defender_natures(parsed["defender_nature"], def_stat)[0]
    if label:
        print(f"\nDefender nature: {nature}  ({label})")
    report_frontier(
        frontier(parsed, nature),
        lambda r: f"{r['HP_SP']} HP / {r[f'{def_stat}_SP']} {def_stat.upper()}",
        lambda r: r["damage_dealt"],
        parsed["survive_rolls"],
    )
    print()
    print(f"Full frontier: {OUTPUTS_FILE.relative_to(ROOT_DIR)}")
