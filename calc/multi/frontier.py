# SP frontier for multi-attacker scenarios: the best spread at every total SP
# added across HP + whichever of DEF/SPD the attackers hit, by survival odds
# and then damage (summed, or the worst single hit with COMBINE = "each"). Reads the same config as
# calc.py, ignoring BUDGET/TUNER. Console shows the key rows; the full frontier
# goes to outputs/outputs.txt.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.shared import (
    ROOT_DIR,
    OUTPUTS_FILE,
    iter_spreads,
    frontier_key,
    report_frontier,
)

from calc import (
    parse_config_multi,
    NATURE_CANDIDATES,
    tracked,
    evaluate,
    objective,
    optimise_multi,
    select_nature,
)


def frontier(parsed: dict, nature: str) -> list[tuple[int, dict]]:
    """[(total, row)]: the best spread (frontier_key) at every total SP added. The
    ceiling is 64 for one tracked stat, 66 for two (as in survive.py)."""
    stats_used, existing = tracked(parsed)
    max_total = 64 if len(stats_used) == 1 else 66
    fixed = sum(parsed["fixed_sp"].values())
    points = []
    for total in range(0, max_total + 1):
        rows = [
            evaluate(parsed, nature, spread, deltas)
            for spread, deltas in iter_spreads(existing, stats_used, total, fixed)
        ]
        if rows:
            points.append(
                (total, min(rows, key=frontier_key(lambda r: objective(r, parsed))))
            )
    return points


if __name__ == "__main__":
    parsed = parse_config_multi()
    stats_used, _ = tracked(parsed)

    nature = parsed["defender_nature"]
    if nature is None:
        # pick the candidate with the lowest damage at full investment -- one
        # max-budget sweep each, rather than a whole frontier per nature
        full = {**parsed, "budget": 66}
        results = {n: optimise_multi(full, n) for n in NATURE_CANDIDATES}
        valid = {n: r for n, r in results.items() if r is not None}
        nature = select_nature(valid, lambda n: objective(valid[n]["best"], parsed))
        print(f"\nDefender nature: {nature}  (auto-selected, best at full investment)")
    else:
        print(f"\nDefender nature: {nature}")

    report_frontier(
        frontier(parsed, nature),
        lambda r: " / ".join(
            [f"{r['HP_SP']} HP"] + [f"{r[f'{s}_SP']} {s.upper()}" for s in stats_used]
        ),
        lambda r: objective(r, parsed),
        parsed["survive_rolls"],
    )
    print()
    print(f"Full frontier: {OUTPUTS_FILE.relative_to(ROOT_DIR)}")
