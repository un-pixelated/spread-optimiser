# Minimum-SP-to-survive finder for multi-attacker scenarios.
# Finds the smallest total SP spend across HP + whichever of DEF/SPD are in
# play where the combined damage from all attackers (or, with COMBINE =
# "each", every attacker's hit on its own) doesn't KO -- on the max rolls, or
# on at least config.SURVIVE_ROLLS/16 of roll outcomes.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.shared import (
    OUTPUTS_FILE,
    ROOT_DIR,
    iter_spreads,
    meets_survival,
    survival_lines,
)

from calc import (
    NATURE_CANDIDATES,
    _spread_label,
    damage_line,
    evaluate,
    objective,
    parse_config_multi,
    print_attacker_lines,
    select_nature,
    sweep_log_line,
    tracked,
)


def find_min_sp_multi(parsed: dict, nature: str) -> dict:
    stats_used, existing = tracked(parsed)
    # 1 stat -> diagonals up to 64 (2 x 32); 2 stats -> up to 66 (the total-SP
    # cap binds before 3 x 32 = 96 would). iter_spreads enforces both caps.
    max_total = 64 if len(stats_used) == 1 else 66
    fixed = sum(parsed["fixed_sp"].values())

    evaluated = []
    best_effort = None

    for total in range(0, max_total + 1):
        survivors = []
        for spread, deltas in iter_spreads(existing, stats_used, total, fixed):
            point = evaluate(parsed, nature, spread, deltas)
            point["total"] = total
            evaluated.append(sweep_log_line(stats_used, point, parsed))

            # tracked across the whole sweep as a fallback for the
            # not-survivable case, where the best available spread (lowest
            # % dealt) is more useful than a bare "not survivable".
            if best_effort is None or objective(point, parsed) < objective(
                best_effort, parsed
            ):
                best_effort = point

            if meets_survival(point["odds"], parsed["survive_rolls"]):
                survivors.append(point)

        if survivors:
            best = max(survivors, key=lambda r: r["HP_SP"])
            best["survives"] = True
            return {"stats_used": stats_used, "best": best, "evaluated": evaluated}

    if best_effort is not None:
        best_effort["survives"] = False
    return {"stats_used": stats_used, "best": best_effort, "evaluated": evaluated}


def report(result, nature, parsed, primary: bool = True):
    stats_used = result["stats_used"]
    best = result["best"]
    survive_rolls = parsed["survive_rolls"]
    # e.g. "", " EACH HIT", " 2 TURNS", " 2 HITS OF EACH ATTACK"
    hits = parsed["hits"]
    if parsed["combine"] == "each":
        each = f" {hits} HITS OF EACH ATTACK" if hits > 1 else " EACH HIT"
    else:
        each = f" {hits} TURNS" if hits > 1 else ""

    if primary:
        OUTPUTS_FILE.write_text("".join(line + "\n" for line in result["evaluated"]))

    print(f"\nDefender nature: {nature}")
    if not best["survives"]:
        print("NOT SURVIVABLE")
    elif survive_rolls < 16:
        print(f"MINIMUM SP TO SURVIVE{each} >= {survive_rolls}/16 ROLLS")
    else:
        print(f"MINIMUM SP TO SURVIVE{each}")
    print(f"  Spread:  {_spread_label(stats_used, best)}")
    print_attacker_lines(best)
    print(damage_line(best, parsed, f", total +{best['total']} SP"))
    for line in survival_lines(best, survive_rolls):
        print(line)

    if primary:
        print()
        print(f"Sweep log: {OUTPUTS_FILE.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    parsed = parse_config_multi()

    if parsed["defender_nature"] is not None:
        nature = parsed["defender_nature"]
        report(find_min_sp_multi(parsed, nature), nature, parsed, primary=True)
    else:
        candidates = {n: find_min_sp_multi(parsed, n) for n in NATURE_CANDIDATES}
        survivable = {n: r for n, r in candidates.items() if r["best"]["survives"]}

        if survivable:
            winner = select_nature(survivable, lambda n: survivable[n]["best"]["total"])
        else:
            # nothing survives under any candidate nature — fall back to
            # whichever candidate deals the least damage instead.
            winner = select_nature(
                candidates, lambda n: objective(candidates[n]["best"], parsed)
            )

        report(candidates[winner], winner, parsed, primary=True)

        if winner != "Serious":
            report(candidates["Serious"], "Serious", parsed, primary=False)
