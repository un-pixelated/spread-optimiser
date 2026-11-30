# Minimum-SP-to-survive finder for Pokémon Champions
# Ignores config.BUDGET/config.TUNER — finds the smallest total SP spend
# (across HP + DEFENSIVE_STAT) where the hit doesn't KO -- on its max roll, or
# on at least config.SURVIVE_ROLLS of its 16 rolls.

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.shared import (
    OUTPUTS_FILE,
    ROOT_DIR,
    chip_pct,
    iter_spreads,
    meets_survival,
    survival_lines,
)

from calc import evaluate, parse_config, resolve_defender_natures, spread_line


def find_min_sp(
    parsed: dict,
    nature: str,
    primary: bool = True,  # writes outputs.txt; False for comparison-only runs
) -> dict | None:
    def_stat = parsed["defensive_stat"]
    # Only HP + DEFENSIVE_STAT are tracked; iter_spreads enforces the 32/stat
    # (and 66-total) caps, so walking totals 0..64 covers every valid spread.
    existing = {"hp": parsed["existing_hp"], def_stat: parsed["existing_def"]}
    fixed = sum(parsed["fixed_sp"].values())
    log_lines = []
    best = None

    def flush_log():
        if primary:
            OUTPUTS_FILE.write_text("".join(line + "\n" for line in log_lines))

    for total in range(0, 65):
        survivors = []
        for spread, deltas in iter_spreads(existing, [def_stat], total, fixed):
            point = evaluate(parsed, nature, spread, deltas)
            point["total"] = total
            log_lines.append(
                f"+{point['delta_hp']:>2} HP / +{point[f'delta_{def_stat}']:>2} {def_stat.upper()}  "
                f"(totals {point['HP_SP']}/{point[f'{def_stat}_SP']}) -> "
                f"{point['DMG']}/{point['HP']} ({point['damage_dealt'] * 100:.2f}%)  [{point['desc']}]"
            )

            # tracked across the whole sweep as a fallback for the
            # not-survivable case, where the best available spread (lowest
            # % dealt) is more useful than a bare "not survivable".
            if best is None or point["damage_dealt"] < best["damage_dealt"]:
                best = point

            if meets_survival(point["odds"], parsed["survive_rolls"]):
                survivors.append(point)

        if survivors:
            # tie-break: prefer more HP over more of the defensive stat — HP
            # helps against any threat, the defensive stat only helps this one.
            winner = max(survivors, key=lambda r: r["HP_SP"])
            winner["survives"] = True
            flush_log()
            return winner

    flush_log()
    if best is not None:
        best["survives"] = False
    return best


if __name__ == "__main__":
    parsed = parse_config()
    def_stat = parsed["defensive_stat"]
    survive_rolls = parsed["survive_rolls"]
    hits = f" {parsed['hits']} HITS" if parsed["hits"] > 1 else ""
    for nature, label, primary in resolve_defender_natures(
        parsed["defender_nature"], def_stat
    ):
        if label:
            print(f"\nDefender nature: {nature}  ({label})")

        result = find_min_sp(parsed, nature, primary=primary)

        print()
        if result is None:
            print("NOT SURVIVABLE")
        else:
            pct = result["DMG"] / result["HP"] * 100
            if not result["survives"]:
                print("NOT SURVIVABLE")
            elif survive_rolls < 16:
                print(f"MINIMUM SP TO SURVIVE{hits} >= {survive_rolls}/16 ROLLS")
            else:
                print(f"MINIMUM SP TO SURVIVE{hits}")
            print(spread_line(result, def_stat, f", total +{result['total']} SP"))
            print(
                f"  Damage:  {result['DMG']} / {result['HP']} HP"
                f"  ({pct:.1f}% dealt, {100 - pct - chip_pct(result):.1f}% remaining)"
            )
            for line in survival_lines(result, survive_rolls):
                print(line)
            print(f"  Desc:    {result['desc']}")

        if primary:
            print()
            print(f"Sweep log: {OUTPUTS_FILE.relative_to(ROOT_DIR)}")
